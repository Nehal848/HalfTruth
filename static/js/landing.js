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
        missionTopic: "",
        missionRounds: 5,
        introOpen: false,
        revealedWord: true,
        introLines: [],
        activeAct: 0,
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
        _introTimers: [],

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
                    this.missionRounds = [3, 5, 7].includes(Number(rawMission.rounds)) ? Number(rawMission.rounds) : 5;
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
            } else {
                this._runIntroOnce();
            }
            this._devInterval = setInterval(() => {
                this.devSeconds = this.devSeconds <= 0 ? 599 : this.devSeconds - 1;
            }, 1000);
            this._carouselInterval = setInterval(() => {
                this.next();
            }, 4000);
            window.addEventListener("scroll", () => this.onScroll(), { passive: true });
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

        _runIntroOnce() {
            let played = false;
            try {
                played = window.sessionStorage.getItem("halftruth.intro") === "1";
            } catch (_err) {
                played = false;
            }
            if (played) {
                this.revealedWord = true;
                return;
            }
            this.introOpen = true;
            this.revealedWord = false;
            const lines = [
                "> INCOMING TRANSMISSION…",
                "> A bomb is armed. 10:00 on the clock.",
                "> You are holding one third of the truth.",
                "> The other two thirds belong to people you cannot see.",
                "> Find them.",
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
            this.introOpen = false;
            setTimeout(() => {
                this.revealedWord = true;
            }, 80);
            for (const t of this._introTimers) {
                clearTimeout(t);
            }
            this._introTimers = [];
            try {
                window.sessionStorage.setItem("halftruth.intro", "1");
            } catch (_err) {
                // Ignore storage errors
            }
        },

        onScroll() {
            const acts = Array.from(document.querySelectorAll("[data-px-act]"));
            if (acts.length < 5) {
                return;
            }
            const mid = window.scrollY + window.innerHeight * 0.5;
            const tops = acts.map((el) => el.getBoundingClientRect().top + window.scrollY);
            let current = 0;
            for (let k = 0; k < 4; k++) {
                if (mid >= tops[k + 1]) {
                    current = k + 1;
                }
            }
            this.activeAct = current;
            this._apt = Math.max(
                0,
                Math.min(
                    4,
                    current < 4 ? current + (mid - tops[current]) / Math.max(1, tops[current + 1] - tops[current]) : 4
                )
            );
            const lastBottom = acts[4].getBoundingClientRect().bottom + window.scrollY;
            const dist = lastBottom - window.scrollY - window.innerHeight * 0.15;
            this.bombFade = Math.max(0, Math.min(1, dist / (window.innerHeight * 0.6)));

            const stage = document.querySelector(".px-stage");
            if (stage) {
                const rect = stage.getBoundingClientRect();
                const vh = window.innerHeight;
                if (rect.top < vh * 0.85 && rect.bottom > vh * 0.15) {
                    const progress = Math.max(0, Math.min(0.999, (vh * 0.85 - rect.top) / (vh * 0.7 + rect.height)));
                    const targetIdx = Math.floor(progress * 4);
                    if (targetIdx !== this._lastScrollIdx) {
                        this._lastScrollIdx = targetIdx;
                        this.pick(targetIdx);
                    }
                }
            }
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
            const cam = new T.PerspectiveCamera(38, W / H, 0.1, 100);
            cam.position.set(0, 0, 10.8);
            sc.add(new T.AmbientLight(0xdbeafe, 0.32));

            const keyLight = new T.DirectionalLight(0xffffff, 1.15);
            keyLight.position.set(5, 9, 6);
            sc.add(keyLight);
            const rimLight = new T.DirectionalLight(0x7da2ff, 0.6);
            rimLight.position.set(-6, 4, -5);
            sc.add(rimLight);

            {
                const es = new T.Scene();
                es.background = new T.Color(0x0a0d16);
                [
                    [0xff5d8f, -6, 4, 3],
                    [0x34f5a1, 6, 3, 3],
                    [0x7da2ff, 0, 7, -4],
                    [0xffffff, 0, -2, 8],
                    [0xffb547, -4, -2, -5],
                ].forEach(([c, x, y, z]) => {
                    const m = new T.Mesh(
                        new T.BoxGeometry(6, 2.2, 0.2),
                        new T.MeshBasicMaterial({ color: new T.Color(c).multiplyScalar(2.4) })
                    );
                    m.position.set(x, y, z);
                    m.lookAt(0, 0, 0);
                    es.add(m);
                });
                sc.environment = new T.PMREMGenerator(r).fromScene(es, 0.04).texture;
            }

            const world = new T.Group();
            sc.add(world);

            // 1. Tactical Floor Grid
            const grid = new T.GridHelper(13, 18, 0x334155, 0x161e2e);
            grid.position.y = -1.25;
            grid.material.transparent = true;
            grid.material.opacity = 0.45;
            world.add(grid);

            // 2. Octagonal Tactical Table + Pedestal
            const darkMetal = new T.MeshStandardMaterial({
                color: 0x141a29,
                metalness: 0.88,
                roughness: 0.34,
                envMapIntensity: 1.1,
            });
            const slateMetal = new T.MeshStandardMaterial({
                color: 0x1e293b,
                metalness: 0.78,
                roughness: 0.38,
                envMapIntensity: 1.0,
            });

            const tableTop = new T.Mesh(new T.CylinderGeometry(3.05, 3.12, 0.22, 8), darkMetal);
            tableTop.position.y = -0.15;
            tableTop.rotation.y = Math.PI / 8;
            world.add(tableTop);

            const tableRim = new T.Mesh(
                new T.TorusGeometry(3.08, 0.025, 8, 8),
                new T.MeshBasicMaterial({ color: 0x475569, transparent: true, opacity: 0.65 })
            );
            tableRim.rotation.x = Math.PI / 2;
            tableRim.rotation.z = Math.PI / 8;
            tableRim.position.y = -0.04;
            world.add(tableRim);

            const pedestal = new T.Mesh(new T.CylinderGeometry(0.95, 1.25, 1.05, 8), slateMetal);
            pedestal.position.y = -0.75;
            pedestal.rotation.y = Math.PI / 8;
            world.add(pedestal);

            // 3. Central Pulsing Bomb Core + Orbiting Rings
            const corePedestal = new T.Mesh(new T.CylinderGeometry(0.62, 0.74, 0.22, 8), slateMetal);
            corePedestal.position.y = 0.06;
            world.add(corePedestal);

            const core = new T.Mesh(
                new T.IcosahedronGeometry(0.36, 2),
                new T.MeshStandardMaterial({
                    color: 0xff5d8f,
                    emissive: 0xff2d6f,
                    emissiveIntensity: 1.05,
                    metalness: 0.25,
                    roughness: 0.25,
                    toneMapped: false,
                })
            );
            core.position.y = 0.68;
            world.add(core);

            const coreCage = new T.Mesh(
                new T.IcosahedronGeometry(0.5, 1),
                new T.MeshBasicMaterial({ color: 0xffffff, wireframe: true, transparent: true, opacity: 0.22 })
            );
            coreCage.position.y = 0.68;
            world.add(coreCage);

            const coreLight = new T.PointLight(0xff3d7f, 2.8, 9);
            coreLight.position.set(0, 0.85, 0);
            world.add(coreLight);

            const ring1 = new T.Mesh(
                new T.TorusGeometry(0.76, 0.018, 8, 64),
                new T.MeshBasicMaterial({ color: 0xff5d8f, toneMapped: false })
            );
            ring1.position.y = 0.68;
            ring1.rotation.x = 1.15;
            world.add(ring1);

            const ring2 = new T.Mesh(
                new T.TorusGeometry(0.92, 0.014, 8, 64),
                new T.MeshBasicMaterial({ color: 0x38e1ff, transparent: true, opacity: 0.7, toneMapped: false })
            );
            ring2.position.y = 0.68;
            ring2.rotation.y = 0.9;
            ring2.rotation.x = -0.8;
            world.add(ring2);

            // 4. Four Translucent Glass Privacy Dividers
            const glassMat = new T.MeshStandardMaterial({
                color: 0x94a3b8,
                metalness: 0.15,
                roughness: 0.12,
                transparent: true,
                opacity: 0.16,
                side: T.DoubleSide,
            });
            for (let i = 0; i < 4; i++) {
                const ang = Math.PI / 4 + (i * Math.PI) / 2;
                const pane = new T.Mesh(new T.BoxGeometry(0.04, 0.92, 2.15), glassMat);
                pane.position.set(Math.sin(ang) * 1.85, 0.42, Math.cos(ang) * 1.85);
                pane.rotation.y = ang;
                world.add(pane);

                const edge = new T.Mesh(
                    new T.BoxGeometry(0.05, 0.03, 2.15),
                    new T.MeshBasicMaterial({ color: 0x64748b, transparent: true, opacity: 0.55 })
                );
                edge.position.set(Math.sin(ang) * 1.85, 0.88, Math.cos(ang) * 1.85);
                edge.rotation.y = ang;
                world.add(edge);
            }

            // 5. Four Realistic Animated Role Stations (distinct role-colored suits, visors & props)
            const STATIONS = [
                { key: "hacker", name: "HACKER", line: "I see the serial and live terminal. I can't touch a wire.", col: 0x34f5a1, suit: 0x064e3b, visor: 0x34f5a1, ang: 0 },
                { key: "analyst", name: "ANALYST", line: "I hold the rulebook and Ops Manual. I can't see the bomb.", col: 0x7da2ff, suit: 0x1e3a8a, visor: 0x7da2ff, ang: Math.PI / 2 },
                { key: "agent", name: "FIELD AGENT", line: "I hold the physical wires and keypad. Tell me what to cut.", col: 0xffb547, suit: 0x78350f, visor: 0xffb547, ang: Math.PI },
                { key: "coordinator", name: "COORDINATOR", line: "I balance power, cool the reactor, and relay the Auth code.", col: 0x00d4ff, suit: 0x164e63, visor: 0x00d4ff, ang: -Math.PI / 2 },
            ];

            const playerHits = [];
            const animRefs = [];

            STATIONS.forEach((st, idx) => {
                const sg = new T.Group();
                sg.rotation.y = st.ang;
                world.add(sg);

                // Floor spotlight ring
                const floorRing = new T.Mesh(
                    new T.RingGeometry(0.62, 0.68, 32),
                    new T.MeshBasicMaterial({ color: st.col, side: T.DoubleSide, transparent: true, opacity: 0.45 })
                );
                floorRing.rotation.x = -Math.PI / 2;
                floorRing.position.set(0, -1.23, 3.6);
                sg.add(floorRing);

                // Stool
                const stoolLeg = new T.Mesh(new T.CylinderGeometry(0.1, 0.14, 0.72, 12), slateMetal);
                stoolLeg.position.set(0, -0.88, 3.6);
                sg.add(stoolLeg);
                const stoolSeat = new T.Mesh(new T.CylinderGeometry(0.36, 0.36, 0.09, 20), slateMetal);
                stoolSeat.position.set(0, -0.49, 3.6);
                sg.add(stoolSeat);

                // Player Torso (role-colored tactical suit + glowing chest emblem & collar)
                const suitMat = new T.MeshStandardMaterial({
                    color: st.suit,
                    metalness: 0.45,
                    roughness: 0.4,
                    emissive: st.col,
                    emissiveIntensity: 0.14,
                });
                const torso = new T.Mesh(new T.BoxGeometry(0.56, 0.72, 0.32), suitMat);
                torso.position.set(0, -0.06, 3.5);
                sg.add(torso);

                const chestBadge = new T.Mesh(
                    new T.BoxGeometry(0.24, 0.12, 0.04),
                    new T.MeshBasicMaterial({ color: st.col, toneMapped: false })
                );
                chestBadge.position.set(0, 0.08, 3.33);
                sg.add(chestBadge);

                const collar = new T.Mesh(
                    new T.TorusGeometry(0.2, 0.028, 8, 24),
                    new T.MeshBasicMaterial({ color: st.col, toneMapped: false })
                );
                collar.rotation.x = Math.PI / 2;
                collar.position.set(0, 0.31, 3.48);
                sg.add(collar);

                // Head + Role Visor/Goggles + Comms Headset
                const headGroup = new T.Group();
                headGroup.position.set(0, 0.56, 3.46);
                sg.add(headGroup);

                const head = new T.Mesh(
                    new T.SphereGeometry(0.22, 20, 16),
                    new T.MeshStandardMaterial({ color: 0xcbd5e1, metalness: 0.3, roughness: 0.4 })
                );
                headGroup.add(head);

                const visor = new T.Mesh(
                    new T.BoxGeometry(0.28, 0.08, 0.12),
                    new T.MeshBasicMaterial({ color: st.visor, toneMapped: false })
                );
                visor.position.set(0, 0.02, -0.18);
                headGroup.add(visor);

                if (st.key === "agent") {
                    const helmet = new T.Mesh(
                        new T.SphereGeometry(0.235, 18, 12, 0, Math.PI * 2, 0, Math.PI * 0.52),
                        suitMat
                    );
                    headGroup.add(helmet);
                } else if (st.key === "coordinator") {
                    const antenna = new T.Mesh(
                        new T.CylinderGeometry(0.012, 0.012, 0.24, 8),
                        new T.MeshBasicMaterial({ color: st.col, toneMapped: false })
                    );
                    antenna.position.set(0.22, 0.14, 0);
                    headGroup.add(antenna);
                }

                const earMat = new T.MeshBasicMaterial({ color: st.col, toneMapped: false });
                const earL = new T.Mesh(new T.CylinderGeometry(0.08, 0.08, 0.06, 14), earMat);
                earL.rotation.z = Math.PI / 2;
                earL.position.set(-0.22, 0, 0);
                const earR = earL.clone();
                earR.position.x = 0.22;
                headGroup.add(earL, earR);

                const hitMesh = new T.Mesh(
                    new T.BoxGeometry(0.95, 1.3, 0.95),
                    new T.MeshBasicMaterial({ visible: false })
                );
                hitMesh.position.set(0, 0.2, 3.5);
                hitMesh.userData = { stationIdx: idx };
                sg.add(hitMesh);
                playerHits.push(hitMesh);

                // Expanding voice ring
                const voiceRing = new T.Mesh(
                    new T.RingGeometry(0.26, 0.3, 28),
                    new T.MeshBasicMaterial({ color: st.col, side: T.DoubleSide, transparent: true, opacity: 0 })
                );
                voiceRing.rotation.x = -Math.PI / 2;
                voiceRing.position.set(0, 0.85, 3.46);
                sg.add(voiceRing);

                // Arms (role-colored sleeves)
                const armGeo = new T.CylinderGeometry(0.065, 0.055, 0.62, 10);
                const armL = new T.Mesh(armGeo, suitMat);
                armL.position.set(-0.26, 0.06, 3.12);
                armL.rotation.x = 1.05;
                const armR = new T.Mesh(armGeo, suitMat);
                armR.position.set(0.26, 0.06, 3.12);
                armR.rotation.x = 1.05;
                sg.add(armL, armR);

                // Role Light
                const roleLight = new T.PointLight(st.col, 1.3, 5);
                roleLight.position.set(0, 0.9, 2.5);
                sg.add(roleLight);

                // Role-specific props on table
                const propGroup = new T.Group();
                sg.add(propGroup);

                if (st.key === "hacker") {
                    [-0.36, 0.36].forEach((mx, mi) => {
                        const frame = new T.Mesh(new T.BoxGeometry(0.58, 0.38, 0.04), darkMetal);
                        frame.position.set(mx, 0.16, 2.25);
                        frame.rotation.y = mi === 0 ? 0.22 : -0.22;
                        const screen = new T.Mesh(
                            new T.PlaneGeometry(0.52, 0.32),
                            new T.MeshBasicMaterial({ color: 0x10b981, transparent: true, opacity: 0.85 })
                        );
                        screen.position.z = 0.025;
                        frame.add(screen);
                        propGroup.add(frame);
                    });
                } else if (st.key === "analyst") {
                    for (let c = -1; c <= 1; c++) {
                        const panel = new T.Mesh(
                            new T.BoxGeometry(0.32, 0.28, 0.02),
                            new T.MeshBasicMaterial({ color: 0x6366f1, transparent: true, opacity: 0.65 })
                        );
                        panel.position.set(c * 0.38, 0.24, 2.25);
                        panel.userData = { baseY: 0.24, offset: c };
                        propGroup.add(panel);
                    }
                } else if (st.key === "agent") {
                    const briefcase = new T.Mesh(new T.BoxGeometry(0.95, 0.14, 0.56), slateMetal);
                    briefcase.position.set(0, 0.03, 2.25);
                    propGroup.add(briefcase);
                    [0xf8fafc, 0xef4444, 0xe2e8f0, 0xf43f5e, 0xf59e0b].forEach((wc, wi) => {
                        const wire = new T.Mesh(
                            new T.CylinderGeometry(0.018, 0.018, 0.68, 8),
                            new T.MeshBasicMaterial({ color: wc, toneMapped: false })
                        );
                        wire.rotation.z = Math.PI / 2;
                        wire.position.set(0, 0.12, 2.08 + wi * 0.085);
                        propGroup.add(wire);
                    });
                } else if (st.key === "coordinator") {
                    for (let b = -1; b <= 1; b++) {
                        const bar = new T.Mesh(
                            new T.BoxGeometry(0.18, 0.42, 0.12),
                            new T.MeshBasicMaterial({ color: 0x06b6d4, transparent: true, opacity: 0.85 })
                        );
                        bar.position.set(b * 0.32, 0.16, 2.25);
                        bar.userData = { offset: b };
                        propGroup.add(bar);
                    }
                }

                animRefs.push({ key: st.key, headGroup, voiceRing, armL, armR, propGroup, floorRing, roleLight });
            });

            // 5b. Core Glow Aura + 60-Tick Holographic Countdown Ring + Data Beams + Role Labels + Shockwave
            const glowCanvas = document.createElement("canvas");
            glowCanvas.width = glowCanvas.height = 128;
            {
                const g = glowCanvas.getContext("2d");
                const gr = g.createRadialGradient(64, 64, 4, 64, 64, 64);
                gr.addColorStop(0, "rgba(255,93,143,0.95)");
                gr.addColorStop(0.35, "rgba(255,61,127,0.35)");
                gr.addColorStop(1, "rgba(255,61,127,0)");
                g.fillStyle = gr;
                g.fillRect(0, 0, 128, 128);
            }
            const glowTex = new T.CanvasTexture(glowCanvas);
            const coreAura = new T.Sprite(
                new T.SpriteMaterial({
                    map: glowTex,
                    blending: T.AdditiveBlending,
                    depthTest: false,
                    depthWrite: false,
                    transparent: true,
                    toneMapped: false,
                    opacity: 0.7,
                })
            );
            coreAura.position.y = 0.68;
            coreAura.scale.set(3.2, 3.2, 1);
            world.add(coreAura);

            const tickLit = new T.MeshBasicMaterial({ color: 0xff5d8f, toneMapped: false });
            const tickDim = new T.MeshBasicMaterial({ color: 0x334155 });
            const ticks = [];
            for (let i = 0; i < 60; i++) {
                const a = (i / 60) * Math.PI * 2;
                const tm = new T.Mesh(new T.BoxGeometry(i % 5 ? 0.025 : 0.045, 0.02, i % 5 ? 0.1 : 0.16), tickDim);
                tm.position.set(Math.sin(a) * 1.15, 0.05, Math.cos(a) * 1.15);
                tm.rotation.y = a;
                world.add(tm);
                ticks.push(tm);
            }

            const pktCanvas = document.createElement("canvas");
            pktCanvas.width = pktCanvas.height = 64;
            {
                const g = pktCanvas.getContext("2d");
                const gr = g.createRadialGradient(32, 32, 2, 32, 32, 32);
                gr.addColorStop(0, "rgba(255,255,255,1)");
                gr.addColorStop(0.45, "rgba(255,255,255,0.35)");
                gr.addColorStop(1, "rgba(255,255,255,0)");
                g.fillStyle = gr;
                g.fillRect(0, 0, 64, 64);
            }
            const pktTex = new T.CanvasTexture(pktCanvas);

            const makeRoleLabel = (txt, hex) => {
                const lcv = document.createElement("canvas");
                lcv.width = 320;
                lcv.height = 72;
                const g = lcv.getContext("2d");
                g.fillStyle = "rgba(8,11,18,0.86)";
                g.fillRect(0, 0, 320, 72);
                g.strokeStyle = hex;
                g.lineWidth = 3;
                g.strokeRect(2, 2, 316, 68);
                g.fillStyle = hex;
                g.font = "700 26px monospace";
                g.textAlign = "center";
                g.fillText(txt, 160, 45);
                const sp = new T.Sprite(
                    new T.SpriteMaterial({
                        map: new T.CanvasTexture(lcv),
                        transparent: true,
                        depthTest: false,
                        toneMapped: false,
                        opacity: 0.78,
                    })
                );
                sp.scale.set(1.35, 0.3, 1);
                sp.renderOrder = 5;
                return sp;
            };

            const ROLE_HEX = ["#34f5a1", "#7da2ff", "#ffb547", "#00d4ff"];
            const dataBeams = STATIONS.map((st, idx) => {
                const startPos = new T.Vector3(Math.sin(st.ang) * 2.2, 0.25, Math.cos(st.ang) * 2.2);
                const endPos = new T.Vector3(0, 0.68, 0);
                const bg = new T.BufferGeometry().setFromPoints([startPos, endPos]);
                const beam = new T.Line(
                    bg,
                    new T.LineBasicMaterial({ color: st.col, transparent: true, opacity: 0.38, toneMapped: false })
                );
                world.add(beam);

                const pkt = new T.Sprite(
                    new T.SpriteMaterial({
                        map: pktTex,
                        color: st.col,
                        blending: T.AdditiveBlending,
                        depthTest: false,
                        transparent: true,
                        toneMapped: false,
                    })
                );
                pkt.scale.set(0.32, 0.32, 1);
                world.add(pkt);

                const label = makeRoleLabel(st.name, ROLE_HEX[idx]);
                label.position.set(Math.sin(st.ang) * 3.45, 1.15, Math.cos(st.ang) * 3.45);
                world.add(label);

                return { startPos, endPos, beam, pkt, label };
            });

            const shockwave = new T.Mesh(
                new T.RingGeometry(0.6, 0.72, 48),
                new T.MeshBasicMaterial({
                    color: 0xff5d8f,
                    side: T.DoubleSide,
                    transparent: true,
                    opacity: 0,
                    toneMapped: false,
                })
            );
            shockwave.rotation.x = -Math.PI / 2;
            shockwave.position.y = 0.02;
            world.add(shockwave);
            let swT = 9;
            let lastAct = 0;
            let lastTickCount = -1;

            // 6. Background Starfield
            const pa = new Float32Array(900);
            for (let i = 0; i < 900; i++) {
                pa[i] = (Math.random() - 0.5) * 20;
            }
            const pg = new T.BufferGeometry();
            pg.setAttribute("position", new T.BufferAttribute(pa, 3));
            const pts = new T.Points(
                pg,
                new T.PointsMaterial({ size: 0.03, color: 0xffffff, transparent: true, opacity: 0.45 })
            );
            sc.add(pts);

            // 5-Act Scroll Poses: Overview -> Hacker -> Analyst -> Agent -> Talk Together
            const POSE = [
                [3.4, 0.3, 1.0, -0.52, 0.38, 10.6],
                [-3.2, 0.2, 1.15, 0.15, 0.32, 9.2],
                [3.2, 0.2, 1.15, -1.57, 0.32, 9.2],
                [-3.2, 0.2, 1.15, -3.14, 0.32, 9.2],
                [0, 1.6, 1.05, -6.283, 0.52, 11.0],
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
                e.target.closest(".px-actin, .px-top, button, input, select, a, .px-tab, .px-prog, .px-intro, .px-orb-toast");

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
                    swT = 0;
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

                const xs = Math.min(1, W / H / 1.5);
                world.position.set(Lp(0) * xs, Lp(1) + Math.sin(t * 1.1) * 0.06, 0);
                world.scale.setScalar(Lp(2) * 0.62);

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
                cam.position.z = Lp(5);

                // Animate bomb core, aura, rings, countdown ticks, data streams & shockwave
                core.position.y = 0.68 + Math.sin(t * 2.5) * 0.05;
                core.rotation.y = t * 0.8;
                core.rotation.x = t * 0.5;
                coreCage.position.y = core.position.y;
                coreCage.rotation.y = -t * 0.6;
                coreLight.intensity = 2.4 + Math.sin(t * Math.PI * 2) * 0.85;
                coreAura.position.y = core.position.y;
                coreAura.material.opacity = 0.52 + Math.sin(t * Math.PI * 2) * 0.2;
                ring1.position.y = core.position.y;
                ring1.rotation.z = t * 1.1;
                ring2.position.y = core.position.y;
                ring2.rotation.z = -t * 0.85;

                const tv = Math.max(0, this.devSeconds || 0);
                const tickCount = Math.ceil((tv / 600) * 60);
                if (tickCount !== lastTickCount) {
                    lastTickCount = tickCount;
                    ticks.forEach((m, i) => {
                        m.material = i < tickCount ? tickLit : tickDim;
                    });
                }

                if (this.activeAct !== lastAct) {
                    lastAct = this.activeAct;
                    swT = 0;
                }
                if (swT < 1) {
                    swT += 0.025;
                    shockwave.scale.setScalar(1 + swT * 4.5);
                    shockwave.material.opacity = (1 - swT) * 0.75;
                } else {
                    shockwave.material.opacity = 0;
                }

                // One-by-one sequential data transfer relay (0 -> 1 -> 2 -> 3)
                const relayStep = Math.floor(t / 2.2) % 4;
                const relayProg = (t % 2.2) / 2.2;
                const focusRoleIdx = this.activeAct === 1 ? 0 : this.activeAct === 2 ? 1 : this.activeAct === 3 ? 2 : -1;

                dataBeams.forEach((db, idx) => {
                    const isTransferring = idx === relayStep;
                    const isFocused = focusRoleIdx === idx || isTransferring;
                    db.pkt.visible = isTransferring;
                    if (isTransferring) {
                        const u = (relayProg * 2) % 1;
                        db.pkt.position.lerpVectors(db.startPos, db.endPos, u);
                        db.pkt.scale.setScalar(0.42);
                    }
                    db.beam.material.opacity = isTransferring ? 0.92 : isFocused ? 0.35 : 0.14;
                    db.label.material.opacity = isTransferring || focusRoleIdx === idx ? 1 : 0.55;
                    animRefs[idx].floorRing.material.opacity = isTransferring || focusRoleIdx === idx ? 0.95 : 0.35;
                    animRefs[idx].roleLight.intensity = isTransferring || focusRoleIdx === idx ? 2.6 : 1.0;
                });

                // Animate operators & speaker voice pulse synced with one-by-one transfer
                const speakerIdx = relayStep;
                animRefs.forEach((op, idx) => {
                    op.headGroup.position.y = 0.56 + Math.sin(t * 2.2 + idx) * 0.025;
                    if (idx === speakerIdx) {
                        const prog = (t % 2.4) / 2.4;
                        op.voiceRing.scale.setScalar(1 + prog * 1.8);
                        op.voiceRing.material.opacity = Math.max(0, (1 - prog) * 0.8);
                    } else {
                        op.voiceRing.material.opacity = 0;
                    }
                    if (op.key === "hacker") {
                        op.armL.position.y = 0.06 + Math.sin(t * 14) * 0.025;
                        op.armR.position.y = 0.06 + Math.cos(t * 15) * 0.025;
                    } else if (op.key === "analyst") {
                        op.armR.position.y = 0.14 + Math.sin(t * 3.2) * 0.08;
                        op.propGroup.children.forEach((p) => {
                            p.position.y = p.userData.baseY + Math.sin(t * 2.5 + p.userData.offset) * 0.04;
                        });
                    } else if (op.key === "agent") {
                        op.armR.position.x = 0.24 + Math.sin(t * 2.0) * 0.06;
                    } else if (op.key === "coordinator") {
                        op.propGroup.children.forEach((b) => {
                            const s = 0.5 + 0.5 * Math.sin(t * 2.5 + b.userData.offset * 1.2);
                            b.scale.y = 0.4 + s * 0.9;
                        });
                    }
                });

                pts.rotation.y = t * 0.025;
                el.style.opacity = String((this.bombFade ?? 1) * (W / H < 0.9 ? 0.45 : 1));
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
            if (this.tzState === "idle") {
                this.startExperiment();
            }
            this.tzDiagDone = true;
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
            this.tzOpen = true;
            this.resetExperiment();
            this.$nextTick(() => {
                const el = document.getElementById("tz");
                if (el) {
                    el.scrollIntoView({ behavior: "smooth", block: "center" });
                }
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
