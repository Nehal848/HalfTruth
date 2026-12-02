/**
 * Alpine reactive store `replay` driving forensic game playback, integrity badge,
 * God View inspection, summary navigation, and accessibility announcements.
 */

import { formatEndReason } from "../store.js";
import { formatTime } from "../ui.js";
import {
    SPEED_STEPS,
    buildSparklinePolyline,
    createPlaybackController,
    expandFrames,
    extractHeatSeries,
    findFrameIndexAt,
    heatAtPlayhead,
    remainingMsAt,
} from "./player.js";

const MARKER_META = {
    strike: { symbol: "✕", label: "Strike", colorClass: "bg-rose-600 text-white border-rose-300" },
    solve: { symbol: "★", label: "Solve", colorClass: "bg-emerald-500 text-neutral-950 border-emerald-200" },
    overheat: { symbol: "▲", label: "Overheat", colorClass: "bg-red-600 text-white border-amber-300" },
    override: { symbol: "⏱", label: "Override", colorClass: "bg-cyan-400 text-neutral-950 border-white" },
    lockout: { symbol: "◇", label: "Lockout end", colorClass: "bg-amber-400 text-neutral-950 border-amber-200" },
    near_miss: { symbol: "⚡", label: "Near miss", colorClass: "bg-amber-500 text-neutral-950 border-yellow-200" },
    clutch_win: { symbol: "◆", label: "Clutch win", colorClass: "bg-emerald-400 text-neutral-950 border-white" },
    first_action: { symbol: "▶", label: "First action", colorClass: "bg-sky-400 text-neutral-950 border-sky-200" },
    final: { symbol: "■", label: "Match end", colorClass: "bg-neutral-200 text-neutral-950 border-white" },
};

export function markerVisual(kind) {
    return MARKER_META[kind] || { symbol: "•", label: kind || "Event", colorClass: "bg-neutral-500 text-white border-neutral-300" };
}

export function resolveAndCleanReplayToken(roomCode, win = null, doc = null) {
    const w = win || (typeof window !== "undefined" ? window : null);
    const d = doc || (typeof document !== "undefined" ? document : null);
    if (!w) {
        return "";
    }
    const storageKey = `ht_judge_token_${roomCode}`;
    let token = "";
    try {
        const params = new URLSearchParams(w.location?.search || "");
        const fromUrl = params.get("token") || "";
        if (fromUrl) {
            token = fromUrl;
            w.sessionStorage?.setItem(storageKey, fromUrl);
            params.delete("token");
            const qs = params.toString();
            const cleanUrl = `${w.location.pathname}${qs ? `?${qs}` : ""}${w.location.hash || ""}`;
            w.history?.replaceState?.(null, d?.title || "", cleanUrl);
        } else {
            token = w.sessionStorage?.getItem(storageKey) || "";
        }
    } catch (_err) {
        // Ignore sessionStorage / URL API errors cleanly
    }
    return token;
}

