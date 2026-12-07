import assert from "node:assert/strict";
import test from "node:test";

import {
    computeBackoffDelay,
    nextClientSeq,
    readLastClientSeq,
    RETRYABLE_CLOSE_MESSAGES,
    shouldAcceptVersion,
} from "../../static/js/halftruth/socket.js";
import {
    createHalfTruthStore,
    diffPresence,
    formatEndReason,
    friendlyErrorMessage,
    smoothSkew,
} from "../../static/js/halftruth/store.js";
import { extrapolateHeat } from "../../static/js/halftruth/roles/coordinator.js";
import {
    createPlaybackController,
    expandFrames,
    findFrameIndexAt,
    heatAtPlayhead,
    remainingMsAt,
} from "../../static/js/halftruth/replay/player.js";
import { createReplayStore, markerVisual } from "../../static/js/halftruth/replay/store.js";
import {
    buildInfoMapRows,
    createJudgeStore,
    summarizeJudgeEvent,
} from "../../static/js/halftruth/spectate/store.js";
import { addToastToList, formatTime, removeToastFromList } from "../../static/js/halftruth/ui.js";
import { createStepHistory, isSafeHistoryReferrer, isSameOriginReferrer } from "../../static/js/halftruth/step_nav.js";

function makeMemoryStorage() {
    const map = new Map();
    return {
        getItem(k) {
            return map.has(k) ? map.get(k) : null;
        },
        setItem(k, v) {
            map.set(k, String(v));
        },
    };
}

test("formatTime formats milliseconds as MM:SS and clamps negatives", () => {
    assert.equal(formatTime(0), "00:00");
    assert.equal(formatTime(-500), "00:00");
    assert.equal(formatTime(500), "00:01");
    assert.equal(formatTime(61000), "01:01");
    assert.equal(formatTime(600000), "10:00");
});

test("shouldAcceptVersion enforces monotonic version guard", () => {
    assert.equal(shouldAcceptVersion(1, null), true);
    assert.equal(shouldAcceptVersion(3, 3), true);
    assert.equal(shouldAcceptVersion(4, 3), true);
    assert.equal(shouldAcceptVersion(2, 3), false);
    assert.equal(shouldAcceptVersion("3", 2), false);
});

test("nextClientSeq persists across simulated page refreshes", () => {
    const storage = makeMemoryStorage();
    assert.equal(readLastClientSeq("ABCD12", storage), 0);

    const s1 = nextClientSeq("ABCD12", 0, storage);
    const s2 = nextClientSeq("ABCD12", s1, storage);
    assert.equal(s1, 1);
    assert.equal(s2, 2);

    // Simulate page reload with fresh inMemorySeq = 0
    const s3 = nextClientSeq("ABCD12", 0, storage);
    assert.equal(s3, 3);
    assert.equal(readLastClientSeq("ABCD12", storage), 3);
});

test("computeBackoffDelay stays within 500ms..8000ms bounds", () => {
    for (let attempt = 0; attempt < 10; attempt += 1) {
        const dMin = computeBackoffDelay(attempt, () => 0);
        const dMax = computeBackoffDelay(attempt, () => 0.999);
        assert.ok(dMin >= 500 && dMin <= 8000);
        assert.ok(dMax >= 500 && dMax <= 8000);
    }
});

test("toast helpers cap visible items at 3 and dismiss by id", () => {
    let list = [];
    for (let i = 1; i <= 5; i += 1) {
        list = addToastToList(list, { id: i, message: `m${i}` }, 3);
    }
    assert.deepEqual(
        list.map((t) => t.id),
        [3, 4, 5]
    );
    list = removeToastFromList(list, 4);
    assert.deepEqual(
        list.map((t) => t.id),
        [3, 5]
    );
});

test("diffPresence reports teammate disconnects and reconnects, ignoring self", () => {
    const prev = [
        { id: 1, nickname: "Alice", connected: true },
        { id: 2, nickname: "Bob", connected: true },
        { id: 3, nickname: "Carol", connected: false },
    ];
    const next = [
        { id: 1, nickname: "Alice", connected: false },
        { id: 2, nickname: "Bob", connected: false },
        { id: 3, nickname: "Carol", connected: true },
    ];
    const diffs = diffPresence(prev, next, 1);
    assert.deepEqual(diffs, [
        { id: 2, nickname: "Bob", status: "disconnected" },
        { id: 3, nickname: "Carol", status: "reconnected" },
    ]);
});

