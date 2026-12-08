/**
 * Analyst role Alpine component: blueprint tabs, local rule strikethrough, row highlights, notes.
 */

export function registerAnalystRole(Alpine) {
    Alpine.data("analystBlueprint", () => ({
        activeTab: "wires",
        ruleFilter: "",
        crossedRules: {},
        selectedHeader: null,
        selectedLed: null,
        highlightedWords: {},
        notes: "",

        init() {
            const ht = Alpine.store("ht");
            const activeItem = ht.state?.sequence?.active_item;
            if (activeItem === "wires") {
                this.activeTab = "wires";
            } else if (activeItem === "otp") {
                this.activeTab = "otp";
            } else if (ht.state?.puzzles?.rescue) {
                this.activeTab = "rescue";
            } else if (ht.state?.puzzles?.quiz) {
                this.activeTab = "quiz";
            }
            this.$watch("$store.ht.state?.sequence?.active_item", (item) => {
                if (item === "wires") {
                    this.activeTab = "wires";
                } else if (item === "otp") {
                    this.activeTab = "otp";
                } else if (item && item.startsWith("quiz:")) {
                    this.activeTab = "quiz";
                }
            });
            this.$watch("$store.ht.state?.puzzles?.quiz?.current_round", () => {
                this.highlightedWords = {};
            });
            const code = ht.roomCode;
            try {
                this.notes = window.sessionStorage.getItem(`ht_notes_${code}`) || "";
            } catch (_err) {
                this.notes = "";
            }
            this.$watch("notes", (val) => {
                try {
                    window.sessionStorage.setItem(`ht_notes_${code}`, val);
                } catch (_err) {
                    // Ignore storage failures
                }
            });
        },

        get priv() {
            return Alpine.store("ht").state?.private || {};
        },

        get puzzles() {
            return Alpine.store("ht").state?.puzzles || {};
        },

        get rescue() {
            return this.puzzles.rescue || null;
        },

        get analystWords() {
            const qText = this.puzzles?.quiz?.question || "";
            return String(qText).split(/\s+/).filter(Boolean);
        },

        toggleHighlightWord(idx) {
            this.highlightedWords = {
                ...this.highlightedWords,
                [idx]: !this.highlightedWords[idx],
            };
        },

        get opsManual() {
            return Alpine.store("ht").state?.ops_manual || null;
        },

        get systems() {
            return Alpine.store("ht").state?.systems || null;
        },

        get lockoutRemainingMs() {
            const until = this.systems?.lockout_until_ms;
            if (!until || !this.systems?.locked) {
                return 0;
            }
            return Math.max(0, until - Alpine.store("ht").clockNowMs);
        },

        get isLocked() {
            return Boolean(this.systems?.locked && this.lockoutRemainingMs > 0);
        },

        toggleRule(idx) {
            this.crossedRules = {
                ...this.crossedRules,
                [idx]: !this.crossedRules[idx],
            };
        },

        ruleMatchesFilter(ruleText) {
            const q = this.ruleFilter.trim().toLowerCase();
            if (!q) {
                return true;
            }
            return String(ruleText || "").toLowerCase().includes(q);
        },

        toggleHeader(code) {
            this.selectedHeader = this.selectedHeader === code ? null : code;
        },

        toggleLed(led) {
            this.selectedLed = this.selectedLed === led ? null : led;
        },

        formatPattern(pattern) {
            if (!pattern) {
                return "";
            }
            return pattern.mode === "uniform"
                ? `Uniform +${pattern.shift} (mod 10)`
                : `Alternating +${pattern.shift} / -${pattern.shift} (mod 10)`;
        },

        formatTransform(mod) {
            if (mod === "none") {
                return "None (keep digits as-is)";
            }
            if (mod === "reverse") {
                return "Reverse all digits";
            }
            if (mod === "add1") {
                return "Add 1 to each digit (mod 10)";
            }
            return mod;
        },

        switchTabKey(direction) {
            const order = ["wires", "otp"];
            if (this.opsManual) {
                order.push("ops");
            }
            if (this.puzzles.quiz) {
                order.push("quiz");
            }
            order.push("notes");
            const idx = order.indexOf(this.activeTab);
            const next = (idx + direction + order.length) % order.length;
            this.activeTab = order[next];
        },
    }));
}

if (typeof window !== "undefined") {
    window.__htRoleRegisters = window.__htRoleRegisters || [];
    window.__htRoleRegisters.push(registerAnalystRole);
}
