/**
 * Landing page Alpine component (/): HalfTruth 3D Command Table & scroll showcase,
 * solo wire experiment, 3D role carousel, one-step Back navigation, and room helpers.
 */

const ROOM_CODE_ALLOWED_RE = /[^ABCDEFGHJKMNPQRSTUVWXYZ23456789]/g;
const INTRO_SEEN_KEY = "halftruth_intro_seen";

const ROLE_CARDS = [
    { name: "Hacker", num: "01", c: "#3dff9a", bg: "#06140d", word: "TRUST", shape: "px-shape-hacker" },
    { name: "Analyst", num: "02", c: "#7fa6ee", bg: "#0b1a33", word: "NO", shape: "px-shape-analyst" },
    { name: "Field Agent", num: "03", c: "#ffb020", bg: "#1a1208", word: "SINGLE", shape: "px-shape-agent" },
    { name: "Coordinator", num: "04", c: "#00d4ff", bg: "#061a20", word: "SCREEN", shape: "px-shape-coordinator" },
];

const PANEL_TRANSFORMS = {
    0: { tf: "translateX(0px) translateZ(0px) rotateY(0deg)", op: 1, z: 10 },
    1: { tf: "translateX(430px) translateZ(-210px) rotateY(-40deg)", op: 0.65, z: 5 },
    "-1": { tf: "translateX(-430px) translateZ(-210px) rotateY(40deg)", op: 0.65, z: 5 },
    2: { tf: "translateX(0px) translateZ(-590px) scale(0.84)", op: 0.22, z: 1 },
};

const SECTION_LABELS = {
    "hero": "Hero",
    "role-hacker": "The Hacker",
    "role-analyst": "The Analyst",
    "role-agent": "The Field Agent",
    "role-coordinator": "The Coordinator",
    "role-inspection": "Role Inspection",
    "how-to-play": "How a Match Plays",
};