test("createHalfTruthStore tracks timing, stale guard, and prevents duplicate busy actions", async () => {
    const handlers = new Map();
    const sent = [];
    let resolveFirst;

    const fakeSocket = {
        seq: 0,
        closedByFatal: false,
        on(ev, fn) {
            if (!handlers.has(ev)) handlers.set(ev, []);
            handlers.get(ev).push(fn);
        },
        emit(ev, payload) {
            for (const fn of handlers.get(ev) || []) fn(payload);
        },
        connect() {},
        close() {},
        send(action, payload) {
            sent.push({ action, payload });
            return new Promise((resolve) => {
                resolveFirst = resolve;
            });
        },
    };

    const store = createHalfTruthStore(
        {
            roomCode: "K7M9P2",
            participantId: 1,
            role: "agent",
            debug: false,
            remainingMs: 50000,
            durationMs: 600000,
            initialState: {
                version: 1,
                status: "ACTIVE",
                role: "agent",
                timing: { duration_ms: 600000 },
                strikes: 0,
                max_strikes: 3,
                progress: { solved: 0, required: 2 },
                private: {},
                puzzles: {},
            },
            initialPlayers: [],
        },
        { socket: fakeSocket }
    );

    store.init();
    fakeSocket.emit("open", {});
    assert.equal(store.connection, "open");
    assert.equal(store.timeCritical, true); // 50000 <= 60000

    const p1 = store.act("cut_wire", { wire_id: 2 }, "wire_2");
    // Second simultaneous click on same busy key is ignored
    const p2 = await store.act("cut_wire", { wire_id: 2 }, "wire_2");
    assert.equal(p2, null);
    assert.equal(sent.length, 1);

    resolveFirst({ feedback: { result: "disarmed" } });
    const fb = await p1;
    assert.deepEqual(fb, { result: "disarmed" });

    fakeSocket.emit("clock", { remaining_ms: 4000, server_t: Date.now() + 500 });
    assert.equal(store.remainingMs, 4000);
    assert.ok(typeof store.skewMs === "number");

    fakeSocket.emit("end", { result: "LOST", reason: "timeout" });
    assert.equal(store.isFinished, true);
    assert.equal(store.endReasonText, "Time ran out");

    store.dispose();
});

test("Phase 9 retryable close codes (4408/1012) and lock-timeout retry feedback", () => {
    assert.ok(RETRYABLE_CLOSE_MESSAGES[4408]);
    assert.ok(RETRYABLE_CLOSE_MESSAGES[1012]);
    assert.equal(
        friendlyErrorMessage("internal", "busy", { retry: true }),
        "Server busy — please try again."
    );
});

test("formatEndReason and smoothSkew handle Phase 5 fields", () => {
    assert.equal(formatEndReason("timeout"), "Time ran out");
    assert.equal(formatEndReason("strikes"), "Too many strikes");
    assert.equal(formatEndReason("abandoned"), "Team disconnected");
    assert.equal(formatEndReason("completed"), "All modules disarmed");
    assert.equal(smoothSkew(null, 1050, 1000), 50);
    assert.equal(smoothSkew(50, 1150, 1000), 80);
});

test("buildInfoMapRows and summarizeJudgeEvent format judge metadata", () => {
    const rows = buildInfoMapRows({
        hacker: { role: "hacker", private: { serial: "SN-12", feed: "AA BB" } },
        analyst: { role: "analyst", private: { rulebook: ["R1"], header_table: { H1: {} } } },
        agent: { role: "agent", private: { wires: [{ id: 1 }], led: "GREEN" } },
    });
    assert.equal(rows.length, 6);
    assert.deepEqual(rows[0].cells, { hacker: true, analyst: false, agent: false });
    assert.deepEqual(rows[2].cells, { hacker: false, analyst: true, agent: false });
    assert.deepEqual(rows[4].cells, { hacker: false, analyst: false, agent: true });

    assert.equal(
        summarizeJudgeEvent({ action_type: "cut_wire", payload: { wire_id: 3 }, result: { result: "disarmed" } }),
        "cut wire #3 -> disarmed"
    );
    assert.equal(
        summarizeJudgeEvent({ action_type: "enter_otp", payload: { code: "123456" }, result: { result: "accepted" } }),
        "entered OTP 123456 -> accepted"
    );
    assert.equal(
        summarizeJudgeEvent({ action_type: "terminal_cmd", payload: { cmd: "diag" } }),
        "cmd 'diag'"
    );
});

