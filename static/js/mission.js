/**
 * Step 1 of 3: Mission type selector (Education vs Classic + playable 3-role quiz preview).
 */
(() => {
    const NEXT_URL = "/session/";
    const STORE_KEY = "halftruth_mission";

    const BANK = {
        Networking: {
            q: "Which protocol maps a domain name to an IP address?",
            c: "Listens on port 53.",
            o: ["DNS", "DHCP", "ARP", "FTP"],
            a: 0,
        },
        Cybersecurity: {
            q: "Which attack tricks a user into handing over credentials through a fake message?",
            c: "The name comes from fishing.",
            o: ["Phishing", "DDoS", "SQL injection", "Ransomware"],
            a: 0,
        },
        Python: {
            q: "Which keyword defines a function in Python?",
            c: "It comes before the function name and the line ends with a colon.",
            o: ["def", "class", "import", "return"],
            a: 0,
        },
        Biology: {
            q: "Which organelle produces most of a cell\u2019s ATP?",
            c: "It is often called the powerhouse of the cell.",
            o: ["Mitochondria", "Ribosome", "Nucleus", "Golgi body"],
            a: 0,
        },
        History: {
            q: "In which year did World War II end?",
            c: "The war in Europe ended in the spring of this year.",
            o: ["1943", "1945", "1947", "1950"],
            a: 1,
        },
    };

    const RESCUE_SUBJECTS = [
        { id: "networking", label: "Networking", title: "Mission 1 · Restore the Network", story: "Reconnect routers, switches, and servers; inspect IP subnets and repair broken packet routes." },
        { id: "cybersecurity", label: "Cybersecurity", title: "Mission 2 · Find the Intruder", story: "Investigate login forensics, spot phishing lures, audit permissions, and lock compromised accounts." },
        { id: "python", label: "Python", title: "Mission 3 · Repair the Code", story: "Trace runtime bugs, fix conditionals/loops, reorder broken statements, and verify exact outputs safely." },
        { id: "biology", label: "Biology", title: "Mission 4 · Save Life Support", story: "Label SVG cell diagrams, wire DNA base pairs, interpret pH kinetics, and order biological pathways." },
        { id: "history", label: "History", title: "Mission 5 · Decode the Past", story: "Reconstruct chronologies, map ancient river basins, vet forged ledgers, and decode archive ciphers." },
        { id: "mixed", label: "Mixed Mission", title: "Full Facility Rescue · Mixed", story: "Cross-sector emergency rotating interactive challenges across Networking, Cybersecurity, Python, Biology, and History." },
    ];
    const TOPICS = ["Networking", "Cybersecurity", "Python", "Biology", "History", "Custom"];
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
            k: "edu",
            c: "#2fd3c0",
            bg: "#0e1330",
            tag: "ATLAS EXPEDITION",
            name: "Education",
            desc: "An expedition through locked Knowledge Gates in calm indigo & cream Atlas style. Six interactive puzzle formats rotate across your squad.",
            b: [
                "6 interactive formats incl. Half-Truth Detector",
                "3-level Hint Ladder, Sync Meter & Concept Cards",
                "Your Atlas end report with collected takeaways",
            ],
            dir: 4,
        },
        {
            k: "classic",
            c: "#ff2e88",
            bg: "#2a0f1d",
            tag: "MODE B",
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
        mode: "edu",
        topic: "Networking",
        custom: "",
        rounds: 5,
        relaxed: false,
        pa: -1,
        rescueSubject: "networking",
        rescueRounds: 5,
    };
    try {
        const saved = JSON.parse(window.sessionStorage.getItem(STORE_KEY) || "{}").ui;
        if (saved && typeof saved === "object") {
            Object.assign(S, saved);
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

    const topicName = () => (S.topic === "Custom" ? S.custom.trim() || "your topic" : S.topic);
    const canContinue = () =>
        S.mode === "classic" || S.mode === "rescue" || S.topic !== "Custom" || S.custom.trim().length > 0;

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
        const topicNodes = TOPICS.map((t) => {
            const btn = el("button", `px-mchip${S.topic === t ? " on" : ""}`, t);
            btn.type = "button";
            btn.dataset.topic = t;
            btn.setAttribute("aria-pressed", String(S.topic === t));
            return btn;
        });
        $("mission-topics").replaceChildren(...topicNodes);

        const roundNodes = [3, 5, 7].map((n) => {
            const btn = el("button", `px-mchip sm font-mono${S.rounds === n ? " on" : ""}`, String(n));
            btn.type = "button";
            btn.dataset.rounds = String(n);
            btn.setAttribute("aria-pressed", String(S.rounds === n));
            return btn;
        });
        $("mission-rounds").replaceChildren(...roundNodes);
        $("mission-custom-box").hidden = S.topic !== "Custom";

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

    function renderPreview() {
        const b = S.topic === "Custom" ? null : BANK[S.topic];
        $("mission-qq").textContent = b
            ? b.q
            : `A question about \u201C${topicName()}\u201D is written when the room starts.`;
        $("mission-qc").textContent = b ? b.c : "The clue arrives together with the question.";

        const optsHost = $("mission-opts");
        if (b) {
            const optNodes = b.o.map((t, i) => {
                const cls = S.pa === i ? (i === b.a ? " ok" : " bad") : "";
                const btn = el("button", `px-mopt${cls}`, t);
                btn.type = "button";
                btn.dataset.opt = String(i);
                return btn;
            });
            optsHost.replaceChildren(...optNodes);
        } else {
            optsHost.replaceChildren();
        }

        $("mission-res").textContent = !b
            ? "Custom topics generate their questions at room start, so there is nothing to tap here yet."
            : S.pa < 0
              ? "Tap an answer as the Agent would, after the team has combined the question and the clue."
              : S.pa === b.a
                ? "Correct. The team combined all three halves."
                : "Wrong. That would be a strike in the real game.";
    }

    function renderSummary() {
        const activeSubj = RESCUE_SUBJECTS.find((x) => x.id === S.rescueSubject) || RESCUE_SUBJECTS[0];
        $("mission-sum").textContent =
            S.mode === "classic"
                ? "Classic mission"
                : S.mode === "rescue"
                  ? `System Rescue \u00B7 ${activeSubj.label} \u00B7 ${S.rescueRounds} challenges`
                  : `Education \u00B7 ${topicName()} \u00B7 ${S.rounds} gates${S.relaxed ? " \u00B7 Relaxed" : ""}`;
        const relaxedBtn = $("mission-relaxed-btn");
        if (relaxedBtn) {
            relaxedBtn.setAttribute("aria-pressed", String(Boolean(S.relaxed)));
            relaxedBtn.textContent = S.relaxed
                ? "Relaxed Classroom Mode: ON (2x clock, zero hint cost)"
                : "Relaxed Classroom Mode: OFF";
            relaxedBtn.style.background = S.relaxed ? "#2fd3c0" : "rgba(19, 78, 74, 0.35)";
            relaxedBtn.style.color = S.relaxed ? "#0e1330" : "#99f6e4";
        }
        const go = $("mission-go");
        const ok = canContinue();
        go.style.background = ok ? "#ff2e88" : "#2a2a36";
        go.style.color = ok ? "#0b0b10" : "#a8a6b3";
        go.setAttribute("aria-disabled", String(!ok));
        $("mission-custom-n").textContent = `${S.custom.length}/40`;
        $("mission-topic-panel").hidden = S.mode !== "edu";
        if ($("mission-rescue-panel")) {
            $("mission-rescue-panel").hidden = S.mode !== "rescue";
        }
    }

    function save() {
        const mission =
            S.mode === "classic"
                ? { type: "classic" }
                : S.mode === "rescue"
                  ? {
                      type: "system_rescue",
                      subject: S.rescueSubject,
                      rounds: S.rescueRounds,
                  }
                  : {
                      type: "education",
                      topic: topicName(),
                      preset: S.topic !== "Custom",
                      rounds: S.rounds,
                      relaxed: Boolean(S.relaxed),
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
        renderPreview();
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
                const ci = $("mission-custom");
                if (ci) ci.value = S.custom;
                renderAll();
            },
        });
    }

    document.addEventListener("click", (e) => {
        if (e.target.closest("#mission-relaxed-btn")) {
            const prev = { ...S };
            S.relaxed = !S.relaxed;
            pushStep("mission-relaxed", "Relaxed toggle", `relaxed:${S.relaxed}`, prev, "#mission-relaxed-btn");
            renderAll();
            return;
        }
        const t = e.target.closest("[data-mode],[data-topic],[data-rounds],[data-opt],[data-rsubject],[data-rrounds]");
        if (!t) return;
        const prev = { ...S };
        if (t.dataset.mode && t.dataset.mode !== S.mode) {
            S.mode = t.dataset.mode;
            const prevLbl = prev.mode === "classic" ? "Classic" : (prev.mode === "rescue" ? "System Rescue" : "Education");
            pushStep("mission-mode", prevLbl, `mode:${prev.mode}->${S.mode}`, prev, `[data-mode="${prev.mode}"]`);
        }
        if (t.dataset.topic && t.dataset.topic !== S.topic) {
            S.topic = t.dataset.topic;
            S.pa = -1;
            pushStep("mission-topic", prev.topic, `topic:${prev.topic}->${S.topic}`, prev, `[data-topic="${prev.topic}"]`);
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
        if (t.dataset.rounds) {
            const nextRounds = Number(t.dataset.rounds);
            if (nextRounds !== S.rounds) {
                S.rounds = nextRounds;
                pushStep("mission-rounds", `${prev.rounds} gates`, `rounds:${prev.rounds}->${S.rounds}`, prev, `[data-rounds="${prev.rounds}"]`);
            }
        }
        if (t.dataset.opt) S.pa = Number(t.dataset.opt);
        renderAll();
    });

    function bootMission() {
        const customInput = $("mission-custom");
        if (customInput) {
            customInput.value = S.custom;
            customInput.addEventListener("input", (e) => {
                S.custom = e.target.value;
                renderPreview();
                renderSummary();
                save();
            });
        }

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
