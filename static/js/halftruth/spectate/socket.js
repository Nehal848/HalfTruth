/**
 * Read-only WebSocket client for Judge / Spectator dashboards.
 */

import { computeBackoffDelay, shouldAcceptVersion } from "../socket.js";

export const JUDGE_FATAL_CODES = {
    4401: "Invalid or missing judge token. Ask the room host for a valid link.",
    4403: "Disconnected: spectator channel is strictly read-only.",
    4404: "Room not found or judge link invalid.",
    4410: "This judge token has been revoked by the host. Ask the host for the new link.",
    4429: "Too many spectators or failed token attempts. Try again shortly.",
};

export class SpectatorSocket {
    constructor({ roomCode, token, url = null, initialVersion = null }) {
        this.roomCode = roomCode;
        this.token = token;
        this.url = url || this._buildUrl(roomCode, token);
        this.currentVersion = initialVersion;
        this.ws = null;
        this.listeners = new Map();
        this.reconnectAttempt = 0;
        this.reconnectTimer = null;
        this.heartbeatTimer = null;
        this.syncTimer = null;
        this.closedByFatal = false;
        this.disposed = false;
        this.receivedSnapshotAfterOpen = false;
        this.networkRttMs = null;
    }

    _buildUrl(roomCode, token) {
        const scheme = window.location.protocol === "https:" ? "wss" : "ws";
        const qs = encodeURIComponent(token || "");
        return `${scheme}://${window.location.host}/ws/spectate/${roomCode}/?token=${qs}`;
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
            } catch (_err) {
                // Never throw into Alpine loop
            }
        }
    }

    connect() {
        if (this.disposed || this.closedByFatal) {
            return;
        }
        this._clearTimers();
        this.receivedSnapshotAfterOpen = false;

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
                if (!this.receivedSnapshotAfterOpen) {
                    this.requestSync();
                }
            }, 1000);
        };

        this.ws.onmessage = (event) => {
            this._handleMessage(event.data);
        };

        this.ws.onclose = (event) => {
            this._clearTimers();
            this.emit("close", { code: event.code, reason: event.reason });

            if (event.code === 4408 || event.code === 1012) {
                if (!this.disposed) {
                    this._scheduleReconnect();
                }
                return;
            }

            const fatal = JUDGE_FATAL_CODES[event.code];
            if (fatal) {
                this.closedByFatal = true;
                this.emit("fatal", { code: event.code, msg: fatal });
                return;
            }
            if (!this.disposed) {
                this._scheduleReconnect();
            }
        };

        this.ws.onerror = () => {};
    }

    _handleMessage(raw) {
        let msg;
        try {
            msg = JSON.parse(raw);
        } catch (_err) {
            return;
        }
        if (!msg || typeof msg !== "object" || typeof msg.type !== "string") {
            return;
        }

        switch (msg.type) {
            case "judge_snapshot":
            case "judge_state": {
                if (!shouldAcceptVersion(msg.version, this.currentVersion)) {
                    return;
                }
                this.currentVersion = msg.version;
                this.receivedSnapshotAfterOpen = true;
                this.emit(msg.type, msg);
                break;
            }
            case "lobby": {
                this.receivedSnapshotAfterOpen = true;
                this.emit("lobby", msg);
                break;
            }
            case "pong": {
                if (typeof msg.t === "number") {
                    const rtt = Math.max(0, Date.now() - msg.t);
                    this.networkRttMs =
                        this.networkRttMs === null
                            ? rtt
                            : Math.round(this.networkRttMs * 0.7 + rtt * 0.3);
                    this.emit("pong", { t: msg.t, networkRttMs: this.networkRttMs });
                }
                break;
            }
            case "revoked": {
                this.closedByFatal = true;
                this.emit("fatal", { code: 4410, msg: JUDGE_FATAL_CODES[4410] });
                break;
            }
            case "judge_event":
            case "presence":
            case "clock":
            case "metrics":
            case "end":
            case "error": {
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

    requestSync() {
        return this._sendRaw({ type: "sync" });
    }

    _sendRaw(data) {
        if (!this.ws || this.ws.readyState !== WebSocket.OPEN) {
            return false;
        }
        this.ws.send(JSON.stringify(data));
        return true;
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

    close() {
        this.disposed = true;
        this._clearTimers();
        if (this.ws) {
            this.ws.close();
        }
    }
}