test("createJudgeStore buffers updates while frozen, strips token URL, and guards stale versions", () => {
    const handlers = new Map();
    let syncCalls = 0;
    const fakeSocket = {
        closedByFatal: false,
        on(ev, fn) {
            if (!handlers.has(ev)) handlers.set(ev, []);
            handlers.get(ev).push(fn);
        },
        emit(ev, payload) {
            for (const fn of handlers.get(ev) || []) fn(payload);
        },
        connect() {},
        close() {},
        requestSync() {
            syncCalls += 1;
        },
    };

    const storage = makeMemoryStorage();
    const replacedUrls = [];
    const prevWindow = globalThis.window;
    const prevDocument = globalThis.document;
    globalThis.document = { title: "PARALLAX // Judge" };
    globalThis.window = {
        sessionStorage: storage,
        location: {
            pathname: "/spectate/K7M9P2/",
            search: "?token=secretJudgeTok",
        },
        history: {
            replaceState(_s, _t, nextUrl) {
                replacedUrls.push(nextUrl);
            },
        },
    };

    try {
        const store = createJudgeStore(
            {
                roomCode: "K7M9P2",
                token: "secretJudgeTok",
                mode: "3P",
                difficulty: "normal",
                initialStatus: "ACTIVE",
            },
            { socket: fakeSocket }
        );
        store.init();
        assert.deepEqual(replacedUrls, ["/spectate/K7M9P2/"]);
        assert.equal(storage.getItem("ht_judge_token_K7M9P2"), "secretJudgeTok");

        fakeSocket.emit("open", {});
        fakeSocket.emit("judge_snapshot", {
            version: 2,
            session: { room_code: "K7M9P2", mode: "3P", difficulty: "normal", status: "ACTIVE" },
            views: {},
            full: { state: { strikes: 0, max_strikes: 3, progress: { solved: 0, required: 2 } } },
            answer_key: { wires: { solution_id: 2 }, otp: { answer: "654321" } },
            players: [],
            events: [{ seq: 1, t_ms: 100, tag: "system", role: "", action_type: "game_started" }],
            timing: { duration_ms: 600000 },
        });
        assert.equal(store.version, 2);

        // Stale version < current version is ignored
        fakeSocket.emit("judge_state", {
            version: 1,
            views: {},
            full: null,
            answer_key: {},
            status: "ACTIVE",
        });
        assert.equal(store.version, 2);

        // Freeze buffers incoming updates instead of applying immediately
        store.toggleFreeze();
        assert.equal(store.frozen, true);
        fakeSocket.emit("judge_state", {
            version: 3,
            views: {},
            full: { state: { strikes: 1, max_strikes: 3, progress: { solved: 1, required: 2 } } },
            answer_key: { wires: { status: "solved", solution_id: 2 } },
            status: "ACTIVE",
        });
        fakeSocket.emit("judge_event", {
            event: { seq: 2, t_ms: 2500, tag: "solve", role: "agent", action_type: "cut_wire", payload: { wire_id: 2 }, result: { result: "disarmed" } },
        });
        assert.equal(store.version, 2);
        assert.equal(store.pendingUpdates, 2);
        assert.equal(store.events.length, 1);

        // Unfreeze flushes buffered messages and requests sync
        store.toggleFreeze();
        assert.equal(store.frozen, false);
        assert.equal(store.pendingUpdates, 0);
        assert.equal(store.version, 3);
        assert.equal(store.events.length, 2);
        assert.equal(store.timelineMarkers.length, 1);
        assert.equal(syncCalls, 1);

        // Metrics and sparkline + end banner
        fakeSocket.emit("metrics", {
            ack_ms: { p50: 4.2, p95: 8.5, max: 12.1, n: 10 },
            pipeline_ms: { p50: 2.0, p95: 4.0, max: 5.0, n: 10 },
            broadcast_ms: { p50: 1.0, p95: 2.0, max: 3.0, n: 11 },
            redis_ms: 0.4,
            db_ms: 0.9,
            actions_total: 10,
            version: 3,
            connections: { players: 3, spectators: 1 },
            supervisor: "ok",
        });
        assert.deepEqual(store.ackP95History, [8.5]);
        assert.ok(store.sparklinePoints.includes(","));

        fakeSocket.emit("end", { result: "WON", reason: "completed" });
        assert.equal(store.isFinished, true);
        assert.equal(store.endReasonText, "All modules disarmed");

        store.dispose();
    } finally {
        globalThis.window = prevWindow;
        globalThis.document = prevDocument;
    }
});

