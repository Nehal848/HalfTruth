/**
 * Alpine reactive store `judge` for the read-only spectator / judge dashboard.
 */

import { formatEndReason, smoothSkew } from "../store.js";
import { formatTime } from "../ui.js";
import { SpectatorSocket } from "./socket.js";

export function buildInfoMapRows(views) {
    const roles = ["hacker", "analyst", "agent"];
    if (views?.coordinator) {
        roles.push("coordinator");
    }
    const items = [
        { label: "Hardware Serial", check: (v) => Boolean(v?.private?.serial) || v?.role === "hacker" },
        { label: "OTP Header & Hex Feed", check: (v) => Boolean(v?.private?.feed) || v?.role === "hacker" },
        { label: "Wire Rulebook", check: (v) => Boolean(v?.private?.rulebook) },
        { label: "Header & LED Tables", check: (v) => Boolean(v?.private?.header_table) },
        { label: "Physical Wires", check: (v) => Boolean(v?.private?.wires) },
        { label: "Keypad LED", check: (v) => Boolean(v?.private?.led) },
        ...(views?.coordinator
            ? [
                  { label: "Power/Heat Ops Manual", check: (v) => Boolean(v?.ops_manual) },
                  { label: "Power Grid & 3-Digit Auth", check: (v) => v?.role === "coordinator" },
              ]
            : []),
    ];
    return items.map((item) => ({
        label: item.label,
        cells: Object.fromEntries(roles.map((r) => [r, item.check(views?.[r])])),
    }));
}

export function summarizeJudgeEvent(ev) {
    if (!ev) {
        return "";
    }
    if (ev.action_type === "cut_wire") {
        return `cut wire #${ev.payload?.wire_id} -> ${ev.result?.result || ""}`;
    }
    if (ev.action_type === "enter_otp") {
        return `entered OTP ${ev.payload?.code} -> ${ev.result?.result || ""}`;
    }
    if (ev.action_type === "enter_auth") {
        return `entered Auth ${ev.payload?.code} -> ${ev.result?.result || ""}`;
    }
    if (ev.action_type === "power_set" || ev.action_type === "set_power") {
        const comms = ev.payload?.comms ?? ev.result?.comms;
        const vault = comms !== undefined ? 100 - comms : ev.payload?.vault;
        return `power ${comms}/${vault}`;
    }
    if (ev.action_type === "vent_toggled" || ev.action_type === "toggle_vent") {
        const stateLabel = ev.result?.open ?? ev.payload?.open ? "opened" : "closed";
        return `vent #${ev.payload?.vent} ${stateLabel}`;
    }
    if (ev.action_type === "override_used" || ev.action_type === "override") {
        return `override engaged (+${ev.payload?.bonus_s ?? ev.result?.applied_s ?? "?"}s)`;
    }
    if (ev.action_type === "env_overheat") {
        return `OVERHEAT strike #${ev.payload?.strikes ?? "?"} -> reset ${ev.payload?.reset_to ?? "?"}`;
    }
    if (ev.action_type === "env_lockout_end") {
        return "thermal lockout cleared";
    }
    if (ev.action_type === "terminal_cmd") {
        return `cmd '${ev.payload?.cmd}'`;
    }
    if (ev.action_type === "game_started") {
        return `game started (${ev.payload?.mode}/${ev.payload?.difficulty})`;
    }
    if (ev.action_type === "game_ended") {
        return `ended: ${ev.payload?.result} (${ev.payload?.reason})`;
    }
    if (ev.action_type === "deadline_extended") {
        return `extended +${ev.payload?.seconds}s (${ev.payload?.reason})`;
    }
    return `${ev.action_type}`;
}

