/**
 * Dedicated Roles Showcase & Private Consoles Inspector (/roles/).
 * Supports direct role focus (?role=...), 4 large unique-shaped Role Cards,
 * 3D Console Deck carousel, and one-step Back navigation via appStepHistory.
 */

const ROLES_META = [
    {
        key: "hacker",
        name: "Hacker",
        num: "01",
        c: "#3dff9a",
        bg: "#06140d",
        word: "TRUST",
        shape: "px-shape-hacker",
    },
    {
        key: "analyst",
        name: "Analyst",
        num: "02",
        c: "#7fa6ee",
        bg: "#0b1a33",
        word: "NO",
        shape: "px-shape-analyst",
    },
    {
        key: "agent",
        name: "Field Agent",
        num: "03",
        c: "#ffb020",
        bg: "#1a1208",
        word: "SINGLE",
        shape: "px-shape-agent",
    },
    {
        key: "coordinator",
        name: "Coordinator",
        num: "04",
        c: "#00d4ff",
        bg: "#061a20",
        word: "SCREEN",
        shape: "px-shape-coordinator",
    },
];

const DECK_PANEL_TRANSFORMS = {
    0: { tf: "translateX(0px) translateZ(0px) rotateY(0deg)", op: 1, z: 10 },
    1: { tf: "translateX(415px) translateZ(-210px) rotateY(-40deg)", op: 0.65, z: 5 },
    "-1": { tf: "translateX(-415px) translateZ(-210px) rotateY(40deg)", op: 0.65, z: 5 },
    2: { tf: "translateX(0px) translateZ(-590px) scale(0.84)", op: 0.22, z: 1 },
};

document.addEventListener("alpine:init", () => {
    if (!window.Alpine) {
        return;
    }

    window.Alpine.data("rolesOverviewPage", (initialRole = "") => ({
        idx: 0,
        seen: [0],
        mx: 0,
        my: 0,
        stepDepth: 0,
        backLabel: "Home",
        _stepNav: null,
        _stepUnsub: null,
        _detachKeys: null,
        _readyHandler: null,
        _pageshowHandler: null,

        init() {
            const roleIdx = ROLES_META.findIndex((r) => r.key === initialRole);
            if (roleIdx >= 0) {
                this.idx = roleIdx;
                if (!this.seen.includes(roleIdx)) {
                    this.seen = [...this.seen, roleIdx];
                }
            }
            this._bindStepNav();
            this._readyHandler = () => this._bindStepNav();
            window.addEventListener("ht:stepnav-ready", this._readyHandler);
            this._pageshowHandler = () => this._syncBackState();
            window.addEventListener("pageshow", this._pageshowHandler);
        },

        destroy() {
            if (this._stepUnsub) this._stepUnsub();
            if (this._detachKeys) this._detachKeys();
            if (this._readyHandler) window.removeEventListener("ht:stepnav-ready", this._readyHandler);
            if (this._pageshowHandler) window.removeEventListener("pageshow", this._pageshowHandler);
        },

        _bindStepNav() {
            if (this._stepNav || !window.HalfTruthStepNav || !window.HalfTruthStepNav.controller) {
                this._syncBackState();
                return;
            }
            this._stepNav = window.HalfTruthStepNav.controller;
            this._stepUnsub = this._stepNav.subscribe(() => this._syncBackState());
            this._detachKeys = this._stepNav.attachKeyboardShortcuts(() => this.stepBack());
            this._syncBackState();
        },

        _syncBackState() {
            if (!this._stepNav) {
                this.stepDepth = 0;
                this.backLabel = "Home";
                return;
            }
            this.stepDepth = this._stepNav.depth;
            const top = this._stepNav.peek();
            if (top) {
                this.backLabel = top.label;
            } else if (this._stepNav.hasSameOriginHistory()) {
                this.backLabel = "Previous page";
            } else {
                this.backLabel = "Home";
            }
        },

        get backAriaLabel() {
            return this.backLabel ? `Go back one step to ${this.backLabel}` : "Go back one step";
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
            return ROLES_META.map((d, i) => {
                const dd = (i - this.idx + 4) % 4;
                const offset = dd === 3 ? -1 : dd;
                const t = DECK_PANEL_TRANSFORMS[offset];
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
            return ROLES_META.map((d, i) => ({
                c: d.c,
                bg: this.seen.includes(i) ? d.c : "transparent",
            }));
        },

        get words() {
            return ROLES_META.map((d, i) => ({
                t: d.word,
                c: d.c,
                revealed: this.seen.includes(i),
            }));
        },

        selectRole(index, focusSelector) {
            this.go(index, {
                trackHistory: true,
                focusTarget: focusSelector || `#role-card-${ROLES_META[index].key}`,
            });
        },

        go(n, opts = {}) {
            const k = ((n % 4) + 4) % 4;
            const prevIdx = this.idx;
            const trackHistory = opts.trackHistory !== undefined ? Boolean(opts.trackHistory) : true;
            if (trackHistory && k !== prevIdx && this._stepNav) {
                this._stepNav.push({
                    id: "role-inspect",
                    label: `${ROLES_META[prevIdx].name}`,
                    dedupeKey: `role-inspect:${prevIdx}->${k}`,
                    previousState: { idx: prevIdx },
                    hash: `#role-${ROLES_META[k].key}`,
                    previousHash: `#role-${ROLES_META[prevIdx].key}`,
                    focusTarget: opts.focusTarget || `#role-card-${ROLES_META[prevIdx].key}`,
                    restore: (prev) => {
                        if (prev && Number.isInteger(prev.idx)) {
                            this.idx = prev.idx;
                        }
                    },
                });
            }
            this.idx = k;
            if (!this.seen.includes(k)) {
                this.seen = [...this.seen, k];
            }
        },

        prev(opts = {}) {
            this.go(this.idx - 1, opts);
        },

        next(opts = {}) {
            this.go(this.idx + 1, opts);
        },

        stepBack() {
            if (!this._stepNav) {
                window.location.assign("/");
                return;
            }
            this._stepNav.back({
                fallbackUrl: "/",
            });
            this._syncBackState();
        },

        onMouseMove(event) {
            const rect = event.currentTarget.getBoundingClientRect();
            if (!rect.width || !rect.height) {
                return;
            }
            this.mx = (event.clientX - rect.left) / rect.width - 0.5;
            this.my = (event.clientY - rect.top) / rect.height - 0.5;
        },

        onMouseLeave() {
            this.mx = 0;
            this.my = 0;
        },
    }));
});
