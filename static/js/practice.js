/**
 * Dedicated 15-Second Solo Defusal Practice page (/practice/).
 * Lets one player experience Hacker -> Analyst -> Field Agent with one-step Back tracking.
 */

const PRACTICE_SEEDS = [
    {
        serial: "KT-4821",
        lastDigit: 1,
        isOdd: true,
        startsVowel: false,
        correctWire: 2,
        wireName: "Wire 2 (Blue)",
        reason: "KT-4821 ends in 1 (ODD), so Rule 1 applies: cut Wire 2 (Blue).",
    },
    {
        serial: "AX-3056",
        lastDigit: 6,
        isOdd: false,
        startsVowel: true,
        correctWire: 3,
        wireName: "Wire 3 (White)",
        reason: "AX-3056 ends in 6 (EVEN) and starts with a vowel (A), so Rule 2 applies: cut Wire 3 (White).",
    },
    {
        serial: "BR-7194",
        lastDigit: 4,
        isOdd: false,
        startsVowel: false,
        correctWire: 1,
        wireName: "Wire 1 (Red)",
        reason: "BR-7194 ends in 4 (EVEN) and starts with a consonant (B), so Rule 3 applies: cut Wire 1 (Red).",
    },
    {
        serial: "EM-9107",
        lastDigit: 7,
        isOdd: true,
        startsVowel: true,
        correctWire: 2,
        wireName: "Wire 2 (Blue)",
        reason: "EM-9107 ends in 7 (ODD), so Rule 1 takes priority: cut Wire 2 (Blue).",
    },
    {
        serial: "OM-6428",
        lastDigit: 8,
        isOdd: false,
        startsVowel: true,
        correctWire: 3,
        wireName: "Wire 3 (White)",
        reason: "OM-6428 ends in 8 (EVEN) and starts with a vowel (O), so Rule 2 applies: cut Wire 3 (White).",
    },
    {
        serial: "ZX-5282",
        lastDigit: 2,
        isOdd: false,
        startsVowel: false,
        correctWire: 1,
        wireName: "Wire 1 (Red)",
        reason: "ZX-5282 ends in 2 (EVEN) and starts with a consonant (Z), so Rule 3 applies: cut Wire 1 (Red).",
    },
];

