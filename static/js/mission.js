/**
 * Step 1 of 3: Mission type selector (Mission: System Rescue vs Classic).
 */
(() => {
    const NEXT_URL = "/session/";
    const STORE_KEY = "halftruth_mission";

    const RESCUE_SUBJECTS = [
        { id: "networking", label: "Networking", title: "Mission 1 · Restore the Network", story: "Reconnect routers, switches, and servers; inspect IP subnets and repair broken packet routes." },
        { id: "cybersecurity", label: "Cybersecurity", title: "Mission 2 · Find the Intruder", story: "Investigate login forensics, spot phishing lures, audit permissions, and lock compromised accounts." },
        { id: "python", label: "Python", title: "Mission 3 · Repair the Code", story: "Trace runtime bugs, fix conditionals/loops, reorder broken statements, and verify exact outputs safely." },
        { id: "biology", label: "Biology", title: "Mission 4 · Save Life Support", story: "Label SVG cell diagrams, wire DNA base pairs, interpret pH kinetics, and order biological pathways." },
        { id: "history", label: "History", title: "Mission 5 · Decode the Past", story: "Reconstruct chronologies, map ancient river basins, vet forged ledgers, and decode archive ciphers." },
        { id: "mixed", label: "Mixed Mission", title: "Full Facility Rescue · Mixed", story: "Cross-sector emergency rotating interactive challenges across Networking, Cybersecurity, Python, Biology, and History." },
    ];
    const MODES = [
        {
            k: "rescue",
            c: "#00e5ff",
            bg: "#071a2b",
            tag: "INTERACTIVE CO-OP",
            name: "Mission: System Rescue",
            desc: "An emergency research facility failure across 5 subjects. Solve live topology, forensics, code repair, SVG diagram, and timeline puzzles — no plain MCQ quizzes.",
            b: [
                "5 interactive puzzle engines (Networking, Cyber, Python, Bio, History)",
                "3 (Short), 5 (Standard), or 7 (Extended) challenge missions",
                "Server-enforced timers (Easy 20m / Normal 15m / Hard 12m)",
            ],
            dir: 3,
        },
        {
            k: "classic",
            c: "#ff2e88",
            bg: "#2a0f1d",
            tag: "ORIGINAL CO-OP",
            name: "Classic",
            desc: "The original mission. Wires, ciphers and a ticking clock, with no topic needed.",
            b: [
                "Wire and cipher puzzles",
                "Pure teamwork and communication",
                "Fastest way to start a game",
            ],
            dir: -4,
        },
    ];

    const getNav = () => (window.HalfTruthStepNav ? window.HalfTruthStepNav.controller : null);
    let navBound = false;
    const S = {
        mode: "rescue",
        rescueSubject: "networking",
        rescueRounds: 5,
    };
    try {
        const saved = JSON.parse(window.sessionStorage.getItem(STORE_KEY) || "{}").ui;
        if (saved && typeof saved === "object") {
            if (saved.mode === "classic" || saved.mode === "rescue") {
                S.mode = saved.mode;
            }
            if (typeof saved.rescueSubject === "string" && RESCUE_SUBJECTS.some((x) => x.id === saved.rescueSubject)) {
                S.rescueSubject = saved.rescueSubject;
            }
            if ([3, 5, 7].includes(Number(saved.rescueRounds))) {
                S.rescueRounds = Number(saved.rescueRounds);
            }
        }
    } catch (_err) {
        // Ignore storage errors
    }

    const $ = (id) => document.getElementById(id);
    const el = (tag, cls, text) => {
        const node = document.createElement(tag);
        if (cls) node.className = cls;
        if (text !== undefined) node.textContent = text;
        return node;
    };

    const canContinue = () => S.mode === "classic" || S.mode === "rescue";

    function renderCards() {
        const host = $("mission-cards");
        if (!host) return;
        const nodes = MODES.map((m) => {
            const on = S.mode === m.k;
            const btn = el("button", "px-mc");
            btn.type = "button";
            btn.dataset.mode = m.k;
            btn.setAttribute("aria-pressed", String(on));
            btn.style.transform = on ? `translateY(-6px) rotateY(${m.dir}deg) scale(1.02)` : "none";
            btn.style.filter = `drop-shadow(0 0 ${on ? 26 : 0}px ${m.c}88)`;

            const outer = el("span", "px-mc-o");
            outer.style.background = m.c;
            const inner = el("span", "px-mc-i");
            inner.style.background = `linear-gradient(160deg,${m.bg},#090912)`;

            const tag = el("span", "px-mc-tag font-mono");
            tag.style.color = m.c;
            tag.append(el("span", "", m.tag), el("span", "", on ? "SELECTED ✓" : "TAP TO SELECT"));

            const name = el("span", "px-mc-name", m.name);
            name.style.color = m.c;

            const desc = el("span", "px-mc-desc", m.desc);

            const bl = el("span", "px-mc-bl font-mono");
            m.b.forEach((line, idx) => {
                if (idx > 0) bl.append(document.createElement("br"));
                bl.append(document.createTextNode(`\u25B8 ${line}`));
            });

            inner.append(tag, name, desc, bl);
            outer.append(inner);
            btn.append(outer);
            return btn;
        });
        host.replaceChildren(...nodes);
    }

    function renderTopics() {
        const rescueSubjEl = $("rescue-subjects");
        if (rescueSubjEl) {
            const subjNodes = RESCUE_SUBJECTS.map((sub) => {
                const btn = el("button", `px-mchip${S.rescueSubject === sub.id ? " on" : ""}`, sub.label);
                btn.type = "button";
                btn.dataset.rsubject = sub.id;
                btn.setAttribute("aria-pressed", String(S.rescueSubject === sub.id));
                return btn;
            });
            rescueSubjEl.replaceChildren(...subjNodes);
        }
        const rescueRoundsEl = $("rescue-rounds");
        if (rescueRoundsEl) {
            const lenLabels = { 3: "Short (3)", 5: "Standard (5)", 7: "Extended (7)" };
            const rNodes = [3, 5, 7].map((n) => {
                const btn = el("button", `px-mchip sm font-mono${S.rescueRounds === n ? " on" : ""}`, lenLabels[n]);
                btn.type = "button";
                btn.dataset.rrounds = String(n);
                btn.setAttribute("aria-pressed", String(S.rescueRounds === n));
                return btn;
            });
            rescueRoundsEl.replaceChildren(...rNodes);
        }
        const activeSubj = RESCUE_SUBJECTS.find((x) => x.id === S.rescueSubject) || RESCUE_SUBJECTS[0];
        if ($("rescue-mission-name")) $("rescue-mission-name").textContent = activeSubj.title;
        if ($("rescue-mission-story")) $("rescue-mission-story").textContent = activeSubj.story;
        if ($("rescue-timer-note")) {
            $("rescue-timer-note").textContent =
                `Selected: ${activeSubj.label} · ${S.rescueRounds} challenges · Recommended timer: Easy 20m (3 hints) / Normal 15m (2 hints) / Hard 12m (1 hint)`;
        }
    }

    function renderSummary() {
        const activeSubj = RESCUE_SUBJECTS.find((x) => x.id === S.rescueSubject) || RESCUE_SUBJECTS[0];
        $("mission-sum").textContent =
            S.mode === "classic"
                ? "Classic mission"
                : `System Rescue \u00B7 ${activeSubj.label} \u00B7 ${S.rescueRounds} challenges`;
        const go = $("mission-go");
        const ok = canContinue();
        go.style.background = ok ? "#ff2e88" : "#2a2a36";
        go.style.color = ok ? "#0b0b10" : "#a8a6b3";
        go.setAttribute("aria-disabled", String(!ok));
        if ($("mission-rescue-panel")) {
            $("mission-rescue-panel").hidden = S.mode !== "rescue";
        }
    }

    function save() {
        const mission =
            S.mode === "classic"
                ? { type: "classic" }
                : {
                    type: "system_rescue",
                    subject: S.rescueSubject,
                    rounds: S.rescueRounds,
                };
        try {
            window.sessionStorage.setItem(STORE_KEY, JSON.stringify({ mission, ui: S }));
        } catch (_err) {
            // Ignore storage errors
        }
    }

    function renderAll() {
        renderCards();
        renderTopics();
        renderSummary();
        save();
    }

    function updateBackUi() {
        const hint = $("mission-back-hint");
        const btn = $("mission-back-btn");
        if (!hint || !btn) return;
        const nav = getNav();
        const top = nav ? nav.peek() : null;
        if (top) {
            hint.textContent = top.label;
            hint.hidden = false;
            btn.setAttribute("aria-label", `Go back one step to ${top.label}`);
        } else if (nav && nav.hasSameOriginHistory()) {
            hint.textContent = "Previous page";
            hint.hidden = false;
            btn.setAttribute("aria-label", "Go back one step to Previous page");
        } else {
            hint.textContent = "Home";
            hint.hidden = false;
            btn.setAttribute("aria-label", "Go back one step to Home");
        }
    }

    function pushStep(id, label, dedupeKey, prevSnap, focusTarget) {
        const nav = getNav();
        if (!nav || nav.isRestoring()) return;
        nav.push({
            id,
            label,
            dedupeKey,
            previousState: prevSnap,
            focusTarget,
            restore: (prev) => {
                if (!prev) return;
                Object.assign(S, prev);
                renderAll();
            },
        });
    }

    document.addEventListener("click", (e) => {
        const t = e.target.closest("[data-mode],[data-rsubject],[data-rrounds]");
        if (!t) return;
        const prev = { ...S };
        if (t.dataset.mode && t.dataset.mode !== S.mode) {
            S.mode = t.dataset.mode;
            const prevLbl = prev.mode === "classic" ? "Classic" : "System Rescue";
            pushStep("mission-mode", prevLbl, `mode:${prev.mode}->${S.mode}`, prev, `[data-mode="${prev.mode}"]`);
        }
        if (t.dataset.rsubject && t.dataset.rsubject !== S.rescueSubject) {
            S.rescueSubject = t.dataset.rsubject;
            pushStep("mission-rsubject", prev.rescueSubject, `rsubject:${prev.rescueSubject}->${S.rescueSubject}`, prev, `[data-rsubject="${prev.rescueSubject}"]`);
        }
        if (t.dataset.rrounds) {
            const nr = Number(t.dataset.rrounds);
            if (nr !== S.rescueRounds) {
                S.rescueRounds = nr;
                pushStep("mission-rrounds", `${prev.rescueRounds} challenges`, `rrounds:${prev.rescueRounds}->${S.rescueRounds}`, prev, `[data-rrounds="${prev.rescueRounds}"]`);
            }
        }
        renderAll();
    });

    function bootMission() {

        const goBtn = $("mission-go");
        if (goBtn) {
            goBtn.addEventListener("click", (e) => {
                if (!canContinue()) {
                    e.preventDefault();
                    return;
                }
                save();
                goBtn.href = NEXT_URL;
            });
        }

        const backBtn = $("mission-back-btn");
        if (backBtn) {
            backBtn.addEventListener("click", () => {
                const nav = getNav();
                if (!nav) {
                    window.location.assign("/");
                    return;
                }
                nav.back({
                    fallbackUrl: "/",
                });
                updateBackUi();
            });
        }

        function bindNavController() {
            const nav = getNav();
            if (!nav || navBound) return;
            navBound = true;
            nav.subscribe(updateBackUi);
            nav.attachKeyboardShortcuts(() => {
                if (backBtn) backBtn.click();
            });
            updateBackUi();
        }

        bindNavController();
        window.addEventListener("ht:stepnav-ready", bindNavController);
        window.addEventListener("pageshow", updateBackUi);

        renderAll();
        updateBackUi();
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", bootMission);
    } else {
        bootMission();
    }
})();
