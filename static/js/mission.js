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

    const TOPICS = ["Networking", "Cybersecurity", "Python", "Biology", "History", "Custom"];
    const MODES = [
        {
            k: "edu",
            c: "#00e5ff",
            bg: "#061a20",
            tag: "MODE A",
            name: "Education",
            desc: "Pick a topic. Clues, puzzles and quiz rounds are built around it, and every role holds a different piece of each question.",
            b: [
                "Quiz rounds between modules",
                "Question, clue and answers split across roles",
                "Score and explanations after the match",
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

    const S = { mode: "edu", topic: "Networking", custom: "", rounds: 5, pa: -1 };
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
    const canContinue = () => S.mode === "classic" || S.topic !== "Custom" || S.custom.trim().length > 0;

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
        $("mission-sum").textContent =
            S.mode === "classic" ? "Classic mission" : `Education \u00B7 ${topicName()} \u00B7 ${S.rounds} rounds`;
        const go = $("mission-go");
        const ok = canContinue();
        go.style.background = ok ? "#ff2e88" : "#2a2a36";
        go.style.color = ok ? "#0b0b10" : "#a8a6b3";
        go.setAttribute("aria-disabled", String(!ok));
        $("mission-custom-n").textContent = `${S.custom.length}/40`;
        $("mission-topic-panel").hidden = S.mode !== "edu";
    }

    function save() {
        const mission =
            S.mode === "classic"
                ? { type: "classic" }
                : { type: "education", topic: topicName(), preset: S.topic !== "Custom", rounds: S.rounds };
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

    document.addEventListener("click", (e) => {
        const t = e.target.closest("[data-mode],[data-topic],[data-rounds],[data-opt]");
        if (!t) return;
        if (t.dataset.mode) S.mode = t.dataset.mode;
        if (t.dataset.topic) {
            S.topic = t.dataset.topic;
            S.pa = -1;
        }
        if (t.dataset.rounds) S.rounds = Number(t.dataset.rounds);
        if (t.dataset.opt) S.pa = Number(t.dataset.opt);
        renderAll();
    });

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

    renderAll();
})();