test("extrapolateHeat, Phase 7 friendlyErrorMessage, and judge heat sparkline work", () => {
    assert.equal(extrapolateHeat({ value: 20, rate_per_s: 1.5, at_ms: 1000 }, 11000), 35);
    assert.equal(extrapolateHeat({ value: 95, rate_per_s: 2.0, at_ms: 1000 }, 20000), 100);
    assert.equal(extrapolateHeat({ value: 5, rate_per_s: -2.0, at_ms: 1000 }, 20000), 0);

    assert.match(
        friendlyErrorMessage("insufficient_power", "", { subsystem: "comms" }),
        /Comms offline/
    );
    assert.match(
        friendlyErrorMessage("insufficient_power", "", { subsystem: "vault" }),
        /Vault underpowered/
    );
    assert.match(friendlyErrorMessage("vent_cooldown"), /cooling down/);
    assert.match(friendlyErrorMessage("vent_limit"), /Maximum open vents/);
    assert.match(friendlyErrorMessage("override_used"), /already been used/);
    assert.match(friendlyErrorMessage("override_unsafe"), /Thermal load too high/);
    assert.match(friendlyErrorMessage("auth_required"), /3-digit/);
    assert.match(friendlyErrorMessage("system_locked"), /SYSTEM LOCKED/);

    assert.equal(
        summarizeJudgeEvent({ action_type: "power_set", payload: { comms: 30, vault: 70 } }),
        "power 30/70"
    );
    assert.equal(
        summarizeJudgeEvent({ action_type: "vent_toggled", payload: { vent: 2, open: true } }),
        "vent #2 opened"
    );
    assert.equal(
        summarizeJudgeEvent({ action_type: "env_overheat", payload: { strikes: 1, reset_to: 55 } }),
        "OVERHEAT strike #1 -> reset 55"
    );
});

