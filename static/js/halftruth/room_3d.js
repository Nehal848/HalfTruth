/**
 * Industrial Bunker 3D WebGL Room Engine (Three.js, CDN-free, CSP-safe, DOM-safe).
 * Generates procedural PBR CanvasTextures (albedo, bump, roughness, stencils, hazard stripes,
 * server faceplates, blueprints, tactical map) and builds grounded, physically lit 3D rooms
 * with zero floating neon primitives or glowing torus rings.
 */

(function () {
    "use strict";

    if (typeof window === "undefined" || typeof document === "undefined" || !window.THREE) {
        return;
    }
    if (window.__htRoom3dInit) {
        return;
    }
    window.__htRoom3dInit = true;

    const THREE = window.THREE;
    const mount = document.getElementById("ht-room-gl");
    if (!mount) {
        return;
    }

    const role = (document.body.dataset.tab || "lobby").toLowerCase();
    const reduceMotion =
        window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    // Restrained industrial palettes (neutral architecture + subtle role practical light)
    const ROLE_ACCENT = {
        hacker: { light: 0x5ed69c, fog: 0x0b0f10, lamp: 0xdceee8, tint: "#3f9f72" },
        analyst: { light: 0x6ea0db, fog: 0x0b0e14, lamp: 0xdce6f5, tint: "#4b7cb8" },
        agent: { light: 0xd99b43, fog: 0x0f0c09, lamp: 0xf5dfbe, tint: "#c4842f" },
        coordinator: { light: 0x50b8c9, fog: 0x091012, lamp: 0xd8eef2, tint: "#3b92a1" },
        lobby: { light: 0xc97b63, fog: 0x0c0b0e, lamp: 0xf2dfc4, tint: "#b06a54" },
    };
    const theme = ROLE_ACCENT[role] || ROLE_ACCENT.lobby;

    // =========================================================================
    // Procedural PBR Texture Generators (seeded deterministic noise)
    // =========================================================================
    let rngSeed = 4219;
    const rand = () => {
        rngSeed = (rngSeed * 1664525 + 1013904223) >>> 0;
        return rngSeed / 4294967296;
    };

    function mkCanvas(w, h) {
        const c = document.createElement("canvas");
        c.width = w;
        c.height = h;
        return [c, c.getContext("2d")];
    }

    function toTex(canvas, repeatX = 1, repeatY = 1) {
        const t = new THREE.CanvasTexture(canvas);
        t.wrapS = THREE.RepeatWrapping;
        t.wrapT = THREE.RepeatWrapping;
        t.repeat.set(repeatX, repeatY);
        t.anisotropy = 4;
        return t;
    }

    // Worn poured concrete walls (albedo + bump)
    function makeConcreteMats(rx = 3, ry = 1.5) {
        const [ca, ga] = mkCanvas(512, 512);
        const [cb, gb] = mkCanvas(512, 512);
        ga.fillStyle = "#2b2f35";
        ga.fillRect(0, 0, 512, 512);
        gb.fillStyle = "#808080";
        gb.fillRect(0, 0, 512, 512);

        // Speckled aggregate & weathering
        for (let i = 0; i < 9000; i++) {
            const x = rand() * 512;
            const y = rand() * 512;
            const s = 1 + rand() * 3.2;
            const v = Math.floor(32 + rand() * 28);
            ga.fillStyle = `rgba(${v},${v + 2},${v + 5},${0.2 + rand() * 0.25})`;
            ga.fillRect(x, y, s, s);
            const bv = Math.floor(90 + rand() * 90);
            gb.fillStyle = `rgba(${bv},${bv},${bv},0.3)`;
            gb.fillRect(x, y, s, s);
        }
        // Subtle vertical water streaks
        for (let i = 0; i < 24; i++) {
            const x = rand() * 512;
            const w = 4 + rand() * 18;
            const gr = ga.createLinearGradient(0, 0, 0, 320 + rand() * 180);
            gr.addColorStop(0, "rgba(10,12,15,0.28)");
            gr.addColorStop(1, "rgba(10,12,15,0)");
            ga.fillStyle = gr;
            ga.fillRect(x, 0, w, 512);
        }
        // Formwork panel seams & tie-rod holes
        ga.strokeStyle = "rgba(12,14,18,0.65)";
        ga.lineWidth = 3;
        gb.strokeStyle = "#2a2a2a";
        gb.lineWidth = 4;
        for (const p of [0, 256]) {
            ga.beginPath(); ga.moveTo(p, 0); ga.lineTo(p, 512); ga.stroke();
            ga.beginPath(); ga.moveTo(0, p); ga.lineTo(512, p); ga.stroke();
            gb.beginPath(); gb.moveTo(p, 0); gb.lineTo(p, 512); gb.stroke();
            gb.beginPath(); gb.moveTo(0, p); gb.lineTo(512, p); gb.stroke();
        }
        for (const hx of [30, 226, 286, 482]) {
            for (const hy of [34, 222, 290, 478]) {
                ga.fillStyle = "#181a1e";
                ga.beginPath(); ga.arc(hx, hy, 4, 0, Math.PI * 2); ga.fill();
                gb.fillStyle = "#101010";
                gb.beginPath(); gb.arc(hx, hy, 4.5, 0, Math.PI * 2); gb.fill();
            }
        }
        return new THREE.MeshStandardMaterial({
            map: toTex(ca, rx, ry),
            bumpMap: toTex(cb, rx, ry),
            bumpScale: 0.08,
            roughness: 0.9,
            metalness: 0.06,
        });
    }

    // Scuffed tiled concrete / steel floor
    function makeFloorMat(rx = 6, ry = 6) {
        const [ca, ga] = mkCanvas(512, 512);
        const [cb, gb] = mkCanvas(512, 512);
        ga.fillStyle = "#1d2025";
        ga.fillRect(0, 0, 512, 512);
        gb.fillStyle = "#7c7c7c";
        gb.fillRect(0, 0, 512, 512);

        for (let i = 0; i < 6500; i++) {
            const x = rand() * 512;
            const y = rand() * 512;
            const v = Math.floor(20 + rand() * 24);
            ga.fillStyle = `rgba(${v},${v + 1},${v + 3},0.35)`;
            ga.fillRect(x, y, 2 + rand() * 3, 2 + rand() * 3);
        }
        // Subtle floor tile joints
        ga.strokeStyle = "rgba(8,10,12,0.8)";
        ga.lineWidth = 4;
        gb.strokeStyle = "#222222";
        gb.lineWidth = 5;
        for (const p of [0, 128, 256, 384]) {
            ga.beginPath(); ga.moveTo(p, 0); ga.lineTo(p, 512); ga.stroke();
            ga.beginPath(); ga.moveTo(0, p); ga.lineTo(512, p); ga.stroke();
            gb.beginPath(); gb.moveTo(p, 0); gb.lineTo(p, 512); gb.stroke();
            gb.beginPath(); gb.moveTo(0, p); gb.lineTo(512, p); gb.stroke();
        }
        // Subtle scuffed scratches
        ga.strokeStyle = "rgba(110,115,125,0.12)";
        ga.lineWidth = 1;
        for (let i = 0; i < 45; i++) {
            const x = rand() * 512, y = rand() * 512;
            ga.beginPath();
            ga.moveTo(x, y);
            ga.lineTo(x + (rand() - 0.5) * 44, y + (rand() - 0.5) * 44);
            ga.stroke();
        }
        return new THREE.MeshStandardMaterial({
            map: toTex(ca, rx, ry),
            bumpMap: toTex(cb, rx, ry),
            bumpScale: 0.06,
            roughness: 0.68,
            metalness: 0.28,
        });
    }

    // Brushed gunmetal / painted steel with rivets
    function makeBrushedMetalMat(baseHex = "#2f353d", metalness = 0.78, roughness = 0.42, riveted = false) {
        const [ca, ga] = mkCanvas(512, 512);
        const [cb, gb] = mkCanvas(512, 512);
        ga.fillStyle = baseHex;
        ga.fillRect(0, 0, 512, 512);
        gb.fillStyle = "#808080";
        gb.fillRect(0, 0, 512, 512);

        // Subtle directional brushed grain
        for (let y = 0; y < 512; y += 2) {
            const alpha = 0.008 + rand() * 0.024;
            ga.fillStyle = rand() > 0.5 ? `rgba(255,255,255,${alpha})` : `rgba(0,0,0,${alpha * 1.2})`;
            ga.fillRect(0, y, 512, 1.5);
            const bv = 122 + Math.floor(rand() * 14);
            gb.fillStyle = `rgb(${bv},${bv},${bv})`;
            gb.fillRect(0, y, 512, 1);
        }
        // Subtle edge grime
        const eg = ga.createRadialGradient(256, 256, 130, 256, 256, 360);
        eg.addColorStop(0, "rgba(0,0,0,0)");
        eg.addColorStop(1, "rgba(0,0,0,0.34)");
        ga.fillStyle = eg;
        ga.fillRect(0, 0, 512, 512);

        if (riveted) {
            ga.strokeStyle = "rgba(0,0,0,0.45)";
            ga.lineWidth = 3;
            ga.strokeRect(10, 10, 492, 492);
            for (let p = 32; p <= 480; p += 56) {
                for (const [rx, ry] of [[p, 24], [p, 488], [24, p], [488, p]]) {
                    ga.fillStyle = "rgba(255,255,255,0.2)";
                    ga.beginPath(); ga.arc(rx - 1, ry - 1, 4, 0, Math.PI * 2); ga.fill();
                    ga.fillStyle = "rgba(0,0,0,0.55)";
                    ga.beginPath(); ga.arc(rx + 1, ry + 1, 4, 0, Math.PI * 2); ga.fill();
                    gb.fillStyle = "#e0e0e0";
                    gb.beginPath(); gb.arc(rx, ry, 4.5, 0, Math.PI * 2); gb.fill();
                }
            }
        }
        return new THREE.MeshStandardMaterial({
            map: toTex(ca, 1, 1),
            bumpMap: toTex(cb, 1, 1),
            bumpScale: 0.014,
            metalness,
            roughness,
        });
    }

    // Worn industrial hazard stripe decal
    function makeHazardMat(rx = 3) {
        const [c, g] = mkCanvas(256, 64);
        g.fillStyle = "#b58524";
        g.fillRect(0, 0, 256, 64);
        g.fillStyle = "#141619";
        for (let x = -64; x < 320; x += 48) {
            g.beginPath();
            g.moveTo(x, 0); g.lineTo(x + 24, 0); g.lineTo(x - 16, 64); g.lineTo(x - 40, 64);
            g.closePath();
            g.fill();
        }
        // Scuffs
        for (let i = 0; i < 600; i++) {
            g.fillStyle = `rgba(20,20,22,${rand() * 0.25})`;
            g.fillRect(rand() * 256, rand() * 64, 2 + rand() * 4, 1 + rand() * 2);
        }
        return new THREE.MeshStandardMaterial({
            map: toTex(c, rx, 1),
            roughness: 0.72,
            metalness: 0.18,
        });
    }

    // Realistic stamped stencil label plate
    function makeStencilMat(title, subtitle = "", bg = "#25292f", fg = "#c9ced6") {
        const [c, g] = mkCanvas(512, 160);
        g.fillStyle = bg;
        g.fillRect(0, 0, 512, 160);
        g.strokeStyle = "rgba(255,255,255,0.16)";
        g.lineWidth = 4;
        g.strokeRect(8, 8, 496, 144);
        g.fillStyle = fg;
        g.font = "bold 46px monospace";
        g.textAlign = "center";
        g.fillText(title, 256, subtitle ? 78 : 96);
        if (subtitle) {
            g.fillStyle = "#c99636";
            g.font = "bold 22px monospace";
            g.fillText(subtitle, 256, 122);
        }
        // Subtle weathering
        for (let i = 0; i < 700; i++) {
            g.fillStyle = `rgba(0,0,0,${rand() * 0.18})`;
            g.fillRect(rand() * 512, rand() * 160, 2, 2);
        }
        return new THREE.MeshStandardMaterial({
            map: toTex(c, 1, 1),
            roughness: 0.58,
            metalness: 0.45,
        });
    }

    // Realistic perforated 19-inch server rack faceplate
    function makeServerRackMat(unitLabel = "RACK-01") {
        const [c, g] = mkCanvas(256, 512);
        g.fillStyle = "#171a1f";
        g.fillRect(0, 0, 256, 512);
        // Side rail ears
        g.fillStyle = "#262b33";
        g.fillRect(0, 0, 18, 512);
        g.fillRect(238, 0, 18, 512);
        // Blade slots
        for (let y = 18; y < 480; y += 46) {
            g.fillStyle = "#101216";
            g.fillRect(22, y, 212, 38);
            g.strokeStyle = "#333944";
            g.lineWidth = 1.5;
            g.strokeRect(22, y, 212, 38);
            // Perforated vent slots
            g.fillStyle = "#08090c";
            for (let vx = 30; vx < 178; vx += 10) {
                for (let vy = y + 8; vy < y + 32; vy += 6) {
                    g.fillRect(vx, vy, 6, 3);
                }
            }
            // Drive latch
            g.fillStyle = "#39404b";
            g.fillRect(186, y + 8, 38, 22);
            // Small status LED
            g.fillStyle = rand() > 0.35 ? "#38b377" : "#c78d2e";
            g.fillRect(204, y + 16, 6, 6);
        }
        g.fillStyle = "#8a94a3";
        g.font = "bold 16px monospace";
        g.textAlign = "center";
        g.fillText(unitLabel, 128, 498);
        return new THREE.MeshStandardMaterial({
            map: toTex(c, 1, 1),
            metalness: 0.72,
            roughness: 0.45,
        });
    }

    // Phosphor CRT terminal screen texture
    function makeCrtMat() {
        const [c, g] = mkCanvas(512, 320);
        g.fillStyle = "#06140e";
        g.fillRect(0, 0, 512, 320);
        g.fillStyle = "#48c98a";
        g.font = "18px monospace";
        const lines = [
            "HALFTRUTH NODE // SUBLEVEL 04",
            "> link status: ENCRYPTED",
            "> carrier lock: 42.8 MHz",
            "> diag: STANDING BY",
            "> scan: BUFFER READY",
            "──────────────────────────────",
            "0x4A 9F 12 C0 88 31 [SYNC]",
            "0xE1 30 34 39 32 37 [DATA]",
            "> _",
        ];
        lines.forEach((line, idx) => {
            g.globalAlpha = idx === 8 ? 0.95 : 0.72;
            g.fillText(line, 24, 42 + idx * 30);
        });
        g.globalAlpha = 0.16;
        g.fillStyle = "#000000";
        for (let y = 0; y < 320; y += 4) {
            g.fillRect(0, y, 512, 2);
        }
        const tex = toTex(c, 1, 1);
        return new THREE.MeshStandardMaterial({
            map: tex,
            emissive: 0x1d7049,
            emissiveMap: tex,
            emissiveIntensity: 0.85,
            roughness: 0.2,
            metalness: 0.1,
        });
    }

    // Drafting table illuminated blueprint map
    function makeBlueprintMat() {
        const [c, g] = mkCanvas(512, 384);
        g.fillStyle = "#162d4d";
        g.fillRect(0, 0, 512, 384);
        g.strokeStyle = "rgba(155, 198, 255, 0.22)";
        g.lineWidth = 1;
        for (let x = 0; x <= 512; x += 24) {
            g.beginPath(); g.moveTo(x, 0); g.lineTo(x, 384); g.stroke();
        }
        for (let y = 0; y <= 384; y += 24) {
            g.beginPath(); g.moveTo(0, y); g.lineTo(512, y); g.stroke();
        }
        g.strokeStyle = "rgba(215, 232, 255, 0.75)";
        g.lineWidth = 2.5;
        g.strokeRect(22, 22, 468, 340);
        // Technical wiring schematic diagram
        g.strokeRect(64, 72, 180, 128);
        g.beginPath(); g.arc(360, 136, 56, 0, Math.PI * 2); g.stroke();
        g.beginPath(); g.moveTo(244, 136); g.lineTo(304, 136); g.stroke();
        for (let i = 0; i < 5; i++) {
            const yy = 92 + i * 22;
            g.beginPath(); g.moveTo(86, yy); g.lineTo(222, yy); g.stroke();
        }
        g.fillStyle = "#d9e8ff";
        g.font = "bold 16px monospace";
        g.fillText("SCHEMATIC REV-4 // MK-IV", 64, 248);
        g.font = "13px monospace";
        g.fillStyle = "rgba(217,232,255,0.75)";
        g.fillText("VERIFY SERIAL BEFORE DISARM", 64, 276);
        g.strokeRect(306, 258, 150, 74);
        g.fillText("CLASSIFIED", 336, 300);
        const tex = toTex(c, 1, 1);
        return new THREE.MeshStandardMaterial({
            map: tex,
            emissive: 0x1e406d,
            emissiveMap: tex,
            emissiveIntensity: 0.45,
            roughness: 0.65,
            metalness: 0.05,
        });
    }

    // Round steel briefing map surface for Lobby
    function makeBriefingTableMat() {
        const [c, g] = mkCanvas(512, 512);
        g.fillStyle = "#22262b";
        g.fillRect(0, 0, 512, 512);
        g.strokeStyle = "rgba(185, 198, 214, 0.25)";
        g.lineWidth = 2;
        for (const r of [60, 120, 180, 232]) {
            g.beginPath(); g.arc(256, 256, r, 0, Math.PI * 2); g.stroke();
        }
        g.beginPath(); g.moveTo(256, 20); g.lineTo(256, 492); g.stroke();
        g.beginPath(); g.moveTo(20, 256); g.lineTo(492, 256); g.stroke();
        g.fillStyle = "#9aa4b2";
        g.font = "bold 18px monospace";
        g.textAlign = "center";
        g.fillText("SECTOR 04 BRIEFING", 256, 210);
        g.fillStyle = "#c98c3c";
        g.font = "bold 14px monospace";
        g.fillText("EYES ONLY", 256, 316);
        return new THREE.MeshStandardMaterial({
            map: toTex(c, 1, 1),
            metalness: 0.6,
            roughness: 0.48,
        });
    }

    // =========================================================================
    // Renderer, Scene & Cinematic Practical Lighting
    // =========================================================================
    let renderer;
    try {
        renderer = new THREE.WebGLRenderer({ antialias: true, powerPreference: "high-performance" });
    } catch (_err) {
        return;
    }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.setClearColor(theme.fog, 1);
    if (THREE.ACESFilmicToneMapping) {
        renderer.toneMapping = THREE.ACESFilmicToneMapping;
        renderer.toneMappingExposure = 1.18;
    }
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    mount.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(theme.fog, 0.044);

    const camera = new THREE.PerspectiveCamera(46, window.innerWidth / Math.max(window.innerHeight, 1), 0.1, 70);

    // Moody realistic bunker lighting: cool weak fill + warm practical overhead lamp + subtle role rim
    scene.add(new THREE.AmbientLight(0x4b5563, 0.45));
    scene.add(new THREE.HemisphereLight(0x7c8ea8, 0x161412, 0.42));

    const overheadSpot = new THREE.SpotLight(theme.lamp, 5.2, 26, Math.PI / 3.4, 0.55, 1.35);
    overheadSpot.position.set(0.4, 6.2, 1.6);
    overheadSpot.target.position.set(0, -0.5, -1.5);
    overheadSpot.castShadow = true;
    overheadSpot.shadow.mapSize.width = 1024;
    overheadSpot.shadow.mapSize.height = 1024;
    scene.add(overheadSpot);
    scene.add(overheadSpot.target);

    const roleRim = new THREE.PointLight(theme.light, 1.9, 18, 1.7);
    roleRim.position.set(-4.8, 2.8, -3.8);
    scene.add(roleRim);

    const backFill = new THREE.PointLight(0x889ab5, 1.1, 18, 1.6);
    backFill.position.set(5.0, 2.6, 2.5);
    scene.add(backFill);

    // Shared realistic materials
    const concreteWallMat = makeConcreteMats(4, 1.6);
    const floorMat = makeFloorMat(6, 6);
    const steelMat = makeBrushedMetalMat("#2e343c", 0.78, 0.44, true);
    const darkSteelMat = makeBrushedMetalMat("#1a1e24", 0.85, 0.36, false);
    const oliveSteelMat = makeBrushedMetalMat("#3a4236", 0.42, 0.58, true);
    const brassMat = new THREE.MeshStandardMaterial({ color: 0xb68b42, metalness: 0.9, roughness: 0.28 });
    const hazardMat = makeHazardMat(4);
    const warmBulbMat = new THREE.MeshBasicMaterial({ color: theme.lamp });

    // =========================================================================
    // 1. Grounded Enclosed Concrete Bunker Architecture
    // =========================================================================
    const floor = new THREE.Mesh(new THREE.PlaneGeometry(34, 34), floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -2.2;
    floor.receiveShadow = true;
    scene.add(floor);

    // Back poured-concrete bunker wall with steel bulkhead door frame
    const backWall = new THREE.Mesh(new THREE.BoxGeometry(28, 11, 0.8), concreteWallMat);
    backWall.position.set(0, 3.2, -9.8);
    backWall.receiveShadow = true;
    scene.add(backWall);

    // Bulkhead doorway recess
    const doorFrame = new THREE.Mesh(new THREE.BoxGeometry(4.2, 5.4, 0.5), darkSteelMat);
    doorFrame.position.set(0, 0.5, -9.3);
    scene.add(doorFrame);
    const doorLeaf = new THREE.Mesh(new THREE.BoxGeometry(3.4, 4.9, 0.25), steelMat);
    doorLeaf.position.set(0, 0.45, -9.2);
    scene.add(doorLeaf);
    const doorSign = new THREE.Mesh(
        new THREE.PlaneGeometry(2.2, 0.68),
        makeStencilMat("SECTOR 04", "RESTRICTED ACCESS")
    );
    doorSign.position.set(0, 3.55, -8.92);
    scene.add(doorSign);

    // Side walls, heavy structural I-beam ribs, horizontal steel conduits, hazard baseboard
    for (const side of [-1, 1]) {
        const wall = new THREE.Mesh(new THREE.BoxGeometry(0.8, 11, 22), concreteWallMat);
        wall.position.set(side * 9.8, 3.2, -1);
        wall.receiveShadow = true;
        scene.add(wall);

        const baseHazard = new THREE.Mesh(new THREE.BoxGeometry(0.18, 0.28, 22), hazardMat);
        baseHazard.position.set(side * 9.35, -2.06, -1);
        scene.add(baseHazard);

        for (let z = -8; z <= 6; z += 4.5) {
            const rib = new THREE.Mesh(new THREE.BoxGeometry(0.75, 11, 0.65), darkSteelMat);
            rib.position.set(side * 9.25, 3.2, z);
            scene.add(rib);
        }
        // Wall steel pipe conduits
        for (const py of [1.8, 2.35, 4.8]) {
            const pipe = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 21, 12), steelMat);
            pipe.rotation.x = Math.PI / 2;
            pipe.position.set(side * 9.15, py, -1);
            scene.add(pipe);
        }
    }

    // Ceiling slab & overhead cage fluorescent lamp fixture
    const ceiling = new THREE.Mesh(new THREE.PlaneGeometry(28, 24), concreteWallMat);
    ceiling.rotation.x = Math.PI / 2;
    ceiling.position.set(0, 7.6, -1);
    scene.add(ceiling);

    for (const z of [-4.5, 0.6]) {
        const truss = new THREE.Mesh(new THREE.BoxGeometry(19.5, 0.45, 0.45), darkSteelMat);
        truss.position.set(0, 7.1, z);
        scene.add(truss);

        const housing = new THREE.Mesh(new THREE.BoxGeometry(3.8, 0.18, 0.55), darkSteelMat);
        housing.position.set(0, 6.42, z);
        scene.add(housing);
        const tube = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.08, 0.18), warmBulbMat);
        tube.position.set(0, 6.3, z);
        scene.add(tube);
        // Hanging steel rods
        for (const rx of [-1.4, 1.4]) {
            const rod = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 0.72, 6), darkSteelMat);
            rod.position.set(rx, 6.82, z);
            scene.add(rod);
        }
    }

    // Helper: heavy industrial steel workbench grounded on floor
    function addWorkbench(w = 6.6, d = 3.2, zPos = -1.6) {
        const tableTopY = -0.35;
        const top = new THREE.Mesh(new THREE.BoxGeometry(w, 0.22, d), steelMat);
        top.position.set(0, tableTopY, zPos);
        top.castShadow = true;
        top.receiveShadow = true;
        scene.add(top);

        // Front hazard bumper trim
        const lip = new THREE.Mesh(new THREE.BoxGeometry(w + 0.04, 0.12, 0.06), hazardMat);
        lip.position.set(0, tableTopY, zPos + d / 2 + 0.01);
        scene.add(lip);

        // 4 sturdy steel legs touching floor (-2.2)
        const legH = tableTopY - (-2.2) - 0.11;
        for (const lx of [-w / 2 + 0.35, w / 2 - 0.35]) {
            for (const lz of [-d / 2 + 0.32, d / 2 - 0.32]) {
                const leg = new THREE.Mesh(new THREE.BoxGeometry(0.24, legH, 0.24), darkSteelMat);
                leg.position.set(lx, -2.2 + legH / 2, zPos + lz);
                leg.castShadow = true;
                scene.add(leg);
            }
        }
        // Lower crossbar shelf
        const shelf = new THREE.Mesh(new THREE.BoxGeometry(w - 0.6, 0.08, d - 0.6), darkSteelMat);
        shelf.position.set(0, -1.65, zPos);
        scene.add(shelf);
        return tableTopY + 0.11;
    }

    // =========================================================================
    // 2. Grounded Role-Specific Industrial Props (No Neon Primitives!)
    // =========================================================================
    const animRefs = {
        fan: null,
        coolantMat: null,
        bombLedMat: null,
        serverLeds: [],
    };

    if (role === "agent") {
        const topY = addWorkbench(6.8, 3.3, -1.4);

        // Heavy olive-drab & riveted gunmetal ordnance briefcase resting flat on workbench
        const caseGroup = new THREE.Group();
        caseGroup.position.set(0, topY, -1.2);
        caseGroup.rotation.y = -0.1;
        scene.add(caseGroup);

        const body = new THREE.Mesh(new THREE.BoxGeometry(3.8, 1.35, 2.1), oliveSteelMat);
        body.position.y = 0.675;
        body.castShadow = true;
        body.receiveShadow = true;
        caseGroup.add(body);

        // Recessed front steel instrument faceplate
        const face = new THREE.Mesh(new THREE.BoxGeometry(3.46, 1.05, 0.08), darkSteelMat);
        face.position.set(0, 0.68, 1.04);
        caseGroup.add(face);

        // Corner bumper guards & brass latches
        for (const cx of [-1.85, 1.85]) {
            const bumper = new THREE.Mesh(new THREE.BoxGeometry(0.18, 1.4, 2.18), darkSteelMat);
            bumper.position.set(cx, 0.68, 0);
            caseGroup.add(bumper);
        }
        for (const lx of [-1.05, 1.05]) {
            const latch = new THREE.Mesh(new THREE.BoxGeometry(0.28, 0.24, 0.12), brassMat);
            latch.position.set(lx, 1.34, 1.06);
            caseGroup.add(latch);
        }

        // Stamped top stencil decal
        const stencil = new THREE.Mesh(
            new THREE.PlaneGeometry(2.6, 0.78),
            makeStencilMat("MK-IV", "ORDNANCE // DISARM ONLY", "#343b30", "#d4d0c5")
        );
        stencil.rotation.x = -Math.PI / 2;
        stencil.position.set(0, 1.36, -0.05);
        caseGroup.add(stencil);

        // 5 matte rubber-insulated curved wires plugged into hex brass glands
        const cableHexes = [0x9e2a2b, 0x2a4d7d, 0xc49a2a, 0xd2d0c8, 0x1e2024];
        for (let i = 0; i < 5; i++) {
            const x = -1.2 + i * 0.6;
            const curve = new THREE.CatmullRomCurve3([
                new THREE.Vector3(x, 0.34, 1.08),
                new THREE.Vector3(x + (i % 2 ? 0.14 : -0.14), 0.7, 1.62 + (i % 3) * 0.1),
                new THREE.Vector3(x, 1.02, 1.08),
            ]);
            const cable = new THREE.Mesh(
                new THREE.TubeGeometry(curve, 24, 0.058, 12, false),
                new THREE.MeshStandardMaterial({
                    color: cableHexes[i],
                    roughness: 0.72,
                    metalness: 0.06,
                })
            );
            cable.castShadow = true;
            caseGroup.add(cable);

            for (const yy of [0.34, 1.02]) {
                const nut = new THREE.Mesh(new THREE.CylinderGeometry(0.11, 0.11, 0.16, 6), brassMat);
                nut.rotation.x = Math.PI / 2;
                nut.position.set(x, yy, 1.08);
                caseGroup.add(nut);
            }
        }

        // Physical armed indicator beacon dome + steel guard ring
        const guard = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.24, 0.1, 16), darkSteelMat);
        guard.position.set(1.45, 1.38, 0.55);
        caseGroup.add(guard);
        const ledMat = new THREE.MeshStandardMaterial({
            color: 0xd9483b,
            emissive: 0xd9483b,
            emissiveIntensity: 1.4,
            roughness: 0.25,
        });
        const dome = new THREE.Mesh(new THREE.SphereGeometry(0.15, 16, 12), ledMat);
        dome.position.set(1.45, 1.45, 0.55);
        caseGroup.add(dome);
        animRefs.bombLedMat = ledMat;

        // Grounded steel toolbox clutter to the left
        const toolbox = new THREE.Mesh(new THREE.BoxGeometry(1.1, 0.65, 0.78), darkSteelMat);
        toolbox.position.set(-2.55, topY + 0.325, -1.65);
        toolbox.rotation.y = 0.28;
        toolbox.castShadow = true;
        scene.add(toolbox);
    } else if (role === "hacker") {
        // Real 19-inch bolted steel server racks lining left & right walls
        for (const side of [-1, 1]) {
            for (let i = 0; i < 3; i++) {
                const rackMat = makeServerRackMat(`U-${side < 0 ? "A" : "B"}${i + 1}`);
                const rack = new THREE.Mesh(
                    new THREE.BoxGeometry(1.55, 4.6, 1.35),
                    [darkSteelMat, darkSteelMat, darkSteelMat, darkSteelMat, rackMat, darkSteelMat]
                );
                rack.position.set(side * 4.5, 0.1, -4.4 + i * 2.15);
                rack.rotation.y = -side * 0.22;
                rack.castShadow = true;
                rack.receiveShadow = true;
                scene.add(rack);

                // Blinking tiny hardware activity LEDs
                for (let row = 0; row < 4; row++) {
                    const lm = new THREE.MeshBasicMaterial({ color: 0x38b377 });
                    const led = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.04, 0.04), lm);
                    led.position.set(side * 4.5 + (side < 0 ? 0.22 : -0.22), -0.9 + row * 0.85, -4.4 + i * 2.15 + 0.7);
                    scene.add(led);
                    animRefs.serverLeds.push({ mat: lm, phase: side * 2 + i * 1.4 + row * 0.8 });
                }
            }
        }

        // Overhead steel cable tray bridge spanning across server aisle
        const tray = new THREE.Mesh(new THREE.BoxGeometry(10.5, 0.18, 1.1), darkSteelMat);
        tray.position.set(0, 3.8, -3.2);
        scene.add(tray);

        // Grounded retro steel desk with real CRT monitor showing phosphor green diagnostics
        const topY = addWorkbench(4.2, 2.2, -1.6);
        const crtBody = new THREE.Mesh(new THREE.BoxGeometry(2.35, 1.65, 1.45), darkSteelMat);
        crtBody.position.set(0, topY + 0.825, -1.75);
        crtBody.castShadow = true;
        scene.add(crtBody);
        const crtScreen = new THREE.Mesh(new THREE.PlaneGeometry(2.02, 1.32), makeCrtMat());
        crtScreen.position.set(0, topY + 0.84, -1.01);
        scene.add(crtScreen);
        const kb = new THREE.Mesh(new THREE.BoxGeometry(1.75, 0.1, 0.56), steelMat);
        kb.position.set(0, topY + 0.05, -0.78);
        kb.rotation.x = 0.08;
        scene.add(kb);
    } else if (role === "coordinator") {
        // Bolted industrial pressure-vessel reactor tank grounded on concrete plinth
        const plinth = new THREE.Mesh(new THREE.CylinderGeometry(2.7, 3.1, 0.45, 24), darkSteelMat);
        plinth.position.set(0, -1.98, -2.0);
        plinth.receiveShadow = true;
        scene.add(plinth);
        const plinthHazard = new THREE.Mesh(new THREE.CylinderGeometry(2.74, 2.74, 0.16, 24), hazardMat);
        plinthHazard.position.set(0, -1.82, -2.0);
        scene.add(plinthHazard);

        // Coolant glass sight column inside reinforced steel cage
        const coolantMat = new THREE.MeshStandardMaterial({
            color: 0x3b8ea5,
            emissive: 0x1b6880,
            emissiveIntensity: 1.0,
            roughness: 0.18,
            metalness: 0.15,
            transparent: true,
            opacity: 0.88,
        });
        const core = new THREE.Mesh(new THREE.CylinderGeometry(0.92, 0.92, 4.4, 24), coolantMat);
        core.position.set(0, 0.42, -2.0);
        scene.add(core);
        animRefs.coolantMat = coolantMat;

        // Heavy steel top & bottom caps + vertical cage bars
        for (const cy of [-1.62, 2.62]) {
            const cap = new THREE.Mesh(new THREE.CylinderGeometry(1.55, 1.55, 0.42, 24), steelMat);
            cap.position.set(0, cy, -2.0);
            cap.castShadow = true;
            scene.add(cap);
        }
        for (let i = 0; i < 6; i++) {
            const a = (i / 6) * Math.PI * 2;
            const bar = new THREE.Mesh(new THREE.CylinderGeometry(0.08, 0.08, 4.2, 10), darkSteelMat);
            bar.position.set(Math.cos(a) * 1.42, 0.5, -2.0 + Math.sin(a) * 1.42);
            bar.castShadow = true;
            scene.add(bar);
        }

        // Real flanged cooling pipes feeding 3 steel exhaust manifolds
        for (let v = 0; v < 3; v++) {
            const x = -3.4 + v * 3.4;
            if (v !== 1) {
                const tank = new THREE.Mesh(new THREE.CylinderGeometry(0.68, 0.78, 3.8, 18), steelMat);
                tank.position.set(x, -0.3, -2.7);
                tank.castShadow = true;
                scene.add(tank);
                const band = new THREE.Mesh(new THREE.CylinderGeometry(0.76, 0.76, 0.22, 18), hazardMat);
                band.position.set(x, 0.85, -2.7);
                scene.add(band);
            }
        }

        // Industrial caged exhaust fan mounted above reactor cap
        const shroud = new THREE.Mesh(new THREE.TorusGeometry(1.45, 0.16, 12, 32), darkSteelMat);
        shroud.position.set(0, 3.7, -1.9);
        scene.add(shroud);
        const fan = new THREE.Group();
        fan.position.set(0, 3.7, -1.9);
        for (let b = 0; b < 5; b++) {
            const a = (b / 5) * Math.PI * 2;
            const blade = new THREE.Mesh(new THREE.BoxGeometry(0.32, 1.25, 0.05), steelMat);
            blade.position.set(Math.cos(a) * 0.65, Math.sin(a) * 0.65, 0);
            blade.rotation.z = a + Math.PI / 2;
            blade.rotation.y = 0.4;
            fan.add(blade);
        }
        scene.add(fan);
        animRefs.fan = fan;
    } else if (role === "analyst") {
        // Heavy slate-topped architectural drafting table with real illuminated blueprint
        const topY = addWorkbench(6.4, 3.4, -1.5);
        const bp = new THREE.Mesh(new THREE.PlaneGeometry(4.6, 2.75), makeBlueprintMat());
        bp.rotation.x = -Math.PI / 2;
        bp.position.set(0, topY + 0.015, -1.45);
        scene.add(bp);

        // Stacked manual binders & brass desk lamp
        for (let i = 0; i < 3; i++) {
            const binder = new THREE.Mesh(
                new THREE.BoxGeometry(0.88, 0.12, 1.15),
                new THREE.MeshStandardMaterial({
                    color: i === 1 ? 0x3b485a : 0x2a2f36,
                    roughness: 0.78,
                    metalness: 0.12,
                })
            );
            binder.position.set(-2.45 + i * 0.05, topY + 0.06 + i * 0.125, -1.95);
            binder.rotation.y = (i - 1) * 0.14;
            binder.castShadow = true;
            scene.add(binder);
        }
        const lampBase = new THREE.Mesh(new THREE.CylinderGeometry(0.28, 0.34, 0.1, 16), brassMat);
        lampBase.position.set(2.55, topY + 0.05, -2.25);
        scene.add(lampBase);
        const lampArm = new THREE.Mesh(new THREE.CylinderGeometry(0.04, 0.04, 1.65, 8), darkSteelMat);
        lampArm.position.set(2.38, topY + 0.85, -2.0);
        lampArm.rotation.z = 0.25;
        lampArm.rotation.x = 0.25;
        scene.add(lampArm);
        const lampShade = new THREE.Mesh(new THREE.ConeGeometry(0.45, 0.36, 16, 1, true), darkSteelMat);
        lampShade.position.set(2.05, topY + 1.58, -1.72);
        lampShade.rotation.z = 0.35;
        scene.add(lampShade);
    } else {
        // Squad Lobby: Round bolted steel briefing table under warm industrial dome lamp
        const tableBase = new THREE.Mesh(new THREE.CylinderGeometry(1.1, 1.65, 1.65, 20), darkSteelMat);
        tableBase.position.set(0, -1.38, -1.6);
        tableBase.castShadow = true;
        scene.add(tableBase);

        const tableTop = new THREE.Mesh(
            new THREE.CylinderGeometry(2.85, 2.85, 0.22, 40),
            [steelMat, makeBriefingTableMat(), darkSteelMat]
        );
        tableTop.position.set(0, -0.45, -1.6);
        tableTop.rotation.y = Math.PI / 2;
        tableTop.castShadow = true;
        tableTop.receiveShadow = true;
        scene.add(tableTop);

        // 4 grounded steel operator stools around table with small muted role seat strips
        const seatColors = [0x3d9970, 0x4b7cb8, 0xc4842f, 0x3b92a1];
        for (let i = 0; i < 4; i++) {
            const a = (i / 4) * Math.PI * 2 + Math.PI / 4;
            const sx = Math.cos(a) * 3.85;
            const sz = -1.6 + Math.sin(a) * 3.2;
            const stem = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.2, 1.25, 10), darkSteelMat);
            stem.position.set(sx, -1.58, sz);
            scene.add(stem);
            const cushion = new THREE.Mesh(new THREE.CylinderGeometry(0.5, 0.48, 0.16, 18), steelMat);
            cushion.position.set(sx, -0.92, sz);
            scene.add(cushion);
            const tag = new THREE.Mesh(
                new THREE.CylinderGeometry(0.51, 0.51, 0.05, 18),
                new THREE.MeshBasicMaterial({ color: seatColors[i] })
            );
            tag.position.set(sx, -0.99, sz);
            scene.add(tag);
        }
    }

    // Subtle floating dust motes caught in the warm overhead lamp cone
    const dustCount = 120;
    const dustPos = new Float32Array(dustCount * 3);
    for (let i = 0; i < dustCount; i++) {
        dustPos[i * 3] = (rand() - 0.5) * 14;
        dustPos[i * 3 + 1] = -1.6 + rand() * 7.8;
        dustPos[i * 3 + 2] = -7 + rand() * 11;
    }
    const dustGeo = new THREE.BufferGeometry();
    dustGeo.setAttribute("position", new THREE.BufferAttribute(dustPos, 3));
    const dust = new THREE.Points(
        dustGeo,
        new THREE.PointsMaterial({ color: 0xe2d8c5, size: 0.055, transparent: true, opacity: 0.36 })
    );
    scene.add(dust);

    // Subtle spark burst feedback on strike / overheat
    let shakePower = 0;
    window.addEventListener("ht:vfx", (evt) => {
        const type = evt?.detail?.type;
        if (type === "strike" || type === "overheat" || type === "lost") {
            shakePower = type === "strike" ? 0.16 : 0.28;
        }
    });

    // =========================================================================
    // Camera Parallax + Full 3D Orbit Inspect Mode
    // =========================================================================
    let inspect3D = false;
    let orbitYaw = 0;
    let orbitPitch = 0.22;
    let orbitDist = 8.4;
    let mouseX = 0;
    let mouseY = 0;
    let dragging = false;
    let lastPX = 0;
    let lastPY = 0;

    const setInspectMode = (enabled) => {
        inspect3D = Boolean(enabled);
        document.body.classList.toggle("ht-inspect-3d", inspect3D);
        window.dispatchEvent(new CustomEvent("ht-inspect3d", { detail: { active: inspect3D } }));
    };
    window.htToggle3DInspect = () => setInspectMode(!inspect3D);
    window.addEventListener("keydown", (e) => {
        if (e.altKey && e.key === "3") setInspectMode(!inspect3D);
        else if (e.key === "Escape" && inspect3D) setInspectMode(false);
    });

    window.addEventListener(
        "mousemove",
        (e) => {
            mouseX = (e.clientX / Math.max(window.innerWidth, 1)) * 2 - 1;
            mouseY = (e.clientY / Math.max(window.innerHeight, 1)) * 2 - 1;
            if (inspect3D && dragging) {
                orbitYaw -= (e.clientX - lastPX) * 0.008;
                orbitPitch = Math.max(-0.08, Math.min(0.95, orbitPitch + (e.clientY - lastPY) * 0.006));
                lastPX = e.clientX;
                lastPY = e.clientY;
            }
        },
        { passive: true }
    );
    window.addEventListener("pointerdown", (e) => {
        if (!inspect3D || (e.target && e.target.closest && e.target.closest("button, a, input"))) return;
        dragging = true;
        lastPX = e.clientX;
        lastPY = e.clientY;
    });
    window.addEventListener("pointerup", () => { dragging = false; });
    window.addEventListener(
        "wheel",
        (e) => { if (inspect3D) orbitDist = Math.max(3.8, Math.min(12.5, orbitDist + e.deltaY * 0.006)); },
        { passive: true }
    );
    window.addEventListener(
        "resize",
        () => {
            camera.aspect = window.innerWidth / Math.max(window.innerHeight, 1);
            camera.updateProjectionMatrix();
            renderer.setSize(window.innerWidth, window.innerHeight);
        },
        { passive: true }
    );

    const getStoreState = () => {
        try {
            const st = window.Alpine && window.Alpine.store ? window.Alpine.store("ht") : null;
            if (!st) return { heat: 35, strikes: 0, critical: false, commsOnline: true };
            const heat = Number(st.state?.environment?.heat?.value ?? 35);
            return {
                heat,
                strikes: Number(st.strikes ?? 0),
                critical: Boolean(st.timeCritical) || heat >= 85,
                commsOnline: st.state?.systems ? Boolean(st.state.systems.comms_online) : true,
            };
        } catch (_err) {
            return { heat: 35, strikes: 0, critical: false, commsOnline: true };
        }
    };

    const clock = new THREE.Clock();
    let rafId = null;
    let contextLost = false;
    let disposed = false;

    const render = () => {
        if (disposed || contextLost) return;
        const dt = Math.min(clock.getDelta(), 0.05);
        const t = clock.elapsedTime;
        const st = getStoreState();

        const targetYaw = inspect3D ? orbitYaw : mouseX * 0.18;
        const targetPitch = inspect3D ? orbitPitch : 0.24 - mouseY * 0.06;
        const targetDist = inspect3D ? orbitDist : 8.6;

        const tx = Math.sin(targetYaw) * Math.cos(targetPitch) * targetDist;
        const ty = Math.sin(targetPitch) * targetDist + 0.55;
        const tz = Math.cos(targetYaw) * Math.cos(targetPitch) * targetDist - 1.5;

        camera.position.x += (tx - camera.position.x) * 0.08;
        camera.position.y += (ty - camera.position.y) * 0.08;
        camera.position.z += (tz - camera.position.z) * 0.08;
        if (shakePower > 0.004) {
            camera.position.x += (Math.random() - 0.5) * shakePower;
            camera.position.y += (Math.random() - 0.5) * shakePower;
            shakePower *= 0.86;
        }
        camera.lookAt(0, 0.2, -1.6);

        if (animRefs.fan) {
            const hf = Math.max(0, Math.min(1, st.heat / 100));
            animRefs.fan.rotation.z += (1.2 + hf * 6.0) * dt;
        }
        if (animRefs.coolantMat) {
            const hf = Math.max(0, Math.min(1, st.heat / 100));
            const hex = hf >= 0.85 ? 0xb8352f : hf >= 0.6 ? 0xb8842e : 0x2f8da3;
            animRefs.coolantMat.color.setHex(hex);
            animRefs.coolantMat.emissive.setHex(hex);
        }
        if (animRefs.bombLedMat) {
            const blink = Math.sin(t * (st.strikes > 0 || st.critical ? 8 : 2.6)) > 0;
            animRefs.bombLedMat.emissiveIntensity = blink ? 1.8 : 0.12;
        }
        for (const l of animRefs.serverLeds) {
            l.mat.color.setHex(!st.commsOnline ? 0xb8352f : Math.sin(t * 3 + l.phase) > 0.15 ? 0x38b377 : 0x162920);
        }
        dust.rotation.y += 0.012 * dt;

        renderer.render(scene, camera);
        if (!reduceMotion && !disposed && !contextLost) {
            rafId = window.requestAnimationFrame(render);
        }
    };

    const disposeMaterial = (mat) => {
        if (!mat) return;
        for (const key of ["map", "bumpMap", "emissiveMap", "roughnessMap", "normalMap"]) {
            if (mat[key] && typeof mat[key].dispose === "function") mat[key].dispose();
        }
        if (typeof mat.dispose === "function") mat.dispose();
    };

    const dispose = () => {
        if (disposed) return;
        disposed = true;
        if (rafId !== null) {
            window.cancelAnimationFrame(rafId);
            rafId = null;
        }
        scene.traverse((obj) => {
            if (obj.geometry && typeof obj.geometry.dispose === "function") obj.geometry.dispose();
            if (Array.isArray(obj.material)) obj.material.forEach(disposeMaterial);
            else disposeMaterial(obj.material);
        });
        renderer.dispose();
        window.__htRoom3dInit = false;
    };

    renderer.domElement.addEventListener("webglcontextlost", (e) => {
        e.preventDefault();
        contextLost = true;
        if (rafId !== null) {
            window.cancelAnimationFrame(rafId);
            rafId = null;
        }
    });
    renderer.domElement.addEventListener("webglcontextrestored", () => {
        if (disposed) return;
        contextLost = false;
        render();
    });
    window.addEventListener("pagehide", dispose, { once: true });

    render();
})();
