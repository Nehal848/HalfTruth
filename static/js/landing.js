/**
 * Landing page Alpine component: 3D role showcase, nickname persistence, and room-code formatting.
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

const SHARDS = [
    { kind: "terminal", l: "5%", t: "18%", s: 68, c: "#3dff9a", d: 34, label: "Terminal" },
    { kind: "radar", l: "88%", t: "15%", s: 72, c: "#00d4ff", d: -26, label: "Radar" },
    { kind: "wires", l: "84%", t: "48%", s: 74, c: "#ffb020", d: 42, label: "Wires" },
    { kind: "key", l: "8%", t: "49%", s: 64, c: "#7fa6ee", d: -38, label: "Cipher" },
    { kind: "lock", l: "16%", t: "34%", s: 52, c: "#ff4d6d", d: 24, label: "Vault" },
    { kind: "timer", l: "78%", t: "32%", s: 56, c: "#ff4d6d", d: -22, label: "Clock" },
];

document.addEventListener("alpine:init", () => {
    if (!window.Alpine) {
        return;
    }

    window.Alpine.data("landingForm", (initialCode = "", hasFormFocus = false) => ({
        nickname: "",
        roomCode: "",
        seatOpen: false,
        idx: 0,
        seen: [0],
        mx: 0,
        my: 0,
        shards: SHARDS,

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

        get titleTf() {
            return `perspective(900px) rotateX(${(this.my * -6).toFixed(2)}deg) rotateY(${(this.mx * 9).toFixed(2)}deg)`;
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

        shardTf(shard) {
            return `translate(${Math.round(this.mx * shard.d * -1)}px, ${Math.round(this.my * shard.d * -1)}px)`;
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
