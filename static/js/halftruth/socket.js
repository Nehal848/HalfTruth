/**
 * WebSocket client for HalfTruth gameplay: reconnects, client_seq, heartbeat, stale guard.
 */

export const FATAL_CLOSE_MESSAGES = {
    4401: "Session expired or missing. Return to the lobby or home page to rejoin.",
    4403: "Access denied. You do not hold an active role in this room.",
    4404: "Room not found. Verify the room code or start a new room.",
    4429: "Too many connections from your network. Try again shortly.",
};

export const RETRYABLE_CLOSE_MESSAGES = {
    1012: "Server restarting — reconnecting automatically…",
    4408: "Connection backed up — reconnecting automatically…",
};

export function shouldAcceptVersion(incomingVersion, currentVersion) {
    if (typeof incomingVersion !== "number" || !Number.isFinite(incomingVersion)) {
        return false;
    }
    if (currentVersion === null || currentVersion === undefined) {
        return true;
    }
    return incomingVersion >= currentVersion;
}

export function readLastClientSeq(roomCode, storage = null) {
    const store = storage || (typeof window !== "undefined" ? window.sessionStorage : null);
    if (!store) {
        return 0;
    }
    try {
        const raw = store.getItem(`ht_seq_${roomCode}`);
        const parsed = raw ? Number.parseInt(raw, 10) : 0;
        return Number.isFinite(parsed) && parsed > 0 ? parsed : 0;
    } catch (_err) {
        return 0;
    }
}

export function nextClientSeq(roomCode, inMemorySeq = 0, storage = null) {
    const store = storage || (typeof window !== "undefined" ? window.sessionStorage : null);
    const stored = readLastClientSeq(roomCode, store);
    const next = Math.max(inMemorySeq, stored) + 1;
    try {
        if (store) {
            store.setItem(`ht_seq_${roomCode}`, String(next));
        }
    } catch (_err) {
        // Ignore storage errors
    }
    return next;
}

export function computeBackoffDelay(attempt, rng = Math.random) {
    const base = Math.min(500 * Math.pow(2, Math.max(0, attempt)), 8000);
    const jitter = Math.round(base * 0.25 * rng());
    return Math.min(base + jitter, 8000);
}

export class GameSocket {
    constructor({ roomCode, url = null, initialVersion = null, storage = null, debug = false }) {
        this.roomCode = roomCode;
        this.url = url || this._buildUrl(roomCode);
        this.currentVersion = initialVersion;
        this.storage = storage || (typeof window !== "undefined" ? window.sessionStorage : null);
        this.debug = debug;
        this.seq = readLastClientSeq(roomCode, this.storage);

        this.ws = null;
        this.listeners = new Map();
        this.inFlight = new Map();
        this.reconnectAttempt = 0;
        this.reconnectTimer = null;
        this.heartbeatTimer = null;
        this.syncTimer = null;
        this.closedByFatal = false;
        this.disposed = false;
        this.receivedStateAfterOpen = false;
        this.latencyMs = null;
    }

    _buildUrl(roomCode) {
        const scheme = window.location.protocol === "https:" ? "wss" : "ws";
        return `${scheme}://${window.location.host}/ws/game/${roomCode}/`;
    }

    on(eventType, handler) {
        if (!this.listeners.has(eventType)) {
            this.listeners.set(eventType, new Set());
        }
        this.listeners.get(eventType).add(handler);
        return () => this.listeners.get(eventType)?.delete(handler);
    }

    emit(eventType, payload) {
        const handlers = this.listeners.get(eventType);
        if (!handlers) {
            return;
        }
        for (const fn of handlers) {
            try {
                fn(payload);
            } catch (err) {
                if (this.debug) {
                    console.warn("Socket listener error:", err);
                }
            }
        }
    }

    connect() {
        if (this.disposed || this.closedByFatal) {
            return;
        }
        this._clearTimers();
        this.receivedStateAfterOpen = false;

        try {
            this.ws = new WebSocket(this.url);
        } catch (_err) {
            this._scheduleReconnect();
            return;
        }

        this.ws.onopen = () => {
            this.reconnectAttempt = 0;
            this.emit("open", {});
            this._startHeartbeat();
            this.syncTimer = setTimeout(() => {
                if (!this.receivedStateAfterOpen) {
                    this._sendRaw({ type: "sync" });
                }
            }, 1000);
        };

        this.ws.onmessage = (event) => {
            this._handleRawMessage(event.data);
        };

        this.ws.onclose = (event) => {
            this._clearTimers();
            this._rejectAllInFlight("connection_closed", "Connection lost.");
            this.emit("close", {
                code: event.code,
                reason: event.reason,
                retryableMessage: RETRYABLE_CLOSE_MESSAGES[event.code] || null,
            });

            const fatalMessage = FATAL_CLOSE_MESSAGES[event.code];
            if (fatalMessage) {
                this.closedByFatal = true;
                this.emit("error", { code: `ws_${event.code}`, msg: fatalMessage, fatal: true });
                return;
            }
            if (!this.disposed) {
                this._scheduleReconnect();
            }
        };

        this.ws.onerror = () => {
            // Browser follows onerror with onclose; handled there
        };
    }