const EXPERIMENT_SEEDS = [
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

    window.Alpine.data("landingForm", (initialCode = "", hasFormFocus = false) => ({
        nickname: "",
        roomCode: "",
        seatOpen: false,
        seatSide: "",
        createMode: "3P",
        createDifficulty: "normal",
        missionType: "classic",
        missionSubject: "networking",
        missionRounds: 5,
        introOpen: true,
        glitchSplashOpen: false,
        glitchFading: false,
        revealedWord: true,
        introLines: [],
        _glitchTimer: null,
        _glitchRaf: null,
        activeAct: 0,
        _apt: 0,
        bombFade: 1,
        lensMode: 0,
        devSeconds: 599,
        tzOpen: false,
        tzDiagDone: false,
        tzSeedIdx: 0,
        tzSerial: "KT-4821",
        tzLastDigit: 1,
        tzIsOdd: true,
        tzStartsVowel: false,
        tzCorrectWire: 2,
        tzWireName: "Wire 2 (Blue)",
        tzRuleReason: "KT-4821 ends in 1 (ODD), so Rule 1 applies: cut Wire 2 (Blue).",
        tzState: "idle",
        tzTimer: 15,
        tzTimeTaken: 0,
        tzOutcome: "",
        tzMessage: "",
        idx: 0,
        seen: [0],
        mx: 0,
        my: 0,
        _devInterval: null,
        _tzInterval: null,
        _carouselInterval: null,
        _manualInspect: false,
        _introTimers: [],
        _stepNav: null,
        _stepUnsub: null,
        _detachKeys: null,
        _readyHandler: null,
        _pageshowHandler: null,
        _scrollHandler: null,
        _sectionTimer: null,
        _restoringScroll: false,
        _scrollSettleRaf: null,
        stepDepth: 0,
        backLabel: "",
        currentSection: "hero",
        hasSameOriginBack: false,

        get appStepHistory() {
            return this._stepNav ? this._stepNav.appStepHistory : [];
        },

        get canStepBack() {
            return Boolean(
                this.stepDepth > 0 ||
                    this.tzOpen ||
                    this.currentSection !== "hero" ||
                    this.hasSameOriginBack
            );
        },

        get canShowBack() {
            return Boolean(
                this.stepDepth > 0 ||
                    this.tzOpen ||
                    this.currentSection !== "hero" ||
                    this.hasSameOriginBack
            );
        },

        get backAriaLabel() {
            return this.backLabel ? `Go back one step to ${this.backLabel}` : "Go back one step";
        },

        _bindStepNav() {
            if (this._stepNav || !window.HalfTruthStepNav || !window.HalfTruthStepNav.controller) {
                this._syncStepState();
                return;
            }
            this._stepNav = window.HalfTruthStepNav.controller;
            this._stepUnsub = this._stepNav.subscribe(() => this._syncStepState());
            this._detachKeys = this._stepNav.attachKeyboardShortcuts(() => this.stepBack());
            this._syncStepState();
        },

        init() {
            this._bindStepNav();
            this._readyHandler = () => this._bindStepNav();
            window.addEventListener("ht:stepnav-ready", this._readyHandler);
            this._pageshowHandler = () => this._syncStepState();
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
                    this.missionSubject = String(rawMission.subject || "networking").slice(0, 40);
                    this.missionRounds = [3, 5, 7].includes(Number(rawMission.rounds)) ? Number(rawMission.rounds) : 5;
                } else {
                    this.missionType = "classic";
                }
            } catch (_err) {
                // Ignore storage errors
            }
            this.roomCode = this.sanitizeCode(initialCode || "");

            const navEntry = window.performance?.getEntriesByType?.("navigation")?.[0];
            const isReload = navEntry ? navEntry.type === "reload" : false;

            let introSeen = false;
            try {
                introSeen = window.sessionStorage.getItem(INTRO_SEEN_KEY) === "1";
            } catch (_err) {
                introSeen = false;
            }
            if (hasFormFocus || this.roomCode || (introSeen && !isReload)) {
                this.introOpen = false;
                this.glitchSplashOpen = false;
                this.revealedWord = true;
                this._syncSplashNav();
            } else {
                if (isReload) {
                    window.scrollTo(0, 0);
                }
                this._runIntroOnce();
            }

            this._devInterval = setInterval(() => {
                this.devSeconds = this.devSeconds <= 0 ? 599 : this.devSeconds - 1;
            }, 1000);
            this._carouselInterval = setInterval(() => {
                if (!this._manualInspect) {
                    this.next({ trackHistory: false });
                }
            }, 4000);
            this._scrollHandler = () => this.onScroll();
            window.addEventListener("scroll", this._scrollHandler, { passive: true });
            this._onEscapeKey = (event) => {
                if (event.key !== "Escape") {
                    return;
                }
                if (this.tzOpen) {
                    event.preventDefault();
                    this.stepBack();
                } else if (this.glitchSplashOpen) {
                    event.preventDefault();
                    this.dismissGlitchSplash();
                } else if (this.introOpen) {
                    event.preventDefault();
                    this.skipIntro();
                }
            };
            window.addEventListener("keydown", this._onEscapeKey);
            this.$nextTick(() => {
                this.onScroll();
                this.setupScrollReveal();
                this.initThreeBomb();
            });
        },

        setupScrollReveal() {
            const targets = document.querySelectorAll(
                ".px-act:not(:first-of-type) .px-actin, #tz, .px-stage, .px-bar2, .px-steps > div"
            );
            if (!targets.length || !window.IntersectionObserver) {
                return;
            }
            const io = new IntersectionObserver(
                (entries) => {
                    entries.forEach((entry) => {
                        entry.target.classList.toggle("px-in", entry.isIntersecting);
                    });
                },
                { threshold: 0.12 }
            );
            targets.forEach((el) => {
                el.classList.add("px-rv");
                io.observe(el);
            });
        },

        _markIntroSeen() {
            try {
                window.sessionStorage.setItem(INTRO_SEEN_KEY, "1");
            } catch (_err) {
                // Ignore storage errors
            }
        },

        _syncSplashNav() {
            const splashActive = Boolean(this.introOpen || this.glitchSplashOpen);
            document.body.classList.toggle("ht-intro-active", splashActive);
            const nav = document.getElementById("px-landing-nav");
            if (nav) {
                nav.classList.toggle("ht-nav-splash-hidden", splashActive);
            }
        },

        _runIntroOnce() {
            this.introOpen = true;
            this.revealedWord = false;
            this._syncSplashNav();
            const lines = [
                "> INCOMING TRANSMISSION…",
                "> A bomb is armed. One shared clock is running.",
                "> Across 3–4 operators, everyone sees a different screen.",
                "> Hacker, Analyst, Field Agent, Coordinator — zero screen sharing.",
                "> Talk to survive.",
            ];
            lines.forEach((line, i) => {
                const t = setTimeout(() => {
                    if (this.introOpen) {
                        this.introLines = [...this.introLines, line];
                    }
                }, 700 * (i + 1));
                this._introTimers.push(t);
            });
            const doneT = setTimeout(() => this.skipIntro(), 4600);
            this._introTimers.push(doneT);
        },

        skipIntro() {
            this._markIntroSeen();
            const wasOpen = this.introOpen;
            if (wasOpen) {
                this.glitchFading = false;
                this.glitchSplashOpen = true;
            }
            this.introOpen = false;
            this._syncSplashNav();
            for (const t of this._introTimers) {
                clearTimeout(t);
            }
            this._introTimers = [];
            if (wasOpen) {
                this.$nextTick(() => this.startGlitchCanvas());
                if (this._glitchTimer) {
                    clearTimeout(this._glitchTimer);
                }
                this._glitchTimer = setTimeout(() => this.dismissGlitchSplash(), 2600);
            } else {
                this.revealedWord = true;
            }
        },

        startGlitchCanvas() {
            const cv = document.getElementById("px-glitch-canvas");
            if (!cv) {
                return;
            }
            const ctx = cv.getContext("2d", { alpha: false });
            const dpr = Math.min(window.devicePixelRatio || 1, 1.5);
            const W = window.innerWidth;
            const H = window.innerHeight;
            cv.width = Math.floor(W * dpr);
            cv.height = Math.floor(H * dpr);
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
            ctx.imageSmoothingEnabled = false;

            const reduced =
                window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
            const fontSize = Math.max(42, Math.min(112, Math.floor(W * 0.105)));
            const boxW = Math.min(W, Math.ceil(fontSize * 6.8));
            const boxH = Math.ceil(fontSize * 1.55);
            const boxX = Math.floor((W - boxW) / 2);
            const boxY = Math.floor((H - boxH) / 2);

            // Pre-render static purple grid background ONCE for 60fps smoothness
            const bgCanvas = document.createElement("canvas");
            bgCanvas.width = W;
            bgCanvas.height = H;
            const bctx = bgCanvas.getContext("2d", { alpha: false });
            bctx.fillStyle = "#090412";
            bctx.fillRect(0, 0, W, H);
            const rad = bctx.createRadialGradient(W / 2, H / 2, 20, W / 2, H / 2, Math.max(W, H) * 0.55);
            rad.addColorStop(0, "rgba(139, 92, 246, 0.14)");
            rad.addColorStop(1, "rgba(9, 4, 18, 0)");
            bctx.fillStyle = rad;
            bctx.fillRect(0, 0, W, H);

            const cell = 48;
            bctx.strokeStyle = "rgba(168, 85, 247, 0.13)";
            bctx.lineWidth = 1;
            bctx.beginPath();
            for (let x = 0; x <= W; x += cell) {
                bctx.moveTo(x + 0.5, 0);
                bctx.lineTo(x + 0.5, H);
            }
            for (let y = 0; y <= H; y += cell) {
                bctx.moveTo(0, y + 0.5);
                bctx.lineTo(W, y + 0.5);
            }
            bctx.stroke();

            bctx.strokeStyle = "rgba(168, 85, 247, 0.22)";
            for (let gx = 0; gx < W; gx += cell) {
                for (let gy = 0; gy < H; gy += cell) {
                    if (((gx * 7 + gy * 13) % 100) < 8) {
                        bctx.fillStyle = "rgba(139, 92, 246, 0.065)";
                        bctx.fillRect(gx, gy, cell, cell);
                        bctx.beginPath();
                        for (let s = 6; s < cell * 2; s += 6) {
                            bctx.moveTo(gx + Math.max(0, s - cell), gy + Math.min(cell, s));
                            bctx.lineTo(gx + Math.min(cell, s), gy + Math.max(0, s - cell));
                        }
                        bctx.stroke();
                        bctx.fillStyle = "rgba(216, 180, 254, 0.35)";
                        bctx.font = "11px monospace";
                        bctx.fillText("×", gx - 3, gy + 4);
                    }
                }
            }

            const makeLayer = (fill) => {
                const oc = document.createElement("canvas");
                oc.width = boxW;
                oc.height = boxH;
                const octx = oc.getContext("2d");
                octx.fillStyle = fill;
                octx.font = `900 ${fontSize}px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace`;
                octx.textAlign = "center";
                octx.textBaseline = "middle";
                octx.fillText("HALFTRUTH", boxW / 2, boxH / 2);
                return oc;
            };
            const layerW = makeLayer("#f8fafc");
            const layerC = makeLayer("#00f0ff");
            const layerM = makeLayer("#ff2a85");

            const numSlices = 8;
            const sliceH = Math.ceil(boxH / numSlices);
            const curDx = new Float32Array(numSlices);
            const tgtDx = new Float32Array(numSlices);
            const curSep = new Float32Array(numSlices);
            const tgtSep = new Float32Array(numSlices);
            let lastPulse = 0;

            const renderFrame = (nowTs) => {
                if (!this.glitchSplashOpen || !document.body.contains(cv)) {
                    return;
                }
                if (!reduced && nowTs - lastPulse > 140) {
                    lastPulse = nowTs;
                    for (let i = 0; i < numSlices; i++) {
                        const burst = Math.random() < 0.32;
                        tgtDx[i] = burst ? (Math.random() - 0.5) * 20 : 0;
                        tgtSep[i] = burst ? 4 + Math.random() * 8 : 2.5;
                    }
                }

                // Blit cached grid in 1 draw call
                ctx.drawImage(bgCanvas, 0, 0, W, H);

                ctx.globalCompositeOperation = "screen";
                for (let i = 0; i < numSlices; i++) {
                    curDx[i] += (tgtDx[i] - curDx[i]) * 0.35;
                    curSep[i] += (tgtSep[i] - curSep[i]) * 0.35;
                    const sy = i * sliceH;
                    const sh = Math.min(sliceH, boxH - sy);
                    if (sh <= 0) {
                        continue;
                    }
                    const dx = reduced ? 0 : curDx[i];
                    const sep = reduced ? 2 : curSep[i];
                    ctx.drawImage(layerC, 0, sy, boxW, sh, boxX + dx - sep, boxY + sy, boxW, sh);
                    ctx.drawImage(layerM, 0, sy, boxW, sh, boxX + dx + sep, boxY + sy, boxW, sh);
                    ctx.drawImage(layerW, 0, sy, boxW, sh, boxX + dx, boxY + sy, boxW, sh);
                }
                ctx.globalCompositeOperation = "source-over";

                this._glitchRaf = requestAnimationFrame(renderFrame);
            };
            this._glitchRaf = requestAnimationFrame(renderFrame);
        },

        dismissGlitchSplash() {
            if (this._glitchTimer) {
                clearTimeout(this._glitchTimer);
                this._glitchTimer = null;
            }
            if (!this.glitchSplashOpen || this.glitchFading) {
                return;
            }
            this.glitchFading = true;
            setTimeout(() => {
                if (this._glitchRaf) {
                    cancelAnimationFrame(this._glitchRaf);
                    this._glitchRaf = null;
                }
                this.glitchSplashOpen = false;
                this.glitchFading = false;
                this.revealedWord = true;
                this._syncSplashNav();
            }, 550);
        },

        _waitForScrollSettle(callback) {
            if (this._scrollSettleRaf) {
                cancelAnimationFrame(this._scrollSettleRaf);
                this._scrollSettleRaf = null;
            }
            let lastY = window.scrollY;
            let sameFrames = 0;
            const started = performance.now();
            const tick = () => {
                const nowY = window.scrollY;
                if (Math.abs(nowY - lastY) < 1) {
                    sameFrames += 1;
                } else {
                    sameFrames = 0;
                }
                lastY = nowY;
                if (sameFrames >= 4 || performance.now() - started > 1200) {
                    this._scrollSettleRaf = null;
                    callback();
                    return;
                }
                this._scrollSettleRaf = requestAnimationFrame(tick);
            };
            this._scrollSettleRaf = requestAnimationFrame(tick);
        },

        onScroll() {
            const acts = Array.from(document.querySelectorAll("[data-px-act]"));
            if (acts.length < 5) {
                return;
            }
            const mid = window.scrollY + window.innerHeight * 0.5;
            const centers = acts.map((el) => {
                const r = el.getBoundingClientRect();
                return r.top + window.scrollY + r.height * 0.5;
            });
            let current = 0;
            for (let k = 0; k < 4; k++) {
                if (mid >= centers[k + 1]) {
                    current = k + 1;
                }
            }
            this.activeAct = current;
            if (mid <= centers[0]) {
                this._apt = 0;
            } else if (mid >= centers[4]) {
                this._apt = 4;
            } else {
                const span = Math.max(1, centers[current + 1] - centers[current]);
                this._apt = Math.max(0, Math.min(4, current + (mid - centers[current]) / span));
            }
            const lastBottom = acts[4].getBoundingClientRect().bottom + window.scrollY;
            const dist = lastBottom - window.scrollY - window.innerHeight * 0.15;
            this.bombFade = Math.max(0, Math.min(1, dist / (window.innerHeight * 0.6)));

            const stage = document.querySelector(".px-stage");
            if (stage && !this._manualInspect) {
                const rect = stage.getBoundingClientRect();
                const vh = window.innerHeight;
                if (rect.top < vh * 0.85 && rect.bottom > vh * 0.15) {
                    const progress = Math.max(0, Math.min(0.999, (vh * 0.85 - rect.top) / (vh * 0.7 + rect.height)));
                    const targetIdx = Math.floor(progress * 4);
                    if (targetIdx !== this._lastScrollIdx) {
                        this._lastScrollIdx = targetIdx;
                        this.go(targetIdx, { trackHistory: false });
                    }
                }
            }
            this._scheduleSectionStepCheck();
        },

        _syncStepState() {
            if (!this._stepNav) {
                this.stepDepth = 0;
                this.backLabel = "";
                this.hasSameOriginBack = false;
                return;
            }
            this.stepDepth = this._stepNav.depth;
            this.hasSameOriginBack = this._stepNav.hasSameOriginHistory();
            const top = this._stepNav.peek();
            if (top) {
                this.backLabel = top.label;
            } else if (this.currentSection !== "hero") {
                this.backLabel = "Hero";
            } else if (this.hasSameOriginBack) {
                this.backLabel = "Previous page";
            } else {
                this.backLabel = "";
            }
        },

        _detectVisibleSection() {
            if (this.tzOpen) {
                return "tz";
            }
            const mid = window.scrollY + window.innerHeight * 0.45;
            const howEl = document.getElementById("how-to-play");
            if (howEl && mid >= howEl.getBoundingClientRect().top + window.scrollY) {
                return "how-to-play";
            }
            const inspectEl = document.getElementById("role-inspection");
            if (inspectEl && mid >= inspectEl.getBoundingClientRect().top + window.scrollY) {
                return "role-inspection";
            }
            const secNames = ["hero", "role-hacker", "role-analyst", "role-agent", "role-coordinator"];
            return secNames[Math.max(0, Math.min(4, this.activeAct))] || "hero";
        },

        _scheduleSectionStepCheck() {
            if (this._restoringScroll || (this._stepNav && this._stepNav.isRestoring())) {
                return;
            }
            if (this._sectionTimer) {
                clearTimeout(this._sectionTimer);
            }
            this._sectionTimer = setTimeout(() => {
                if (this._restoringScroll || (this._stepNav && this._stepNav.isRestoring())) {
                    this._syncStepState();
                    return;
                }
                const nextSec = this._detectVisibleSection();
                const prevSec = this.currentSection;
                if (!nextSec || nextSec === prevSec || nextSec === "tz") {
                    this._syncStepState();
                    return;
                }
                if (this._stepNav) {
                    const trimmed = this._stepNav.popIf(
                        (top) => top && top.id === "section" && top.previousState && top.previousState.sectionId === nextSec
                    );
                    if (!trimmed) {
                        this._stepNav.push({
                            id: "section",
                            label: SECTION_LABELS[prevSec] || "Previous section",
                            dedupeKey: `section:${prevSec}->${nextSec}`,
                            previousState: { sectionId: prevSec },
                            hash: nextSec === "hero" ? "" : `#${nextSec}`,
                            previousHash: prevSec === "hero" ? "" : `#${prevSec}`,
                            focusTarget: `#${prevSec}`,
                            restore: (prev) => this._scrollToSection(prev && prev.sectionId ? prev.sectionId : "hero"),
                        });
                    }
                }
                this.currentSection = nextSec;
                this._syncStepState();
            }, 160);
        },

        _scrollToSection(sectionId) {
            if (this._sectionTimer) {
                clearTimeout(this._sectionTimer);
                this._sectionTimer = null;
            }
            const targetId = sectionId || "hero";
            this._restoringScroll = true;
            this.currentSection = targetId;
            if (targetId === "hero") {
                window.scrollTo({ top: 0, behavior: "smooth" });
            } else {
                const el = document.getElementById(targetId);
                if (el) {
                    el.scrollIntoView({ behavior: "smooth", block: "start" });
                }
            }
            this._waitForScrollSettle(() => {
                this._restoringScroll = false;
                this.currentSection = this._detectVisibleSection();
                this._syncStepState();
            });
        },

        stepBack() {
            if (this._sectionTimer) {
                clearTimeout(this._sectionTimer);
                this._sectionTimer = null;
            }
            if (!this._stepNav) {
                if (this.tzOpen) {
                    this.closeExperiment();
                } else {
                    this._scrollToSection("hero");
                }
                return;
            }
            this._stepNav.back({
                fallback: () => {
                    if (this.tzOpen) {
                        this.closeExperiment();
                        return;
                    }
                    if (this.currentSection !== "hero") {
                        this._scrollToSection("hero");
                        return;
                    }
                    this._scrollToSection("how-to-play");
                },
            });
            this._syncStepState();
        },

        showOrbToast(msg) {
            let wrap = document.getElementById("px-orb-toast");
            if (!wrap) {
                wrap = document.createElement("div");
                wrap.id = "px-orb-toast";
                wrap.className = "px-orb-toast";
                document.body.appendChild(wrap);
            }
            const item = document.createElement("div");
            item.textContent = msg;
            wrap.appendChild(item);
            setTimeout(() => item.remove(), 2600);
        },

        initThreeBomb() {
            const el = document.getElementById("px-gl-stage");
            if (!el || el.dataset.glInit || !window.THREE) {
                return;
            }
            el.dataset.glInit = "1";
            const T = window.THREE;
            let W = window.innerWidth;
            let H = window.innerHeight;
            const r = new T.WebGLRenderer({ antialias: true, alpha: true });
            r.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.5));
            r.setSize(W, H);
            r.toneMapping = T.ACESFilmicToneMapping;
            r.toneMappingExposure = 1.1;
            r.outputEncoding = T.sRGBEncoding;
            el.appendChild(r.domElement);

            const sc = new T.Scene();
            sc.fog = new T.FogExp2(0x07070b, 0.032);
            const cam = new T.PerspectiveCamera(40, W / H, 0.1, 100);
            cam.position.set(0, 0, 10.8);

            // Studio Noir Lighting (from reference 3D model)
            sc.add(new T.AmbientLight(0xb8c4e0, 0.55));
            const keySpot = new T.SpotLight(0xfff6e8, 2.2, 24, Math.PI / 3.4, 0.55, 1.2);
            keySpot.position.set(0, 8.2, 0.5);
            sc.add(keySpot);
            const rimLight = new T.DirectionalLight(0x5c9dff, 0.45);
            rimLight.position.set(-5, 4, -5);
            sc.add(rimLight);

            const world = new T.Group();
            sc.add(world);
            // Offset y by -1.05 so the table (y=0.98) & core (y=1.66) sit centered in the camera
            const modelRoot = new T.Group();
            modelRoot.position.y = -1.05;
            world.add(modelRoot);

            // 1. Matte Obsidian Floor & Subtle Polar Tactical Rings
            const floor = new T.Mesh(
                new T.CircleGeometry(14, 48),
                new T.MeshStandardMaterial({ color: 0x0b0b12, roughness: 0.85, metalness: 0.2 })
            );
            floor.rotation.x = -Math.PI / 2;
            modelRoot.add(floor);

            const floorGrid = new T.PolarGridHelper(6.8, 12, 6, 48, 0x262638, 0x161622);
            floorGrid.position.y = 0.01;
            modelRoot.add(floorGrid);

            // 2. Octagonal Tactical Co-Op Table
            const tableMat = new T.MeshStandardMaterial({ color: 0x13131e, roughness: 0.42, metalness: 0.55 });
            const trimMat = new T.MeshStandardMaterial({ color: 0x2a2a3d, roughness: 0.35, metalness: 0.8 });
            const postMat = new T.MeshStandardMaterial({ color: 0x52526b, roughness: 0.3, metalness: 0.85 });

            const tableTop = new T.Mesh(new T.CylinderGeometry(2.95, 2.88, 0.14, 8), tableMat);
            tableTop.position.y = 0.98;
            tableTop.rotation.y = Math.PI / 8;
            modelRoot.add(tableTop);

            const tableTrim = new T.Mesh(new T.TorusGeometry(2.92, 0.028, 10, 8), trimMat);
            tableTrim.rotation.x = Math.PI / 2;
            tableTrim.rotation.z = Math.PI / 8;
            tableTrim.position.y = 1.05;
            modelRoot.add(tableTrim);

            const pedestal = new T.Mesh(new T.CylinderGeometry(0.72, 1.05, 0.92, 8), tableMat);
            pedestal.position.y = 0.46;
            pedestal.rotation.y = Math.PI / 8;
            modelRoot.add(pedestal);

            // 3. Central Levitating Split-Prism Bomb Core + Dual Gyroscopic Rings
            const coreBase = new T.Mesh(new T.CylinderGeometry(0.55, 0.65, 0.12, 16), trimMat);
            coreBase.position.y = 1.1;
            modelRoot.add(coreBase);

            const coreLight = new T.PointLight(0xff3b5c, 2.2, 5.5);
            coreLight.position.set(0, 1.68, 0);
            modelRoot.add(coreLight);

            const core = new T.Mesh(
                new T.OctahedronGeometry(0.32, 0),
                new T.MeshStandardMaterial({
                    color: 0xff3b5c,
                    emissive: 0xff3b5c,
                    emissiveIntensity: 0.85,
                    roughness: 0.18,
                    metalness: 0.65,
                    flatShading: true,
                })
            );
            core.position.y = 1.66;
            modelRoot.add(core);

            const ring1 = new T.Mesh(
                new T.TorusGeometry(0.52, 0.016, 10, 40),
                new T.MeshBasicMaterial({ color: 0xff3b5c, transparent: true, opacity: 0.8 })
            );
            ring1.position.y = 1.66;
            modelRoot.add(ring1);

            const ring2 = new T.Mesh(
                new T.TorusGeometry(0.64, 0.012, 10, 40),
                new T.MeshBasicMaterial({ color: 0x00e5ff, transparent: true, opacity: 0.55 })
            );
            ring2.position.y = 1.66;
            modelRoot.add(ring2);

            // 4. Smoked-Glass Privacy Dividers between all 4 seats
            const glassMat = new T.MeshStandardMaterial({
                color: 0x1a1e2e,
                roughness: 0.12,
                metalness: 0.3,
                transparent: true,
                opacity: 0.34,
                side: T.DoubleSide,
            });
            for (let i = 0; i < 4; i++) {
                const divG = new T.Group();
                divG.rotation.y = Math.PI / 4 + (i * Math.PI) / 2;
                const pane = new T.Mesh(new T.BoxGeometry(0.03, 0.86, 1.92), glassMat);
                pane.position.set(0, 1.49, 1.82);
                const post = new T.Mesh(new T.CylinderGeometry(0.025, 0.025, 0.9, 10), postMat);
                post.position.set(0, 1.49, 2.78);
                divG.add(pane, post);
                modelRoot.add(divG);
            }

            // Live CanvasTexture generator for each role's station screens
            const makeScreenTexture = (roleKey) => {
                const cv = document.createElement("canvas");
                cv.width = 256;
                cv.height = 160;
                const ctx = cv.getContext("2d");
                ctx.fillStyle = "#06090F";
                ctx.fillRect(0, 0, 256, 160);

                if (roleKey === "hacker") {
                    ctx.fillStyle = "#071B12";
                    ctx.fillRect(6, 6, 244, 148);
                    ctx.strokeStyle = "#2AF598";
                    ctx.lineWidth = 2;
                    ctx.strokeRect(6, 6, 244, 148);
                    ctx.fillStyle = "#2AF598";
                    ctx.font = "bold 14px monospace";
                    ctx.fillText("NODE://HALFTRUTH", 16, 28);
                    ctx.font = "12px monospace";
                    ctx.fillStyle = "#86F7C5";
                    ctx.fillText("> diag --bus 0x4F", 16, 54);
                    ctx.fillText("SERIAL: KT-4821", 16, 76);
                    ctx.fillText("> scan --ch 7", 16, 102);
                    ctx.fillStyle = "#FFFFFF";
                    ctx.font = "bold 16px monospace";
                    ctx.fillText("OTP: 481702", 16, 128);
                } else if (roleKey === "analyst") {
                    ctx.fillStyle = "#0A1630";
                    ctx.fillRect(6, 6, 244, 148);
                    ctx.strokeStyle = "rgba(92,157,255,0.28)";
                    for (let x = 20; x < 250; x += 22) {
                        ctx.beginPath();
                        ctx.moveTo(x, 6);
                        ctx.lineTo(x, 154);
                        ctx.stroke();
                    }
                    for (let y = 20; y < 150; y += 22) {
                        ctx.beginPath();
                        ctx.moveTo(6, y);
                        ctx.lineTo(250, y);
                        ctx.stroke();
                    }
                    ctx.strokeStyle = "#5C9DFF";
                    ctx.lineWidth = 2;
                    ctx.strokeRect(6, 6, 244, 148);
                    ctx.fillStyle = "#DCE9FF";
                    ctx.font = "bold 14px monospace";
                    ctx.fillText("WIRE BLUEPRINT", 16, 30);
                    ctx.fillStyle = "#5C9DFF";
                    ctx.font = "12px monospace";
                    ctx.fillText("1. A-M + 2 WHITE", 16, 60);
                    ctx.fillStyle = "#2AF598";
                    ctx.font = "bold 14px monospace";
                    ctx.fillText("-> CUT LAST WHITE", 16, 86);
                    ctx.strokeStyle = "#FFB830";
                    ctx.lineWidth = 3;
                    ctx.beginPath();
                    ctx.moveTo(20, 118);
                    ctx.bezierCurveTo(90, 100, 160, 136, 234, 118);
                    ctx.stroke();
                } else if (roleKey === "agent") {
                    ctx.fillStyle = "#140B0A";
                    ctx.fillRect(6, 6, 244, 148);
                    ctx.strokeStyle = "#FFB830";
                    ctx.lineWidth = 2;
                    ctx.strokeRect(6, 6, 244, 148);
                    ctx.fillStyle = "#FF3B5C";
                    ctx.font = "bold 42px monospace";
                    ctx.fillText("04:18", 56, 76);
                    ctx.fillStyle = "#FFB830";
                    ctx.font = "bold 13px monospace";
                    ctx.fillText("ARMED · 5 WIRES · OTP", 34, 118);
                } else {
                    ctx.fillStyle = "#071A22";
                    ctx.fillRect(6, 6, 244, 148);
                    ctx.strokeStyle = "#00E5FF";
                    ctx.lineWidth = 2;
                    ctx.strokeRect(6, 6, 244, 148);
                    ctx.fillStyle = "#00E5FF";
                    ctx.font = "bold 14px monospace";
                    ctx.fillText("REACTOR 100 MW", 16, 28);
                    [
                        [35, "#2AF598"],
                        [30, "#5C9DFF"],
                        [35, "#FFB830"],
                    ].forEach(([val, col], bi) => {
                        ctx.fillStyle = col;
                        ctx.fillRect(22 + bi * 46, 132 - val * 2, 28, val * 2);
                    });
                    ctx.fillStyle = "#FF3B5C";
                    ctx.font = "bold 24px monospace";
                    ctx.fillText("46°C", 172, 92);
                }
                const tex = new T.CanvasTexture(cv);
                tex.needsUpdate = true;
                return tex;
            };

            // Articulated Human Player builder (from reference 3D model)
            const buildHumanPlayer = (seat) => {
                const skinMat = new T.MeshStandardMaterial({ color: seat.skin, roughness: 0.58, metalness: 0.04 });
                const hairMat = new T.MeshStandardMaterial({ color: seat.hair, roughness: 0.78 });
                const jacketMat = new T.MeshStandardMaterial({ color: seat.jacket, roughness: 0.68, metalness: 0.08 });
                const shirtMat = new T.MeshStandardMaterial({ color: seat.shirt, roughness: 0.72 });
                const pantsMat = new T.MeshStandardMaterial({ color: 0x1a1d28, roughness: 0.82 });
                const shoeMat = new T.MeshStandardMaterial({ color: 0x262834, roughness: 0.65 });
                const soleMat = new T.MeshStandardMaterial({ color: 0xece8e0, roughness: 0.5 });
                const glowMat = new T.MeshStandardMaterial({
                    color: seat.col,
                    emissive: seat.col,
                    emissiveIntensity: 1.05,
                });

                const root = new T.Group();
                const pelvis = new T.Mesh(new T.BoxGeometry(0.42, 0.16, 0.34), pantsMat);
                pelvis.position.set(0, 0.84, 3.55);
                root.add(pelvis);

                [-0.13, 0.13].forEach((lx) => {
                    const thigh = new T.Mesh(new T.CylinderGeometry(0.085, 0.075, 0.5, 12), pantsMat);
                    thigh.rotation.x = Math.PI / 2 - 0.08;
                    thigh.position.set(lx, 0.84, 3.26);
                    const knee = new T.Mesh(new T.SphereGeometry(0.078, 12, 12), pantsMat);
                    knee.position.set(lx, 0.82, 3.01);
                    const calf = new T.Mesh(new T.CylinderGeometry(0.07, 0.056, 0.64, 12), pantsMat);
                    calf.position.set(lx, 0.48, 2.98);
                    calf.rotation.x = -0.06;
                    const shoe = new T.Mesh(new T.BoxGeometry(0.12, 0.09, 0.25), shoeMat);
                    shoe.position.set(lx, 0.09, 2.89);
                    const sole = new T.Mesh(new T.BoxGeometry(0.125, 0.03, 0.26), soleMat);
                    sole.position.set(lx, 0.035, 2.89);
                    const shoeAccent = new T.Mesh(new T.BoxGeometry(0.126, 0.02, 0.1), glowMat);
                    shoeAccent.position.set(lx, 0.095, 2.89);
                    root.add(thigh, knee, calf, shoe, sole, shoeAccent);
                });

                const upperBody = new T.Group();
                upperBody.position.set(0, 0.9, 3.54);
                root.add(upperBody);

                const torso = new T.Mesh(new T.CylinderGeometry(0.22, 0.19, 0.56, 16), jacketMat);
                torso.scale.set(1.12, 1, 0.78);
                torso.position.set(0, 0.28, 0);
                const chestPanel = new T.Mesh(new T.BoxGeometry(0.15, 0.44, 0.04), shirtMat);
                chestPanel.position.set(0, 0.3, -0.16);
                const hood = new T.Mesh(
                    new T.TorusGeometry(0.17, 0.055, 10, 20, Math.PI * 1.25),
                    jacketMat
                );
                hood.rotation.x = Math.PI / 2 + 0.35;
                hood.rotation.z = -Math.PI * 0.12;
                hood.position.set(0, 0.54, 0.05);
                const lanyard = new T.Mesh(new T.TorusGeometry(0.15, 0.015, 8, 20), glowMat);
                lanyard.rotation.x = Math.PI / 2 + 0.22;
                lanyard.position.set(0, 0.53, -0.02);
                upperBody.add(torso, chestPanel, hood, lanyard);

                const headGroup = new T.Group();
                headGroup.position.set(0, 0.58, -0.02);
                upperBody.add(headGroup);

                const neck = new T.Mesh(new T.CylinderGeometry(0.068, 0.078, 0.12, 12), skinMat);
                neck.position.set(0, 0.04, 0);
                headGroup.add(neck);

                const skull = new T.Mesh(new T.SphereGeometry(0.175, 22, 22), skinMat);
                skull.scale.set(0.92, 1.07, 0.97);
                skull.position.set(0, 0.21, -0.01);
                headGroup.add(skull);

                const nose = new T.Mesh(new T.ConeGeometry(0.022, 0.055, 8), skinMat);
                nose.rotation.x = -Math.PI / 2;
                nose.position.set(0, 0.195, -0.178);
                headGroup.add(nose);

                const eyeWhiteMat = new T.MeshBasicMaterial({ color: 0xf5f5f5 });
                const pupilMat = new T.MeshBasicMaterial({ color: 0x14161d });
                [-0.058, 0.058].forEach((ex) => {
                    const eyeW = new T.Mesh(new T.SphereGeometry(0.022, 10, 10), eyeWhiteMat);
                    eyeW.scale.set(1.1, 0.78, 0.55);
                    eyeW.position.set(ex, 0.225, -0.158);
                    const pupil = new T.Mesh(new T.SphereGeometry(0.012, 8, 8), pupilMat);
                    pupil.position.set(ex, 0.225, -0.17);
                    const brow = new T.Mesh(new T.BoxGeometry(0.048, 0.012, 0.014), hairMat);
                    brow.position.set(ex, 0.258, -0.16);
                    headGroup.add(eyeW, pupil, brow);
                });

                const mouth = new T.Mesh(
                    new T.SphereGeometry(0.022, 10, 10),
                    new T.MeshBasicMaterial({ color: 0x6b3038 })
                );
                mouth.scale.set(1.4, 0.32, 0.45);
                mouth.position.set(0, 0.135, -0.162);
                headGroup.add(mouth);

                [-0.162, 0.162].forEach((ex) => {
                    const ear = new T.Mesh(new T.SphereGeometry(0.036, 10, 10), skinMat);
                    ear.scale.set(0.45, 1.1, 0.75);
                    ear.position.set(ex, 0.205, -0.01);
                    headGroup.add(ear);
                });

                const hairCap = new T.Mesh(
                    new T.SphereGeometry(0.184, 18, 16, 0, Math.PI * 2, 0, Math.PI * 0.58),
                    hairMat
                );
                hairCap.scale.set(0.95, 1.05, 1.02);
                hairCap.position.set(0, 0.225, 0.005);
                headGroup.add(hairCap);

                if (seat.key === "hacker") {
                    const bangs = new T.Mesh(new T.BoxGeometry(0.24, 0.065, 0.08), hairMat);
                    bangs.position.set(0, 0.31, -0.12);
                    bangs.rotation.x = 0.22;
                    const frameMat = new T.MeshStandardMaterial({ color: 0x181822, metalness: 0.7, roughness: 0.3 });
                    const lensMat = new T.MeshBasicMaterial({ color: 0x2af598, transparent: true, opacity: 0.26 });
                    [-0.06, 0.06].forEach((gx) => {
                        const lens = new T.Mesh(new T.BoxGeometry(0.088, 0.052, 0.01), lensMat);
                        lens.position.set(gx, 0.224, -0.182);
                        const rim = new T.Mesh(new T.BoxGeometry(0.095, 0.058, 0.008), frameMat);
                        rim.position.set(gx, 0.224, -0.184);
                        headGroup.add(rim, lens);
                    });
                    const bridge = new T.Mesh(new T.BoxGeometry(0.036, 0.01, 0.01), frameMat);
                    bridge.position.set(0, 0.23, -0.183);
                    headGroup.add(bangs, bridge);
                } else if (seat.key === "analyst") {
                    const bun = new T.Mesh(new T.SphereGeometry(0.09, 14, 14), hairMat);
                    bun.position.set(0, 0.34, 0.16);
                    const tie = new T.Mesh(new T.TorusGeometry(0.068, 0.014, 8, 16), glowMat);
                    tie.position.set(0, 0.33, 0.13);
                    headGroup.add(bun, tie);
                } else if (seat.key === "agent") {
                    const capMat = new T.MeshStandardMaterial({ color: 0x221e1a, roughness: 0.7 });
                    const dome = new T.Mesh(
                        new T.SphereGeometry(0.188, 16, 12, 0, Math.PI * 2, 0, Math.PI * 0.5),
                        capMat
                    );
                    dome.position.set(0, 0.24, 0);
                    const brim = new T.Mesh(new T.BoxGeometry(0.24, 0.018, 0.15), capMat);
                    brim.position.set(0, 0.27, -0.18);
                    brim.rotation.x = 0.12;
                    headGroup.add(dome, brim);
                } else {
                    [-0.155, 0.155].forEach((hx) => {
                        const lock = new T.Mesh(new T.CylinderGeometry(0.045, 0.038, 0.22, 10), hairMat);
                        lock.position.set(hx, 0.18, 0.02);
                        headGroup.add(lock);
                    });
                    const backHair = new T.Mesh(new T.BoxGeometry(0.28, 0.24, 0.09), hairMat);
                    backHair.position.set(0, 0.18, 0.14);
                    headGroup.add(backHair);
                }

                const band = new T.Mesh(new T.TorusGeometry(0.195, 0.02, 10, 24, Math.PI), postMat);
                band.position.set(0, 0.23, -0.01);
                headGroup.add(band);

                [-0.185, 0.185].forEach((cx) => {
                    const padM = new T.Mesh(new T.CylinderGeometry(0.062, 0.062, 0.048, 16), postMat);
                    padM.rotation.z = Math.PI / 2;
                    padM.position.set(cx, 0.21, -0.01);
                    const ledRing = new T.Mesh(new T.TorusGeometry(0.048, 0.009, 8, 18), glowMat);
                    ledRing.rotation.y = Math.PI / 2;
                    ledRing.position.set(cx + (cx > 0 ? 0.026 : -0.026), 0.21, -0.01);
                    headGroup.add(padM, ledRing);
                });

                const micBoom = new T.Mesh(new T.CylinderGeometry(0.007, 0.007, 0.2, 8), postMat);
                micBoom.rotation.x = Math.PI / 2;
                micBoom.rotation.z = -0.35;
                micBoom.position.set(-0.14, 0.145, -0.12);
                const micLed = new T.Mesh(
                    new T.SphereGeometry(0.015, 8, 8),
                    new T.MeshBasicMaterial({ color: seat.col })
                );
                micLed.position.set(-0.085, 0.135, -0.2);
                headGroup.add(micBoom, micLed);

                const makeArm = (side) => {
                    const shPivot = new T.Group();
                    shPivot.position.set(side * 0.275, 0.49, -0.02);
                    const shBall = new T.Mesh(new T.SphereGeometry(0.074, 12, 12), jacketMat);
                    const upperArm = new T.Mesh(new T.CylinderGeometry(0.062, 0.054, 0.34, 12), jacketMat);
                    upperArm.position.set(0, -0.17, 0);
                    const elbowPivot = new T.Group();
                    elbowPivot.position.set(0, -0.34, 0);
                    const elbowBall = new T.Mesh(new T.SphereGeometry(0.056, 10, 10), jacketMat);
                    const forearm = new T.Mesh(new T.CylinderGeometry(0.052, 0.042, 0.32, 12), jacketMat);
                    forearm.position.set(0, -0.16, 0);
                    const hand = new T.Mesh(new T.BoxGeometry(0.072, 0.095, 0.036), skinMat);
                    hand.position.set(0, -0.35, 0);
                    elbowPivot.add(elbowBall, forearm, hand);
                    shPivot.add(shBall, upperArm, elbowPivot);
                    upperBody.add(shPivot);
                    shPivot.rotation.set(0.42, 0, side * 0.16);
                    elbowPivot.rotation.set(1.22, 0, -side * 0.12);
                    return { shPivot, elbowPivot, hand };
                };
                const armL = makeArm(-1);
                const armR = makeArm(1);

                if (seat.key === "agent") {
                    const toolG = new T.Group();
                    toolG.position.set(0, -0.38, -0.03);
                    toolG.rotation.x = Math.PI / 2;
                    const handleMat = new T.MeshStandardMaterial({ color: 0xffb830, roughness: 0.4 });
                    const bladeMat = new T.MeshStandardMaterial({ color: 0xc8d0dc, metalness: 0.9, roughness: 0.2 });
                    const h1 = new T.Mesh(new T.BoxGeometry(0.022, 0.11, 0.018), handleMat);
                    h1.position.set(-0.016, 0.04, 0);
                    h1.rotation.z = -0.12;
                    const h2 = new T.Mesh(new T.BoxGeometry(0.022, 0.11, 0.018), handleMat);
                    h2.position.set(0.016, 0.04, 0);
                    h2.rotation.z = 0.12;
                    const jaw = new T.Mesh(new T.ConeGeometry(0.028, 0.08, 6), bladeMat);
                    jaw.rotation.x = Math.PI;
                    jaw.position.set(0, -0.055, 0);
                    toolG.add(h1, h2, jaw);
                    armR.elbowPivot.add(toolG);
                } else if (seat.key === "analyst") {
                    const tab = new T.Mesh(
                        new T.BoxGeometry(0.22, 0.28, 0.018),
                        new T.MeshStandardMaterial({ color: 0x162447, emissive: 0x5c9dff, emissiveIntensity: 0.55 })
                    );
                    tab.position.set(0.03, -0.38, -0.04);
                    tab.rotation.x = -0.65;
                    armL.elbowPivot.add(tab);
                }

                return { root, upperBody, headGroup, mouth, micLed, armL, armR };
            };

            // 5. Four Realistic Articulated Players & Role Stations
            const STATIONS = [
                { key: "hacker", name: "HACKER", line: "I see the serial and live terminal. I can't touch a wire.", col: 0x2af598, skin: 0xe6c2a8, hair: 0x1a181e, jacket: 0x182624, shirt: 0x0e1418, ang: 0 },
                { key: "analyst", name: "ANALYST", line: "I hold the rulebook and Ops Manual. I can't see the bomb.", col: 0x5c9dff, skin: 0xd2a07e, hair: 0x2b1d16, jacket: 0x1b223c, shirt: 0xe8eef8, ang: Math.PI / 2 },
                { key: "agent", name: "FIELD AGENT", line: "I hold the physical wires and keypad. Tell me what to cut.", col: 0xffb830, skin: 0xb8825e, hair: 0x1b1613, jacket: 0x2c241b, shirt: 0x1b1815, ang: Math.PI },
                { key: "coordinator", name: "COORDINATOR", line: "I balance power, cool the reactor, and relay the Auth code.", col: 0x00e5ff, skin: 0xeccab2, hair: 0x3d1f28, jacket: 0x142934, shirt: 0xddf4fa, ang: -Math.PI / 2 },
            ];

            const playerHits = [];
            const animPlayers = [];
            const headWorldPositions = [];

            STATIONS.forEach((st, idx) => {
                const g = new T.Group();
                g.rotation.y = st.ang;
                modelRoot.add(g);

                const fRing = new T.Mesh(
                    new T.RingGeometry(0.68, 0.74, 32),
                    new T.MeshBasicMaterial({ color: st.col, side: T.DoubleSide, transparent: true, opacity: 0.55 })
                );
                fRing.rotation.x = -Math.PI / 2;
                fRing.position.set(0, 0.02, 3.62);
                g.add(fRing);

                const sLight = new T.PointLight(st.col, 1.55, 5.2);
                sLight.position.set(0, 1.55, 2.25);
                g.add(sLight);

                // Ergonomic Gaming Chair with 5-star base
                const chMat = new T.MeshStandardMaterial({ color: 0x171722, roughness: 0.48, metalness: 0.35 });
                const seatMesh = new T.Mesh(new T.BoxGeometry(0.68, 0.1, 0.6), chMat);
                seatMesh.position.set(0, 0.72, 3.6);
                const backMesh = new T.Mesh(new T.BoxGeometry(0.58, 0.96, 0.09), chMat);
                backMesh.position.set(0, 1.24, 3.9);
                const stem = new T.Mesh(new T.CylinderGeometry(0.045, 0.055, 0.66, 10), postMat);
                stem.position.set(0, 0.36, 3.62);
                const accentBar = new T.Mesh(
                    new T.BoxGeometry(0.44, 0.038, 0.038),
                    new T.MeshBasicMaterial({ color: st.col })
                );
                accentBar.position.set(0, 1.62, 3.85);
                g.add(seatMesh, backMesh, stem, accentBar);

                for (let legI = 0; legI < 5; legI++) {
                    const la = (legI * Math.PI * 2) / 5;
                    const spoke = new T.Mesh(new T.BoxGeometry(0.05, 0.04, 0.42), postMat);
                    spoke.position.set(Math.sin(la) * 0.2, 0.05, 3.62 + Math.cos(la) * 0.2);
                    spoke.rotation.y = la;
                    g.add(spoke);
                }

                const human = buildHumanPlayer(st);
                g.add(human.root);

                const hit = new T.Mesh(
                    new T.CylinderGeometry(0.68, 0.68, 1.9, 12),
                    new T.MeshBasicMaterial({ visible: false })
                );
                hit.position.set(0, 1.35, 3.25);
                hit.userData = { stationIdx: idx };
                g.add(hit);
                playerHits.push(hit);

                const matMesh = new T.Mesh(
                    new T.BoxGeometry(1.18, 0.012, 0.56),
                    new T.MeshStandardMaterial({ color: 0x0d0d14, roughness: 0.9 })
                );
                matMesh.position.set(0, 1.058, 2.48);
                const mug = new T.Mesh(
                    new T.CylinderGeometry(0.042, 0.038, 0.11, 14),
                    new T.MeshStandardMaterial({ color: idx % 2 ? 0xe8e4dc : st.col, roughness: 0.35 })
                );
                mug.position.set(0.68, 1.11, 2.55);
                g.add(matMesh, mug);

                const extraAnim = [];
                const glowMat = new T.MeshStandardMaterial({ color: st.col, emissive: st.col, emissiveIntensity: 1.0 });
                const screenTex = makeScreenTexture(st.key);
                const screenMat = new T.MeshBasicMaterial({ map: screenTex });

                if (st.key === "hacker") {
                    const frameMat = new T.MeshStandardMaterial({ color: 0x14141c, roughness: 0.4, metalness: 0.6 });
                    [
                        [-0.54, 0.28],
                        [0, 0],
                        [0.54, -0.28],
                    ].forEach(([mx, rot]) => {
                        const bezel = new T.Mesh(new T.BoxGeometry(0.5, 0.35, 0.03), frameMat);
                        bezel.position.set(mx, 1.36, 2.08 + Math.abs(mx) * 0.22);
                        bezel.rotation.y = rot;
                        const scr = new T.Mesh(new T.PlaneGeometry(0.46, 0.3), screenMat);
                        scr.position.set(0, 0, 0.018);
                        bezel.add(scr);
                        g.add(bezel);
                    });
                    const kb = new T.Mesh(
                        new T.BoxGeometry(0.56, 0.03, 0.2),
                        new T.MeshStandardMaterial({ color: 0x161b22, emissive: 0x2af598, emissiveIntensity: 0.35 })
                    );
                    kb.position.set(0, 1.07, 2.62);
                    g.add(kb);
                } else if (st.key === "analyst") {
                    const holoMat = new T.MeshBasicMaterial({
                        map: screenTex,
                        transparent: true,
                        opacity: 0.88,
                        side: T.DoubleSide,
                    });
                    [-0.44, 0, 0.44].forEach((hx, hi) => {
                        const pane = new T.Mesh(new T.PlaneGeometry(0.4, 0.28), holoMat);
                        pane.position.set(hx, 1.48, 2.1 + Math.abs(hx) * 0.16);
                        pane.rotation.y = -hx * 0.45;
                        g.add(pane);
                        extraAnim.push({ mesh: pane, baseY: 1.48, phase: hi * 1.4 });
                    });
                    const padM = new T.Mesh(
                        new T.BoxGeometry(0.62, 0.035, 0.38),
                        new T.MeshStandardMaterial({ color: 0x162447, emissive: 0x5c9dff, emissiveIntensity: 0.45 })
                    );
                    padM.position.set(0, 1.07, 2.52);
                    g.add(padM);
                } else if (st.key === "agent") {
                    const caseBase = new T.Mesh(
                        new T.BoxGeometry(0.96, 0.14, 0.56),
                        new T.MeshStandardMaterial({ color: 0x1e1e28, roughness: 0.4, metalness: 0.7 })
                    );
                    caseBase.position.set(0, 1.12, 2.34);
                    const caseLid = new T.Mesh(
                        new T.BoxGeometry(0.96, 0.42, 0.04),
                        new T.MeshStandardMaterial({ color: 0x15151e, roughness: 0.4, metalness: 0.7 })
                    );
                    caseLid.position.set(0, 1.38, 2.05);
                    const lidScreen = new T.Mesh(new T.PlaneGeometry(0.68, 0.3), screenMat);
                    lidScreen.position.set(0, 0, 0.024);
                    caseLid.add(lidScreen);
                    g.add(caseBase, caseLid);
                    [0xf5f2eb, 0xff3b5c, 0xe8e4dc, 0xff6b81, 0xffb830].forEach((wc, wi) => {
                        const wMesh = new T.Mesh(
                            new T.CylinderGeometry(0.015, 0.015, 0.52, 8),
                            new T.MeshStandardMaterial({ color: wc, emissive: wc, emissiveIntensity: 0.35 })
                        );
                        wMesh.rotation.z = Math.PI / 2;
                        wMesh.position.set(-0.14, 1.21, 2.18 + wi * 0.075);
                        g.add(wMesh);
                    });
                    const kp = new T.Mesh(new T.BoxGeometry(0.24, 0.05, 0.32), glowMat);
                    kp.position.set(0.3, 1.21, 2.34);
                    g.add(kp);
                } else {
                    const deck = new T.Mesh(
                        new T.BoxGeometry(0.88, 0.1, 0.34),
                        new T.MeshStandardMaterial({ color: 0x121b24, metalness: 0.7, roughness: 0.3 })
                    );
                    deck.position.set(0, 1.1, 2.52);
                    const statusScr = new T.Mesh(new T.PlaneGeometry(0.54, 0.32), screenMat);
                    statusScr.position.set(0, 1.44, 2.04);
                    g.add(deck, statusScr);
                    [-0.36, 0.36].forEach((bx, bi) => {
                        const col = new T.Mesh(
                            new T.CylinderGeometry(0.075, 0.075, 0.48, 16),
                            new T.MeshStandardMaterial({
                                color: 0x00e5ff,
                                emissive: 0x00e5ff,
                                emissiveIntensity: 0.9,
                                transparent: true,
                                opacity: 0.85,
                            })
                        );
                        col.position.set(bx, 1.32, 2.16);
                        g.add(col);
                        extraAnim.push({ mesh: col, isBar: true, phase: bi * 1.6 });
                    });
                }

                const hPos = new T.Vector3(0, 1.98, 3.48).applyAxisAngle(new T.Vector3(0, 1, 0), st.ang);
                headWorldPositions.push({ key: st.key, pos: hPos, hex: st.col });
                animPlayers.push({ key: st.key, human, extraAnim, fRing, sLight });
            });

            // 6. Overhead Voice-Comms Curves & Traveling Data Orbs
            const packets = [];
            [
                [0, 1],
                [1, 2],
                [2, 3],
                [3, 0],
                [0, 2],
            ].forEach(([a, b], pi) => {
                const p1 = headWorldPositions[a].pos;
                const p2 = headWorldPositions[b].pos;
                const mid = p1.clone().add(p2).multiplyScalar(0.5);
                mid.y += 1.25 + (pi % 2) * 0.25;
                const curve = new T.QuadraticBezierCurve3(p1, mid, p2);
                const ptsArr = curve.getPoints(28);
                const line = new T.Line(
                    new T.BufferGeometry().setFromPoints(ptsArr),
                    new T.LineBasicMaterial({ color: headWorldPositions[a].hex, transparent: true, opacity: 0.25 })
                );
                modelRoot.add(line);
                const orb = new T.Mesh(
                    new T.SphereGeometry(0.055, 10, 10),
                    new T.MeshBasicMaterial({ color: headWorldPositions[a].hex })
                );
                modelRoot.add(orb);
                packets.push({ curve, orb, speed: 0.34 + pi * 0.05, offset: pi * 0.21 });
            });

            // 7. Floating Ambient Dust Motes
            const dustGeo = new T.BufferGeometry();
            const dustPos = new Float32Array(70 * 3);
            for (let i = 0; i < 70; i++) {
                dustPos[i * 3] = (Math.random() - 0.5) * 11;
                dustPos[i * 3 + 1] = 0.6 + Math.random() * 4.2;
                dustPos[i * 3 + 2] = (Math.random() - 0.5) * 11;
            }
            dustGeo.setAttribute("position", new T.BufferAttribute(dustPos, 3));
            const dust = new T.Points(
                dustGeo,
                new T.PointsMaterial({ color: 0xf5f2eb, size: 0.045, transparent: true, opacity: 0.38 })
            );
            modelRoot.add(dust);

            // 5-Act Scroll Poses: Overview -> Hacker -> Analyst -> Agent -> Coordinator
            const POSE = [
                [2.85, 0.18, 0.98, -0.52, 0.36, 11.6],
                [-2.65, 0.24, 0.96, 0.15, 0.32, 12.0],
                [2.85, 0.32, 0.94, -1.57, 0.32, 12.0],
                [-2.65, 0.24, 0.96, -3.14, 0.32, 12.0],
                [2.85, 0.30, 0.96, -4.712, 0.34, 12.0],
            ];

            let drag = 0;
            let lx0 = 0;
            let ly0 = 0;
            let UX = 0;
            let UY = 0;
            let vx = 0;
            let vy = 0;
            let idle = 9;
            let moved = 0;
            let smx = 0;
            let smy = 0;
            let ap = 0;
            const rc = new T.Raycaster();
            const mv = new T.Vector2();

            const ptr = (e) => {
                mv.set((e.clientX / window.innerWidth) * 2 - 1, -(e.clientY / window.innerHeight) * 2 + 1);
                rc.setFromCamera(mv, cam);
                const h = rc.intersectObjects(playerHits, false)[0];
                return h ? h.object.userData.stationIdx : -1;
            };
            const ui = (e) =>
                e.target &&
                e.target.closest &&
                e.target.closest(".px-actin, .px-top, .px-hud-nav-wrap, .px-hud-cta, button, input, select, a, .px-tab, .px-prog, .px-intro, .px-orb-toast");

            const onDown = (e) => {
                if (e.pointerType === "touch" || ui(e) || (this.bombFade ?? 1) < 0.15) {
                    return;
                }
                drag = 1;
                moved = 0;
                lx0 = e.clientX;
                ly0 = e.clientY;
                idle = 0;
                vx = vy = 0;
                document.body.style.userSelect = "none";
            };
            const onMove = (e) => {
                if (e.pointerType === "touch") {
                    return;
                }
                if (drag) {
                    const dx = e.clientX - lx0;
                    const dy = e.clientY - ly0;
                    lx0 = e.clientX;
                    ly0 = e.clientY;
                    moved += Math.abs(dx) + Math.abs(dy);
                    vx = dx * 0.008;
                    vy = dy * 0.006;
                    UX += vx;
                    UY = Math.max(-0.5, Math.min(0.6, UY + vy));
                    idle = 0;
                    document.body.style.cursor = "grabbing";
                } else if (!ui(e) && (this.bombFade ?? 1) >= 0.15) {
                    const h = ptr(e);
                    document.body.style.cursor = h >= 0 ? "pointer" : "grab";
                } else {
                    document.body.style.cursor = "";
                }
            };
            const onUp = (e) => {
                if (!drag) {
                    return;
                }
                drag = 0;
                document.body.style.cursor = "";
                document.body.style.userSelect = "";
                if (moved < 6 && !ui(e)) {
                    const h = ptr(e);
                    if (h >= 0) {
                        const st = STATIONS[h];
                        this.showOrbToast(`${st.name}: ${st.line}`);
                    }
                }
            };
            window.addEventListener("pointerdown", onDown);
            window.addEventListener("pointermove", onMove);
            window.addEventListener("pointerup", onUp);

            const t0 = performance.now();
            const loop = () => {
                if (!document.body.contains(el)) {
                    window.removeEventListener("pointerdown", onDown);
                    window.removeEventListener("pointermove", onMove);
                    window.removeEventListener("pointerup", onUp);
                    r.dispose();
                    return;
                }
                requestAnimationFrame(loop);
                // Pause heavy 3D rendering while full-screen intro/glitch overlays cover the page
                if (this.introOpen || (this.glitchSplashOpen && !this.glitchFading)) {
                    return;
                }
                const t = (performance.now() - t0) / 1000;
                if (window.innerWidth !== W || window.innerHeight !== H) {
                    W = window.innerWidth;
                    H = window.innerHeight;
                    r.setSize(W, H);
                    cam.aspect = W / H;
                    cam.updateProjectionMatrix();
                }

                ap += ((this._apt || 0) - ap) * 0.07;
                const i0 = Math.min(3, Math.floor(ap));
                const f = ap - i0;
                const e = f * f * (3 - 2 * f);
                const Lp = (k) => POSE[i0][k] + (POSE[i0 + 1][k] - POSE[i0][k]) * e;

                const isStacked = W < 860;
                const aspect = W / Math.max(1, H);
                const xs = isStacked ? 0 : Math.min(1.16, aspect / 1.55);
                const yOff = isStacked ? -0.55 : 0;
                const sMul = isStacked
                    ? Math.min(0.52, Math.max(0.44, aspect * 0.82))
                    : W < 1024
                      ? 0.58
                      : Math.min(0.75, 0.58 + (W - 1024) * 0.00038);
                world.position.set(Lp(0) * xs, Lp(1) + yOff + Math.sin(t * 1.1) * 0.06, 0);
                world.scale.setScalar(Lp(2) * sMul);

                if (!drag) {
                    UX += vx;
                    UY = Math.max(-0.5, Math.min(0.6, UY + vy));
                    vx *= 0.94;
                    vy *= 0.94;
                    idle += 0.016;
                    if (idle > 2.2) {
                        UX = (((UX + Math.PI) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI) - Math.PI;
                        UX *= 0.95;
                        UY *= 0.95;
                    }
                }
                smx += (this.mx - smx) * 0.08;
                smy += (this.my - smy) * 0.08;
                world.rotation.y = Lp(3) + smx * 0.45 + UX + t * 0.08;
                world.rotation.x = Lp(4) + smy * 0.25 + UY;
                cam.position.z = Lp(5) + (isStacked ? 2.2 : 0);

                // Animate Split-Prism Core, Rings & Dust
                core.rotation.y = t * 0.7;
                core.rotation.x = Math.sin(t * 0.9) * 0.35;
                core.position.y = 1.66 + Math.sin(t * 2.1) * 0.06;
                ring1.rotation.x = t * 0.9;
                ring1.rotation.y = t * 0.5;
                ring2.rotation.x = -t * 0.6;
                ring2.rotation.z = t * 0.8;
                dust.rotation.y = t * 0.03;

                // Animate Realistic Articulated Human Players & Role Props
                const speakerIdx = Math.floor(t / 3.0) % 4;
                const focusRoleIdx = this.activeAct >= 1 && this.activeAct <= 4 ? this.activeAct - 1 : -1;

                animPlayers.forEach((pl, i) => {
                    const h = pl.human;
                    const talking = i === speakerIdx;
                    const focused = focusRoleIdx === i;

                    pl.fRing.material.opacity = talking || focused ? 0.9 : 0.45;
                    pl.sLight.intensity = talking || focused ? 2.4 : 1.35;

                    h.upperBody.scale.y = 1 + Math.sin(t * 2.3 + i) * 0.012;
                    const targetLean = talking || focused ? -0.15 : -0.07;
                    h.upperBody.rotation.x += (targetLean - h.upperBody.rotation.x) * 0.08;

                    if (talking) {
                        h.headGroup.rotation.y = Math.sin(t * 2.2 + i) * 0.34;
                        h.headGroup.rotation.x = 0.04 + Math.sin(t * 6.5) * 0.05;
                        h.mouth.scale.y = 0.35 + Math.abs(Math.sin(t * 14)) * 0.85;
                        h.micLed.scale.setScalar(1.25 + Math.sin(t * 12) * 0.3);
                    } else {
                        h.headGroup.rotation.y = Math.sin(t * 0.9 + i * 1.7) * 0.22;
                        h.headGroup.rotation.x = 0.18 + Math.sin(t * 1.4 + i) * 0.03;
                        h.mouth.scale.y = 0.28;
                        h.micLed.scale.setScalar(0.85);
                    }

                    if (pl.key === "hacker") {
                        h.armL.shPivot.rotation.x = 0.44 + Math.sin(t * 14) * 0.035;
                        h.armR.shPivot.rotation.x = 0.44 + Math.cos(t * 15.5) * 0.035;
                        h.armL.elbowPivot.rotation.x = 1.24 + Math.sin(t * 18) * 0.06;
                        h.armR.elbowPivot.rotation.x = 1.24 + Math.cos(t * 19) * 0.06;
                    } else if (pl.key === "analyst") {
                        h.armL.shPivot.rotation.x = 0.56;
                        h.armL.elbowPivot.rotation.x = 1.38;
                        h.armR.shPivot.rotation.x = 0.52 + Math.sin(t * 2.8) * 0.12;
                        h.armR.elbowPivot.rotation.x = 1.15 + Math.cos(t * 3.2) * 0.18;
                    } else if (pl.key === "agent") {
                        h.armL.shPivot.rotation.x = 0.48;
                        h.armL.elbowPivot.rotation.x = 1.18;
                        h.armR.shPivot.rotation.x = 0.52 + Math.sin(t * 1.5) * 0.06;
                        h.armR.shPivot.rotation.z = 0.14 + Math.sin(t * 1.1) * 0.14;
                        h.armR.elbowPivot.rotation.x = 1.16 + Math.sin(t * 2.2) * 0.05;
                    } else {
                        h.armL.shPivot.rotation.x = 0.46 + Math.sin(t * 2.4) * 0.1;
                        h.armR.shPivot.rotation.x = 0.46 + Math.cos(t * 2.1) * 0.1;
                        h.armL.elbowPivot.rotation.x = 1.22 + Math.sin(t * 2.4) * 0.08;
                        h.armR.elbowPivot.rotation.x = 1.22 + Math.cos(t * 2.1) * 0.08;
                    }

                    pl.extraAnim.forEach((ex) => {
                        if (ex.isBar) {
                            ex.mesh.scale.y = 0.45 + 0.65 * Math.abs(Math.sin(t * 1.6 + ex.phase));
                        } else {
                            ex.mesh.position.y = ex.baseY + Math.sin(t * 2.2 + ex.phase) * 0.045;
                        }
                    });
                });

                // Animate Overhead Voice-Comms Data Orbs
                packets.forEach((pk) => {
                    const u = (t * pk.speed + pk.offset) % 1;
                    pk.orb.position.copy(pk.curve.getPoint(u));
                });

                el.style.opacity = String((this.bombFade ?? 1) * (isStacked || W / Math.max(1, H) < 0.9 ? 0.45 : 1));
                r.render(sc, cam);
            };
            loop();
        },

        destroy() {
            if (this._devInterval) {
                clearInterval(this._devInterval);
            }
            if (this._tzInterval) {
                clearInterval(this._tzInterval);
            }
            if (this._carouselInterval) {
                clearInterval(this._carouselInterval);
            }
            if (this._sectionTimer) {
                clearTimeout(this._sectionTimer);
            }
            if (this._scrollSettleRaf) {
                cancelAnimationFrame(this._scrollSettleRaf);
            }
            if (this._stepUnsub) {
                this._stepUnsub();
            }
            if (this._detachKeys) {
                this._detachKeys();
            }
            if (this._readyHandler) {
                window.removeEventListener("ht:stepnav-ready", this._readyHandler);
            }
            if (this._pageshowHandler) {
                window.removeEventListener("pageshow", this._pageshowHandler);
            }
            if (this._scrollHandler) {
                window.removeEventListener("scroll", this._scrollHandler);
            }
            if (this._onEscapeKey) {
                window.removeEventListener("keydown", this._onEscapeKey);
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

        pickRandomSeed() {
            let nextIdx = Math.floor(Math.random() * EXPERIMENT_SEEDS.length);
            if (EXPERIMENT_SEEDS.length > 1 && nextIdx === this.tzSeedIdx) {
                nextIdx = (nextIdx + 1) % EXPERIMENT_SEEDS.length;
            }
            this.tzSeedIdx = nextIdx;
            const seed = EXPERIMENT_SEEDS[nextIdx];
            this.tzSerial = seed.serial;
            this.tzLastDigit = seed.lastDigit;
            this.tzIsOdd = seed.isOdd;
            this.tzStartsVowel = seed.startsVowel;
            this.tzCorrectWire = seed.correctWire;
            this.tzWireName = seed.wireName;
            this.tzRuleReason = seed.reason;
        },

        runExperimentDiag() {
            const wasDiag = this.tzDiagDone;
            if (this.tzState === "idle") {
                this.startExperiment();
            }
            this.tzDiagDone = true;
            if (!wasDiag && this._stepNav) {
                this._stepNav.push({
                    id: "experiment-diag",
                    label: "Experiment Setup",
                    dedupeKey: "experiment:diag",
                    previousState: { tzDiagDone: false },
                    hash: "#tz",
                    previousHash: "#tz",
                    focusTarget: "#px-tz-diag-btn",
                    restore: () => {
                        this.tzDiagDone = false;
                    },
                });
            }
        },

        startExperiment() {
            if (this.tzState !== "idle") {
                return;
            }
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
                    clearInterval(this._tzInterval);
                    this._tzInterval = null;
                }
            }, 1000);
        },

        pickExperimentWire(wireNum = 0) {
            if (this.tzState === "done") {
                return;
            }
            if (this._tzInterval) {
                clearInterval(this._tzInterval);
                this._tzInterval = null;
            }
            this.tzTimeTaken = Math.max(1, 15 - this.tzTimer);
            this.tzState = "done";
            if (wireNum === this.tzCorrectWire) {
                this.tzOutcome = "DEFUSED ✓";
                this.tzMessage = `Defused in ${this.tzTimeTaken}s! ${this.tzRuleReason}`;
            } else {
                this.tzOutcome = "BOOM";
                this.tzMessage = `Wrong wire! ${this.tzRuleReason}`;
            }
        },

        resetExperiment() {
            if (this._tzInterval) {
                clearInterval(this._tzInterval);
                this._tzInterval = null;
            }
            this.pickRandomSeed();
            this.tzTimer = 15;
            this.tzTimeTaken = 0;
            this.tzOutcome = "";
            this.tzMessage = "";
            this.tzDiagDone = false;
            this.tzState = "idle";
            this.startExperiment();
        },

        closeExperiment() {
            if (this._tzInterval) {
                clearInterval(this._tzInterval);
                this._tzInterval = null;
            }
            this.tzOpen = false;
            this.tzState = "idle";
            this.tzDiagDone = false;
            this.tzTimer = 15;
            this.tzOutcome = "";
            this.tzMessage = "";
        },

        scrollToExperiment() {
            if (this._sectionTimer) {
                clearTimeout(this._sectionTimer);
                this._sectionTimer = null;
            }
            const prevScrollY = window.scrollY;
            const prevSection = this.currentSection || "hero";
            if (!this.tzOpen && this._stepNav) {
                this._stepNav.push({
                    id: "experiment",
                    label: SECTION_LABELS[prevSection] || "Back",
                    dedupeKey: "experiment:open",
                    previousState: { scrollY: prevScrollY, sectionId: prevSection },
                    hash: "#tz",
                    previousHash: prevSection === "hero" ? "" : `#${prevSection}`,
                    focusTarget: "#px-try-alone-btn",
                    restore: (prev) => {
                        this.closeExperiment();
                        this._restoringScroll = true;
                        this.currentSection = (prev && prev.sectionId) || "hero";
                        window.scrollTo({ top: prev && Number.isFinite(prev.scrollY) ? prev.scrollY : 0, behavior: "smooth" });
                        this._waitForScrollSettle(() => {
                            this._restoringScroll = false;
                            this.currentSection = this._detectVisibleSection();
                            this._syncStepState();
                        });
                    },
                });
            }
            this._restoringScroll = true;
            this.tzOpen = true;
            this.resetExperiment();
            this.$nextTick(() => {
                const el = document.getElementById("tz");
                if (el) {
                    el.scrollIntoView({ behavior: "smooth", block: "center" });
                }
                this._waitForScrollSettle(() => {
                    this._restoringScroll = false;
                    this._syncStepState();
                });
            });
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

        go(n, opts = {}) {
            const k = ((n % 4) + 4) % 4;
            const prevIdx = this.idx;
            const trackHistory = opts.trackHistory !== undefined ? Boolean(opts.trackHistory) : true;
            if (trackHistory && k !== prevIdx) {
                this._manualInspect = true;
                if (this._carouselInterval) {
                    clearInterval(this._carouselInterval);
                    this._carouselInterval = null;
                }
                if (this._stepNav) {
                    this._stepNav.push({
                        id: "role-inspect",
                        label: `${ROLE_CARDS[prevIdx].name} Card`,
                        dedupeKey: `role-inspect:${prevIdx}->${k}`,
                        previousState: { idx: prevIdx },
                        hash: "#role-inspection",
                        previousHash: "#role-inspection",
                        focusTarget: opts.focusTarget || `[data-role-card="${prevIdx}"]`,
                        restore: (prev) => {
                            if (prev && Number.isInteger(prev.idx)) {
                                this.idx = prev.idx;
                            }
                        },
                    });
                }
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