test("replay playback helpers handle delta expansion, binary search, deadline segments, and heat", () => {
    const frames = [
        {
            i: 0,
            at_ms: 0,
            views: {
                hacker: { private: {} },
                analyst: { private: { rulebook: ["R1"] } },
                agent: { private: { wires: [] } },
                coordinator: { environment: { heat: { value: 20, rate_per_s: 1.0, at_ms: 0 } } },
            },
        },
        {
            i: 1,
            at_ms: 5000,
            views: {
                hacker: { private: { serial: "AB-1234" } },
            },
        },
        {
            i: 2,
            at_ms: 12000,
            views: {
                coordinator: { environment: { heat: { value: 30, rate_per_s: -0.5, at_ms: 12000 } } },
            },
        },
    ];
    const expanded = expandFrames(frames, "4P");
    assert.equal(expanded[1].analyst.private.rulebook[0], "R1");
    assert.equal(expanded[1].hacker.private.serial, "AB-1234");
    assert.equal(expanded[2].coordinator.environment.heat.rate_per_s, -0.5);

    assert.equal(findFrameIndexAt(frames, 0), 0);
    assert.equal(findFrameIndexAt(frames, 4999), 0);
    assert.equal(findFrameIndexAt(frames, 5000), 1);
    assert.equal(findFrameIndexAt(frames, 11999), 1);
    assert.equal(findFrameIndexAt(frames, 12000), 2);
    assert.equal(findFrameIndexAt(frames, 50000), 2);

    const segments = [
        { from_ms: 0, to_ms: 600000 },
        { from_ms: 8000, to_ms: 640000 },
    ];
    assert.equal(remainingMsAt(segments, 3000, 12000, "completed"), 597000);
    assert.equal(remainingMsAt(segments, 10000, 12000, "completed"), 630000);
    assert.equal(remainingMsAt(segments, 12000, 12000, "timeout"), 0);

    // Extrapolation works cleanly for both 0-based and epoch heat.at_ms using shared extrapolateHeat
    assert.equal(heatAtPlayhead(expanded[0].coordinator.environment, 4000, 0), 24);
    assert.equal(
        heatAtPlayhead(
            { heat: { value: 20, rate_per_s: 1.0, at_ms: 1780310000000 } },
            4000,
            1780310000000
        ),
        24
    );

    // Playback controller purity: arbitrary seeks match continuous playback and loop respects bounds
    const ctrl = createPlaybackController({ maxMs: 12000, initialSpeed: 4 });
    ctrl.play();
    ctrl.advance(1250); // 1250 * 4 = 5000ms
    assert.equal(ctrl.tMs, 5000);
    ctrl.setLoopRange(4000, 8000);
    ctrl.advance(1000); // +4000 -> wraps back to 5000 inside [4000, 8000]
    assert.equal(ctrl.tMs, 5000);
    ctrl.seek(0);
    assert.equal(ctrl.tMs, 0);
});

