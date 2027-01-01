/**
 * 3D perspective stage tilt + Canvas 2D holographic particle & shockwave VFX engine.
 * 100% CDN-free, CSP-safe, DOM-safe, respects prefers-reduced-motion.
 */

const ROLE_PALETTES = {
    hacker: ["#3dff9a", "#10b981", "#a7f3d0"],
    analyst: ["#7da2ff", "#38bdf8", "#c7d2fe"],
    agent: ["#ffb020", "#fb923c", "#fde68a"],
    coordinator: ["#00d4ff", "#22d3ee", "#a5f3fc"],
    lobby: ["#ff5d8f", "#7da2ff", "#38e1ff"],
    landing: ["#ff5d8f", "#7da2ff", "#38e1ff"],
};

const EVENT_PALETTES = {
    strike: ["#ff4d6d", "#fb923c", "#ffffff"],
    overheat: ["#ff2a5f", "#ffb020", "#fff1f2"],
    module: ["#34f5a1", "#22d3ee", "#ecfdf5"],
    won: ["#34f5a1", "#38e1ff", "#fde047", "#ffffff"],
    lost: ["#ff4d6d", "#fb7185", "#fb923c", "#fde68a"],
};

const MAX_AMBIENT = 90;
const MAX_BURST = 240;
const MAX_RINGS = 12;

function getPalette() {
    const tab = (document.body?.dataset?.tab || "lobby").toLowerCase();
    return ROLE_PALETTES[tab] || ROLE_PALETTES.lobby;
}

