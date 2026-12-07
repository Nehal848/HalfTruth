/**
 * Field Agent role Alpine component: wire cutter, 4P auth/vault stage, & OTP keypad.
 */

export function registerAgentRole(Alpine) {
    Alpine.data("agentDeck", () => ({
        confirmWireId: null,
        code: "",
        wireSuccessPulse: false,
        otpSuccessPulse: false,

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
