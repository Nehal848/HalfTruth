/**
 * Alpine reactive store `ht` backed by GameSocket and server-projected state.
 */

import { GameSocket } from "./socket.js";
import { SoundManager, addToastToList, removeToastFromList } from "./ui.js";

const FRIENDLY_ERROR_MESSAGES = {
    rate_limited: "Slow down — too many actions sent at once.",
    not_allowed: "Your role cannot perform that action right now.",
    not_active: "The mission is no longer active.",
    game_not_active: "The mission is no longer active.",
    time_expired: "Time expired — mission terminated.",
    vent_cooldown: "Vent is still cooling down.",
    vent_limit: "Maximum open vents reached — close one first.",
    override_used: "Dead-Man Override has already been used.",
    override_unsafe: "Thermal load too high for Dead-Man Override.",
    auth_required: "Submit the 3-digit Coordinator authorization code first.",
    system_locked: "SYSTEM LOCKED — thermal overheat lockout active.",
    bonus_unavailable: "Bonus is not available right now.",
    interact_invalid: "That interaction is not valid for the active gate.",
    tries_exhausted: "Pair matching tries exhausted — commit your best full pairs.",
    step_locked: "That pair is already locked in.",
    no_hints_left: "Not enough hint charges remaining.",
    review_limit: "No review tokens left.",
    review_unavailable: "Review token cannot be used on this gate.",
    internal: "Internal server error. Please try again.",
};

const END_REASON_MESSAGES = {
    timeout: "Time ran out",
    strikes: "Too many strikes",
    abandoned: "Team disconnected",
    completed: "All modules disarmed",
    quiz_below_pass: "Quiz score below the 60% pass mark",
    host_ended: "Session ended by the host",
};

export function formatEndReason(reason, result = null) {
    if (reason && END_REASON_MESSAGES[reason]) {
        return END_REASON_MESSAGES[reason];
    }
    return result === "WON" ? "All modules disarmed" : "Mission failed — security lockdown triggered.";
}

export function smoothSkew(prevSkewMs, serverT, clientNowMs = Date.now()) {
    if (typeof serverT !== "number" || !Number.isFinite(serverT)) {
        return prevSkewMs;
    }
    const sample = serverT - clientNowMs;
    return prevSkewMs === null || prevSkewMs === undefined
        ? Math.round(sample)
        : Math.round(prevSkewMs * 0.7 + sample * 0.3);
}

export function diffPresence(prevPlayers, nextPlayers, selfId = null) {
    const prevById = new Map((prevPlayers || []).map((p) => [p.id, p]));
    const notices = [];
    for (const player of nextPlayers || []) {
        if (selfId !== null && player.id === selfId) {
            continue;
        }
        const prev = prevById.get(player.id);
        if (!prev) {
            continue;
        }
        if (prev.connected && !player.connected) {
            notices.push({ id: player.id, nickname: player.nickname, status: "disconnected" });
        } else if (!prev.connected && player.connected) {
            notices.push({ id: player.id, nickname: player.nickname, status: "reconnected" });
        }
    }
    return notices;
}

export function friendlyErrorMessage(code, fallbackMsg = "Action failed.", feedback = null) {
    if (feedback?.retry) {
        return "Server busy — please try again.";
    }
    if (code === "insufficient_power") {
        if (feedback?.subsystem === "comms") {
            return "Comms offline — ask Coordinator for more Comms power.";
        }
        if (feedback?.subsystem === "vault") {
            return "Vault underpowered — ask Coordinator for more Vault power.";
        }
        return "Insufficient subsystem power — coordinate with Coordinator.";
    }
    return FRIENDLY_ERROR_MESSAGES[code] || fallbackMsg || "Action failed.";
}

