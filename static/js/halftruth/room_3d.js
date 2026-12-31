/**
 * Full-viewport Three.js 3D WebGL Room Engine for HalfTruth (CDN-free, CSP-safe, DOM-safe).
 * Uses already-vendored static/vendor/three.min.js — builds a distinct, physically lit
 * 3D enclosed chamber & hero props for Hacker, Analyst, Field Agent, Coordinator, and Lobby.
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

    const ROLE_THEME = {
        hacker: { accent: 0x3dff9a, sec: 0x0ea5e9, fog: 0x020c08, wall: 0x0b1714, floor: 0x07120e },
        analyst: { accent: 0x6ea8ff, sec: 0x38bdf8, fog: 0x050e24, wall: 0x0e1830, floor: 0x081022 },
        agent: { accent: 0xffb020, sec: 0xf97316, fog: 0x160c03, wall: 0x1e150c, floor: 0x140d07 },
        coordinator: { accent: 0x00d4ff, sec: 0x38bdf8, fog: 0x021218, wall: 0x091c24, floor: 0x061318 },
        lobby: { accent: 0xff5d8f, sec: 0x38e1ff, fog: 0x0b0714, wall: 0x181124, floor: 0x100b1a },
    };

    const WIRE_HEX = {
        red: 0xff3b5c,
        blue: 0x3b82f6,
        yellow: 0xfacc15,
        white: 0xe5e7eb,
        black: 0x262930,
    };

    const reduceMotion =
        window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

    const mount = document.getElementById("ht-room-gl");
    if (!mount) {
        return;
    }

    const role = (document.body.dataset.tab || "lobby").toLowerCase();
    const theme = ROLE_THEME[role] || ROLE_THEME.lobby;

    let renderer;
    try {
        renderer = new THREE.WebGLRenderer({
            antialias: true,
            alpha: false,
            powerPreference: "high-performance",
        });
    } catch (_err) {
        return;
    }

    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 1.75));
    renderer.setSize(window.innerWidth, window.innerHeight);
    renderer.setClearColor(theme.fog, 1);
    if (THREE.ACESFilmicToneMapping) {
        renderer.toneMapping = THREE.ACESFilmicToneMapping;
        renderer.toneMappingExposure = 1.25;
    }
    mount.appendChild(renderer.domElement);

    const scene = new THREE.Scene();
    scene.fog = new THREE.FogExp2(theme.fog, 0.048);

    const camera = new THREE.PerspectiveCamera(
        52,
        window.innerWidth / Math.max(window.innerHeight, 1),
        0.1,
        80
    );

    // Lighting rig
    const ambient = new THREE.AmbientLight(0x88a2c8, 0.65);
    scene.add(ambient);

    const hemi = new THREE.HemisphereLight(theme.accent, 0x05070d, 0.6);
    scene.add(hemi);

    const keyLight = new THREE.PointLight(theme.accent, 4.2, 26, 1.3);
    keyLight.position.set(0, 4.4, 2.8);
    scene.add(keyLight);

    const rimLight = new THREE.PointLight(theme.sec, 2.8, 28, 1.4);
    rimLight.position.set(-5.8, 3.2, -3.5);
    scene.add(rimLight);

    const fillLight = new THREE.PointLight(0xffffff, 1.5, 22, 1.5);
    fillLight.position.set(5.5, 2.2, 3.5);
    scene.add(fillLight);

    // Shared materials
    const metalMat = new THREE.MeshStandardMaterial({
        color: theme.wall,
        metalness: 0.72,
        roughness: 0.36,
    });
    const darkMetalMat = new THREE.MeshStandardMaterial({
        color: 0x0c1018,
        metalness: 0.85,
        roughness: 0.28,
    });
    const accentGlowMat = new THREE.MeshBasicMaterial({ color: theme.accent });
    const secGlowMat = new THREE.MeshBasicMaterial({ color: theme.sec });

    // =========================================================================
    // 1. Enclosed 3D Chamber Architecture (Floor, Walls, Ribbed Pillars, Ceiling)
    // =========================================================================
    const floorGeo = new THREE.PlaneGeometry(36, 36);
    const floorMat = new THREE.MeshStandardMaterial({
        color: theme.floor,
        metalness: 0.62,
        roughness: 0.42,
    });
    const floor = new THREE.Mesh(floorGeo, floorMat);
    floor.rotation.x = -Math.PI / 2;
    floor.position.y = -2.2;
    scene.add(floor);

    const grid = new THREE.GridHelper(34, 34, theme.accent, theme.sec);
    grid.position.y = -2.18;
    grid.material.opacity = 0.28;
    grid.material.transparent = true;
    scene.add(grid);

    // Angled side bulkhead walls + vertical steel ribs + glowing light strips
    const backWall = new THREE.Mesh(new THREE.BoxGeometry(28, 11, 0.6), metalMat);
    backWall.position.set(0, 3.2, -10.5);
    scene.add(backWall);

    // Giant recessed back emblem ring framing the room depth
    const backRing = new THREE.Mesh(
        new THREE.TorusGeometry(4.6, 0.08, 16, 64),
        new THREE.MeshBasicMaterial({ color: theme.accent, transparent: true, opacity: 0.48 })
    );
    backRing.position.set(0, 2.2, -9.8);
    scene.add(backRing);

    const backRingInner = new THREE.Mesh(
        new THREE.TorusGeometry(3.4, 0.04, 12, 48),
        new THREE.MeshBasicMaterial({ color: theme.sec, transparent: true, opacity: 0.35 })
    );
    backRingInner.position.set(0, 2.2, -9.6);
    scene.add(backRingInner);

    for (const side of [-1, 1]) {
        const wall = new THREE.Mesh(new THREE.BoxGeometry(0.6, 11, 24), metalMat);
        wall.position.set(side * 10.5, 3.2, -1);
        scene.add(wall);

        for (let z = -8; z <= 6; z += 3.5) {
            const pillar = new THREE.Mesh(new THREE.BoxGeometry(0.95, 11, 0.85), darkMetalMat);
            pillar.position.set(side * 9.8, 3.2, z);
            scene.add(pillar);

            const strip = new THREE.Mesh(new THREE.BoxGeometry(0.1, 7.6, 0.14), accentGlowMat);
            strip.position.set(side * 9.28, 2.2, z);
            scene.add(strip);
        }

        // Floor edge hazard trim
        const trim = new THREE.Mesh(new THREE.BoxGeometry(0.22, 0.1, 22), secGlowMat);
        trim.position.set(side * 8.6, -2.14, -1);
        scene.add(trim);
    }

    // Overhead ceiling trusses + glowing light bars
    for (let z = -7; z <= 5; z += 4) {
        const beam = new THREE.Mesh(new THREE.BoxGeometry(21, 0.65, 0.7), darkMetalMat);
        beam.position.set(0, 7.6, z);
        scene.add(beam);

        const lightBar = new THREE.Mesh(new THREE.BoxGeometry(10, 0.1, 0.22), accentGlowMat);
        lightBar.position.set(0, 7.22, z);
        scene.add(lightBar);
    }

    // Circular pedestal stage under hero prop
    const pedestal = new THREE.Mesh(
        new THREE.CylinderGeometry(3.1, 3.6, 0.45, 32),
        darkMetalMat
    );
    pedestal.position.set(0, -1.98, -1.8);
    scene.add(pedestal);

    const pedestalRing = new THREE.Mesh(
        new THREE.TorusGeometry(3.15, 0.055, 12, 64),
        accentGlowMat
    );
    pedestalRing.rotation.x = Math.PI / 2;
    pedestalRing.position.set(0, -1.74, -1.8);
    scene.add(pedestalRing);

    // =========================================================================
    // 2. Role-Specific Hero 3D Geometry
    // =========================================================================
    const hero = new THREE.Group();
    hero.position.set(0, 0.1, -1.8);
    scene.add(hero);

    const animRefs = {
        spinners: [],
        leds: [],
        turbineBlades: null,
        plasmaCore: null,
        coreLight: keyLight,
        laserPlane: null,
        pylons: [],
        bombLedMat: null,
        bombCoreMat: null,
    };

    if (role === "hacker") {
        // Towering left & right 3D server rack banks with blinking emerald LED rows
        for (const side of [-1, 1]) {
            for (let i = 0; i < 3; i++) {
                const rack = new THREE.Mesh(new THREE.BoxGeometry(1.5, 4.6, 1.35), darkMetalMat);
                rack.position.set(side * 5.2, 0.3, -4.5 + i * 2.2);
                scene.add(rack);
                for (let row = 0; row < 7; row++) {
                    const ledMat = new THREE.MeshBasicMaterial({
                        color: row % 3 === 0 ? 0x38bdf8 : theme.accent,
                    });
                    const led = new THREE.Mesh(new THREE.BoxGeometry(1.15, 0.08, 0.05), ledMat);
                    led.position.set(side * 5.2, -1.2 + row * 0.52, -4.5 + i * 2.2 + 0.7);
                    scene.add(led);
                    animRefs.leds.push({ mat: ledMat, phase: side * 2 + i * 1.3 + row * 0.7 });
                }
            }
        }
        // Central floating encrypted 3D monolith + wireframe cage + orbiting satellites
        const mono = new THREE.Mesh(
            new THREE.OctahedronGeometry(1.35, 0),
            new THREE.MeshStandardMaterial({
                color: 0x06291c,
                emissive: theme.accent,
                emissiveIntensity: 0.9,
                metalness: 0.8,
                roughness: 0.2,
                transparent: true,
                opacity: 0.88,
            })
        );
        hero.add(mono);
        animRefs.spinners.push({ obj: mono, rx: 0.25, ry: 0.65, rz: 0.1 });

        const cage = new THREE.Mesh(
            new THREE.IcosahedronGeometry(2.05, 1),
            new THREE.MeshBasicMaterial({
                color: theme.accent,
                wireframe: true,
                transparent: true,
                opacity: 0.55,
            })
        );
        hero.add(cage);
        animRefs.spinners.push({ obj: cage, rx: -0.18, ry: -0.35, rz: 0.12 });

        const ring1 = new THREE.Mesh(new THREE.TorusGeometry(2.65, 0.05, 12, 64), accentGlowMat);
        ring1.rotation.x = 1.15;
        hero.add(ring1);
        animRefs.spinners.push({ obj: ring1, rx: 0.1, ry: 0.45, rz: 0.55 });

        const ring2 = new THREE.Mesh(new THREE.TorusGeometry(3.05, 0.035, 12, 64), secGlowMat);
        ring2.rotation.x = -0.8;
        hero.add(ring2);
        animRefs.spinners.push({ obj: ring2, rx: -0.25, ry: -0.35, rz: -0.4 });

        const laser = new THREE.Mesh(
            new THREE.PlaneGeometry(5.6, 0.08),
            new THREE.MeshBasicMaterial({
                color: theme.accent,
                transparent: true,
                opacity: 0.72,
                side: THREE.DoubleSide,
            })
        );
        hero.add(laser);
        animRefs.laserPlane = laser;
    } else if (role === "agent") {
        // Real 3D beveled metallic bomb briefcase & curved TubeGeometry wires!
        const bombGroup = new THREE.Group();
        bombGroup.position.set(0, -0.3, 0.4);
        bombGroup.rotation.x = 0.24;
        hero.add(bombGroup);

        const chassis = new THREE.Mesh(
            new THREE.BoxGeometry(5.2, 2.5, 2.6),
            new THREE.MeshStandardMaterial({ color: 0x20242c, metalness: 0.82, roughness: 0.32 })
        );
        bombGroup.add(chassis);

        // Glowing armored corner bumper strips
        const topRim = new THREE.Mesh(new THREE.BoxGeometry(5.36, 0.12, 2.72), accentGlowMat);
        topRim.position.y = 1.25;
        bombGroup.add(topRim);

        const frontPlate = new THREE.Mesh(
            new THREE.BoxGeometry(4.7, 1.9, 0.18),
            new THREE.MeshStandardMaterial({ color: 0x11151d, metalness: 0.9, roughness: 0.25 })
        );
        frontPlate.position.z = 1.32;
        bombGroup.add(frontPlate);

        // 5 real curved 3D wires arching out of the bomb front plate!
        const wireColors = [WIRE_HEX.red, WIRE_HEX.blue, WIRE_HEX.yellow, WIRE_HEX.white, WIRE_HEX.black];
        for (let i = 0; i < 5; i++) {
            const xOff = -1.6 + i * 0.8;
            const curve = new THREE.CatmullRomCurve3([
                new THREE.Vector3(xOff, -0.75, 1.42),
                new THREE.Vector3(xOff + (i % 2 ? 0.18 : -0.18), -0.1, 2.15 + (i % 3) * 0.18),
                new THREE.Vector3(xOff, 0.68, 1.42),
            ]);
            const wireGeo = new THREE.TubeGeometry(curve, 24, 0.085, 12, false);
            const wireMat = new THREE.MeshStandardMaterial({
                color: wireColors[i],
                emissive: wireColors[i],
                emissiveIntensity: 0.22,
                metalness: 0.25,
                roughness: 0.35,
            });
            bombGroup.add(new THREE.Mesh(wireGeo, wireMat));

            // Brass terminal sockets
            for (const yy of [-0.75, 0.68]) {
                const sock = new THREE.Mesh(
                    new THREE.CylinderGeometry(0.15, 0.16, 0.22, 12),
                    new THREE.MeshStandardMaterial({ color: 0xd99b26, metalness: 0.9, roughness: 0.25 })
                );
                sock.rotation.x = Math.PI / 2;
                sock.position.set(xOff, yy, 1.36);
                bombGroup.add(sock);
            }
        }

        // Top blinking LED beacon dome + ticking energy core ring
        const ledMat = new THREE.MeshBasicMaterial({ color: 0xffb020 });
        const beacon = new THREE.Mesh(new THREE.SphereGeometry(0.32, 16, 16), ledMat);
        beacon.position.set(0, 1.52, 0.4);
        bombGroup.add(beacon);
        animRefs.bombLedMat = ledMat;

        const coreRing = new THREE.Mesh(new THREE.TorusGeometry(2.9, 0.05, 12, 64), accentGlowMat);
        coreRing.rotation.x = Math.PI / 2;
        coreRing.position.set(0, 1.85, 0);
        hero.add(coreRing);
        animRefs.spinners.push({ obj: coreRing, rx: 0, ry: 0, rz: 0.45 });

        const coreMat = new THREE.MeshBasicMaterial({ color: 0xffb020, wireframe: true, transparent: true, opacity: 0.38 });
        const coreSphere = new THREE.Mesh(new THREE.OctahedronGeometry(0.95, 1), coreMat);
        coreSphere.position.set(0, 2.35, -0.8);
        hero.add(coreSphere);
        animRefs.bombCoreMat = coreMat;
        animRefs.spinners.push({ obj: coreSphere, rx: 0.4, ry: 0.85, rz: 0 });
    } else if (role === "coordinator") {
        // Towering 3D cylindrical reactor turbine core + 6 spinning blades + 3 vent chimneys!
        const plasmaMat = new THREE.MeshStandardMaterial({
            color: 0x00d4ff,
            emissive: 0x00d4ff,
            emissiveIntensity: 1.5,
            roughness: 0.15,
            metalness: 0.2,
            transparent: true,
            opacity: 0.9,
        });
        const plasma = new THREE.Mesh(new THREE.CylinderGeometry(1.15, 1.15, 4.9, 28), plasmaMat);
        plasma.position.y = 0.7;
        hero.add(plasma);
        animRefs.plasmaCore = plasmaMat;

        // Glowing containment rings around the reactor column
        for (let i = 0; i < 4; i++) {
            const cRing = new THREE.Mesh(
                new THREE.TorusGeometry(1.75 + (i % 2) * 0.35, 0.1, 14, 48),
                i % 2 === 0 ? accentGlowMat : darkMetalMat
            );
            cRing.rotation.x = Math.PI / 2;
            cRing.position.y = -1.1 + i * 1.25;
            hero.add(cRing);
        }

        // Spinning 6-blade 3D turbine assembly
        const turbine = new THREE.Group();
        turbine.position.set(0, 0.95, 0.4);
        const bladeMat = new THREE.MeshStandardMaterial({
            color: 0x93c5fd,
            emissive: 0x00d4ff,
            emissiveIntensity: 0.45,
            metalness: 0.88,
            roughness: 0.2,
        });
        for (let i = 0; i < 6; i++) {
            const angle = (i / 6) * Math.PI * 2;
            const blade = new THREE.Mesh(new THREE.BoxGeometry(0.45, 2.3, 0.12), bladeMat);
            blade.position.set(Math.cos(angle) * 1.85, Math.sin(angle) * 0.08, Math.sin(angle) * 1.85);
            blade.rotation.set(0.35, -angle, 0.22);
            turbine.add(blade);
        }
        hero.add(turbine);
        animRefs.turbineBlades = turbine;

        // 3 physical cooling vent chimneys
        for (let v = 0; v < 3; v++) {
            const a = ((v - 1) * Math.PI) / 3 - Math.PI / 2;
            const ch = new THREE.Mesh(new THREE.CylinderGeometry(0.55, 0.72, 3.8, 16), darkMetalMat);
            ch.position.set(Math.cos(a) * 4.4, 0.1, Math.sin(a) * 3.4 - 1.5);
            scene.add(ch);
            const cap = new THREE.Mesh(new THREE.TorusGeometry(0.56, 0.07, 10, 24), secGlowMat);
            cap.rotation.x = Math.PI / 2;
            cap.position.set(ch.position.x, 2.0, ch.position.z);
            scene.add(cap);
        }
    } else if (role === "analyst") {
        // War-room holographic projection table + giant 3D wireframe globe + floating data planes!
        const globe = new THREE.Mesh(
            new THREE.IcosahedronGeometry(2.15, 2),
            new THREE.MeshBasicMaterial({
                color: theme.accent,
                wireframe: true,
                transparent: true,
                opacity: 0.58,
            })
        );
        globe.position.y = 1.0;
        hero.add(globe);
        animRefs.spinners.push({ obj: globe, rx: 0.12, ry: 0.35, rz: 0.04 });

        const core = new THREE.Mesh(
            new THREE.OctahedronGeometry(1.0, 0),
            new THREE.MeshStandardMaterial({
                color: 0x1e3a8a,
                emissive: theme.sec,
                emissiveIntensity: 1.0,
                transparent: true,
                opacity: 0.72,
            })
        );
        core.position.y = 1.0;
        hero.add(core);
        animRefs.spinners.push({ obj: core, rx: -0.35, ry: -0.5, rz: 0.15 });

        const orbit1 = new THREE.Mesh(new THREE.TorusGeometry(2.9, 0.05, 12, 64), secGlowMat);
        orbit1.position.y = 1.0;
        orbit1.rotation.x = 1.15;
        hero.add(orbit1);
        animRefs.spinners.push({ obj: orbit1, rx: 0, ry: 0.25, rz: 0.65 });

        // Floating translucent 3D blueprint schematic panels flanking the table
        const planeMat = new THREE.MeshBasicMaterial({
            color: theme.accent,
            transparent: true,
            opacity: 0.14,
            side: THREE.DoubleSide,
        });
        for (const side of [-1, 1]) {
            const p = new THREE.Mesh(new THREE.PlaneGeometry(2.4, 3.2), planeMat);
            p.position.set(side * 4.4, 0.9, -0.5);
            p.rotation.y = -side * 0.45;
            scene.add(p);
            const border = new THREE.LineSegments(
                new THREE.EdgesGeometry(p.geometry),
                new THREE.LineBasicMaterial({ color: theme.sec, transparent: true, opacity: 0.75 })
            );
            border.position.copy(p.position);
            border.rotation.copy(p.rotation);
            scene.add(border);
        }
    } else {
        // Squad Lobby 3D briefing table with 4 role-colored operator pylons!
        const crystal = new THREE.Mesh(
            new THREE.OctahedronGeometry(1.15, 0),
            new THREE.MeshStandardMaterial({
                color: 0xff5d8f,
                emissive: 0xff5d8f,
                emissiveIntensity: 0.48,
                metalness: 0.55,
                roughness: 0.25,
                transparent: true,
                opacity: 0.78,
            })
        );
        crystal.position.y = 1.0;
        hero.add(crystal);
        animRefs.spinners.push({ obj: crystal, rx: 0.22, ry: 0.75, rz: 0.18 });

        const orbit = new THREE.Mesh(new THREE.TorusGeometry(2.5, 0.055, 12, 64), secGlowMat);
        orbit.position.y = 1.0;
        orbit.rotation.x = 1.25;
        hero.add(orbit);
        animRefs.spinners.push({ obj: orbit, rx: 0, ry: 0.35, rz: 0.5 });

        const pylonColors = [0x3dff9a, 0x7da2ff, 0xffb020, 0x00d4ff];
        for (let i = 0; i < 4; i++) {
            const a = (i / 4) * Math.PI * 2 + Math.PI / 4;
            const pylon = new THREE.Mesh(
                new THREE.CylinderGeometry(0.28, 0.42, 2.2, 8),
                darkMetalMat
            );
            pylon.position.set(Math.cos(a) * 3.8, -0.7, Math.sin(a) * 2.8);
            hero.add(pylon);
            const cap = new THREE.Mesh(
                new THREE.SphereGeometry(0.26, 16, 16),
                new THREE.MeshBasicMaterial({ color: pylonColors[i] })
            );
            cap.position.set(pylon.position.x, 0.65, pylon.position.z);
            hero.add(cap);
            animRefs.pylons.push({ obj: cap, baseY: 0.65, phase: i * 1.5 });
        }
    }

    // =========================================================================
    // 3. True 3D Volumetric Particle Field + Explosion/Spark Burst Pool
    // =========================================================================
    const dustCount = 260;
    const dustPos = new Float32Array(dustCount * 3);
    for (let i = 0; i < dustCount; i++) {
        dustPos[i * 3] = (Math.random() - 0.5) * 22;
        dustPos[i * 3 + 1] = -2 + Math.random() * 9.5;
        dustPos[i * 3 + 2] = -9 + Math.random() * 16;
    }
    const dustGeo = new THREE.BufferGeometry();
    dustGeo.setAttribute("position", new THREE.BufferAttribute(dustPos, 3));
    const dustMat = new THREE.PointsMaterial({
        color: theme.accent,
        size: 0.11,
        transparent: true,
        opacity: 0.72,
    });
    const dust = new THREE.Points(dustGeo, dustMat);
    scene.add(dust);

    const sparkCount = 140;
    const sparkPos = new Float32Array(sparkCount * 3);
    const sparkVel = [];
    let sparkLife = 0;
    for (let i = 0; i < sparkCount; i++) {
        sparkVel.push({ x: 0, y: 0, z: 0 });
    }
    const sparkGeo = new THREE.BufferGeometry();
    sparkGeo.setAttribute("position", new THREE.BufferAttribute(sparkPos, 3));
    const sparkMat = new THREE.PointsMaterial({
        color: 0xffffff,
        size: 0.18,
        transparent: true,
        opacity: 0,
    });
    const sparks = new THREE.Points(sparkGeo, sparkMat);
    scene.add(sparks);

    let shakePower = 0;
    const triggerBurst3D = (hexColor, intensity = 1) => {
        sparkMat.color.setHex(hexColor);
        sparkMat.opacity = 1;
        sparkLife = 1.0;
        shakePower = 0.28 * intensity;
        for (let i = 0; i < sparkCount; i++) {
            sparkPos[i * 3] = (Math.random() - 0.5) * 0.6;
            sparkPos[i * 3 + 1] = 0.4 + (Math.random() - 0.5) * 0.6;
            sparkPos[i * 3 + 2] = -1.8 + (Math.random() - 0.5) * 0.6;
            const speed = (2.5 + Math.random() * 6.5) * intensity;
            const theta = Math.random() * Math.PI * 2;
            const phi = Math.random() * Math.PI;
            sparkVel[i].x = Math.sin(phi) * Math.cos(theta) * speed;
            sparkVel[i].y = Math.cos(phi) * speed * 0.8 + 1.8;
            sparkVel[i].z = Math.sin(phi) * Math.sin(theta) * speed;
        }
        sparkGeo.attributes.position.needsUpdate = true;
    };

    window.addEventListener("ht:vfx", (evt) => {
        const type = evt?.detail?.type;
        if (type === "strike" || type === "overheat") {
            triggerBurst3D(0xff3b5c, type === "overheat" ? 1.5 : 1.0);
        } else if (type === "won") {
            triggerBurst3D(0x34f5a1, 1.4);
        } else if (type === "lost") {
            triggerBurst3D(0xff4d6d, 1.8);
        } else if (type === "module") {
            triggerBurst3D(0x38e1ff, 1.1);
        }
    });

    // =========================================================================
    // 4. Interactive Camera (Subtle Parallax + Full 3D Drag-Orbit Inspect Mode!)
    // =========================================================================
    let inspect3D = false;
    let orbitYaw = 0;
    let orbitPitch = 0.14;
    let orbitDist = 7.6;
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
        if (e.altKey && e.key === "3") {
            setInspectMode(!inspect3D);
        } else if (e.key === "Escape" && inspect3D) {
            setInspectMode(false);
        }
    });

    window.addEventListener(
        "mousemove",
        (e) => {
            mouseX = (e.clientX / Math.max(window.innerWidth, 1)) * 2 - 1;
            mouseY = (e.clientY / Math.max(window.innerHeight, 1)) * 2 - 1;
            if (inspect3D && dragging) {
                orbitYaw -= (e.clientX - lastPX) * 0.008;
                orbitPitch = Math.max(-0.2, Math.min(0.95, orbitPitch + (e.clientY - lastPY) * 0.006));
                lastPX = e.clientX;
                lastPY = e.clientY;
            }
        },
        { passive: true }
    );

    window.addEventListener("pointerdown", (e) => {
        if (!inspect3D) return;
        if (e.target && e.target.closest && e.target.closest("button, a, input")) return;
        dragging = true;
        lastPX = e.clientX;
        lastPY = e.clientY;
    });
    window.addEventListener("pointerup", () => {
        dragging = false;
    });
    window.addEventListener(
        "wheel",
        (e) => {
            if (!inspect3D) return;
            orbitDist = Math.max(4.4, Math.min(13.0, orbitDist + e.deltaY * 0.006));
        },
        { passive: true }
    );

    window.addEventListener(
        "resize",
        () => {
            const w = window.innerWidth;
            const h = Math.max(window.innerHeight, 1);
            camera.aspect = w / h;
            camera.updateProjectionMatrix();
            renderer.setSize(w, h);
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

    const render = () => {
        const dt = Math.min(clock.getDelta(), 0.05);
        const t = clock.elapsedTime;
        const st = getStoreState();

        // Smooth camera position (subtle parallax in HUD mode; full orbit in Inspect 3D mode)
        const targetYaw = inspect3D ? orbitYaw : mouseX * 0.24;
        const targetPitch = inspect3D ? orbitPitch : 0.14 - mouseY * 0.08;
        const targetDist = inspect3D ? orbitDist : 10.6;

        const targetX = Math.sin(targetYaw) * Math.cos(targetPitch) * targetDist;
        const targetY = Math.sin(targetPitch) * targetDist + 0.7;
        const targetZ = Math.cos(targetYaw) * Math.cos(targetPitch) * targetDist - 1.8;

        camera.position.x += (targetX - camera.position.x) * 0.08;
        camera.position.y += (targetY - camera.position.y) * 0.08;
        camera.position.z += (targetZ - camera.position.z) * 0.08;

        if (shakePower > 0.004) {
            camera.position.x += (Math.random() - 0.5) * shakePower;
            camera.position.y += (Math.random() - 0.5) * shakePower;
            shakePower *= 0.88;
        }
        camera.lookAt(0, 0.35, -1.8);

        // Animate hero 3D props
        for (const sp of animRefs.spinners) {
            sp.obj.rotation.x += sp.rx * dt;
            sp.obj.rotation.y += sp.ry * dt;
            sp.obj.rotation.z += sp.rz * dt;
        }
        if (animRefs.laserPlane) {
            animRefs.laserPlane.position.y = Math.sin(t * 1.4) * 2.1;
            animRefs.laserPlane.material.color.setHex(st.commsOnline ? theme.accent : 0xff3b5c);
        }
        if (animRefs.leds.length) {
            for (const l of animRefs.leds) {
                const on = Math.sin(t * 3.5 + l.phase) > 0.1;
                l.mat.color.setHex(!st.commsOnline ? 0xff3b5c : on ? theme.accent : 0x072c1e);
            }
        }
        if (animRefs.turbineBlades && animRefs.plasmaCore) {
            const hf = Math.max(0, Math.min(1, st.heat / 100));
            const bladeSpeed = 1.4 + hf * 6.5;
            animRefs.turbineBlades.rotation.y += bladeSpeed * dt;
            const pHex = hf >= 0.85 ? 0xff2e55 : hf >= 0.6 ? 0xffb020 : 0x00d4ff;
            animRefs.plasmaCore.color.setHex(pHex);
            animRefs.plasmaCore.emissive.setHex(pHex);
            keyLight.color.setHex(pHex);
        }
        if (animRefs.bombLedMat) {
            const rate = st.strikes > 0 || st.critical ? 9 : 2.6;
            const hot = Math.sin(t * rate) > 0;
            const c = st.strikes > 0 || st.critical ? 0xff2e55 : 0xffb020;
            animRefs.bombLedMat.color.setHex(hot ? c : 0x331c05);
            if (animRefs.bombCoreMat) animRefs.bombCoreMat.color.setHex(c);
            keyLight.color.setHex(c);
        }
        for (const p of animRefs.pylons) {
            p.obj.position.y = p.baseY + Math.sin(t * 2.2 + p.phase) * 0.16;
        }

        // Gentle back-ring rotation & dust drift
        backRing.rotation.z += 0.12 * dt;
        backRingInner.rotation.z -= 0.18 * dt;
        dust.rotation.y += 0.025 * dt;

        // 3D spark bursts
        if (sparkLife > 0) {
            sparkLife = Math.max(0, sparkLife - dt * 1.15);
            sparkMat.opacity = sparkLife;
            for (let i = 0; i < sparkCount; i++) {
                sparkVel[i].y -= 7.2 * dt;
                sparkPos[i * 3] += sparkVel[i].x * dt;
                sparkPos[i * 3 + 1] += sparkVel[i].y * dt;
                sparkPos[i * 3 + 2] += sparkVel[i].z * dt;
            }
            sparkGeo.attributes.position.needsUpdate = true;
        }

        renderer.render(scene, camera);
        if (!reduceMotion) {
            window.requestAnimationFrame(render);
        }
    };

    render();
})();