export function createReplayStore(
    bootstrap,
    { fetchFn = null, storage = null, win = null, doc = null, reducedMotion = null } = {}
) {
    const w = win || (typeof window !== "undefined" ? window : null);
    const d = doc || (typeof document !== "undefined" ? document : null);
    const fetchImpl = fetchFn || (typeof fetch !== "undefined" ? fetch.bind(globalThis) : null);
    const isReducedMotion =
        reducedMotion !== null
            ? Boolean(reducedMotion)
            : Boolean(w?.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches);

    const ctrl = createPlaybackController({ maxMs: 0, initialSpeed: 1 });
    let rafId = null;
    let lastFrameTs = 0;
    let godViewTimer = null;
    let flashTimer = null;

    const frameStateCache = new Map();

    const store = {
        roomCode: bootstrap.roomCode,
        loading: true,
        loadError: null,
        token: "",

        meta: {
            room_code: bootstrap.roomCode,
            mode: "3P",
            difficulty: "normal",
            status: "WON",
            reason: "",
            started_ms: 0,
            duration_ms: 600000,
            original_duration_ms: 600000,
        },
        players: [],
        integrity: {
            chain: "verified",
            replay: "verified",
            final_state: "match",
            regeneration: "match",
            problems: [],
            events: 0,
            head_hash: "",
        },
        frames: [],
        expandedViews: [],
        heatSeries: [],
        highlights: [],
        summary: {
            outcome: {},
            roles: {},
            modules: {},
            communication_gaps: [],
            mistakes: [],
            environment: null,
            critical_path: [],
        },
        answerKey: {},
        deadlineSegments: [{ from_ms: 0, to_ms: 600000 }],

        // Playback reactive mirrors
        tMs: 0,
        maxMs: 0,
        playing: false,
        speed: 1,
        speedSteps: SPEED_STEPS,
        frameIndex: 0,
        loopRange: null,
        loopDraftStartMs: null,
        stopAtFrameIndex: null,

        // UI State
        viewMode: "grid", // 'grid' | 'focus' | 'answer_key'
        focusedRole: "hacker",
        whatDidTheyKnow: false,
        projectorMode: false,
        activeTab: "stage", // 'stage' | 'summary'
        roleFilter: "all",
        tagFilter: "all",
        helpOpen: false,
        integrityDrawerOpen: false,
        liveAnnouncement: "",
        paneFlash: { hacker: false, analyst: false, agent: false, coordinator: false },

        // God View /frame/<i>.json state
        frameGodState: null,
        frameGodLoading: false,
        frameGodError: null,
        secretsOnlyExpanded: false,

        get session() {
            return {
                room_code: this.meta.room_code,
                mode: this.meta.mode,
                difficulty: this.meta.difficulty,
                status: this.views?.hacker?.status || this.meta.status,
            };
        },
        get isFinished() {
            return this.meta.status === "WON" || this.meta.status === "LOST";
        },
        get currentFrame() {
            if (!this.frames.length || this.frameIndex < 0) {
                return null;
            }
            return this.frames[this.frameIndex] || null;
        },
        get views() {
            if (!this.expandedViews.length || this.frameIndex < 0) {
                return {};
            }
            return this.expandedViews[this.frameIndex] || {};
        },
        get strikes() {
            return this.currentFrame?.strikes ?? 0;
        },
        get maxStrikes() {
            return this.views?.hacker?.max_strikes ?? this.summary?.outcome?.strikes_allowed ?? 3;
        },
        get progress() {
            return this.currentFrame?.progress || { solved: 0, required: 2 };
        },
        get durationMs() {
            return this.meta.duration_ms || 600000;
        },
        get remainingMs() {
            return remainingMsAt(
                this.deadlineSegments,
                this.tMs,
                this.maxMs,
                this.meta.reason
            );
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
            return formatEndReason(this.meta.reason, this.meta.status);
        },
        get coordinatorHeat() {
            return heatAtPlayhead(
                this.views?.coordinator?.environment,
                this.tMs,
                this.meta.started_ms || 0
            );
        },
        get events() {
            const sliceEnd = this.frameIndex >= 0 ? this.frameIndex + 1 : 0;
            return this.frames.slice(0, sliceEnd).map((f) => ({
                seq: f.seq ?? f.i + 1,
                role: f.event?.role || "",
                action_type: f.event?.action_type || "",
                payload: f.event?.payload || {},
                result: f.event?.result || {},
                t_ms: f.at_ms,
                tag: f.tag,
                summary: f.event?.summary || "",
                i: f.i,
            }));
        },
        get lastActionByRole() {
            const out = { hacker: "", analyst: "", agent: "", coordinator: "" };
            const limit = Math.min(this.frames.length - 1, this.frameIndex);
            for (let idx = 0; idx <= limit; idx += 1) {
                const f = this.frames[idx];
                const r = f.event?.role;
                if (r && Object.prototype.hasOwnProperty.call(out, r)) {
                    out[r] = f.event?.summary || f.event?.action_type || "";
                }
            }
            return out;
        },
        get heatSparklinePoints() {
            const pts = this.heatSeries.filter((p) => p.i <= this.frameIndex);
            return buildSparklinePolyline(pts, 120, 26);
        },
        get timelineHeatPoints() {
            return buildSparklinePolyline(this.heatSeries, 1000, 32);
        },
        get integrityBadge() {
            const chainOk = this.integrity?.chain === "verified";
            const replayOk = this.integrity?.replay === "verified";
            const stateOk = this.integrity?.final_state === "match";
            const regen = this.integrity?.regeneration;
            if (chainOk && replayOk && stateOk) {
                if (regen === "drift") {
                    return {
                        status: "warning",
                        label: "Warning: Engine drift",
                        badgeClass: "bg-amber-950/90 border-amber-500 text-amber-200",
                    };
                }
                return {
                    status: "verified",
                    label: "Verified ✓",
                    badgeClass: "bg-emerald-950/90 border-emerald-500 text-emerald-200",
                };
            }
            return {
                status: "failed",
                label: "Integrity failure ✗",
                badgeClass: "bg-rose-950/90 border-rose-500 text-rose-200",
            };
        },
        get timelineMarkers() {
            const span = Math.max(1, this.maxMs);
            return (this.highlights || []).map((h) => ({
                ...h,
                ...markerVisual(h.kind),
                pct: Math.max(0.5, Math.min(99, (h.at_ms / span) * 100)),
                tooltip: `${formatTime(h.at_ms)} · ${h.label}`,
            }));
        },
        get gapBands() {
            const span = Math.max(1, this.maxMs);
            return (this.summary?.communication_gaps || []).map((g) => ({
                ...g,
                leftPct: Math.max(0, Math.min(100, (g.start_ms / span) * 100)),
                widthPct: Math.max(0.5, Math.min(100, ((g.end_ms - g.start_ms) / span) * 100)),
                tooltip: `Idle gap (est.): ${Math.round(g.duration_ms / 1000)}s`,
            }));
        },
        get filteredEvents() {
            return (this.frames || []).filter((f) => {
                if (this.roleFilter !== "all") {
                    const evRole = f.event?.role || "system";
                    if (evRole !== this.roleFilter) {
                        return false;
                    }
                }
                if (this.tagFilter !== "all" && f.tag !== this.tagFilter) {
                    return false;
                }
                return true;
            });
        },
        get focusedViewJson() {
            const v = this.views?.[this.focusedRole] || {};
            return JSON.stringify(v, null, 2);
        },
        get godFrameSecretsJson() {
            const st = this.frameGodState?.state || {};
            const out = {
                meta: st.meta || {},
                wires_secret: st.puzzles?.wires?.secrets || {},
                otp_secret: st.puzzles?.otp?.secrets || {},
                coordinator_secret: st.secrets || {},
            };
            return JSON.stringify(out, null, 2);
        },
        get godFrameFullJson() {
            return JSON.stringify(this.frameGodState?.state || {}, null, 2);
        },
        get playheadPct() {
            if (!this.maxMs || this.maxMs <= 0) {
                return 0;
            }
            return Math.max(0, Math.min(100, (this.tMs / this.maxMs) * 100));
        },
        get exportHref() {
            return bootstrap.exportUrl || `/replay/${this.roomCode}/export.json`;
        },

        playerForRole(role) {
            const match = (this.players || []).find((p) => p.role === role);
            if (!match) {
                return null;
            }
            return { ...match, connected: true };
        },

        markerMeta(kind) {
            return markerVisual(kind);
        },

        async init() {
            this.token = resolveAndCleanReplayToken(this.roomCode, w, d);
            await this.loadBundle();
        },

        _authHeaders() {
            const headers = {};
            if (this.token) {
                headers["X-Judge-Token"] = this.token;
            }
            return headers;
        },

        async loadBundle() {
            if (!fetchImpl || !bootstrap.dataUrl) {
                this.loading = false;
                return;
            }
            this.loading = true;
            this.loadError = null;
            try {
                const resp = await fetchImpl(bootstrap.dataUrl, {
                    headers: this._authHeaders(),
                    credentials: "same-origin",
                });
                if (!resp.ok) {
                    let detail = resp.statusText || "Failed to load replay.";
                    try {
                        const errJson = await resp.json();
                        if (errJson?.error) {
                            detail = errJson.error;
                        }
                    } catch (_e) {
                        // Ignore non-JSON error
                    }
                    this.loadError = { status: resp.status, message: detail };
                    this.loading = false;
                    return;
                }
                const bundle = await resp.json();
                this.applyBundle(bundle);
            } catch (_err) {
                this.loadError = { status: 0, message: "Network error loading replay bundle." };
            } finally {
                this.loading = false;
            }
        },

        applyBundle(bundle) {
            this.meta = bundle.meta || this.meta;
            this.players = bundle.players || [];
            this.integrity = bundle.integrity || this.integrity;
            this.frames = bundle.frames || [];
            this.highlights = bundle.highlights || [];
            this.summary = bundle.summary || this.summary;
            this.answerKey = bundle.answer_key || {};
            this.deadlineSegments = bundle.deadline_segments || this.deadlineSegments;

            this.expandedViews = expandFrames(this.frames, this.meta.mode || "3P");
            this.heatSeries = extractHeatSeries(
                this.expandedViews,
                this.frames,
                this.meta.started_ms || 0
            );
            const maxFrameT =
                this.frames.length > 0 ? Number(this.frames[this.frames.length - 1].at_ms || 0) : 0;
            ctrl.setBounds(maxFrameT);
            this.maxMs = ctrl.maxMs;
            this.seekToMs(0, { announce: false });
        },

        _syncFromController({ announce = false } = {}) {
            const prevIdx = this.frameIndex;
            this.tMs = ctrl.tMs;
            this.playing = ctrl.playing;
            this.speed = ctrl.speed;
            this.loopRange = ctrl.loopRange;

            const nextIdx = findFrameIndexAt(this.frames, this.tMs);
            if (nextIdx !== prevIdx) {
                this.frameIndex = nextIdx;
                if (nextIdx >= 0 && this.frames[nextIdx]) {
                    const frm = this.frames[nextIdx];
                    this._triggerPaneFlash(frm.views || {});
                    if (announce || (!this.playing || this.speed <= 2)) {
                        this.liveAnnouncement = `${formatTime(frm.at_ms)} ${frm.event?.role || "system"}: ${frm.event?.summary || frm.event?.action_type}`;
                    }
                    if (this.viewMode === "answer_key") {
                        this._scheduleGodFrameFetch(nextIdx);
                    }
                    this._scrollEventRowIntoView(nextIdx);
                }
            }
            if (this.stopAtFrameIndex !== null && this.frameIndex >= this.stopAtFrameIndex && this.playing) {
                this.pause();
                this.stopAtFrameIndex = null;
            }
        },

        _triggerPaneFlash(deltaViews) {
            if (isReducedMotion) {
                return;
            }
            const next = { hacker: false, analyst: false, agent: false, coordinator: false };
            for (const r of Object.keys(deltaViews || {})) {
                if (Object.prototype.hasOwnProperty.call(next, r)) {
                    next[r] = true;
                }
            }
            this.paneFlash = next;
            if (flashTimer) {
                clearTimeout(flashTimer);
            }
            flashTimer = setTimeout(() => {
                this.paneFlash = { hacker: false, analyst: false, agent: false, coordinator: false };
            }, 350);
        },

        _scrollEventRowIntoView(frameI) {
            if (!d) {
                return;
            }
            const el = d.querySelector(`[data-replay-event-i="${frameI}"]`);
            if (el && typeof el.scrollIntoView === "function") {
                el.scrollIntoView({ block: "nearest" });
            }
        },

        _scheduleGodFrameFetch(frameI) {
            if (frameI < 0 || !fetchImpl || !bootstrap.frameUrlTemplate) {
                return;
            }
            if (frameStateCache.has(frameI)) {
                this.frameGodState = frameStateCache.get(frameI);
                this.frameGodLoading = false;
                this.frameGodError = null;
                return;
            }
            if (godViewTimer) {
                clearTimeout(godViewTimer);
            }
            this.frameGodLoading = true;
            godViewTimer = setTimeout(async () => {
                await this.fetchGodFrame(frameI);
            }, 75);
        },

        async fetchGodFrame(frameI) {
            if (frameI < 0 || !fetchImpl || !bootstrap.frameUrlTemplate) {
                return;
            }
            if (frameStateCache.has(frameI)) {
                this.frameGodState = frameStateCache.get(frameI);
                this.frameGodLoading = false;
                return;
            }
            const url = bootstrap.frameUrlTemplate.replace("{i}", String(frameI));
            this.frameGodLoading = true;
            this.frameGodError = null;
            try {
                const resp = await fetchImpl(url, {
                    headers: this._authHeaders(),
                    credentials: "same-origin",
                });
                if (!resp.ok) {
                    this.frameGodError = `HTTP ${resp.status}`;
                    return;
                }
                const data = await resp.json();
                frameStateCache.set(frameI, data);
                if (this.frameIndex === frameI) {
                    this.frameGodState = data;
                }
            } catch (_err) {
                this.frameGodError = "Failed to load frame state.";
            } finally {
                this.frameGodLoading = false;
            }
        },

        play() {
            ctrl.play();
            this.playing = ctrl.playing;
            this._startRaf();
        },

        pause() {
            ctrl.pause();
            this.playing = false;
            this._stopRaf();
        },

        togglePlay() {
            if (ctrl.playing) {
                this.pause();
            } else {
                this.play();
            }
        },

        _startRaf() {
            this._stopRaf();
            if (!w?.requestAnimationFrame) {
                return;
            }
            lastFrameTs = typeof performance !== "undefined" ? performance.now() : Date.now();
            const step = (ts) => {
                if (!ctrl.playing) {
                    return;
                }
                const dt = Math.max(0, ts - lastFrameTs);
                lastFrameTs = ts;
                ctrl.advance(dt);
                this._syncFromController({ announce: false });
                if (ctrl.playing) {
                    rafId = w.requestAnimationFrame(step);
                } else {
                    this._stopRaf();
                }
            };
            rafId = w.requestAnimationFrame(step);
        },

        _stopRaf() {
            if (rafId !== null && w?.cancelAnimationFrame) {
                w.cancelAnimationFrame(rafId);
                rafId = null;
            }
        },

        seekToMs(targetMs, { announce = true } = {}) {
            this.stopAtFrameIndex = null;
            ctrl.seek(targetMs);
            this._syncFromController({ announce });
        },

        seekToFrame(i) {
            if (!this.frames.length) {
                return;
            }
            const clamped = Math.max(0, Math.min(this.frames.length - 1, Number(i) || 0));
            this.stopAtFrameIndex = null;
            this.seekToMs(this.frames[clamped].at_ms ?? 0, { announce: true });
        },

        stepNext() {
            if (this.frameIndex < this.frames.length - 1) {
                this.pause();
                this.seekToFrame(this.frameIndex + 1);
            }
        },

        stepPrev() {
            if (this.frameIndex > 0) {
                this.pause();
                this.seekToFrame(this.frameIndex - 1);
            }
        },

        nextHighlight() {
            const next = (this.highlights || []).find((h) => h.i > this.frameIndex);
            if (next) {
                this.seekToFrame(next.i);
            }
        },

        prevHighlight() {
            const candidates = (this.highlights || []).filter((h) => h.i < this.frameIndex);
            if (candidates.length) {
                this.seekToFrame(candidates[candidates.length - 1].i);
            }
        },

        playToNextKeyMoment() {
            const target = (this.highlights || []).find(
                (h) => h.i > this.frameIndex && (h.kind === "strike" || h.kind === "solve")
            );
            if (!target) {
                return;
            }
            this.stopAtFrameIndex = target.i;
            this.play();
        },

        setSpeed(s) {
            ctrl.setSpeed(s);
            this.speed = ctrl.speed;
        },

        faster() {
            ctrl.stepSpeed(1);
            this.speed = ctrl.speed;
        },

        slower() {
            ctrl.stepSpeed(-1);
            this.speed = ctrl.speed;
        },

        restart() {
            this.pause();
            this.seekToMs(0);
        },

        goToEnd() {
            this.pause();
            this.seekToMs(this.maxMs);
        },

        toggleLoopMarker() {
            if (this.loopRange) {
                ctrl.setLoopRange(null, null);
                this.loopRange = null;
                this.loopDraftStartMs = null;
                return;
            }
            if (this.loopDraftStartMs === null) {
                this.loopDraftStartMs = this.tMs;
            } else {
                const start = Math.min(this.loopDraftStartMs, this.tMs);
                const end = Math.max(this.loopDraftStartMs, this.tMs);
                ctrl.setLoopRange(start, end);
                this.loopRange = ctrl.loopRange;
                this.loopDraftStartMs = null;
            }
        },

        clearLoop() {
            ctrl.setLoopRange(null, null);
            this.loopRange = null;
            this.loopDraftStartMs = null;
        },

        setViewMode(mode) {
            this.viewMode = mode;
            if (mode === "answer_key" && this.frameIndex >= 0) {
                this._scheduleGodFrameFetch(this.frameIndex);
            }
        },

        focusRole(role) {
            this.focusedRole = role;
            if (this.viewMode === "grid") {
                this.viewMode = "focus";
            }
        },

        toggleProjectorMode() {
            this.projectorMode = !this.projectorMode;
        },

        handleKeydown(event) {
            const tag = event?.target?.tagName;
            if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
                return;
            }
            const k = event.key;
            if (k === " ") {
                event.preventDefault();
                this.togglePlay();
            } else if (k === "ArrowRight") {
                event.preventDefault();
                this.stepNext();
            } else if (k === "ArrowLeft") {
                event.preventDefault();
                this.stepPrev();
            } else if (k === "]") {
                event.preventDefault();
                this.nextHighlight();
            } else if (k === "[") {
                event.preventDefault();
                this.prevHighlight();
            } else if (k === "-" || k === "_") {
                event.preventDefault();
                this.slower();
            } else if (k === "+" || k === "=") {
                event.preventDefault();
                this.faster();
            } else if (k === "Home") {
                event.preventDefault();
                this.restart();
            } else if (k === "End") {
                event.preventDefault();
                this.goToEnd();
            } else if (k === "1") {
                this.focusRole("hacker");
            } else if (k === "2") {
                this.focusRole("analyst");
            } else if (k === "3") {
                this.focusRole("agent");
            } else if (k === "4" && this.meta.mode === "4P") {
                this.focusRole("coordinator");
            } else if (k === "p" || k === "P") {
                this.toggleProjectorMode();
            } else if (k === "?") {
                event.preventDefault();
                this.helpOpen = !this.helpOpen;
            } else if (k === "Escape") {
                this.helpOpen = false;
                this.integrityDrawerOpen = false;
            }
        },

        dispose() {
            this._stopRaf();
            if (godViewTimer) {
                clearTimeout(godViewTimer);
                godViewTimer = null;
            }
            if (flashTimer) {
                clearTimeout(flashTimer);
                flashTimer = null;
            }
        },
    };

    return store;
}
