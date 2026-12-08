/**
 * Step 2 of 3: Dedicated Create Room / Join Room Alpine component (/session/).
 */

const SESSION_ROOM_CODE_ALLOWED_RE = /[^ABCDEFGHJKMNPQRSTUVWXYZ23456789]/g;

document.addEventListener("alpine:init", () => {
    if (!window.Alpine) {
        return;
    }

    window.Alpine.data("sessionEntryForm", (initialCode = "") => ({
        nickname: "",
        roomCode: "",
        seatSide: "",
        createMode: "3P",
        createDifficulty: "normal",
        missionType: "classic",
        missionSubject: "networking",
        missionTopic: "",
        missionRounds: 5,
        missionRelaxed: false,
        backLabel: "",
        _stepNav: null,
        _stepUnsub: null,
        _detachKeys: null,
        _readyHandler: null,
        _pageshowHandler: null,

        _bindStepNav() {
            if (this._stepNav || !window.HalfTruthStepNav || !window.HalfTruthStepNav.controller) {
                this.syncBackState();
                return;
            }
            this._stepNav = window.HalfTruthStepNav.controller;
            this._stepUnsub = this._stepNav.subscribe(() => this.syncBackState());
            this._detachKeys = this._stepNav.attachKeyboardShortcuts(() => this.stepBack());
            this.syncBackState();
        },

        init() {
            this._bindStepNav();
            this._readyHandler = () => this._bindStepNav();
            window.addEventListener("ht:stepnav-ready", this._readyHandler);
            this._pageshowHandler = () => this.syncBackState();
            window.addEventListener("pageshow", this._pageshowHandler);
            try {
                const saved = window.localStorage.getItem("halftruth.nickname");
                if (saved) {
                    this.nickname = saved.slice(0, 24);
                }
            } catch (_err) {
                // Ignore storage errors
            }
            try {
                const rawMission = JSON.parse(window.sessionStorage.getItem("halftruth_mission") || "{}").mission;
                if (rawMission && rawMission.type === "system_rescue") {
                    this.missionType = "system_rescue";
                    this.missionSubject = String(rawMission.subject || "networking").toLowerCase();
                    this.missionRounds = [3, 5, 7].includes(Number(rawMission.rounds))
                        ? Number(rawMission.rounds)
                        : 5;
                } else if (rawMission && rawMission.type === "education") {
                    this.missionType = "education";
                    this.missionTopic = String(rawMission.topic || "Networking").slice(0, 40);
                    this.missionRounds = [3, 5, 7].includes(Number(rawMission.rounds))
                        ? Number(rawMission.rounds)
                        : 5;
                    this.missionRelaxed = Boolean(rawMission.relaxed);
                }
            } catch (_err) {
                // Ignore storage errors
            }
            this.roomCode = this.sanitizeCode(initialCode || "");
            if (this.roomCode) {
                this.seatSide = "join";
            }
            this.$watch("seatSide", (nextSide, prevSide) => {
                if (!this._stepNav || this._stepNav.isRestoring() || !nextSide || nextSide === prevSide) {
                    return;
                }
                this._stepNav.push({
                    id: "session-side",
                    label: prevSide ? (prevSide === "join" ? "Join Room" : "Create Room") : "All options",
                    dedupeKey: `side:${prevSide || "none"}->${nextSide}`,
                    previousState: { seatSide: prevSide || "" },
                    focusTarget: "#session-back-btn",
                    restore: (prev) => {
                        this.seatSide = prev && prev.seatSide ? prev.seatSide : "";
                    },
                });
            });
            this.syncBackState();
        },

        destroy() {
            if (this._stepUnsub) this._stepUnsub();
            if (this._detachKeys) this._detachKeys();
            if (this._readyHandler) window.removeEventListener("ht:stepnav-ready", this._readyHandler);
            if (this._pageshowHandler) window.removeEventListener("pageshow", this._pageshowHandler);
        },

        syncBackState() {
            if (!this._stepNav) {
                this.backLabel = "Change mission";
                return;
            }
            const top = this._stepNav.peek();
            this.backLabel = top ? top.label : "Change mission";
        },

        get backAriaLabel() {
            return this.backLabel ? `Go back one step to ${this.backLabel}` : "Go back one step";
        },

        stepBack() {
            if (!this._stepNav) {
                window.location.assign("/mission/");
                return;
            }
            this._stepNav.back({
                fallback: () => {
                    window.location.assign("/mission/");
                },
            });
        },

        sanitizeCode(raw) {
            return String(raw || "")
                .toUpperCase()
                .replace(SESSION_ROOM_CODE_ALLOWED_RE, "")
                .slice(0, 6);
        },

        onCodeInput(event) {
            const cleaned = this.sanitizeCode(event.target.value);
            this.roomCode = cleaned;
            event.target.value = cleaned;
        },

        saveNickname() {
            const trimmed = this.nickname.trim();
            if (!trimmed) {
                return;
            }
            try {
                window.localStorage.setItem("halftruth.nickname", trimmed.slice(0, 24));
            } catch (_err) {
                // Ignore storage errors
            }
        },
    }));
});
