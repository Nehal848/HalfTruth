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
                this.initThreeBomb();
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
            r.toneMappingExposure = 1.15;
            r.outputEncoding = T.sRGBEncoding;
            el.appendChild(r.domElement);

            const sc = new T.Scene();
            const cam = new T.PerspectiveCamera(38, W / H, 0.1, 100);
            cam.position.set(0, 0, 9);
            sc.add(new T.AmbientLight(0xffffff, 0.22));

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

            const G = new T.Group();
            sc.add(G);
            const rr = (w, h, rad) => {
                const q = new T.Shape();
                const x = -w / 2;
                const y = -h / 2;
                q.moveTo(x + rad, y);
                q.lineTo(x + w - rad, y);
                q.quadraticCurveTo(x + w, y, x + w, y + rad);
                q.lineTo(x + w, y + h - rad);
                q.quadraticCurveTo(x + w, y + h, x + w - rad, y + h);
                q.lineTo(x + rad, y + h);
                q.quadraticCurveTo(x, y + h, x, y + h - rad);
                q.lineTo(x, y + rad);
                q.quadraticCurveTo(x, y, x + rad, y);
                return q;
            };
            const ex = (w, h, rad, d, bv) => {
                const g = new T.ExtrudeGeometry(rr(w, h, rad), {
                    depth: d,
                    bevelEnabled: true,
                    bevelThickness: bv,
                    bevelSize: bv,
                    bevelSegments: 5,
                    curveSegments: 10,
                });
                g.translate(0, 0, -d / 2);
                return g;
            };

            const kl = new T.DirectionalLight(0xffffff, 0.7);
            kl.position.set(2, 3, 6);
            sc.add(kl);
            const rl = new T.PointLight(0xff3d7f, 2, 14);
            rl.position.set(0, -1, -3);
            sc.add(rl);

            G.add(
                new T.Mesh(
                    ex(3.5, 2.3, 0.34, 0.9, 0.1),
                    new T.MeshStandardMaterial({ color: 0x30303f, metalness: 0.92, roughness: 0.34, envMapIntensity: 1.2 })
                )
            );
            const ed = new T.Mesh(
                ex(3.5, 2.3, 0.34, 0.9, 0.1),
                new T.MeshBasicMaterial({ color: 0xff5d8f, side: T.BackSide, toneMapped: false })
            );
            ed.scale.set(1.018, 1.025, 1.03);
            G.add(ed);

            const bz = new T.Mesh(
                ex(3.0, 1.1, 0.16, 0.05, 0.04),
                new T.MeshStandardMaterial({ color: 0x07070c, metalness: 0.9, roughness: 0.2 })
            );
            bz.position.set(0, 0.45, 0.56);
            G.add(bz);

            const cv = document.createElement("canvas");
            cv.width = 640;
            cv.height = 200;
            const c2 = cv.getContext("2d");
            const tx = new T.CanvasTexture(cv);
            tx.encoding = T.sRGBEncoding;
            const scr = new T.Mesh(new T.PlaneGeometry(2.8, 0.88), new T.MeshBasicMaterial({ map: tx, toneMapped: false }));
            scr.position.set(0, 0.45, 0.67);
            G.add(scr);
            const gls = new T.Mesh(
                new T.PlaneGeometry(2.8, 0.88),
                new T.MeshBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.07 })
            );
            gls.position.set(0, 0.45, 0.68);
            G.add(gls);

            [
                [-1.55, 1.0],
                [1.55, 1.0],
                [-1.55, -1.0],
                [1.55, -1.0],
            ].forEach(([x, y]) => {
                const m = new T.Mesh(
                    new T.CylinderGeometry(0.07, 0.07, 0.05, 16),
                    new T.MeshStandardMaterial({ color: 0xa5a5b8, metalness: 1, roughness: 0.3 })
                );
                m.rotation.x = Math.PI / 2;
                m.position.set(x, y, 0.6);
                G.add(m);
            });
            for (let i = 0; i < 5; i++) {
                const m = new T.Mesh(new T.BoxGeometry(0.7, 0.04, 0.02), new T.MeshBasicMaterial({ color: 0x050508 }));
                m.position.set(0.8, -0.38 - i * 0.12, 0.56);
                G.add(m);
            }

            const lc = document.createElement("canvas");
            lc.width = 300;
            lc.height = 64;
            const l2 = lc.getContext("2d");
            l2.fillStyle = "#0a0a10";
            l2.fillRect(0, 0, 300, 64);
            l2.strokeStyle = "#ffffff40";
            l2.strokeRect(1, 1, 298, 62);
            l2.fillStyle = "#c9c6bd";
            l2.font = "700 20px monospace";
            l2.fillText("ROOM JM382D", 16, 28);
            l2.fillStyle = "#ff5d8f";
            l2.font = "700 15px monospace";
            l2.fillText("3 SEATS · NORMAL", 16, 50);
            const pl = new T.Mesh(new T.PlaneGeometry(1.2, 0.26), new T.MeshBasicMaterial({ map: new T.CanvasTexture(lc) }));
            pl.position.set(-0.55, -0.98, 0.56);
            G.add(pl);

            const an = new T.Mesh(
                new T.CylinderGeometry(0.03, 0.03, 0.7, 8),
                new T.MeshStandardMaterial({ color: 0x9a9aae, metalness: 1, roughness: 0.3 })
            );
            an.position.set(-1.3, 1.55, 0);
            G.add(an);
            const tip = new T.Mesh(new T.SphereGeometry(0.07, 12, 12), new T.MeshBasicMaterial({ color: 0xff3355 }));
            tip.position.set(-1.3, 1.92, 0);
            G.add(tip);

            [-1.2, -0.4, 0.5, 1.3].forEach((x) => {
                const m = new T.Mesh(
                    new T.CylinderGeometry(0.11, 0.11, 0.12, 16),
                    new T.MeshStandardMaterial({ color: 0x050508, metalness: 0.8, roughness: 0.4 })
                );
                m.position.set(x, -1.27, 0);
                G.add(m);
            });

            [-1, 1].forEach((sd, k) => {
                const cm = new T.MeshStandardMaterial({ color: 0x1c1c27, metalness: 0.88, roughness: 0.32 });
                const cy = new T.Mesh(new T.CylinderGeometry(0.46, 0.46, 1.9, 36), cm);
                cy.position.set(sd * 2.45, -0.15, -0.1);
                G.add(cy);
                [0.55, -0.55].forEach((yy) => {
                    const tr = new T.Mesh(
                        new T.TorusGeometry(0.47, 0.035, 8, 44),
                        new T.MeshBasicMaterial({ color: k ? 0x7da2ff : 0x34f5a1, toneMapped: false })
                    );
                    tr.rotation.x = Math.PI / 2;
                    tr.position.set(sd * 2.45, yy - 0.15, -0.1);
                    G.add(tr);
                });
                const cap = new T.Mesh(
                    new T.CylinderGeometry(0.2, 0.2, 0.14, 20),
                    new T.MeshStandardMaterial({ color: 0xc8c8d8, metalness: 1, roughness: 0.25 })
                );
                cap.position.set(sd * 2.45, 0.87, -0.1);
                G.add(cap);
                const st = new T.Mesh(
                    new T.BoxGeometry(0.8, 0.2, 0.42),
                    new T.MeshStandardMaterial({ color: 0x14141c, metalness: 0.7, roughness: 0.4 })
                );
                st.position.set(sd * 1.95, 0.45, -0.05);
                G.add(st);
                const st2 = st.clone();
                st2.position.y = -0.65;
                G.add(st2);
            });

            [0x34f5a1, 0xffb547, 0xff5d8f].forEach((c, i) => {
                const m = new T.Mesh(new T.SphereGeometry(0.09, 16, 16), new T.MeshBasicMaterial({ color: c }));
                m.position.set(-1.4 + i * 0.36, -0.62, 0.6);
                G.add(m);
            });

            [
                [-1.2, 0x3dff9a, -1.8],
                [-0.4, 0x7fa6ee, -0.9],
                [0.5, 0xffb020, 0.3],
                [1.3, 0xff4d6d, 1.8],
            ].forEach(([x, c, dx]) => {
                const cu = new T.CatmullRomCurve3([
                    new T.Vector3(x, -1.2, 0),
                    new T.Vector3(x, -1.8, 0.2),
                    new T.Vector3(x + dx * 0.4, -2.3, 0.4),
                    new T.Vector3(x + dx * 0.5, -2.9, 0.1),
                ]);
                G.add(
                    new T.Mesh(
                        new T.TubeGeometry(cu, 28, 0.075, 10),
                        new T.MeshStandardMaterial({ color: c, roughness: 0.42, metalness: 0.1, emissive: c, emissiveIntensity: 0.28 })
                    )
                );
                const tp = new T.Mesh(
                    new T.CylinderGeometry(0.1, 0.1, 0.18, 14),
                    new T.MeshStandardMaterial({ color: 0xc8c8d8, metalness: 1, roughness: 0.25 })
                );
                tp.position.copy(cu.getPoint(1));
                G.add(tp);
            });

            const SH = [0x34f5a1, 0x7da2ff, 0xffb547].map((c, i) => {
                const l = new T.PointLight(c, 1.6, 16);
                sc.add(l);
                const m = new T.Mesh(new T.OctahedronGeometry(0.3), new T.MeshBasicMaterial({ color: c }));
                sc.add(m);
                return { l, m, o: i * 2.094 };
            });

            const pa = new Float32Array(900);
            for (let i = 0; i < 900; i++) {
                pa[i] = (Math.random() - 0.5) * 16;
            }
            const pg = new T.BufferGeometry();
            pg.setAttribute("position", new T.BufferAttribute(pa, 3));
            const pts = new T.Points(pg, new T.PointsMaterial({ size: 0.03, color: 0xffffff, transparent: true, opacity: 0.55 }));
            sc.add(pts);

            const POSE = [
                [3.2, 0.3, 0.95, -0.3, 0, 9.8],
                [-3.2, 0.2, 1, 0.7, 0, 9.2],
                [3.2, 0.2, 1, -0.7, 0, 9.2],
                [-3.1, 1.1, 1.2, 0.45, 0.5, 8.2],
                [0, 1.7, 0.95, 0, 0, 10.2],
            ];
            const COL = ["#ff5d8f", "#34f5a1", "#7da2ff"];
            let lk = "";
            let ap = 0;
            const paint = (gm) => {
                const k = `${gm}:${this.devSeconds}`;
                if (k === lk) {
                    return;
                }
                lk = k;
                const C = COL[gm];
                c2.shadowBlur = 0;
                c2.fillStyle = "#020306";
                c2.fillRect(0, 0, 640, 200);
                const grad = c2.createLinearGradient(0, 0, 0, 200);
                grad.addColorStop(0, `${C}2a`);
                grad.addColorStop(1, "#0000");
                c2.fillStyle = grad;
                c2.fillRect(0, 0, 640, 200);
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

            const t0 = performance.now();
            const loop = () => {
                if (!document.body.contains(el)) {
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
                const xs = Math.min(1, W / H / 1.5);
                G.position.x = Lp(0) * xs;
                G.position.y = Lp(1) + Math.sin(t * 1.2) * 0.12;
                G.scale.setScalar(Lp(2) * 0.72);
                G.rotation.y += (Lp(3) + this.mx * 0.6 + Math.sin(t * 0.5) * 0.15 - G.rotation.y) * 0.08;
                G.rotation.x += (Lp(4) + this.my * 0.4 - G.rotation.x) * 0.08;
                cam.position.z = Lp(5);
                el.style.opacity = String((this.bombFade ?? 1) * (W / H < 0.9 ? 0.45 : 1));
                ed.material.color.set(COL[gm]);
                tip.material.color.setHex(Math.floor(t * 2) % 2 ? 0xff3355 : 0x440011);
                SH.forEach((q, i) => {
                    const a = t * 0.7 + q.o;
                    q.m.position.set(
                        G.position.x + Math.cos(a) * 3.5 * G.scale.x,
                        G.position.y + Math.sin(t * 0.9 + q.o) * 1.3,
                        Math.sin(a) * 3.4
                    );
                    q.m.rotation.x = t;
                    q.m.rotation.y = t * 1.3;
                    q.l.position.copy(q.m.position);
                    q.l.intensity = gm === 0 ? 1.6 : gm - 1 === i ? 4 : 0.5;
                });
                pts.rotation.y = t * 0.03;
                paint(gm);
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
