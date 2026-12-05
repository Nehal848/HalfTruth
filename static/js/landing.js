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
        tzState: "idle",
        tzTimer: 10,
        tzOutcome: "",
        idx: 0,
        seen: [0],
        mx: 0,
        my: 0,
        _devInterval: null,
        _tzInterval: null,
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
            r.toneMappingExposure = 0.9;
            r.outputEncoding = T.sRGBEncoding;
            el.appendChild(r.domElement);

            const sc = new T.Scene();
            const cam = new T.PerspectiveCamera(38, W / H, 0.1, 100);
            cam.position.set(0, 0, 9.8);
            sc.add(new T.AmbientLight(0xffffff, 0.18));

            {
                const es = new T.Scene();
                es.background = new T.Color(0x0a0a14);
                [
                    [0xff5d8f, -6, 3, 2],
                    [0x34f5a1, 6, 2, 3],
                    [0x7da2ff, 0, 6, -4],
                    [0xffffff, 0, -2, 8],
                    [0xffb547, -4, -3, -5],
                ].forEach(([c, x, y, z]) => {
                    const m = new T.Mesh(
                        new T.BoxGeometry(6, 2.2, 0.2),
                        new T.MeshBasicMaterial({ color: new T.Color(c).multiplyScalar(2.6) })
                    );
                    m.position.set(x, y, z);
                    m.lookAt(0, 0, 0);
                    es.add(m);
                });
                sc.environment = new T.PMREMGenerator(r).fromScene(es, 0.04).texture;
            }

            const RC = [0x34f5a1, 0x7da2ff, 0xffb547];
            const G = new T.Group();
            const Rg = new T.Group();
            sc.add(G, Rg);
            const P = (ph, th, R) =>
                new T.Vector3(-R * Math.cos(ph) * Math.sin(th), R * Math.cos(th), R * Math.sin(ph) * Math.sin(th));
            const tube = (pts, rad, col, par) => {
                par.add(
                    new T.Mesh(
                        new T.TubeGeometry(new T.CatmullRomCurve3(pts), pts.length * 2, rad, 6),
                        new T.MeshBasicMaterial({ color: col, toneMapped: false })
                    )
                );
            };
            const R0 = 1.7;
            const gap = 0.05;
            const L3 = (Math.PI * 2) / 3;
            const WG = [];
            const arc = (ps, pl, th, R) => Array.from({ length: 21 }, (_, k) => P(ps + (pl * k) / 20, th, R));

            RC.forEach((c, i) => {
                const wg = new T.Group();
                const ps = i * L3 + gap;
                const pl = L3 - 2 * gap;
                const pe = ps + pl;
                const shell = new T.Mesh(
                    new T.SphereGeometry(R0, 44, 30, ps, pl),
                    new T.MeshStandardMaterial({
                        color: 0x0e0e15,
                        metalness: 0.85,
                        roughness: 0.5,
                        envMapIntensity: 0.45,
                        side: T.DoubleSide,
                        emissive: c,
                        emissiveIntensity: 0,
                    })
                );
                wg.add(shell);
                wg.add(
                    new T.Mesh(
                        new T.SphereGeometry(R0 - 0.1, 32, 24, ps, pl),
                        new T.MeshBasicMaterial({
                            color: c,
                            side: T.BackSide,
                            transparent: true,
                            opacity: 0.18,
                            toneMapped: false,
                        })
                    )
                );
                const mer = (ph) => Array.from({ length: 21 }, (_, k) => P(ph, (k / 20) * Math.PI, R0 + 0.01));
                tube(mer(ps), 0.035, c, wg);
                tube(mer(pe), 0.035, c, wg);
                tube(arc(ps, pl, Math.PI / 2, R0 + 0.02), 0.05, c, wg);
                [Math.PI / 3, (2 * Math.PI) / 3].forEach((th) => tube(arc(ps, pl, th, R0 + 0.012), 0.012, 0x6a6a7e, wg));
                const pm = ps + pl / 2;
                wg.userData = { d: new T.Vector3(-Math.cos(pm), 0, Math.sin(pm)), shell };
                G.add(wg);
                WG.push(wg);
            });

            const core = new T.Mesh(
                new T.IcosahedronGeometry(0.85, 2),
                new T.MeshStandardMaterial({
                    color: 0xff5d8f,
                    emissive: 0xff2d6f,
                    emissiveIntensity: 0.95,
                    roughness: 0.3,
                    toneMapped: false,
                })
            );
            G.add(core);
            const cw = new T.Mesh(
                new T.IcosahedronGeometry(1.12, 1),
                new T.MeshBasicMaterial({ color: 0xffffff, wireframe: true, transparent: true, opacity: 0.22, toneMapped: false })
            );
            G.add(cw);
            const cl = new T.PointLight(0xff3d7f, 2.2, 8);
            G.add(cl);

            const gc = document.createElement("canvas");
            gc.width = gc.height = 128;
            {
                const g = gc.getContext("2d");
                const gr = g.createRadialGradient(64, 64, 4, 64, 64, 64);
                gr.addColorStop(0, "rgba(255,93,143,.9)");
                gr.addColorStop(0.35, "rgba(255,61,127,.35)");
                gr.addColorStop(1, "rgba(255,61,127,0)");
                g.fillStyle = gr;
                g.fillRect(0, 0, 128, 128);
            }
            const aura = new T.Sprite(
                new T.SpriteMaterial({
                    map: new T.CanvasTexture(gc),
                    blending: T.AdditiveBlending,
                    depthTest: false,
                    depthWrite: false,
                    transparent: true,
                    toneMapped: false,
                    opacity: 0.75,
                })
            );
            aura.scale.set(7.2, 7.2, 1);
            aura.renderOrder = -1;
            G.add(aura);

            const lit = new T.MeshBasicMaterial({ color: 0xff5d8f, toneMapped: false });
            const dim = new T.MeshBasicMaterial({ color: 0x2c2c3c });
            const TK = [];
            for (let i = 0; i < 60; i++) {
                const a = (i / 60) * Math.PI * 2;
                const m = new T.Mesh(new T.BoxGeometry(i % 5 ? 0.04 : 0.07, i % 5 ? 0.2 : 0.34, 0.04), dim);
                m.position.set(Math.sin(a) * 2.55, Math.cos(a) * 2.55, 0);
                m.rotation.z = -a;
                Rg.add(m);
                TK.push(m);
            }

            const cv = document.createElement("canvas");
            cv.width = 640;
            cv.height = 200;
            const c2 = cv.getContext("2d");
            const tx = new T.CanvasTexture(cv);
            tx.encoding = T.sRGBEncoding;
            const scr = new T.Mesh(new T.PlaneGeometry(3, 0.94), new T.MeshBasicMaterial({ map: tx, toneMapped: false }));
            scr.position.set(0, -3.3, 0);
            Rg.add(scr);

            let lk = "";
            const COL = ["#ff5d8f", "#34f5a1", "#7da2ff"];
            const paint = (gm, tv) => {
                const k = `${gm}:${tv}`;
                if (k === lk) {
                    return;
                }
                lk = k;
                const C = COL[gm];
                c2.shadowBlur = 0;
                c2.fillStyle = "#04050a";
                c2.fillRect(0, 0, 640, 200);
                c2.strokeStyle = C;
                c2.lineWidth = 4;
                c2.strokeRect(2, 2, 636, 196);
                c2.fillStyle = `${C}16`;
                for (let y = 0; y < 200; y += 4) {
                    c2.fillRect(0, y, 640, 1);
                }
                c2.fillStyle = `${C}bb`;
                c2.font = "700 20px monospace";
                c2.textAlign = "left";
                c2.fillText(["DETONATION IN", "SERIAL DECODED", "FIRST RULE"][gm], 24, 38);
                c2.textAlign = "right";
                c2.fillText("● LIVE", 616, 38);
                c2.textAlign = "center";
                c2.shadowBlur = 30;
                c2.shadowColor = C;
                c2.fillStyle = C;
                c2.font = `700 ${[128, 100, 72][gm]}px monospace`;
                const txt = gm === 0 ? this.devClockText : gm === 1 ? "KT-4821" : "ODD → CUT 2";
                c2.fillText(txt, 320, 160);
                tx.needsUpdate = true;
            };

            const LT = RC.map((c) => {
                const l = new T.PointLight(c, 1.5, 16);
                sc.add(l);
                return l;
            });

            const pa = new Float32Array(900);
            for (let i = 0; i < 900; i++) {
                pa[i] = (Math.random() - 0.5) * 18;
            }
            const pg = new T.BufferGeometry();
            pg.setAttribute("position", new T.BufferAttribute(pa, 3));
            const pts = new T.Points(pg, new T.PointsMaterial({ size: 0.03, color: 0xffffff, transparent: true, opacity: 0.5 }));
            sc.add(pts);

            const POSE = [
                [4.1, 0.2, 1, 0, 0.1, 9.8],
                [-3.6, 0.2, 1.1, 0.52, 0.1, 9.4],
                [3.6, 0.2, 1.1, -1.571, 0.1, 9.4],
                [-3.3, 0.3, 1.15, -3.665, 0.1, 9.2],
                [0, 2.2, 1, -6.283, 0, 10.4],
            ];
            const EXW = [
                [0.3, 0.3, 0.3],
                [0.95, 0.15, 0.15],
                [0.15, 0.95, 0.15],
                [0.15, 0.15, 0.95],
                [0, 0, 0],
            ];
            let lc = -1;
            const t0 = performance.now();
            const RCS = ["#34f5a1", "#7da2ff", "#ffb547"];
            const NAMES = ["HACKER", "ANALYST", "FIELD AGENT"];
            const LINES = [
                "I can read the serial. I can't touch the wires.",
                "I hold the rulebook. I can't see the bomb.",
                "I hold the wires. I can't read the manual.",
            ];

            const wc = document.createElement("canvas");
            wc.width = wc.height = 64;
            {
                const g = wc.getContext("2d");
                const gr = g.createRadialGradient(32, 32, 2, 32, 32, 32);
                gr.addColorStop(0, "rgba(255,255,255,1)");
                gr.addColorStop(0.4, "rgba(255,255,255,.35)");
                gr.addColorStop(1, "rgba(255,255,255,0)");
                g.fillStyle = gr;
                g.fillRect(0, 0, 64, 64);
            }
            const wtex = new T.CanvasTexture(wc);

            const lab = (txt, c) => {
                const lcv = document.createElement("canvas");
                lcv.width = 360;
                lcv.height = 80;
                const g = lcv.getContext("2d");
                g.fillStyle = "rgba(8,8,14,.82)";
                g.fillRect(0, 0, 360, 80);
                g.strokeStyle = c;
                g.lineWidth = 3;
                g.strokeRect(1.5, 1.5, 357, 77);
                g.fillStyle = c;
                g.font = "700 30px monospace";
                g.textAlign = "center";
                g.fillText(txt, 180, 52);
                const sp = new T.Sprite(
                    new T.SpriteMaterial({
                        map: new T.CanvasTexture(lcv),
                        transparent: true,
                        depthTest: false,
                        toneMapped: false,
                        opacity: 0,
                    })
                );
                sp.renderOrder = 5;
                sc.add(sp);
                return sp;
            };
            const LB = NAMES.map((n, i) => lab(n, RCS[i]));
            const TH = RC.map((c) => {
                const g = new T.BufferGeometry();
                g.setAttribute("position", new T.BufferAttribute(new Float32Array(6), 3));
                const l = new T.Line(g, new T.LineBasicMaterial({ color: c, transparent: true, opacity: 0, toneMapped: false }));
                l.frustumCulled = false;
                sc.add(l);
                return l;
            });
            const PK = RC.map((c) => {
                const sp = new T.Sprite(
                    new T.SpriteMaterial({
                        map: wtex,
                        color: c,
                        blending: T.AdditiveBlending,
                        depthTest: false,
                        transparent: true,
                        toneMapped: false,
                        opacity: 0,
                    })
                );
                sp.scale.set(0.55, 0.55, 1);
                sc.add(sp);
                return sp;
            });

            const OR = [];
            [
                [3.1, 0.4, 0],
                [3.45, -0.5, 0.8],
            ].forEach(([R, rx, rz], k) => {
                const o = new T.Group();
                o.rotation.set(rx, 0, rz);
                o.add(
                    new T.Mesh(
                        new T.TorusGeometry(R, 0.009, 6, 120),
                        new T.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.2, toneMapped: false })
                    )
                );
                const bd = new T.Sprite(
                    new T.SpriteMaterial({
                        map: wtex,
                        color: RC[k + 1],
                        blending: T.AdditiveBlending,
                        depthTest: false,
                        transparent: true,
                        toneMapped: false,
                    })
                );
                bd.scale.set(0.5, 0.5, 1);
                o.add(bd);
                o.userData = { R, bd, sp: 0.45 + k * 0.3 };
                Rg.add(o);
                OR.push(o);
            });

            const sw = new T.Mesh(
                new T.RingGeometry(1.8, 1.9, 64),
                new T.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0, side: T.DoubleSide, toneMapped: false, depthTest: false })
            );
            sc.add(sw);
            let swT = 9;

            const ma = new Float32Array(660);
            for (let i = 0; i < 220; i++) {
                const R = 2.1 + Math.random() * 1.5;
                const a = Math.random() * 6.283;
                const b = Math.acos(2 * Math.random() - 1);
                ma[i * 3] = R * Math.sin(b) * Math.cos(a);
                ma[i * 3 + 1] = R * Math.cos(b);
                ma[i * 3 + 2] = R * Math.sin(b) * Math.sin(a);
            }
            const mg = new T.BufferGeometry();
            mg.setAttribute("position", new T.BufferAttribute(ma, 3));
            const mo = new T.Points(
                mg,
                new T.PointsMaterial({
                    size: 0.07,
                    map: wtex,
                    color: 0xffc2d6,
                    transparent: true,
                    opacity: 0.9,
                    blending: T.AdditiveBlending,
                    depthWrite: false,
                })
            );
            G.add(mo);

            let drag = 0;
            let lx0 = 0;
            let ly0 = 0;
            let UX = 0;
            let UY = 0;
            let vx = 0;
            let vy = 0;
            let idle = 9;
            let hov = -1;
            let moved = 0;
            let smx = 0;
            let smy = 0;
            let ap = 0;
            const pop = [0, 0, 0];
            const hv = [0, 0, 0];
            const V1 = new T.Vector3();
            const rc = new T.Raycaster();
            const mv = new T.Vector2();

            const ptr = (e) => {
                mv.set((e.clientX / window.innerWidth) * 2 - 1, -(e.clientY / window.innerHeight) * 2 + 1);
                rc.setFromCamera(mv, cam);
                const h = rc.intersectObjects(
                    WG.map((w) => w.userData.shell),
                    false
                )[0];
                return h ? WG.findIndex((w) => w.userData.shell === h.object) : -1;
            };
            const ui = (e) =>
                e.target &&
                e.target.closest &&
                e.target.closest(".px-actin, .px-top, .px-seat-panel, button, input, select, a, .px-tab, .px-prog, .px-intro, .px-orb-toast");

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
                    UY = Math.max(-1, Math.min(1, UY + vy));
                    idle = 0;
                    document.body.style.cursor = "grabbing";
                } else if (!ui(e) && (this.bombFade ?? 1) >= 0.15) {
                    hov = ptr(e);
                    document.body.style.cursor = hov >= 0 ? "pointer" : "grab";
                } else {
                    hov = -1;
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
                        pop[h] = 1.3;
                        this.showOrbToast(`${NAMES[h]}: ${LINES[h]}`);
                    } else {
                        swT = 0;
                        pop[0] = pop[1] = pop[2] = 0.7;
                    }
                }
            };
            window.addEventListener("pointerdown", onDown);
            window.addEventListener("pointermove", onMove);
            window.addEventListener("pointerup", onUp);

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
                const gm = [0, 1, 2, 0, 0][Math.round(ap)] || 0;
                const i0 = Math.min(3, Math.floor(ap));
                const f = ap - i0;
                const e = f * f * (3 - 2 * f);
                const Lp = (k) => POSE[i0][k] + (POSE[i0 + 1][k] - POSE[i0][k]) * e;
                const exr = (i) => EXW[i0][i] + (EXW[i0 + 1][i] - EXW[i0][i]) * e;

                const xs = Math.min(1, W / H / 1.5);
                const ss = Lp(2) * 0.62;
                const tv = Math.max(0, this.devSeconds || 0);
                G.position.set(Lp(0) * xs, Lp(1) + Math.sin(t * 1.1) * 0.1, 0);
                Rg.position.copy(G.position);
                G.scale.setScalar(ss);
                Rg.scale.setScalar(ss);

                if (!drag) {
                    UX += vx;
                    UY = Math.max(-1, Math.min(1, UY + vy));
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
                G.rotation.y = Lp(3) + smx * 0.5 + UX;
                G.rotation.x = Lp(4) + smy * 0.3 + UY;
                cam.position.z = Lp(5);
                G.updateMatrixWorld(true);

                WG.forEach((w, i) => {
                    pop[i] *= 0.94;
                    hv[i] += ((hov === i ? 0.3 : 0) - hv[i]) * 0.15;
                    const x = exr(i) + pop[i] + hv[i];
                    w.position.copy(w.userData.d).multiplyScalar(x);
                    w.userData.shell.material.emissiveIntensity = Math.max(0, x - 0.5) * 0.8 + hv[i] * 1.2;
                    const k = Math.max(0, Math.min(1, (x - 0.45) * 2));
                    V1.copy(w.userData.d).multiplyScalar(x + R0 * 1.25);
                    G.localToWorld(V1);
                    LB[i].position.copy(V1);
                    LB[i].material.opacity = k;
                    LB[i].scale.set(2.3 * ss * 1.2, 0.51 * ss * 1.2, 1);
                    V1.copy(w.userData.d).multiplyScalar(x + R0 * 0.55);
                    G.localToWorld(V1);
                    const a = TH[i].geometry.attributes.position;
                    a.setXYZ(0, G.position.x, G.position.y, G.position.z);
                    a.setXYZ(1, V1.x, V1.y, V1.z);
                    a.needsUpdate = true;
                    TH[i].material.opacity = k * 0.85;
                    const u = (t * 0.45 + i * 0.33) % 1;
                    PK[i].position.set(
                        G.position.x + (V1.x - G.position.x) * u,
                        G.position.y + (V1.y - G.position.y) * u,
                        G.position.z + (V1.z - G.position.z) * u
                    );
                    PK[i].material.opacity = k;
                });

                core.rotation.y = t * 0.6;
                core.rotation.x = t * 0.4;
                cw.rotation.y = -t * 0.5;
                core.scale.setScalar(1 + Math.sin(t * Math.PI * 2) * 0.05);
                cl.intensity = 1.6 + Math.sin(t * Math.PI * 2) * 0.6;
                aura.material.opacity = 0.36 + Math.sin(t * Math.PI * 2) * 0.15 + (i0 === 3 || ap > 3.5 ? 0.2 : 0);

                const n = Math.ceil((tv / 600) * 60);
                if (n !== lc) {
                    lc = n;
                    TK.forEach((m, i) => {
                        m.material = i < n ? lit : dim;
                    });
                }
                LT.forEach((l, i) => {
                    const a = t * 0.6 + i * 2.094;
                    l.position.set(G.position.x + Math.cos(a) * 4, Math.sin(t * 0.7 + i) * 2, Math.sin(a) * 4 + 1);
                });
                OR.forEach((o, k) => {
                    const a = t * o.userData.sp + k * 2;
                    o.userData.bd.position.set(Math.cos(a) * o.userData.R, Math.sin(a) * o.userData.R, 0);
                    o.rotation.y = Math.sin(t * 0.3 + k) * 0.5;
                });
                mo.rotation.y = t * 0.12;
                mo.rotation.x = t * 0.05;
                if (swT < 1) {
                    swT += 0.02;
                    sw.position.copy(G.position);
                    sw.scale.setScalar((1 + swT * 5) * ss);
                    sw.material.opacity = (1 - swT) * 0.7;
                    sw.lookAt(cam.position);
                } else {
                    sw.material.opacity = 0;
                }
                pts.rotation.y = t * 0.03;
                paint(gm, tv);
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