    _handleRawMessage(rawData) {
        let msg;
        try {
            msg = JSON.parse(rawData);
        } catch (_err) {
            return;
        }
        if (!msg || typeof msg !== "object" || typeof msg.type !== "string") {
            return;
        }

        switch (msg.type) {
            case "state": {
                if (!shouldAcceptVersion(msg.version, this.currentVersion)) {
                    return;
                }
                this.currentVersion = msg.version;
                this.receivedStateAfterOpen = true;
                this.emit("state", msg);
                break;
            }
            case "ack": {
                if (typeof msg.client_seq === "number" && this.inFlight.has(msg.client_seq)) {
                    const entry = this.inFlight.get(msg.client_seq);
                    clearTimeout(entry.timer);
                    this.inFlight.delete(msg.client_seq);
                    this.emit("inflight", new Set(this.inFlight.keys()));
                    entry.resolve(msg);
                }
                this.emit("ack", msg);
                break;
            }
            case "error": {
                if (typeof msg.client_seq === "number" && this.inFlight.has(msg.client_seq)) {
                    const entry = this.inFlight.get(msg.client_seq);
                    clearTimeout(entry.timer);
                    this.inFlight.delete(msg.client_seq);
                    this.emit("inflight", new Set(this.inFlight.keys()));
                    entry.reject(msg);
                }
                this.emit("error", msg);
                break;
            }
            case "pong": {
                if (typeof msg.t === "number") {
                    const rtt = Math.max(0, Date.now() - msg.t);
                    this.latencyMs =
                        this.latencyMs === null ? rtt : Math.round(this.latencyMs * 0.7 + rtt * 0.3);
                    this.emit("pong", { t: msg.t, latencyMs: this.latencyMs });
                }
                break;
            }
            case "event":
            case "presence":
            case "clock":
            case "end":
            case "webrtc_offer":
            case "webrtc_answer":
            case "webrtc_ice":
            case "voice_state": {
                this.emit(msg.type, msg);
                break;
            }
            default:
                break;
        }
    }

    _startHeartbeat() {
        this._sendPing();
        this.heartbeatTimer = setInterval(() => this._sendPing(), 5000);
    }

    _sendPing() {
        this._sendRaw({ type: "ping", t: Date.now() });
    }

    _scheduleReconnect() {
        const delay = computeBackoffDelay(this.reconnectAttempt);
        this.reconnectAttempt += 1;
        this.reconnectTimer = setTimeout(() => this.connect(), delay);
    }

    _clearTimers() {
        if (this.heartbeatTimer) {
            clearInterval(this.heartbeatTimer);
            this.heartbeatTimer = null;
        }
        if (this.syncTimer) {
            clearTimeout(this.syncTimer);
            this.syncTimer = null;
        }
        if (this.reconnectTimer) {
            clearTimeout(this.reconnectTimer);
            this.reconnectTimer = null;
        }
    }

    _rejectAllInFlight(code, msg) {
        for (const [seq, entry] of this.inFlight.entries()) {
            clearTimeout(entry.timer);
            entry.reject({ type: "error", code, msg, client_seq: seq });
        }
        this.inFlight.clear();
        this.emit("inflight", new Set());
    }

    _sendRaw(data) {
        if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
            return false;
        }
        this.ws.send(JSON.stringify(data));
        return true;
    }

    requestSync() {
        return this._sendRaw({ type: "sync" });
    }

    send(action, payload = {}) {
        if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
            return Promise.reject({ type: "error", code: "offline", msg: "Socket is not connected." });
        }

        const seq = nextClientSeq(this.roomCode, this.seq, this.storage);
        this.seq = seq;

        return new Promise((resolve, reject) => {
            const timer = setTimeout(() => {
                if (this.inFlight.has(seq)) {
                    this.inFlight.delete(seq);
                    this.emit("inflight", new Set(this.inFlight.keys()));
                    reject({
                        type: "error",
                        code: "timeout",
                        msg: "Action timed out waiting for server confirmation.",
                        client_seq: seq,
                    });
                }
            }, 15000);

            this.inFlight.set(seq, { resolve, reject, timer });
            this.emit("inflight", new Set(this.inFlight.keys()));
            const sent = this._sendRaw({
                type: "action",
                action,
                payload,
                client_seq: seq,
            });
            if (!sent) {
                clearTimeout(timer);
                this.inFlight.delete(seq);
                this.emit("inflight", new Set(this.inFlight.keys()));
                reject({ type: "error", code: "offline", msg: "Socket is not connected." });
            }
        });
    }

    close() {
        this.disposed = true;
        this._clearTimers();
        this._rejectAllInFlight("closed", "Socket closed.");
        if (this.ws) {
            this.ws.close();
        }
    }
}