export function createJudgeStore(bootstrap, { socket = null } = {}) {
    let tickTimer = null;
    let lastTickPerf = 0;

    const emptyMetrics = {
        ack_ms: { p50: 0, p95: 0, max: 0, n: 0 },
        pipeline_ms: { p50: 0, p95: 0, max: 0, n: 0 },
        broadcast_ms: { p50: 0, p95: 0, max: 0, n: 0 },
        redis_ms: 0,
        db_ms: 0,
        actions_total: 0,
        version: 0,
        connections: { players: 0, spectators: 0 },
        supervisor: "missing",
    };

    const store = {
        roomCode: bootstrap.roomCode,
        connection: "connecting",
        version: 0,
        session: {
            room_code: bootstrap.roomCode,
            mode: bootstrap.mode || "3P",
            difficulty: bootstrap.difficulty || "normal",
            status: bootstrap.initialStatus || "WAITING",
        },
        lobby: null,
        views: {},
        full: null,
        answerKey: {},
        players: [],
        events: [],
        timing: { duration_ms: 600000 },
        remainingMs: 600000,
        durationMs: 600000,
        skewMs: null,
        metrics: emptyMetrics,
        ackP95History: [],
        heatHistory: [],
        networkRttMs: null,
        result: null,
        endReason: null,
        fatalError: null,

        // UI controls
        layout: "grid", // 'grid' | 'focus' | 'presenter'
        focusedRole: "hacker",
        godViewOpen: true,
        fullStateOpen: false,
        frozen: false,
        pendingUpdates: 0,
        _buffered: [],
        roleFilter: "all",
        tagFilter: "all",
        autoScroll: true,
        paneFlash: { hacker: false, analyst: false, agent: false, coordinator: false },
        lastActionByRole: { hacker: "", analyst: "", agent: "", coordinator: "" },
        _socket: null,

        get status() {
            return this.session?.status || "WAITING";
        },
        get isWaiting() {
            return this.status === "WAITING";
        },
        get isFinished() {
            return this.result === "WON" || this.result === "LOST" || this.status === "WON" || this.status === "LOST";
        },
        get strikes() {
            return this.full?.state?.strikes ?? this.answerKey?.strikes_used ?? 0;
        },
        get maxStrikes() {
            return this.full?.state?.max_strikes ?? this.answerKey?.strikes_allowed ?? 3;
        },
        get progress() {
            return this.full?.state?.progress || { solved: 0, required: 2 };
        },
        get timeFraction() {
            if (!this.durationMs || this.durationMs <= 0) {
                return 0;
            }
            return Math.max(0, Math.min(1, this.remainingMs / this.durationMs));
        },
        get timeCritical() {
            return this.timeFraction <= 0.2 || this.remainingMs <= 60000;
        },
        get endReasonText() {
            return formatEndReason(this.endReason, this.result);
        },
        get infoMapRows() {
            return buildInfoMapRows(this.views);
        },
        get filteredEvents() {
            return this.events.filter((ev) => {
                if (this.roleFilter !== "all") {
                    const evRole = ev.role || "system";
                    if (evRole !== this.roleFilter) {
                        return false;
                    }
                }
                if (this.tagFilter !== "all" && ev.tag !== this.tagFilter) {
                    return false;
                }
                return true;
            });
        },
        get timelineMarkers() {
            const dur = this.durationMs > 0 ? this.durationMs : 600000;
            return this.events
                .filter(
                    (ev) =>
                        ev.tag === "strike" ||
                        ev.tag === "solve" ||
                        ev.tag === "reveal" ||
                        ev.action_type === "env_overheat" ||
                        ev.action_type === "override_used"
                )
                .map((ev) => ({
                    seq: ev.seq,
                    tag: ev.tag,
                    kind: ev.action_type,
                    role: ev.role || "system",
                    pct: Math.min(98, Math.max(1, (ev.t_ms / dur) * 100)),
                    tooltip: `${formatTime(ev.t_ms)} [${ev.tag}] ${ev.role || "system"}: ${summarizeJudgeEvent(ev)}`,
                }));
        },
        get coordinatorHeat() {
            const env = this.views?.coordinator?.environment;
            if (!env || !env.heat) {
                return 0;
            }
            return Number(env.heat.value || 0);
        },
        get heatSparklinePoints() {
            const data = this.heatHistory;
            if (!data || data.length === 0) {
                return "0,24 120,24";
            }
            return data
                .map((val, idx) => {
                    const x = data.length === 1 ? 60 : Math.round((idx / (data.length - 1)) * 120);
                    const y = Math.round(24 - (Math.max(0, Math.min(100, val)) / 100) * 20);
                    return `${x},${y}`;
                })
                .join(" ");
        },
        get sparklinePoints() {
            const data = this.ackP95History;
            if (!data || data.length === 0) {
                return "0,24 120,24";
            }
            const maxVal = Math.max(1, ...data);
            return data
                .map((val, idx) => {
                    const x = data.length === 1 ? 60 : Math.round((idx / (data.length - 1)) * 120);
                    const y = Math.round(24 - (val / maxVal) * 20);
                    return `${x},${y}`;
                })
                .join(" ");
        },
        get fullStateJson() {
            return JSON.stringify(this.full?.state || {}, null, 2);
        },
        get secretsOnlyJson() {
            const st = this.full?.state || {};
            const out = {
                meta: st.meta || {},
                wires_secret: st.puzzles?.wires?.secrets || {},
                otp_secret: st.puzzles?.otp?.secrets || {},
                coordinator_secret: st.secrets || {},
            };
            return JSON.stringify(out, null, 2);
        },

        init() {
            this._startClock();
            const token = this._resolveAndCleanToken();
            const sock =
                socket ||
                new SpectatorSocket({
                    roomCode: this.roomCode,
                    token,
                    initialVersion: this.version,
                });
            this._socket = sock;

            sock.on("open", () => {
                this.connection = "open";
            });
            sock.on("close", () => {
                this.connection = sock.closedByFatal ? "closed" : "reconnecting";
            });
            sock.on("fatal", (msg) => {
                this.fatalError = msg.msg;
                this.connection = "closed";
            });
            sock.on("pong", (msg) => {
                this.networkRttMs = msg.networkRttMs;
            });
            sock.on("clock", (msg) => {
                if (typeof msg.server_t === "number") {
                    this.skewMs = smoothSkew(this.skewMs, msg.server_t);
                }
                if (typeof msg.remaining_ms === "number") {
                    this.remainingMs = Math.max(0, msg.remaining_ms);
                    lastTickPerf = typeof performance !== "undefined" ? performance.now() : 0;
                }
            });
            sock.on("metrics", (msg) => {
                this.metrics = msg;
                const p95 = msg.ack_ms?.p95 ?? 0;
                this.ackP95History = [...this.ackP95History, p95].slice(-30);
            });

            const bufferOrApply = (type, msg) => {
                if (this.frozen) {
                    this._buffered.push({ type, msg });
                    this.pendingUpdates = this._buffered.length;
                    return;
                }
                this._applyMessage(type, msg);
            };

            sock.on("lobby", (msg) => bufferOrApply("lobby", msg));
            sock.on("judge_snapshot", (msg) => bufferOrApply("judge_snapshot", msg));
            sock.on("judge_state", (msg) => bufferOrApply("judge_state", msg));
            sock.on("judge_event", (msg) => bufferOrApply("judge_event", msg));
            sock.on("presence", (msg) => bufferOrApply("presence", msg));
            sock.on("end", (msg) => bufferOrApply("end", msg));

            sock.connect();
        },

        _resolveAndCleanToken() {
            const key = `ht_judge_token_${this.roomCode}`;
            let token = bootstrap.token || "";
            try {
                if (token) {
                    window.sessionStorage.setItem(key, token);
                } else {
                    token = window.sessionStorage.getItem(key) || "";
                }
                if (window.location.search.includes("token=")) {
                    window.history.replaceState({}, document.title, window.location.pathname);
                }
            } catch (_err) {
                // Ignore storage/history unavailability in non-browser tests
            }
            return token;
        },

        _applyMessage(type, msg) {
            if (type === "lobby") {
                this.lobby = msg.snapshot;
                if (msg.snapshot?.status) {
                    this.session = { ...this.session, status: msg.snapshot.status };
                }
                return;
            }
            if (type === "judge_snapshot") {
                this.lobby = null;
                this.version = msg.version;
                this.session = msg.session;
                this.views = msg.views || {};
                this.full = msg.full || null;
                this.answerKey = msg.answer_key || {};
                this.players = msg.players || [];
                this.events = msg.events || [];
                this.timing = msg.timing || { duration_ms: 600000 };
                this.durationMs = this.timing.duration_ms || 600000;
                const snapHeat = msg.views?.coordinator?.environment?.heat?.value;
                if (typeof snapHeat === "number") {
                    this.heatHistory = [snapHeat];
                }
                return;
            }
            if (type === "judge_state") {
                if (typeof msg.version === "number" && msg.version < this.version) {
                    return;
                }
                const prevViews = this.views || {};
                this.version = msg.version;
                this.views = msg.views || {};
                this.full = msg.full || null;
                this.answerKey = msg.answer_key || {};
                this.session = { ...this.session, status: msg.status };
                const liveHeat = msg.views?.coordinator?.environment?.heat?.value;
                if (typeof liveHeat === "number") {
                    this.heatHistory = [...this.heatHistory, liveHeat].slice(-40);
                }
                for (const r of ["hacker", "analyst", "agent", "coordinator"]) {
                    if (JSON.stringify(prevViews[r]) !== JSON.stringify(this.views[r])) {
                        this._flashRolePane(r);
                    }
                }
                return;
            }
            if (type === "judge_event") {
                const ev = msg.event;
                if (ev) {
                    const exists = this.events.some((e) => e.seq === ev.seq);
                    if (!exists) {
                        this.events = [...this.events, ev].slice(-200);
                    }
                    if (ev.role) {
                        this.lastActionByRole = {
                            ...this.lastActionByRole,
                            [ev.role]: summarizeJudgeEvent(ev),
                        };
                    }
                }
                return;
            }
            if (type === "presence") {
                this.players = msg.players || [];
                return;
            }
            if (type === "end") {
                this.result = msg.result;
                this.endReason = msg.reason || null;
                this.session = { ...this.session, status: msg.result };
            }
        },

        _flashRolePane(role) {
            this.paneFlash = { ...this.paneFlash, [role]: true };
            setTimeout(() => {
                this.paneFlash = { ...this.paneFlash, [role]: false };
            }, 600);
        },

        toggleFreeze() {
            this.frozen = !this.frozen;
            if (!this.frozen && this._buffered.length > 0) {
                const batch = this._buffered;
                this._buffered = [];
                this.pendingUpdates = 0;
                for (const item of batch) {
                    this._applyMessage(item.type, item.msg);
                }
                this._socket?.requestSync();
            }
        },

        setLayout(mode) {
            this.layout = mode;
        },

        togglePresenter() {
            this.layout = this.layout === "presenter" ? "grid" : "presenter";
        },

        focusRolePane(role) {
            if (role === "coordinator" && this.session?.mode !== "4P") {
                return;
            }
            this.focusedRole = role;
            this.layout = "focus";
        },

        toggleFullscreen() {
            if (typeof document === "undefined") {
                return;
            }
            if (!document.fullscreenElement) {
                document.documentElement.requestFullscreen?.().catch(() => {});
            } else {
                document.exitFullscreen?.().catch(() => {});
            }
        },

        handleShortcut(event) {
            const tag = event.target?.tagName?.toLowerCase();
            if (tag === "input" || tag === "textarea" || tag === "select") {
                return;
            }
            if (event.key === "1") this.focusRolePane("hacker");
            else if (event.key === "2") this.focusRolePane("analyst");
            else if (event.key === "3") this.focusRolePane("agent");
            else if (event.key === "4") this.focusRolePane("coordinator");
            else if (event.key.toLowerCase() === "g") this.godViewOpen = !this.godViewOpen;
            else if (event.key.toLowerCase() === "p") this.togglePresenter();
            else if (event.key.toLowerCase() === "f") this.toggleFreeze();
        },

        playerForRole(role) {
            return (this.players || []).find((p) => p.role === role) || null;
        },

        summarizeEvent(ev) {
            return summarizeJudgeEvent(ev);
        },

        _startClock() {
            if (tickTimer || typeof performance === "undefined") {
                return;
            }
            lastTickPerf = performance.now();
            tickTimer = setInterval(() => {
                const now = performance.now();
                const delta = now - lastTickPerf;
                lastTickPerf = now;
                if (!this.isWaiting && !this.isFinished && this.remainingMs > 0) {
                    this.remainingMs = Math.max(0, this.remainingMs - delta);
                }
            }, 200);
        },

        dispose() {
            if (tickTimer) {
                clearInterval(tickTimer);
                tickTimer = null;
            }
            this._socket?.close();
        },
    };

    return store;
}
