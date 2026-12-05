/**
 * Landing page Alpine component: Parallax hero device, solo wire experiment,
 * 3D role carousel, Take-a-Seat gate, nickname persistence, and room-code formatting.
 */

const ROOM_CODE_ALLOWED_RE = /[^ABCDEFGHJKMNPQRSTUVWXYZ23456789]/g;

const ROLE_CARDS = [
    { name: "Hacker", num: "01", c: "#3dff9a", bg: "#06140d", word: "TRUST" },
    { name: "Analyst", num: "02", c: "#7fa6ee", bg: "#0b1a33", word: "NO" },
    { name: "Field Agent", num: "03", c: "#ffb020", bg: "#1a1208", word: "SINGLE" },
    { name: "Coordinator", num: "04", c: "#00d4ff", bg: "#061a20", word: "SCREEN" },
];

const PANEL_TRANSFORMS = {
    0: { tf: "translateX(0px) translateZ(0px) rotateY(0deg)", op: 1, z: 10 },
    1: { tf: "translateX(360px) translateZ(-200px) rotateY(-42deg)", op: 0.6, z: 5 },
    "-1": { tf: "translateX(-360px) translateZ(-200px) rotateY(42deg)", op: 0.6, z: 5 },
    2: { tf: "translateX(0px) translateZ(-540px) scale(0.85)", op: 0.22, z: 1 },
};

document.addEventListener("alpine:init", () => {
    if (!window.Alpine) {
        return;
    }

    window.Alpine.data("landingForm", (initialCode = "", hasFormFocus = false) => ({
        nickname: "",
        roomCode: "",
        seatOpen: false,
        lensMode: 0,
        devSeconds: 599,
        tzState: "idle",
        tzTimer: 10,
        tzOutcome: "",
        idx: 0,
        seen: [0],
        mx: 0,
        my: 0,
        _devInterval: null,
        _tzInterval: null,

        init() {
            try {
                const saved = window.localStorage.getItem("halftruth.nickname");
                if (saved) {
                    this.nickname = saved.slice(0, 24);
                }
            } catch (_err) {
                // Ignore storage errors
            }
            this.roomCode = this.sanitizeCode(initialCode || "");
            if (hasFormFocus || this.roomCode) {
                this.seatOpen = true;
                this.$nextTick(() => {
                    const el = document.getElementById("take-a-seat");
                    if (el) {
                        el.scrollIntoView({ behavior: "smooth", block: "start" });
                    }
                });
            }
            this._devInterval = setInterval(() => {
                this.devSeconds = this.devSeconds <= 0 ? 599 : this.devSeconds - 1;
            }, 1000);
        },

        destroy() {
            if (this._devInterval) {
                clearInterval(this._devInterval);
            }
            if (this._tzInterval) {
                clearInterval(this._tzInterval);
            }
        },

        get devClockText() {
            const m = String(Math.floor(this.devSeconds / 60)).padStart(2, "0");
            const s = String(this.devSeconds % 60).padStart(2, "0");
            const sep = this.devSeconds % 2 === 1 ? " " : ":";
            return `${m}${sep}${s}`;
        },

        get tzClockText() {
            return `00:${String(this.tzTimer).padStart(2, "0")}`;
        },

        startExperiment() {
            if (this.tzState !== "idle") {
                return;
            }
            this.tzState = "run";
            this.tzTimer = 10;
            this._tzInterval = setInterval(() => {
                if (this.tzState !== "run") {
                    return;
                }
                this.tzTimer -= 1;
                if (this.tzTimer <= 0) {
                    this.tzState = "done";
                    this.tzOutcome = "TIME'S UP";
                    clearInterval(this._tzInterval);
                    this._tzInterval = null;
                }
            }, 1000);
        },

        pickExperimentWire() {
            if (this.tzState === "done") {
                return;
            }
            if (this._tzInterval) {
                clearInterval(this._tzInterval);
                this._tzInterval = null;
            }
            this.tzState = "done";
            this.tzOutcome = "BOOM";
        },

        resetExperiment() {
            if (this._tzInterval) {
                clearInterval(this._tzInterval);
                this._tzInterval = null;
            }
            this.tzTimer = 10;
            this.tzOutcome = "";
            this.tzState = "idle";
            this.startExperiment();
        },

        scrollToExperiment() {
            const el = document.getElementById("tz");
            if (el) {
                el.scrollIntoView({ behavior: "smooth", block: "center" });
            }
            this.startExperiment();
        },

        get got() {
            return this.seen.length;
        },

        get allSeen() {
            return this.seen.length === 4;
        },

        get stageTf() {
            return `rotateX(${(this.my * -9).toFixed(2)}deg) rotateY(${(this.mx * 14).toFixed(2)}deg)`;
        },

        get panels() {
            return ROLE_CARDS.map((d, i) => {
                const dd = (i - this.idx + 4) % 4;
                const offset = dd === 3 ? -1 : dd;
                const t = PANEL_TRANSFORMS[offset];
                const revealed = this.seen.includes(i);
                return {
                    ...d,
                    index: i,
                    n: i + 1,
                    tf: t.tf,
                    op: t.op,
                    z: t.z,
                    glow: d.c + (offset === 0 ? "55" : "1e"),
                    revealed,
                };
            });
        },

        get pips() {
            return ROLE_CARDS.map((d, i) => ({
                c: d.c,
                bg: this.seen.includes(i) ? d.c : "transparent",
            }));
        },

        get words() {
            return ROLE_CARDS.map((d, i) => ({
                t: d.word,
                c: d.c,
                revealed: this.seen.includes(i),
            }));
        },

        go(n) {
            const k = ((n % 4) + 4) % 4;
            this.idx = k;
            if (!this.seen.includes(k)) {
                this.seen = [...this.seen, k];
            }
        },

        prev() {
            this.go(this.idx - 1);
        },

        next() {
            this.go(this.idx + 1);
        },

        onMouseMove(event) {
            const rect = event.currentTarget.getBoundingClientRect();
            this.mx = (event.clientX - rect.left) / rect.width - 0.5;
            this.my = (event.clientY - rect.top) / rect.height - 0.5;
        },

        onMouseLeave() {
            this.mx = 0;
            this.my = 0;
        },

        scrollToSeat() {
            this.seatOpen = true;
            this.$nextTick(() => {
                const el = document.getElementById("take-a-seat");
                if (el) {
                    el.scrollIntoView({ behavior: "smooth", block: "start" });
                }
                const nick = document.getElementById("create-nickname");
                if (nick) {
                    setTimeout(() => nick.focus({ preventScroll: true }), 250);
                }
            });
        },

        sanitizeCode(raw) {
            return String(raw || "")
                .toUpperCase()
                .replace(ROOM_CODE_ALLOWED_RE, "")
                .slice(0, 6);
        },

        onCodeInput(event) {
            const clean = this.sanitizeCode(event.target.value);
            this.roomCode = clean;
            event.target.value = clean;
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
