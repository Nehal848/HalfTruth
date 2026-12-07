/**
 * Field Agent role Alpine component: wire cutter, 4P auth/vault stage, & OTP keypad.
 */

export function registerAgentRole(Alpine) {
    Alpine.data("agentDeck", () => ({
        confirmWireId: null,
        code: "",
        wireSuccessPulse: false,
        otpSuccessPulse: false,
        selectedChoice: null,
        decodedText: "",
        selectedOddChoices: [],
        pairSelections: [0, 1, 2, 3],
        chainOrder: [0, 1, 2, 3],
        commitPending: false,
        commitCountdownS: 2,
        _commitTimer: null,

        init() {
            this.$watch("$store.ht.state?.puzzles?.quiz?.current_round", () => {
                this.resetGateInputs();
            });
            this.$watch("$store.ht.state?.puzzles?.quiz?.locked_pairs", (lp) => {
                if (lp && typeof lp === "object") {
                    const next = [...this.pairSelections];
                    for (const [dKey, tVal] of Object.entries(lp)) {
                        next[Number(dKey)] = Number(tVal);
                    }
                    this.pairSelections = next;
                }
            });
        },

        destroy() {
            this.cancelCommit();
        },

        resetGateInputs() {
            this.cancelCommit();
            this.selectedChoice = null;
            this.decodedText = "";
            this.selectedOddChoices = [];
            this.pairSelections = [0, 1, 2, 3];
            this.chainOrder = [0, 1, 2, 3];
        },

        get priv() {
            return Alpine.store("ht").state?.private || {};
        },

        get wires() {
            return this.priv.wires || [];
        },

        get systems() {
            return Alpine.store("ht").state?.systems || null;
        },

        get is4P() {
            return Boolean(this.systems);
        },

        get authOk() {
            return !this.is4P || Boolean(this.systems?.auth_ok);
        },

        get isAuthStage() {
            return this.is4P && !this.authOk && !this.otpSolved;
        },

        get otpLength() {
            return this.priv.otp_length || 6;
        },

        get expectedCodeLength() {
            return this.isAuthStage ? 3 : this.otpLength;
        },

        get wiresSolved() {
            return Alpine.store("ht").state?.puzzles?.wires?.status === "solved";
        },

        get otpSolved() {
            return Alpine.store("ht").state?.puzzles?.otp?.status === "solved";
        },

        get activeItem() {
            return Alpine.store("ht").state?.sequence?.active_item || null;
        },

        get wiresLocked() {
            return this.activeItem !== null && this.activeItem !== "wires";
        },

        get otpLocked() {
            return this.activeItem !== null && this.activeItem !== "otp";
        },

        get quizLocked() {
            return this.activeItem !== null && !this.activeItem.startsWith("quiz:");
        },

        isOptionEliminated(idx) {
            return (this.quiz?.eliminated_options || []).includes(idx);
        },

        themedWireName(wire) {
            return Alpine.store("ht").state?.theme_pack?.wire_names?.[wire?.colour] || "";
        },

        get quiz() {
            return Alpine.store("ht").state?.puzzles?.quiz || null;
        },

        get quizSolved() {
            return this.quiz?.status === "solved";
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

        openWireConfirm(wire) {
            const ht = Alpine.store("ht");
            if (
                wire.cut ||
                this.wiresSolved ||
                this.isLocked ||
                ht.controlsDisabled ||
                ht.isBusy(`wire_${wire.id}`)
            ) {
                return;
            }
            ht.playClick();
            this.confirmWireId = wire.id;
            this.$nextTick(() => {
                const btn = this.$refs.confirmCutBtn;
                if (btn) {
                    btn.focus();
                }
            });
        },

        cancelWireConfirm() {
            const prevId = this.confirmWireId;
            this.confirmWireId = null;
            if (prevId !== null) {
                this.$nextTick(() => {
                    const el = document.getElementById(`ht-wire-btn-${prevId}`);
                    if (el) {
                        el.focus();
                    }
                });
            }
        },

        async confirmCutWire() {
            const wireId = this.confirmWireId;
            if (wireId === null) {
                return;
            }
            const ht = Alpine.store("ht");
            if (ht.controlsDisabled || this.isLocked || ht.isBusy(`wire_${wireId}`)) {
                return;
            }
            this.confirmWireId = null;
            try {
                const fb = await ht.act("cut_wire", { wire_id: wireId }, `wire_${wireId}`);
                if (fb?.result === "disarmed") {
                    ht.playSuccess();
                    this.wireSuccessPulse = true;
                    setTimeout(() => {
                        this.wireSuccessPulse = false;
                    }, 900);
                }
            } catch (_err) {
                // Error toast already shown by store
            }
        },

        pressDigit(digit) {
            const ht = Alpine.store("ht");
            if (
                this.otpSolved ||
                this.isLocked ||
                ht.controlsDisabled ||
                ht.isBusy("enter_otp") ||
                ht.isBusy("enter_auth")
            ) {
                return;
            }
            if (this.code.length >= this.expectedCodeLength) {
                return;
            }
            ht.playClick();
            this.code += String(digit);
        },

        backspaceDigit() {
            if (this.code.length > 0) {
                this.code = this.code.slice(0, -1);
            }
        },

        clearDigits() {
            Alpine.store("ht").playClick();
            this.code = "";
        },

        async submitOtp() {
            const ht = Alpine.store("ht");
            const actionName = this.isAuthStage ? "enter_auth" : "enter_otp";
            if (
                this.otpSolved ||
                this.isLocked ||
                ht.controlsDisabled ||
                ht.isBusy("enter_otp") ||
                ht.isBusy("enter_auth") ||
                this.code.length !== this.expectedCodeLength
            ) {
                return;
            }
            const submitted = this.code;
            try {
                const fb = await ht.act(actionName, { code: submitted }, actionName);
                this.code = "";
                if (fb?.result === "accepted") {
                    ht.playSuccess();
                    this.otpSuccessPulse = true;
                    setTimeout(() => {
                        this.otpSuccessPulse = false;
                    }, 900);
                }
            } catch (_err) {
                this.code = "";
            }
        },

        get canCommitRound() {
            if (!this.quiz || this.quizSolved || this.quizLocked) {
                return false;
            }
            const fmt = this.quiz.format || "split_question";
            if (fmt === "split_question" || fmt === "half_truth") {
                return this.selectedChoice !== null && !this.isOptionEliminated(this.selectedChoice);
            }
            if (fmt === "decode_term") {
                return this.decodedText.trim().length >= 2;
            }
            if (fmt === "odd_one_out") {
                return this.selectedOddChoices.length === 2;
            }
            if (fmt === "match_pairs") {
                return new Set(this.pairSelections).size === 4;
            }
            if (fmt === "order_chain") {
                return this.chainOrder.length === 4;
            }
            return false;
        },

        selectChoice(idx) {
            if (this.isOptionEliminated(idx)) {
                return;
            }
            Alpine.store("ht").playClick();
            this.selectedChoice = idx;
        },

        toggleOddItem(idx) {
            if (this.isOptionEliminated(idx)) {
                return;
            }
            Alpine.store("ht").playClick();
            if (this.selectedOddChoices.includes(idx)) {
                this.selectedOddChoices = this.selectedOddChoices.filter((x) => x !== idx);
            } else if (this.selectedOddChoices.length < 2) {
                this.selectedOddChoices = [...this.selectedOddChoices, idx];
            } else {
                this.selectedOddChoices = [this.selectedOddChoices[1], idx];
            }
        },

        isPairLocked(dIdx) {
            return Object.prototype.hasOwnProperty.call(this.quiz?.locked_pairs || {}, String(dIdx));
        },

        setPairChoice(dIdx, tIdx) {
            if (this.isPairLocked(dIdx)) {
                return;
            }
            Alpine.store("ht").playClick();
            const next = [...this.pairSelections];
            next[dIdx] = tIdx;
            this.pairSelections = next;
        },

        async lockSinglePair(dIdx) {
            const ht = Alpine.store("ht");
            if (this.isPairLocked(dIdx) || ht.controlsDisabled || this.isLocked) {
                return;
            }
            try {
                const fb = await ht.act(
                    "round_interact",
                    { kind: "link_pair", def_idx: dIdx, term_idx: this.pairSelections[dIdx] },
                    "round_interact"
                );
                if (fb?.result === "pair_locked") {
                    ht.playSuccess();
                } else if (fb?.result === "pair_wrong") {
                    ht.pushToast(`Mismatch (-${fb.penalty_s || 0}s, ${fb.tries_left} tries left)`, "warning");
                }
            } catch (_err) {
                // Toast handled in store
            }
        },

        moveChainStep(pos, delta) {
            const target = pos + delta;
            if (target < 0 || target >= this.chainOrder.length) {
                return;
            }
            Alpine.store("ht").playClick();
            const next = [...this.chainOrder];
            const tmp = next[pos];
            next[pos] = next[target];
            next[target] = tmp;
            this.chainOrder = next;
        },

        async checkChainOrder() {
            const ht = Alpine.store("ht");
            if (ht.controlsDisabled || this.isLocked) {
                return;
            }
            try {
                const fb = await ht.act(
                    "round_interact",
                    { kind: "check_order", order: [...this.chainOrder] },
                    "round_interact"
                );
                if (fb) {
                    ht.pushToast(`${fb.right_count}/4 steps are in the right spot`, "info");
                }
            } catch (_err) {
                // Toast handled in store
            }
        },

        async toggleDoubleDown() {
            const ht = Alpine.store("ht");
            if (ht.controlsDisabled || this.isLocked) {
                return;
            }
            try {
                await ht.act("round_interact", { kind: "double_down" }, "round_interact");
            } catch (_err) {
                // Toast handled in store
            }
        },

        beginCommit() {
            if (!this.canCommitRound || this.commitPending) {
                return;
            }
            Alpine.store("ht").playClick();
            this.commitPending = true;
            this.commitCountdownS = 2;
            this._commitTimer = setInterval(() => {
                if (this.commitCountdownS <= 1) {
                    this.executeCommitNow();
                } else {
                    this.commitCountdownS -= 1;
                }
            }, 1000);
        },

        cancelCommit() {
            this.commitPending = false;
            this.commitCountdownS = 2;
            if (this._commitTimer) {
                clearInterval(this._commitTimer);
                this._commitTimer = null;
            }
        },

        async executeCommitNow() {
            const ht = Alpine.store("ht");
            this.cancelCommit();
            if (!this.canCommitRound || !this.quiz || this.isLocked || ht.controlsDisabled) {
                return;
            }
            const fmt = this.quiz.format || "split_question";
            let payload = {};
            if (fmt === "split_question" || fmt === "half_truth") {
                payload = { choice: this.selectedChoice };
            } else if (fmt === "decode_term") {
                payload = { text: this.decodedText.trim() };
            } else if (fmt === "odd_one_out") {
                payload = { choices: [...this.selectedOddChoices] };
            } else if (fmt === "match_pairs") {
                payload = { pairs: [...this.pairSelections] };
            } else if (fmt === "order_chain") {
                payload = { order: [...this.chainOrder] };
            }
            try {
                const fb = await ht.act("round_submit", payload, "round_submit");
                if (fb?.result === "correct") {
                    ht.playSuccess();
                    this.resetGateInputs();
                } else if (fb?.result === "retry") {
                    ht.pushToast(fb.message || "Free retry — try another!", "warning");
                }
            } catch (_err) {
                // Toast handled in store
            }
        },

        async answerQuiz(choiceIdx) {
            const ht = Alpine.store("ht");
            if (
                !this.quiz ||
                this.quizSolved ||
                this.isLocked ||
                ht.controlsDisabled ||
                ht.isBusy("answer_quiz")
            ) {
                return;
            }
            ht.playClick();
            try {
                const fb = await ht.act("answer_quiz", { choice: choiceIdx }, "answer_quiz");
                if (fb?.result === "correct") {
                    ht.playSuccess();
                }
            } catch (_err) {
                // Toast handled in store
            }
        },

        handleKeypadKey(event) {
            if (event.key >= "0" && event.key <= "9") {
                event.preventDefault();
                this.pressDigit(event.key);
            } else if (event.key === "Backspace") {
                event.preventDefault();
                this.backspaceDigit();
            } else if (event.key === "Escape") {
                event.preventDefault();
                this.clearDigits();
            } else if (event.key === "Enter") {
                event.preventDefault();
                this.submitOtp();
            }
        },
    }));
}

if (typeof window !== "undefined") {
    window.__htRoleRegisters = window.__htRoleRegisters || [];
    window.__htRoleRegisters.push(registerAgentRole);
}
