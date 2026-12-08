function lobbyRoom(config) {
    const ROLE_LABELS = {
        hacker: "Hacker",
        analyst: "Analyst",
        agent: "Field Agent",
        coordinator: "Coordinator",
    };

    const scheme = window.location.protocol === "https:" ? "wss" : "ws";
    const wsUrl = `${scheme}://${window.location.host}/ws/lobby/${config.roomCode}/`;

    const initialSnapshot = config.snapshotElementId
        ? JSON.parse(document.getElementById(config.snapshotElementId).textContent)
        : config.initialSnapshot;

    return {
        roomCode: config.roomCode,
        participantId: config.participantId,
        isHost: config.isHost,
        csrfToken: config.csrfToken,
        snapshot: initialSnapshot,
        wsStatus: "connecting",
        socket: null,
        reconnectAttempts: 0,
        pollTimer: null,
        errorMessage: "",
        copiedCode: false,
        copiedLink: false,
        judgeUrl: "",
        kicked: false,
        endedByHost: false,
        confirmEndSession: false,
        confirmLeaveRoom: false,

        init() {
            this.connectSocket();
        },

        connectSocket() {
            this.wsStatus = this.reconnectAttempts > 0 ? "reconnecting" : "connecting";
            this.socket = new WebSocket(wsUrl);

            this.socket.onopen = () => {
                this.wsStatus = "connected";
                this.reconnectAttempts = 0;
                this.stopPolling();
            };

            this.socket.onmessage = (event) => {
                try {
                    const data = JSON.parse(event.data);
                    if (data.type === "lobby.snapshot" && data.snapshot) {
                        this.snapshot = data.snapshot;
                    } else if (data.type === "lobby.started" && data.play_url) {
                        window.location.href = data.play_url;
                    } else if (data.type === "lobby.kicked") {
                        this.kicked = true;
                    } else if (data.type === "lobby.closed") {
                        this.endedByHost = true;
                    }
                } catch (_err) {
                    // Ignore malformed frames
                }
            };

            this.socket.onclose = (event) => {
                if (event && event.code === 4409) {
                    this.kicked = true;
                    this.wsStatus = "disconnected";
                    return;
                }
                if (event && (event.code === 4401 || event.code === 4403 || event.code === 4404 || event.code === 4429)) {
                    this.wsStatus = "disconnected";
                    return;
                }
                this.scheduleReconnect();
            };

            this.socket.onerror = () => {
                this.startPolling();
            };
        },

        scheduleReconnect() {
            const delay = Math.min(1000 * Math.pow(2, this.reconnectAttempts), 15000);
            this.reconnectAttempts += 1;
            this.wsStatus = "reconnecting";
            this.startPolling();
            setTimeout(() => this.connectSocket(), delay);
        },

        startPolling() {
            if (this.pollTimer) {
                return;
            }
            this.wsStatus = "polling";
            this.pollTimer = setInterval(async () => {
                try {
                    const resp = await fetch(`/room/${this.roomCode}/snapshot/`);
                    if (!resp.ok) {
                        return;
                    }
                    const data = await resp.json();
                    if (data.play_url) {
                        window.location.href = data.play_url;
                        return;
                    }
                    this.snapshot = data;
                } catch (_err) {
                    // Keep polling
                }
            }, 3000);
        },

        stopPolling() {
            if (this.pollTimer) {
                clearInterval(this.pollTimer);
                this.pollTimer = null;
            }
        },

        roleLabel(role) {
            return ROLE_LABELS[role] || role;
        },

        roleHolder(role) {
            return this.snapshot.participants.find((p) => p.role === role) || null;
        },

        currentParticipant() {
            return this.snapshot.participants.find((p) => p.id === this.participantId) || null;
        },

        async postAction(url, body) {
            this.errorMessage = "";
            try {
                const resp = await fetch(url, {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json",
                        "X-CSRFToken": this.csrfToken,
                    },
                    body: JSON.stringify(body),
                });
                const data = await resp.json();
                if (!resp.ok) {
                    this.errorMessage = data.error || "Request failed.";
                    return null;
                }
                if (data.snapshot) {
                    this.snapshot = data.snapshot;
                }
                return data;
            } catch (_err) {
                this.errorMessage = "Network error communicating with server.";
                return null;
            }
        },

        async claimRole(role) {
            await this.postAction(`/room/${this.roomCode}/role/`, {
                action: "claim",
                role,
            });
        },

        async releaseRole() {
            await this.postAction(`/room/${this.roomCode}/role/`, {
                action: "release",
            });
        },

        async toggleReady() {
            const me = this.currentParticipant();
            if (!me) {
                return;
            }
            await this.postAction(`/room/${this.roomCode}/ready/`, {
                ready: !me.ready,
            });
        },

        async startGame() {
            const data = await this.postAction(`/room/${this.roomCode}/start/`, {});
            if (data && data.play_url) {
                window.location.href = data.play_url;
            }
        },

        async kickPlayer(targetId) {
            await this.postAction(`/room/${this.roomCode}/kick/`, {
                participant_id: targetId,
            });
        },

        async switchMode(mode) {
            await this.postAction(`/room/${this.roomCode}/mode/`, {
                mode,
            });
        },

        async endSession() {
            if (!this.isHost) {
                return;
            }
            if (!this.confirmEndSession) {
                this.confirmEndSession = true;
                setTimeout(() => {
                    this.confirmEndSession = false;
                }, 4000);
                return;
            }
            this.confirmEndSession = false;
            const data = await this.postAction(`/room/${this.roomCode}/end/`, {});
            if (data && data.ok) {
                window.location.assign(data.redirect_url || "/");
            }
        },

        async leaveRoom() {
            if (this.isHost) {
                return;
            }
            if (!this.confirmLeaveRoom) {
                this.confirmLeaveRoom = true;
                setTimeout(() => {
                    this.confirmLeaveRoom = false;
                }, 4000);
                return;
            }
            this.confirmLeaveRoom = false;
            const data = await this.postAction(`/room/${this.roomCode}/leave/`, {});
            if (data && data.ok) {
                window.location.assign(data.redirect_url || "/");
            }
        },

        async fetchJudgeLink() {
            this.errorMessage = "";
            try {
                const resp = await fetch(`/room/${this.roomCode}/judge-link/`);
                const data = await resp.json();
                if (!resp.ok) {
                    this.errorMessage = data.error || "Unable to fetch judge link.";
                    return;
                }
                this.judgeUrl = `${window.location.origin}${data.judge_url}`;
            } catch (_err) {
                this.errorMessage = "Failed to fetch judge link.";
            }
        },

        async rotateJudgeLink() {
            this.errorMessage = "";
            try {
                const resp = await fetch(`/room/${this.roomCode}/judge-link/rotate/`, {
                    method: "POST",
                    headers: {
                        "X-CSRFToken": this.csrfToken,
                    },
                });
                const data = await resp.json();
                if (!resp.ok) {
                    this.errorMessage = data.error || "Unable to regenerate judge link.";
                    return;
                }
                this.judgeUrl = `${window.location.origin}${data.judge_url}`;
            } catch (_err) {
                this.errorMessage = "Failed to regenerate judge link.";
            }
        },

        async copyCode() {
            await navigator.clipboard.writeText(this.roomCode);
            this.copiedCode = true;
            setTimeout(() => (this.copiedCode = false), 1500);
        },

        async copyShareLink() {
            const url = `${window.location.origin}/?code=${this.roomCode}`;
            await navigator.clipboard.writeText(url);
            this.copiedLink = true;
            setTimeout(() => (this.copiedLink = false), 1500);
        },
    };
}