function isReducedMotion() {
    return (
        typeof window !== "undefined" &&
        window.matchMedia &&
        window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
}

function createCanvas(id, zIndex, prepend = false) {
    let c = document.getElementById(id);
    if (!c) {
        c = document.createElement("canvas");
        c.id = id;
        c.setAttribute("aria-hidden", "true");
        c.style.cssText = [
            "position:fixed",
            "inset:0",
            "width:100%",
            "height:100%",
            "pointer-events:none",
            `z-index:${zIndex}`,
        ].join(";");
        if (prepend && document.body.firstChild) {
            document.body.insertBefore(c, document.body.firstChild);
        } else {
            document.body.appendChild(c);
        }
    }
    return c;
}

function initRoomVfx() {
    if (typeof window === "undefined" || typeof document === "undefined") {
        return;
    }
    if (window.__htRoomVfxInit) {
        return;
    }
    window.__htRoomVfxInit = true;

    const reduce = isReducedMotion();
    const bgCanvas = createCanvas("ht-vfx-bg", 0, true);
    const fxCanvas = createCanvas("ht-vfx-fx", 45, false);
    const bgCtx = bgCanvas.getContext("2d");
    const fxCtx = fxCanvas.getContext("2d");
    if (!bgCtx || !fxCtx) {
        return;
    }

    let width = 1;
    let height = 1;
    let dpr = 1;

    const resize = () => {
        dpr = Math.min(window.devicePixelRatio || 1, 1.75);
        width = Math.max(window.innerWidth, 1);
        height = Math.max(window.innerHeight, 1);
        for (const [c, ctx] of [
            [bgCanvas, bgCtx],
            [fxCanvas, fxCtx],
        ]) {
            c.width = Math.floor(width * dpr);
            c.height = Math.floor(height * dpr);
            ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        }
    };
    resize();
    window.addEventListener("resize", resize, { passive: true });

    // Ambient 3D depth motes
    const motes = [];
    const spawnMote = (randomZ = false) => {
        const pal = getPalette();
        return {
            x: (Math.random() - 0.5) * 2.2,
            y: (Math.random() - 0.5) * 1.9,
            z: randomZ ? Math.random() : 1.0,
            speed: 0.08 + Math.random() * 0.16,
            size: 1.0 + Math.random() * 2.2,
            color: pal[Math.floor(Math.random() * pal.length)],
            alpha: 0.25 + Math.random() * 0.5,
        };
    };
    for (let i = 0; i < MAX_AMBIENT; i++) {
        motes.push(spawnMote(true));
    }

    // Burst particles & shockwave rings
    const bursts = [];
    const rings = [];
    const bgRings = [];

    const addBgRing = (x, y, color, maxRadius = 420, lineWidth = 2.5) => {
        if (reduce) {
            return;
        }
        bgRings.push({ x, y, color, radius: 18, maxRadius, lineWidth, life: 0, maxLife: 1.4 });
    };

    const addBurst = (x, y, count, colors, speedScale = 1, gravity = 180) => {
        if (reduce) {
            return;
        }
        for (let i = 0; i < count && bursts.length < MAX_BURST; i++) {
            const angle = Math.random() * Math.PI * 2;
            const speed = (60 + Math.random() * 260) * speedScale;
            bursts.push({
                x,
                y,
                vx: Math.cos(angle) * speed,
                vy: Math.sin(angle) * speed - 40 * speedScale,
                gravity,
                life: 0,
                maxLife: 0.45 + Math.random() * 0.7,
                size: 1.5 + Math.random() * 3.5,
                color: colors[Math.floor(Math.random() * colors.length)],
            });
        }
    };

    const addRing = (x, y, color, maxRadius = 260, lineWidth = 3) => {
        if (reduce || rings.length >= MAX_RINGS) {
            return;
        }
        rings.push({ x, y, color, radius: 12, maxRadius, lineWidth, life: 0, maxLife: 0.72 });
    };

    const triggerShake = (durationMs = 340) => {
        if (reduce) {
            return;
        }
        const shell = document.querySelector(".ht-room-shell") || document.querySelector("main");
        if (!shell) {
            return;
        }
        shell.classList.remove("ht-vfx-shake");
        void shell.offsetWidth;
        shell.classList.add("ht-vfx-shake");
        window.setTimeout(() => shell.classList.remove("ht-vfx-shake"), durationMs + 40);
    };

    const triggerEventVfx = (type) => {
        const cx = width * 0.5;
        const cy = height * 0.44;
        const colors = EVENT_PALETTES[type] || getPalette();
        if (type === "strike") {
            addRing(cx, cy, "#ff4d6d", Math.min(width, height) * 0.52, 4);
            addBurst(cx, cy, 46, colors, 1.3, 240);
            triggerShake(380);
        } else if (type === "overheat") {
            addRing(cx, cy, "#ff2a5f", Math.min(width, height) * 0.65, 5);
            addRing(cx, cy, "#ffb020", Math.min(width, height) * 0.45, 3);
            addBurst(cx, cy, 70, colors, 1.45, 190);
            triggerShake(480);
        } else if (type === "module") {
            addRing(cx, cy, "#34f5a1", Math.min(width, height) * 0.46, 3.5);
            addBurst(cx, cy, 42, colors, 1.05, 80);
        } else if (type === "won") {
            addRing(cx, cy, "#34f5a1", Math.min(width, height) * 0.7, 4);
            addRing(cx, cy, "#38e1ff", Math.min(width, height) * 0.5, 3);
            addBurst(cx * 0.7, cy, 55, colors, 1.3, 120);
            addBurst(cx * 1.3, cy, 55, colors, 1.3, 120);
        } else if (type === "lost") {
            addRing(cx, cy, "#ff4d6d", Math.min(width, height) * 0.78, 6);
            addBurst(cx, cy, 90, colors, 1.7, 260);
            triggerShake(520);
        }
    };

    window.addEventListener("ht:vfx", (evt) => {
        const type = evt?.detail?.type;
        if (type) {
            triggerEventVfx(type);
        }
    });

    // Subtle click sparks on tactile game controls
    document.addEventListener(
        "pointerdown",
        (evt) => {
            if (reduce) {
                return;
            }
            const btn = evt.target?.closest?.("button, .px-btn, .ht-key-btn");
            if (!btn || btn.disabled) {
                return;
            }
            addBurst(evt.clientX, evt.clientY, 10, getPalette(), 0.45, 120);
        },
        { passive: true }
    );

    // Smooth 3D tilt CSS vars (--rx, --ry, --sx, --sy)
    let targetRx = 0;
    let targetRy = 0;
    let curRx = 0;
    let curRy = 0;
    let targetSx = 50;
    let targetSy = 30;
    let curSx = 50;
    let curSy = 30;

    if (!reduce) {
        document.addEventListener(
            "mousemove",
            (evt) => {
                const nx = (evt.clientX / Math.max(width, 1)) * 2 - 1;
                const ny = (evt.clientY / Math.max(height, 1)) * 2 - 1;
                targetRy = nx * 2.1;
                targetRx = -ny * 1.6;
                targetSx = (evt.clientX / Math.max(width, 1)) * 100;
                targetSy = (evt.clientY / Math.max(height, 1)) * 100;
            },
            { passive: true }
        );
    }

    // Subtle rotating holo-ring state
    let rotAngle = 0;
    let lastTs = performance.now();

    const drawStaticBackdrop = () => {
        bgCtx.clearRect(0, 0, width, height);
        // Skip redundant concentric rings & ambient motes when Three.js 3D room is active
        if (document.getElementById("ht-room-gl")) {
            return;
        }
        const pal = getPalette();
        const cx = width * 0.5;
        const cy = height * 0.48;
        // Faint holographic concentric target rings
        bgCtx.save();
        bgCtx.translate(cx, cy);
        const maxR = Math.min(width, height) * 0.44;
        bgCtx.strokeStyle = pal[0];
        bgCtx.globalAlpha = 0.08;
        bgCtx.lineWidth = 1;
        bgCtx.beginPath();
        bgCtx.arc(0, 0, maxR, 0, Math.PI * 2);
        bgCtx.stroke();
        bgCtx.globalAlpha = 0.05;
        bgCtx.setLineDash([8, 12]);
        bgCtx.rotate(rotAngle);
        bgCtx.beginPath();
        bgCtx.arc(0, 0, maxR * 0.78, 0, Math.PI * 2);
        bgCtx.stroke();
        bgCtx.rotate(-rotAngle * 1.8);
        bgCtx.strokeStyle = pal[1] || pal[0];
        bgCtx.setLineDash([3, 9]);
        bgCtx.beginPath();
        bgCtx.arc(0, 0, maxR * 0.56, 0, Math.PI * 2);
        bgCtx.stroke();
        bgCtx.restore();

        // Ambient 3D projected motes
        for (const m of motes) {
            const p = 1 / Math.max(m.z, 0.08);
            const sx = cx + m.x * (width * 0.28) * p * 0.45;
            const sy = cy + m.y * (height * 0.28) * p * 0.45;
            if (sx < -20 || sx > width + 20 || sy < -20 || sy > height + 20) {
                continue;
            }
            const r = Math.min(m.size * (1.2 - m.z * 0.85) * 1.35, 5.2);
            const alpha = m.alpha * (1 - m.z * 0.75);
            bgCtx.save();
            bgCtx.globalAlpha = Math.max(0.05, alpha);
            bgCtx.fillStyle = m.color;
            bgCtx.shadowColor = m.color;
            bgCtx.shadowBlur = r * 4;
            bgCtx.beginPath();
            bgCtx.arc(sx, sy, Math.max(0.6, r), 0, Math.PI * 2);
            bgCtx.fill();
            bgCtx.restore();
        }
    };

    if (reduce) {
        drawStaticBackdrop();
        return;
    }

    const tick = (now) => {
        const dt = Math.min((now - lastTs) / 1000, 0.05);
        lastTs = now;

        const critical = Boolean(document.querySelector(".ht-room-critical"));
        const speedMult = critical ? 2.1 : 1.0;

        // Smooth 3D tilt CSS vars
        curRx += (targetRx - curRx) * 0.08;
        curRy += (targetRy - curRy) * 0.08;
        curSx += (targetSx - curSx) * 0.1;
        curSy += (targetSy - curSy) * 0.1;
        const rootStyle = document.documentElement.style;
        rootStyle.setProperty("--ht-rx", `${curRx.toFixed(3)}deg`);
        rootStyle.setProperty("--ht-ry", `${curRy.toFixed(3)}deg`);
        rootStyle.setProperty("--ht-sx", `${curSx.toFixed(1)}%`);
        rootStyle.setProperty("--ht-sy", `${curSy.toFixed(1)}%`);

        rotAngle += dt * 0.12 * speedMult;

        // Update 3D ambient motes
        for (let i = 0; i < motes.length; i++) {
            const m = motes[i];
            m.z -= m.speed * dt * speedMult;
            if (m.z <= 0.06) {
                motes[i] = spawnMote(false);
            }
        }
        drawStaticBackdrop();

        // Ambient welcome / stage rings drawn BEHIND UI panels
        for (let i = bgRings.length - 1; i >= 0; i--) {
            const ring = bgRings[i];
            ring.life += dt;
            const t = ring.life / ring.maxLife;
            if (t >= 1) {
                bgRings.splice(i, 1);
                continue;
            }
            const eased = 1 - Math.pow(1 - t, 3);
            ring.radius = 18 + ring.maxRadius * eased;
            bgCtx.save();
            bgCtx.globalAlpha = (1 - t) * 0.5;
            bgCtx.strokeStyle = ring.color;
            bgCtx.lineWidth = Math.max(1, ring.lineWidth * (1 - t * 0.5));
            bgCtx.shadowColor = ring.color;
            bgCtx.shadowBlur = 22;
            bgCtx.beginPath();
            bgCtx.arc(ring.x, ring.y, ring.radius, 0, Math.PI * 2);
            bgCtx.stroke();
            bgCtx.restore();
        }

        // Update & draw foreground burst VFX + shockwaves
        fxCtx.clearRect(0, 0, width, height);
        for (let i = rings.length - 1; i >= 0; i--) {
            const ring = rings[i];
            ring.life += dt;
            const t = ring.life / ring.maxLife;
            if (t >= 1) {
                rings.splice(i, 1);
                continue;
            }
            const eased = 1 - Math.pow(1 - t, 3);
            ring.radius = 12 + ring.maxRadius * eased;
            fxCtx.save();
            fxCtx.globalAlpha = (1 - t) * 0.85;
            fxCtx.strokeStyle = ring.color;
            fxCtx.lineWidth = Math.max(1, ring.lineWidth * (1 - t * 0.6));
            fxCtx.shadowColor = ring.color;
            fxCtx.shadowBlur = 18;
            fxCtx.beginPath();
            fxCtx.arc(ring.x, ring.y, ring.radius, 0, Math.PI * 2);
            fxCtx.stroke();
            fxCtx.restore();
        }

        for (let i = bursts.length - 1; i >= 0; i--) {
            const b = bursts[i];
            b.life += dt;
            const t = b.life / b.maxLife;
            if (t >= 1) {
                bursts.splice(i, 1);
                continue;
            }
            b.vy += b.gravity * dt;
            b.x += b.vx * dt;
            b.y += b.vy * dt;
            b.vx *= 0.985;
            fxCtx.save();
            fxCtx.globalAlpha = 1 - t;
            fxCtx.fillStyle = b.color;
            fxCtx.shadowColor = b.color;
            fxCtx.shadowBlur = 12;
            fxCtx.beginPath();
            fxCtx.arc(b.x, b.y, b.size * (1 - t * 0.5), 0, Math.PI * 2);
            fxCtx.fill();
            fxCtx.restore();
        }

        window.requestAnimationFrame(tick);
    };

    // Subtle welcome energy pulse on room load (skipped when Three.js 3D room is active)
    if (!document.getElementById("ht-room-gl")) {
        window.setTimeout(() => {
            const pal = getPalette();
            addBgRing(width * 0.5, height * 0.45, pal[0], Math.min(width, height) * 0.55, 2.5);
        }, 350);
    }

    window.requestAnimationFrame(tick);
}

if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initRoomVfx, { once: true });
} else {
    initRoomVfx();
}