export function createHalfTruthStore(bootstrap, { sound = null, socket = null } = {}) {
    const soundMgr = sound || new SoundManager();
    const initialState = bootstrap.initialState || {};
    if (initialState?.puzzles?.quiz && typeof soundMgr.setEducationMode === "function") {
        soundMgr.setEducationMode(true);
    }
    const initialDurationMs =
        initialState.timing?.duration_ms ?? bootstrap.durationMs ?? 720000;
    const initialStatus = initialState.status || "ACTIVE";
    const initialResult =
        initialStatus === "WON" || initialStatus === "LOST" ? initialStatus : null;

    let toastCounter = 1;
    let eventCounter = 1;
    let tickTimer = null;
    let zeroSyncTimer = null;
    let zeroSyncSent = false;
    let lastTickPerf = 0;
    let lastTickBeepSecond = null;
    let lastAnnouncedMilestone = null;
    let endSoundPlayed = initialResult !== null;
    let hadDisconnected = false;

    let savedContrast = false;
    try {
        savedContrast = typeof window !== "undefined" && window.localStorage.getItem("halftruth.contrast") === "1";
    } catch (_err) {
        savedContrast = false;
    }

    const store = {
        roomCode: bootstrap.roomCode,
        participantId: bootstrap.participantId,
        isHost: Boolean(bootstrap.isHost),
        confirmSessionExit: false,
        debug: Boolean(bootstrap.debug),
        connection: "connecting",
        state: initialState,
        version: initialState.version ?? 0,
        remainingMs: bootstrap.remainingMs ?? initialDurationMs,
        durationMs: initialDurationMs,
        skewMs: null,
        clockNowMs: Date.now(),
        waitingForServerEnd: false,
        players: bootstrap.initialPlayers || [],
        events: [],
        toasts: [],
        inFlight: new Set(),
        latencyMs: null,
        result: initialResult,
        endReason: bootstrap.endReason || null,
        endSummary: null,
        fatalError: null,
        busyControls: {},
        strikeShake: false,
        screenFlash: false,
        muted: soundMgr.muted,
        highContrast: savedContrast,
        helpOpen: false,
        drawerOpen: false,
        _socket: null,

        get role() {
            return this.state?.role || bootstrap.role || "";
        },
        get strikes() {
            return this.state?.strikes ?? 0;
        },
        get maxStrikes() {
            return this.state?.max_strikes ?? 3;
        },
        get progress() {
            return this.state?.progress || { solved: 0, required: 2 };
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
        get isFinished() {
            return (
                this.result === "WON" ||
                this.result === "LOST" ||
                this.state?.status === "WON" ||
                this.state?.status === "LOST"
            );
        },
        get controlsDisabled() {
            return this.connection !== "open" || this.isFinished;
        },
        get endReasonText() {
            return formatEndReason(this.endReason, this.result);
        },
        get quiz() {
            return this.state?.puzzles?.quiz || null;
        },
        get isEducation() {
            return Boolean(this.quiz);
        },
        get rescue() {
            return this.state?.puzzles?.rescue || null;
        },
        get isSystemRescue() {
            return Boolean(this.rescue);
        },
        get roleLabel() {
            if (this.rescue) {
                const rescueRoles = {
                    hacker: "Ops Terminal",
                    analyst: "Intel Dossier",
                    agent: "Field Ops",
                    coordinator: "Facility Grid",
                };
                return rescueRoles[this.role] || this.role;
            }
            if (!this.quiz) {
                const classicRoles = {
                    hacker: "Hacker",
                    analyst: "Analyst",
                    agent: "Field Agent",
                    coordinator: "Coordinator",
                };
                return classicRoles[this.role] || this.role;
            }
            const atlasRoles = {
                hacker: "Decoder Bench",
                analyst: "Archive Desk",
                agent: "Gate Console",
                coordinator: "Warden's Ledger",
            };
            return atlasRoles[this.role] || this.role;
        },
        get syncBonusAvailable() {
            return Boolean(this.quiz?.sync_bonus_available);
        },

        async readyBeat() {
            try {
                await this.act("round_interact", { kind: "ready_beat" }, "ready_beat");
            } catch (_err) {
                // Handled in store toast
            }
        },

        async dismissReveal() {
            try {
                await this.act("round_interact", { kind: "dismiss_reveal" }, "dismiss_reveal");
            } catch (_err) {
                // Handled in store toast
            }
        },

        async claimSyncBonus(choice) {
            try {
                const fb = await this.act("sync_bonus", { choice }, "sync_bonus");
                if (fb?.result) {
                    this.playSuccess();
                    this.pushToast(
                        choice === "time" ? "Sync Bonus: +10s added!" : "Sync Bonus: +1 free hint unlocked!",
                        "success"
                    );
                }
            } catch (_err) {
                // Handled in store toast
            }
        },

        async rescueStart() {
            try {
                await this.act("rescue_start", {}, "rescue_start");
            } catch (_err) {
                // Handled in store toast
            }
        },

        async rescueHint() {
            try {
                const fb = await this.act("rescue_hint", {}, "rescue_hint");
                if (fb?.hint) {
                    this.playSuccess();
                    const cost = fb.hint_cost_s ? ` (-${fb.hint_cost_s}s)` : "";
                    this.pushToast(`Hint #${fb.level} unlocked${cost}`, "info", 5000);
                }
            } catch (_err) {
                // Handled in store toast
            }
        },

        async rescueSupport(kind) {
            try {
                const fb = await this.act("rescue_support", { kind }, "rescue_support");
                if (fb?.result === "support_used") {
                    this.playSuccess();
                    this.pushToast(`Facility Support '${kind}' deployed!`, "success");
                }
            } catch (_err) {
                // Handled in store toast
            }
        },

        async endSession() {
            if (!this.isHost || this.isBusy("session_end")) {
                return;
            }
            if (!this.confirmSessionExit) {
                this.confirmSessionExit = true;
                setTimeout(() => {
                    this.confirmSessionExit = false;
                }, 4000);
                return;
            }
            this.confirmSessionExit = false;
            this.busyControls.session_end = true;
            try {
                const csrf =
                    document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
                const resp = await fetch(`/play/${this.roomCode}/end/`, {
                    method: "POST",
                    headers: { "X-CSRFToken": csrf, "Content-Type": "application/json" },
                    body: "{}",
                });
                const data = await resp.json();
                if (!resp.ok) {
                    this.pushToast(data.error || "Unable to end session.", "error");
                } else {
                    this._handleFinished("LOST", null, "host_ended");
                }
            } catch (_err) {
                this.pushToast("Network error ending session.", "error");
            } finally {
                delete this.busyControls.session_end;
            }
        },

        async leaveSession() {
            if (this.isHost || this.isBusy("session_leave")) {
                return;
            }
            if (!this.confirmSessionExit) {
                this.confirmSessionExit = true;
                setTimeout(() => {
                    this.confirmSessionExit = false;
                }, 4000);
                return;
            }
            this.confirmSessionExit = false;
            this.busyControls.session_leave = true;
            try {
                const csrf =
                    document.querySelector('meta[name="csrf-token"]')?.getAttribute("content") || "";
                const resp = await fetch(`/play/${this.roomCode}/leave/`, {
                    method: "POST",
                    headers: { "X-CSRFToken": csrf, "Content-Type": "application/json" },
                    body: "{}",
                });
                const data = await resp.json();
                if (!resp.ok) {
                    this.pushToast(data.error || "Unable to leave session.", "error");
                } else {
                    window.location.assign(data.redirect_url || "/");
                }
            } catch (_err) {
                this.pushToast("Network error leaving session.", "error");
            } finally {
                delete this.busyControls.session_leave;
            }
        },

        init() {
            this._startLocalClock();
            const sock =
                socket ||
                new GameSocket({
                    roomCode: this.roomCode,
                    initialVersion: this.version,
                    debug: this.debug,
                });
            this._socket = sock;

            sock.on("open", () => {
                const wasReconnecting = hadDisconnected;
                this.connection = "open";
                if (wasReconnecting) {
                    this.pushToast("Back online", "success");
                }
                hadDisconnected = false;
            });

            sock.on("close", (info) => {
                if (!sock.closedByFatal) {
                    hadDisconnected = true;
                    this.connection = "reconnecting";
                    if (info?.code === 4408) {
                        this.pushToast("Connection backed up — reconnecting automatically.", "warning");
                    } else if (info?.code === 1012) {
                        this.pushToast("Server restarting — reconnecting automatically.", "info");
                    }
                } else {
                    this.connection = "closed";
                }
            });

            sock.on("state", (msg) => {
                const prevStrikes = this.strikes;
                const nextState = msg.state;
                this.state = nextState;
                this.version = msg.version;
                if (nextState?.timing?.duration_ms) {
                    this.durationMs = nextState.timing.duration_ms;
                }
                if ((nextState?.strikes ?? 0) > prevStrikes) {
                    this._triggerStrikeFeedback();
                }
                if (nextState?.status === "WON" || nextState?.status === "LOST") {
                    this._handleFinished(
                        nextState.status,
                        {
                            strikes: nextState.strikes,
                            progress: nextState.progress,
                        },
                        this.endReason
                    );
                }
            });

            sock.on("clock", (msg) => {
                if (typeof msg.server_t === "number") {
                    this.skewMs = smoothSkew(this.skewMs, msg.server_t);
                    this.clockNowMs = Date.now() + (this.skewMs || 0);
                }
                if (typeof msg.remaining_ms === "number") {
                    this.remainingMs = Math.max(0, msg.remaining_ms);
                    lastTickPerf = typeof performance !== "undefined" ? performance.now() : 0;
                    if (this.remainingMs > 0) {
                        this.waitingForServerEnd = false;
                        zeroSyncSent = false;
                        if (zeroSyncTimer) {
                            clearTimeout(zeroSyncTimer);
                            zeroSyncTimer = null;
                        }
                    }
                }
            });

            sock.on("pong", (msg) => {
                this.latencyMs = msg.latencyMs;
            });

            sock.on("inflight", (seqs) => {
                this.inFlight = seqs;
            });

            sock.on("presence", (msg) => {
                const nextPlayers = msg.players || [];
                const diffs = diffPresence(this.players, nextPlayers, this.participantId);
                this.players = nextPlayers;
                for (const d of diffs) {
                    this.pushToast(
                        `${d.nickname} ${d.status}`,
                        d.status === "disconnected" ? "warning" : "info"
                    );
                }
            });

            sock.on("event", (msg) => {
                const item = {
                    id: eventCounter++,
                    kind: msg.kind,
                    by: msg.by,
                    summary: msg.summary || `${msg.by} triggered ${msg.kind}`,
                    timestamp: Date.now(),
                };
                this.events = [item, ...this.events].slice(0, 50);
                if (msg.kind === "env_overheat") {
                    this._triggerOverheatFeedback();
                }
            });

            sock.on("end", (msg) => {
                const reason = msg.reason || msg.summary?.reason || null;
                this._handleFinished(msg.result, msg.summary || null, reason);
            });

            for (const sigType of ["webrtc_offer", "webrtc_answer", "webrtc_ice", "voice_state"]) {
                sock.on(sigType, (msg) => {
                    if (typeof this._onSignal === "function") {
                        this._onSignal(msg);
                    }
                });
            }

            sock.on("error", (msg) => {
                if (msg.fatal) {
                    this.fatalError = msg.msg;
                    this.connection = "closed";
                    return;
                }
                if (msg.code === "time_expired") {
                    this._handleFinished("LOST", this.endSummary, "timeout");
                }
                // Non-action errors surface directly as toasts
                if (typeof msg.client_seq !== "number") {
                    this.pushToast(
                        friendlyErrorMessage(msg.code, msg.msg, msg.feedback || null),
                        "error"
                    );
                }
            });

            sock.connect();
        },

        _startLocalClock() {
            if (tickTimer || typeof performance === "undefined") {
                return;
            }
            lastTickPerf = performance.now();
            tickTimer = setInterval(() => {
                this.clockNowMs = Date.now() + (this.skewMs || 0);
                const now = performance.now();
                const delta = now - lastTickPerf;
                lastTickPerf = now;
                if (!this.isFinished && this.remainingMs > 0) {
                    this.remainingMs = Math.max(0, this.remainingMs - delta);
                    const secLeft = Math.ceil(this.remainingMs / 1000);
                    if (secLeft > 0 && secLeft <= 10 && secLeft !== lastTickBeepSecond) {
                        lastTickBeepSecond = secLeft;
                        soundMgr.tick();
                    }
                    if ((secLeft === 60 || secLeft === 30 || secLeft === 10) && secLeft !== lastAnnouncedMilestone) {
                        lastAnnouncedMilestone = secLeft;
                        if (typeof document !== "undefined") {
                            const ann = document.getElementById("sr-announcer");
                            if (ann) {
                                ann.textContent = `${secLeft} seconds remaining`;
                            }
                        }
                    }
                }
                if (!this.isFinished && this.remainingMs <= 0) {
                    this.waitingForServerEnd = true;
                    if (!zeroSyncSent) {
                        zeroSyncSent = true;
                        zeroSyncTimer = setTimeout(() => {
                            if (!this.isFinished && this.remainingMs <= 0 && this._socket) {
                                this._socket.requestSync();
                            }
                        }, 1000);
                    }
                }
            }, 200);
        },

        dispose() {
            if (tickTimer) {
                clearInterval(tickTimer);
                tickTimer = null;
            }
            if (zeroSyncTimer) {
                clearTimeout(zeroSyncTimer);
                zeroSyncTimer = null;
            }
            if (this._socket && typeof this._socket.close === "function") {
                this._socket.close();
            }
        },

        _triggerOverheatFeedback() {
            this.screenFlash = true;
            setTimeout(() => {
                this.screenFlash = false;
            }, 600);
            if (typeof window !== "undefined") {
                window.dispatchEvent(new CustomEvent("ht:vfx", { detail: { type: "overheat" } }));
            }
            this.pushToast("SYSTEM OVERHEAT — lockout engaged", "error", 5000);
        },

        _triggerStrikeFeedback() {
            soundMgr.strike();
            this.strikeShake = true;
            this.screenFlash = true;
            if (typeof window !== "undefined") {
                window.dispatchEvent(new CustomEvent("ht:vfx", { detail: { type: "strike" } }));
            }
            setTimeout(() => {
                this.strikeShake = false;
            }, 500);
            setTimeout(() => {
                this.screenFlash = false;
            }, 450);
        },

        _handleFinished(outcome, summary, reason = null) {
            this.result = outcome;
            this.endSummary = summary;
            this.waitingForServerEnd = false;
            if (reason) {
                this.endReason = reason;
            }
            if (zeroSyncTimer) {
                clearTimeout(zeroSyncTimer);
                zeroSyncTimer = null;
            }
            if (!endSoundPlayed) {
                endSoundPlayed = true;
                soundMgr.end(outcome === "WON");
                if (typeof window !== "undefined") {
                    window.dispatchEvent(
                        new CustomEvent("ht:vfx", {
                            detail: { type: outcome === "WON" ? "won" : "lost" },
                        })
                    );
                }
            }
        },

        unlockSound() {
            soundMgr.unlock();
        },

        toggleMute() {
            this.muted = soundMgr.toggleMute();
        },

        toggleContrast() {
            this.highContrast = !this.highContrast;
            try {
                if (typeof window !== "undefined") {
                    window.localStorage.setItem("halftruth.contrast", this.highContrast ? "1" : "0");
                }
            } catch (_err) {
                // Ignore storage errors
            }
        },

        playClick() {
            soundMgr.unlock();
            soundMgr.click();
        },

        playSuccess() {
            soundMgr.success();
        },

        pushToast(message, level = "info", durationMs = 4000) {
            const id = toastCounter++;
            this.toasts = addToastToList(this.toasts, { id, message, level }, 3);
            setTimeout(() => {
                this.dismissToast(id);
            }, durationMs);
        },

        dismissToast(id) {
            this.toasts = removeToastFromList(this.toasts, id);
        },

        openHelp() {
            this.helpOpen = true;
            if (typeof window !== "undefined" && window.HalfTruthStepNav?.controller) {
                window.HalfTruthStepNav.controller.push({
                    id: "help-drawer",
                    label: "Mission Console",
                    dedupeKey: "game:help-drawer",
                    previousState: { helpOpen: false },
                    focusTarget: "#ht-help-trigger",
                    restore: () => {
                        this.helpOpen = false;
                    },
                });
            }
        },

        closeHelp() {
            if (typeof window !== "undefined" && window.HalfTruthStepNav?.controller) {
                const nav = window.HalfTruthStepNav.controller;
                const top = nav.peek();
                if (top && top.id === "help-drawer") {
                    nav.pop();
                    return;
                }
            }
            this.helpOpen = false;
        },

        isBusy(key) {
            return Boolean(this.busyControls[key]);
        },

        sendRaw(data) {
            if (this._socket && typeof this._socket._sendRaw === "function") {
                return this._socket._sendRaw(data);
            }
            return false;
        },

        async act(action, payload = {}, busyKey = action) {
            soundMgr.unlock();
            if (this.controlsDisabled || this.busyControls[busyKey]) {
                return null;
            }
            this.busyControls = { ...this.busyControls, [busyKey]: true };

            try {
                const ack = await this._socket.send(action, payload);
                return ack.feedback || {};
            } catch (err) {
                const code = err?.code || "internal";
                if (code === "time_expired") {
                    this._handleFinished("LOST", this.endSummary);
                }
                this.pushToast(
                    friendlyErrorMessage(code, err?.msg, err?.feedback || null),
                    "error"
                );
                throw err;
            } finally {
                const nextBusy = { ...this.busyControls };
                delete nextBusy[busyKey];
                this.busyControls = nextBusy;
            }
        },
    };

    return store;
}
