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
        missionTopic: "",
        missionRounds: 5,

        init() {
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
                if (rawMission && rawMission.type === "education") {
                    this.missionType = "education";
                    this.missionTopic = String(rawMission.topic || "Networking").slice(0, 40);
                    this.missionRounds = [3, 5, 7].includes(Number(rawMission.rounds))
                        ? Number(rawMission.rounds)
                        : 5;
                }
            } catch (_err) {
                // Ignore storage errors
            }
            this.roomCode = this.sanitizeCode(initialCode || "");
            if (this.roomCode) {
                this.seatSide = "join";
            }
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