test("createReplayStore strips URL token, seeks deterministically, throttles aria-live, and handles keys", async () => {
    const storage = makeMemoryStorage();
    const replaced = [];
    const fetchCalls = [];
    const fakeWindow = {
        sessionStorage: storage,
        location: { pathname: "/replay/R8TEST/", search: "?token=secretTok99", hash: "" },
        history: { replaceState: (_s, _t, u) => replaced.push(u) },
    };
    const fakeDocument = { title: "PARALLAX // Replay", querySelector: () => null };

    const sampleBundle = {
        meta: {
            room_code: "R8TEST",
            mode: "3P",
            difficulty: "normal",
            status: "WON",
            reason: "completed",
            started_ms: 0,
            duration_ms: 600000,
            original_duration_ms: 600000,
        },
        players: [
            { nickname: "Alice", role: "hacker" },
            { nickname: "Bob", role: "analyst" },
            { nickname: "Carol", role: "agent" },
        ],
        integrity: {
            chain: "verified",
            replay: "verified",
            final_state: "match",
            regeneration: "match",
            problems: [],
            events: 2,
            head_hash: "abc123",
        },
        frames: [
            {
                i: 0,
                seq: 1,
                at_ms: 0,
                tag: "system",
                class: "recorded",
                event: { role: "", action_type: "game_started", summary: "game started" },
                views: {
                    hacker: { status: "ACTIVE", private: {} },
                    analyst: { status: "ACTIVE", private: {} },
                    agent: { status: "ACTIVE", private: { wires: [{ id: 1, cut: false }] } },
                },
                deadline_ms: 600000,
                strikes: 0,
                progress: { solved: 0, required: 2 },
            },
            {
                i: 1,
                seq: 2,
                at_ms: 15000,
                tag: "strike",
                class: "input",
                event: { role: "agent", action_type: "cut_wire", summary: "cut wire #1 -> wrong" },
                views: {
                    agent: { status: "ACTIVE", private: { wires: [{ id: 1, cut: true }] } },
                },
                deadline_ms: 600000,
                strikes: 1,
                progress: { solved: 0, required: 2 },
            },
        ],
        highlights: [{ i: 1, at_ms: 15000, kind: "strike", label: "Wrong cut" }],
        summary: { outcome: { result: "WON" }, roles: {}, modules: {}, communication_gaps: [], mistakes: [], environment: null, critical_path: [] },
        answer_key: { wires: { solution_id: 2 }, otp: { answer: "654321" } },
        deadline_segments: [{ from_ms: 0, to_ms: 600000 }],
    };

    const store = createReplayStore(
        {
            roomCode: "R8TEST",
            dataUrl: "/replay/R8TEST/data.json",
            frameUrlTemplate: "/replay/R8TEST/frame/{i}.json",
            exportUrl: "/replay/R8TEST/export.json",
        },
        {
            win: fakeWindow,
            doc: fakeDocument,
            reducedMotion: true,
            fetchFn: async (url, opts) => {
                fetchCalls.push({ url, headers: opts?.headers || {} });
                return {
                    ok: true,
                    json: async () => sampleBundle,
                };
            },
        }
    );

    await store.init();
    assert.deepEqual(replaced, ["/replay/R8TEST/"]);
    assert.equal(storage.getItem("ht_judge_token_R8TEST"), "secretTok99");
    assert.equal(fetchCalls[0].headers["X-Judge-Token"], "secretTok99");
    assert.equal(store.integrityBadge.label, "Verified ✓");
    assert.equal(store.strikes, 0);

    // Seek forward to strike then backward -> pure function of playhead
    store.seekToFrame(1);
    assert.equal(store.strikes, 1);
    assert.equal(store.views.agent.private.wires[0].cut, true);
    assert.match(store.liveAnnouncement, /cut wire #1/);

    store.seekToFrame(0);
    assert.equal(store.strikes, 0);
    assert.equal(store.views.agent.private.wires[0].cut, false);

    // Marker shapes include both colour class and symbol
    const vis = markerVisual("strike");
    assert.ok(vis.symbol && vis.colorClass);

    // Shortcuts switch speed, focus, projector, help
    store.handleKeydown({ key: "]", preventDefault() {} });
    assert.equal(store.frameIndex, 1);
    store.handleKeydown({ key: "1", preventDefault() {} });
    assert.equal(store.viewMode, "focus");
    assert.equal(store.focusedRole, "hacker");
    store.handleKeydown({ key: "p", preventDefault() {} });
    assert.equal(store.projectorMode, true);
    store.handleKeydown({ key: "?", preventDefault() {} });
    assert.equal(store.helpOpen, true);

    store.dispose();
});

test("Phase 9 retryable close codes (4408/1012) and lock-timeout retry feedback", () => {
    assert.ok(RETRYABLE_CLOSE_MESSAGES[4408]);
    assert.ok(RETRYABLE_CLOSE_MESSAGES[1012]);
    assert.equal(
        friendlyErrorMessage("internal", "busy", { retry: true }),
        "Server busy — please try again."
    );
});

import { shouldInitiateOffer } from "../../static/js/halftruth/voice.js";

test("voice: glare-free role priority handshake", () => {
    assert.equal(shouldInitiateOffer("hacker", "analyst"), true);
    assert.equal(shouldInitiateOffer("analyst", "hacker"), false);
    assert.equal(shouldInitiateOffer("agent", "coordinator"), true);
    assert.equal(shouldInitiateOffer("coordinator", "agent"), false);
    assert.equal(shouldInitiateOffer("hacker", "hacker"), false);
    assert.equal(shouldInitiateOffer("unknown", "hacker"), false);
});

import { createVoiceManager } from "../../static/js/halftruth/voice.js";

test("voice: two roles exchange offer and answer regardless of join order", async () => {
    const sentByAnalyst = [];
    const sentByHacker = [];

    class FakeRTCPeerConnection {
        constructor() {
            this.localDescription = null;
            this.remoteDescription = null;
        }
        addTrack() {}
        async createOffer() { return { type: "offer", sdp: "fake-offer" }; }
        async createAnswer() { return { type: "answer", sdp: "fake-answer" }; }
        async setLocalDescription(desc) { this.localDescription = desc; }
        async setRemoteDescription(desc) { this.remoteDescription = desc; }
        async addIceCandidate() {}
        close() {}
    }

    const fakeGetUserMedia = async () => ({
        getAudioTracks: () => [{ enabled: true, stop() {} }],
        getTracks: () => [{ enabled: true, stop() {} }],
    });

    const analystMgr = createVoiceManager({
        role: "analyst",
        sendSignal: (msg) => sentByAnalyst.push(msg),
        RTCPeerConnectionImpl: FakeRTCPeerConnection,
        getUserMediaImpl: fakeGetUserMedia,
    });
    const hackerMgr = createVoiceManager({
        role: "hacker",
        sendSignal: (msg) => sentByHacker.push(msg),
        RTCPeerConnectionImpl: FakeRTCPeerConnection,
        getUserMediaImpl: fakeGetUserMedia,
    });

    // Analyst joins first -> Hacker records analyst's voice_state before joining
    await analystMgr.joinComms();
    for (const m of sentByAnalyst) {
        await hackerMgr.handleSignal({ ...m, role: "analyst" });
    }

    // Hacker joins second -> Hacker initiates offer to Analyst
    await hackerMgr.joinComms();
    const offer = sentByHacker.find((m) => m.type === "webrtc_offer" && m.target_role === "analyst");
    assert.ok(offer, "Hacker should initiate offer to Analyst even when Analyst joined first");

    await analystMgr.handleSignal({ ...offer, sender_role: "hacker" });
    const answer = sentByAnalyst.find((m) => m.type === "webrtc_answer" && m.target_role === "hacker");
    assert.ok(answer, "Analyst should reply with webrtc_answer to Hacker");

    await hackerMgr.handleSignal({ ...answer, sender_role: "analyst" });
    assert.equal(hackerMgr.getPeerCount(), 1);
    assert.equal(analystMgr.getPeerCount(), 1);
});

test("step_nav: appStepHistory pops one layer at a time across roles and overlays without pushState", () => {
    const events = [];
    const replacedUrls = [];
    let pushStateCalls = 0;
    let historyBackCalls = 0;
    const focusCalls = [];
    const mockElements = {
        "#role-0": { tagName: "DIV", focused: false, hasAttribute: () => true, focus: () => focusCalls.push("#role-0") },
        "#role-1": { tagName: "DIV", focused: false, hasAttribute: () => true, focus: () => focusCalls.push("#role-1") },
        "#role-2": { tagName: "DIV", focused: false, hasAttribute: () => true, focus: () => focusCalls.push("#role-2") },
    };
    const fakeWindow = {
        location: { origin: "https://halftruth.example", pathname: "/", search: "", hash: "" },
        history: {
            length: 4,
            state: null,
            replaceState(_s, _t, url) {
                replacedUrls.push(url);
                fakeWindow.location.hash = url.includes("#") ? url.slice(url.indexOf("#")) : "";
            },
            pushState() {
                pushStateCalls += 1;
            },
            back() {
                historyBackCalls += 1;
            },
        },
        CustomEvent: class MockEvent {
            constructor(name, init) {
                this.name = name;
                this.detail = init?.detail;
            }
        },
        dispatchEvent(ev) {
            events.push(ev.detail);
        },
    };
    const fakeDoc = {
        referrer: "https://external.example/",
        querySelector: (sel) => mockElements[sel] || null,
    };

    const nav = createStepHistory({ windowObj: fakeWindow, documentObj: fakeDoc });
    let activeRole = "hacker";
    let modalOpen = false;

    nav.push({
        id: "role-inspect",
        label: "Hacker",
        dedupeKey: "role:0->1",
        previousState: { role: "hacker" },
        hash: "#role-inspection",
        previousHash: "#role-inspection",
        focusTarget: "#role-0",
        restore: (st) => {
            activeRole = st.role;
        },
    });
    activeRole = "analyst";

    // Duplicate push ignored
    const dup = nav.push({
        id: "role-inspect",
        label: "Hacker",
        dedupeKey: "role:0->1",
        previousState: { role: "hacker" },
        restore: () => {},
    });
    assert.equal(dup, false);
    assert.equal(nav.depth, 1);

    nav.push({
        id: "role-inspect",
        label: "Analyst",
        dedupeKey: "role:1->2",
        previousState: { role: "analyst" },
        hash: "#role-inspection",
        previousHash: "#role-inspection",
        focusTarget: "#role-1",
        restore: (st) => {
            activeRole = st.role;
        },
    });
    activeRole = "agent";

    nav.push({
        id: "experiment",
        label: "Agent",
        dedupeKey: "exp:open",
        previousState: { modalOpen: false },
        hash: "#tz",
        previousHash: "#role-inspection",
        focusTarget: "#role-2",
        restore: (st) => {
            modalOpen = st.modalOpen;
        },
    });
    modalOpen = true;

    assert.equal(nav.depth, 3);
    assert.equal(nav.appStepHistory.length, 3);

    // Step 1 back: closes only modal, leaves role at agent
    const b1 = nav.back();
    assert.equal(b1.source, "stack");
    assert.equal(modalOpen, false);
    assert.equal(activeRole, "agent");
    assert.equal(nav.depth, 2);

    // Step 2 back: steps agent -> analyst
    const b2 = nav.back();
    assert.equal(b2.source, "stack");
    assert.equal(activeRole, "analyst");
    assert.equal(nav.depth, 1);

    // Step 3 back: steps analyst -> hacker
    const b3 = nav.back();
    assert.equal(b3.source, "stack");
    assert.equal(activeRole, "hacker");
    assert.equal(nav.depth, 0);

    // Focus restored per step and zero pushState calls emitted
    assert.deepEqual(focusCalls, ["#role-2", "#role-1", "#role-0"]);
    assert.equal(pushStateCalls, 0);
    assert.ok(replacedUrls.includes("/#tz"));

    // Empty stack + external referrer MUST NOT call window.history.back(); triggers fallback instead
    let fallbackRan = false;
    const b4 = nav.back({
        fallback: () => {
            fallbackRan = true;
        },
    });
    assert.equal(b4.source, "fallback");
    assert.equal(fallbackRan, true);
    assert.equal(historyBackCalls, 0);
    assert.equal(events[events.length - 1].action, "fallback");
});

test("step_nav: allows history.back only with same-origin referrer and >1 history length", () => {
    assert.equal(isSameOriginReferrer("", "https://halftruth.example"), false);
    assert.equal(isSameOriginReferrer("https://other.example/foo", "https://halftruth.example"), false);
    assert.equal(isSameOriginReferrer("https://halftruth.example/mission/", "https://halftruth.example"), true);

    let backCount = 0;
    const fakeWindow = {
        location: { origin: "https://halftruth.example", pathname: "/how-to-play/", search: "", hash: "" },
        history: { length: 2, state: null, back: () => { backCount += 1; }, replaceState() {} },
    };
    const sameOriginDoc = { referrer: "https://halftruth.example/" };
    const navSame = createStepHistory({ windowObj: fakeWindow, documentObj: sameOriginDoc });
    const resSame = navSame.back({ fallback: () => { throw new Error("should not fallback"); } });
    assert.equal(resSame.source, "history");
    assert.equal(backCount, 1);

    // Length <= 1 blocks history.back even if same-origin
    fakeWindow.history.length = 1;
    let fallbackHit = false;
    const resFresh = navSame.back({ fallback: () => { fallbackHit = true; } });
    assert.equal(resFresh.source, "fallback");
    assert.equal(fallbackHit, true);
    assert.equal(backCount, 1);
});

test("step_nav: skips history.back on POST referrer and navigates cleanly via fallbackUrl", () => {
    assert.equal(isSafeHistoryReferrer("https://halftruth.example/room/create/", "https://halftruth.example"), false);
    assert.equal(isSafeHistoryReferrer("https://halftruth.example/room/join/", "https://halftruth.example"), false);
    assert.equal(isSafeHistoryReferrer("https://halftruth.example/session/", "https://halftruth.example"), true);

    let backCalls = 0;
    const assigned = [];
    const fakeWin = {
        location: {
            origin: "https://halftruth.example",
            pathname: "/room/ABC123/",
            search: "",
            hash: "",
            assign: (url) => { assigned.push(url); },
        },
        history: { length: 3, state: null, back: () => { backCalls += 1; }, replaceState() {} },
    };
    const navPostRef = createStepHistory({
        windowObj: fakeWin,
        documentObj: { referrer: "https://halftruth.example/room/create/" },
    });
    const res = navPostRef.back({ fallbackUrl: "/session/" });
    assert.equal(res.source, "fallback");
    assert.equal(backCalls, 0);
    assert.deepEqual(assigned, ["/session/"]);
});
