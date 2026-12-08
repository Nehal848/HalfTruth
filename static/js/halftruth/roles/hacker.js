/**
 * Hacker role Alpine component: monospace CLI terminal with 4P signal/lockout support.
 */

const ALLOWED_COMMANDS = ["help", "diag", "scan", "hint", "clue"];
const MAX_LINES = 200;

export function registerHackerRole(Alpine) {
    Alpine.data("hackerTerminal", () => ({
        input: "",
        history: [],
        historyIdx: -1,
        lines: [],
        lineSeq: 1,
        _prevCommsOnline: null,

        init() {
            const banner = Alpine.store("ht").state?.theme_pack?.banner || "HALFTRUTH NODE TERMINAL";
            this.appendLine(
                "sys",
                `${banner} — Type diag, scan, or help below (or click a Quick Command button).`
            );
            this.$watch("$store.ht.state?.systems?.comms_online", (online) => {
                if (online === false && this._prevCommsOnline !== false) {
                    this.appendLine("err", "Comms offline — ask your coordinator for more signal");
                }
                this._prevCommsOnline = online;
            });
            if (this.systems && this.systems.comms_online === false) {
                this._prevCommsOnline = false;
                this.appendLine("err", "Comms offline — ask your coordinator for more signal");
            }
        },

        get priv() {
            return Alpine.store("ht").state?.private || {};
        },

        get puzzles() {
            return Alpine.store("ht").state?.puzzles || {};
        },

        get rescue() {
            return this.puzzles.rescue || null;
        },

        get systems() {
            return Alpine.store("ht").state?.systems || null;
        },

        get lockoutRemainingMs() {
            const until = this.systems?.lockout_until_ms;
            if (!until || !this.systems?.locked) {
                return 0;
            }
            return Math.max(0, until - Alpine.store("ht").clockNowMs);
        },

        get isLocked() {
            return Boolean(this.systems?.locked && this.lockoutRemainingMs > 0);
        },

        appendLine(kind, text) {
            this.lines = [...this.lines, { id: this.lineSeq++, kind, text }].slice(-MAX_LINES);
            this.$nextTick(() => {
                const box = this.$refs.scrollback;
                if (box) {
                    box.scrollTop = box.scrollHeight;
                }
            });
        },

        autocomplete() {
            const raw = this.input.trim().toLowerCase();
            if (!raw) {
                return;
            }
            const match = ALLOWED_COMMANDS.find((cmd) => cmd.startsWith(raw));
            if (match) {
                this.input = match;
            }
        },

        historyUp() {
            if (this.history.length === 0) {
                return;
            }
            if (this.historyIdx === -1) {
                this.historyIdx = this.history.length - 1;
            } else if (this.historyIdx > 0) {
                this.historyIdx -= 1;
            }
            this.input = this.history[this.historyIdx];
        },

        historyDown() {
            if (this.historyIdx === -1) {
                return;
            }
            if (this.historyIdx < this.history.length - 1) {
                this.historyIdx += 1;
                this.input = this.history[this.historyIdx];
            } else {
                this.historyIdx = -1;
                this.input = "";
            }
        },

        async runQuick(cmd) {
            this.input = cmd;
            await this.submit();
        },

        async runRescueCmd(cmd) {
            this.input = cmd;
            await this.submit();
        },

        async runHintLevel(level) {
            const ht = Alpine.store("ht");
            if (ht.controlsDisabled || this.isLocked || ht.isBusy("terminal_cmd")) {
                return;
            }
            this.appendLine("cmd", `halftruth@node:~$ hint --level ${level}`);
            try {
                const fb = await ht.act("terminal_cmd", { cmd: "hint", level }, "terminal_cmd");
                if (fb) {
                    ht.playSuccess();
                    const costNote = fb.hint_cost_s ? ` (-${fb.hint_cost_s}s, ${fb.hints_left} uses left)` : ` (${fb.hints_left} uses left)`;
                    this.appendLine("out", `[HINT L${fb.level || level}] ${fb.clue}${costNote}`);
                }
            } catch (err) {
                this.appendLine("err", `Error: ${err?.msg || "Hint failed."}`);
            }
        },

        async submit() {
            const ht = Alpine.store("ht");
            const cmd = this.input.trim().toLowerCase();
            if (!cmd || ht.controlsDisabled || this.isLocked || ht.isBusy("terminal_cmd")) {
                return;
            }
            this.appendLine("cmd", `halftruth@node:~$ ${cmd}`);
            this.history = [...this.history, cmd];
            this.historyIdx = -1;
            this.input = "";

            if (cmd === "clear") {
                this.lines = [];
                return;
            }

            if (this.rescue) {
                if (cmd === "hint" || cmd === "clue") {
                    await ht.rescueHint();
                    const unlocked = ht.rescue?.unlocked_hints || [];
                    if (unlocked.length > 0) {
                        this.appendLine("out", `[HINT #${unlocked.length}] ${unlocked[unlocked.length - 1]}`);
                    }
                    return;
                }
                try {
                    const fb = await ht.act("rescue_inspect", { command: cmd }, "rescue_inspect");
                    if (fb?.output) {
                        ht.playSuccess();
                        this.appendLine("out", `[${String(fb.command || cmd).toUpperCase()}] ${fb.output}`);
                    }
                } catch (err) {
                    this.appendLine("err", `Error: ${err?.msg || "Diagnostic failed."}`);
                }
                return;
            }

            const hintMatch = cmd.match(/^(?:hint|clue)(?:\s+--level)?\s+([123])$/);
            if (hintMatch) {
                const level = Number(hintMatch[1]);
                try {
                    const fb = await ht.act("terminal_cmd", { cmd: "hint", level }, "terminal_cmd");
                    if (fb) {
                        ht.playSuccess();
                        const costNote = fb.hint_cost_s ? ` (-${fb.hint_cost_s}s, ${fb.hints_left} uses left)` : ` (${fb.hints_left} uses left)`;
                        this.appendLine("out", `[HINT L${fb.level || level}] ${fb.clue}${costNote}`);
                    }
                } catch (err) {
                    this.appendLine("err", `Error: ${err?.msg || "Hint failed."}`);
                }
                return;
            }

            if (!ALLOWED_COMMANDS.includes(cmd)) {
                this.appendLine(
                    "err",
                    `Unknown command '${cmd}'. Allowed: ${ALLOWED_COMMANDS.join(", ")}, clear`
                );
                return;
            }

            try {
                const fb = await ht.act("terminal_cmd", { cmd }, "terminal_cmd");
                if (!fb) {
                    return;
                }
                if (fb.cmd === "help") {
                    this.appendLine("out", `Available commands: ${(fb.commands || []).join(", ")}`);
                } else if (fb.cmd === "diag") {
                    ht.playSuccess();
                    this.appendLine("out", `[DIAG] Hardware serial acquired: ${fb.serial}`);
                } else if (fb.cmd === "scan") {
                    ht.playSuccess();
                    this.appendLine("out", `[SCAN] Encrypted feed unlocked — header: ${fb.header}`);
                } else if (fb.cmd === "hint" || fb.cmd === "clue") {
                    ht.playSuccess();
                    const costNote = fb.hint_cost_s ? ` (-${fb.hint_cost_s}s, ${fb.hints_left} hints left)` : "";
                    this.appendLine("out", `[HINT] ${fb.clue}${costNote}`);
                }
            } catch (err) {
                if (err?.code === "insufficient_power") {
                    this.appendLine(
                        "err",
                        "Comms offline — ask your coordinator for more signal"
                    );
                } else {
                    this.appendLine("err", `Error: ${err?.msg || "Command failed."}`);
                }
            }
        },
    }));
}

if (typeof window !== "undefined") {
    window.__htRoleRegisters = window.__htRoleRegisters || [];
    window.__htRoleRegisters.push(registerHackerRole);
}