document.addEventListener("alpine:init", () => {
    if (!window.Alpine) {
        return;
    }

    window.Alpine.data("soloPracticePage", () => ({
        tzDiagDone: false,
        tzSeedIdx: 0,
        tzSerial: PRACTICE_SEEDS[0].serial,
        tzLastDigit: PRACTICE_SEEDS[0].lastDigit,
        tzIsOdd: PRACTICE_SEEDS[0].isOdd,
        tzStartsVowel: PRACTICE_SEEDS[0].startsVowel,
        tzCorrectWire: PRACTICE_SEEDS[0].correctWire,
        tzWireName: PRACTICE_SEEDS[0].wireName,
        tzRuleReason: PRACTICE_SEEDS[0].reason,
        tzState: "run",
        tzTimer: 15,
        tzTimeTaken: 0,
        tzOutcome: "",
        tzMessage: "",
        backLabel: "Home",
        _tzInterval: null,
        _stepNav: null,
        _stepUnsub: null,
        _detachKeys: null,
        _readyHandler: null,
        _pageshowHandler: null,
        _onEscapeKey: null,

        init() {
            this._applySeed(0);
            this._bindStepNav();
            this._readyHandler = () => this._bindStepNav();
            window.addEventListener("ht:stepnav-ready", this._readyHandler);
            this._pageshowHandler = () => this._syncBackState();
            window.addEventListener("pageshow", this._pageshowHandler);
            this._onEscapeKey = (event) => {
                if (event.key === "Escape") {
                    event.preventDefault();
                    this.stepBack();
                }
            };
            window.addEventListener("keydown", this._onEscapeKey);
            this._startClock();
        },

        destroy() {
            this._stopClock();
            if (this._stepUnsub) this._stepUnsub();
            if (this._detachKeys) this._detachKeys();
            if (this._readyHandler) window.removeEventListener("ht:stepnav-ready", this._readyHandler);
            if (this._pageshowHandler) window.removeEventListener("pageshow", this._pageshowHandler);
            if (this._onEscapeKey) window.removeEventListener("keydown", this._onEscapeKey);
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
                this.backLabel = "Home";
                return;
            }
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

        get tzClockText() {
            return `00:${String(Math.max(0, this.tzTimer)).padStart(2, "0")}`;
        },

        _applySeed(idx) {
            const safeIdx = ((idx % PRACTICE_SEEDS.length) + PRACTICE_SEEDS.length) % PRACTICE_SEEDS.length;
            const seed = PRACTICE_SEEDS[safeIdx];
            this.tzSeedIdx = safeIdx;
            this.tzSerial = seed.serial;
            this.tzLastDigit = seed.lastDigit;
            this.tzIsOdd = seed.isOdd;
            this.tzStartsVowel = seed.startsVowel;
            this.tzCorrectWire = seed.correctWire;
            this.tzWireName = seed.wireName;
            this.tzRuleReason = seed.reason;
        },

        _stopClock() {
            if (this._tzInterval) {
                clearInterval(this._tzInterval);
                this._tzInterval = null;
            }
        },

        _startClock() {
            this._stopClock();
            this.tzState = "run";
            this.tzTimer = 15;
            this.tzTimeTaken = 0;
            this._tzInterval = setInterval(() => {
                if (this.tzState !== "run") {
                    return;
                }
                this.tzTimer -= 1;
                if (this.tzTimer <= 0) {
                    this.tzState = "done";
                    this.tzOutcome = "TIME'S UP";
                    this.tzMessage = `The 15-second timer ran out! ${this.tzRuleReason}`;
                    this._stopClock();
                }
            }, 1000);
        },

        _captureSnapshot() {
            return {
                tzSeedIdx: this.tzSeedIdx,
                tzDiagDone: this.tzDiagDone,
                tzState: this.tzState,
                tzTimer: Math.max(3, this.tzTimer),
                tzOutcome: this.tzOutcome,
                tzMessage: this.tzMessage,
            };
        },

        _restoreSnapshot(snap) {
            if (!snap) {
                return;
            }
            this._stopClock();
            this._applySeed(snap.tzSeedIdx || 0);
            this.tzDiagDone = Boolean(snap.tzDiagDone);
            this.tzOutcome = snap.tzOutcome || "";
            this.tzMessage = snap.tzMessage || "";
            if (snap.tzState === "done") {
                this.tzState = "done";
                this.tzTimer = snap.tzTimer || 0;
            } else {
                this.tzState = "run";
                this.tzTimer = Number.isFinite(snap.tzTimer) ? Math.max(3, snap.tzTimer) : 15;
                this._tzInterval = setInterval(() => {
                    if (this.tzState !== "run") {
                        return;
                    }
                    this.tzTimer -= 1;
                    if (this.tzTimer <= 0) {
                        this.tzState = "done";
                        this.tzOutcome = "TIME'S UP";
                        this.tzMessage = `The 15-second timer ran out! ${this.tzRuleReason}`;
                        this._stopClock();
                    }
                }, 1000);
            }
        },

        runExperimentDiag() {
            if (this.tzDiagDone) {
                return;
            }
            const prev = this._captureSnapshot();
            this.tzDiagDone = true;
            if (this._stepNav) {
                this._stepNav.push({
                    id: "practice-diag",
                    label: "Serial Locked",
                    dedupeKey: `practice-diag:${this.tzSeedIdx}`,
                    previousState: prev,
                    focusTarget: "#px-tz-diag-btn",
                    restore: (snap) => this._restoreSnapshot(snap),
                });
            }
        },

        pickExperimentWire(wireNum = 0) {
            if (this.tzState === "done") {
                return;
            }
            const prev = this._captureSnapshot();
            this._stopClock();
            this.tzTimeTaken = Math.max(1, 15 - this.tzTimer);
            this.tzState = "done";
            if (wireNum === this.tzCorrectWire) {
                this.tzOutcome = "DEFUSED ✓";
                this.tzMessage = `Defused in ${this.tzTimeTaken}s! ${this.tzRuleReason}`;
            } else {
                this.tzOutcome = "BOOM";
                this.tzMessage = `Wrong wire! ${this.tzRuleReason}`;
            }
            if (this._stepNav) {
                this._stepNav.push({
                    id: "practice-cut",
                    label: "Active Drill",
                    dedupeKey: `practice-cut:${this.tzSeedIdx}:${wireNum}`,
                    previousState: prev,
                    focusTarget: `#tz-wire-${wireNum || 1}`,
                    restore: (snap) => this._restoreSnapshot(snap),
                });
            }
        },

        playAnotherSeed() {
            const prev = this._captureSnapshot();
            let nextIdx = (this.tzSeedIdx + 1) % PRACTICE_SEEDS.length;
            if (PRACTICE_SEEDS.length > 1) {
                const candidate = Math.floor(Math.random() * PRACTICE_SEEDS.length);
                if (candidate !== this.tzSeedIdx) {
                    nextIdx = candidate;
                }
            }
            this._applySeed(nextIdx);
            this.tzDiagDone = false;
            this.tzOutcome = "";
            this.tzMessage = "";
            this._startClock();
            if (this._stepNav) {
                this._stepNav.push({
                    id: "practice-seed",
                    label: `Seed ${prev.tzSerial || PRACTICE_SEEDS[prev.tzSeedIdx].serial}`,
                    dedupeKey: `practice-seed:${prev.tzSeedIdx}->${nextIdx}`,
                    previousState: prev,
                    focusTarget: "#practice-seed-btn",
                    restore: (snap) => this._restoreSnapshot(snap),
                });
            }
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
    }));
});
