/**
 * Coordinator role Alpine component: power slider, extrapolated heat, vents, hold-to-override.
 */

import { extrapolateHeat } from "../env_helpers.js";

export { extrapolateHeat };

export function registerCoordinatorRole(Alpine) {
    Alpine.data("coordinatorConsole", () => ({
        draftComms: null,
        ghostComms: null,
        holdActive: false,
        holdProgress: 0,
        _holdStartPerf: 0,
        _holdTimer: null,
        _heatTimer: null,
        nowPerfMs: Date.now(),

        init() {
            const env = this.env;
            if (typeof env.power?.comms === "number") {
                this.draftComms = env.power.comms;
            }
            this._heatTimer = setInterval(() => {
                this.nowPerfMs = Date.now();
            }, 100);
            this.$watch("$store.ht.state", () => {
                const srvComms = this.serverComms;
                this.draftComms = srvComms;
                this.ghostComms = null;
            });
        },

        destroy() {
            if (this._heatTimer) {
                clearInterval(this._heatTimer);
                this._heatTimer = null;
            }
            this.cancelOverrideHold();
        },

        get env() {
            return Alpine.store("ht").state?.environment || {};
        },

        get nowEstMs() {
            const ht = Alpine.store("ht");
            return this.nowPerfMs + (ht.skewMs || 0);
        },

        get serverComms() {
            return this.env.power?.comms ?? 50;
        },

        get serverVault() {
            return this.env.power?.vault ?? 50;
        },

        get displayComms() {
            return this.draftComms !== null ? this.draftComms : this.serverComms;
        },

        get displayVault() {
            return 100 - this.displayComms;
        },

        get currentHeat() {
            return extrapolateHeat(this.env.heat, this.nowEstMs);
        },

        get heatRate() {
            return Number(this.env.heat?.rate_per_s || 0);
        },

        get heatRateLabel() {
            const r = this.heatRate;
            if (r > 0.005) {
                return `Heating +${r.toFixed(2)}/s`;
            }
            if (r < -0.005) {
                return `Cooling ${r.toFixed(2)}/s`;
            }
            return "Thermal equilibrium 0.00/s";
        },

        get heatZone() {
            const h = this.currentHeat;
            if (h >= 85) {
                return "critical";
            }
            if (h >= 60) {
                return "warning";
            }
            return "nominal";
        },

        get vents() {
            return this.env.vents || [];
        },

        get maxOpenVents() {
            return this.env.max_open_vents ?? 2;
        },

        get openVentCount() {
            return this.vents.filter((v) => v.open).length;
        },

        get ventLimitReached() {
            return this.openVentCount >= this.maxOpenVents;
        },

        ventCooldownMs(vent) {
            if (!vent || !vent.cooldown_until_ms) {
                return 0;
            }
            return Math.max(0, vent.cooldown_until_ms - this.nowEstMs);
        },

        get lockoutRemainingMs() {
            const until = this.env.lockout_until_ms;
            if (!until) {
                return 0;
            }
            return Math.max(0, until - this.nowEstMs);
        },

        get overrideAvailable() {
            return Boolean(this.env.override?.available);
        },

        async commitPower() {
            const ht = Alpine.store("ht");
            const target = Number(this.displayComms);
            if (
                ht.controlsDisabled ||
                ht.isBusy("set_power") ||
                target === this.serverComms
            ) {
                this.draftComms = this.serverComms;
                return;
            }
            this.ghostComms = target;
            try {
                await ht.act("set_power", { comms: target }, "set_power");
                ht.playClick();
            } catch (_err) {
                this.draftComms = this.serverComms;
                this.ghostComms = null;
            }
        },

        async toggleVent(ventId) {
            const ht = Alpine.store("ht");
            const key = `vent_${ventId}`;
            if (ht.controlsDisabled || ht.isBusy(key)) {
                return;
            }
            try {
                await ht.act("toggle_vent", { vent: ventId }, key);
                ht.playClick();
            } catch (_err) {
                // Error toast displayed by store
            }
        },

        startOverrideHold(event) {
            if (event && event.repeat) {
                return;
            }
            const ht = Alpine.store("ht");
            if (!this.overrideAvailable || ht.controlsDisabled || ht.isBusy("override")) {
                return;
            }
            if (this.holdActive) {
                return;
            }
            this.holdActive = true;
            this.holdProgress = 0;
            this._holdStartPerf = typeof performance !== "undefined" ? performance.now() : Date.now();

            this._holdTimer = setInterval(() => {
                const now = typeof performance !== "undefined" ? performance.now() : Date.now();
                const elapsed = now - this._holdStartPerf;
                this.holdProgress = Math.min(1, elapsed / 2000);
                if (this.holdProgress >= 1) {
                    this.cancelOverrideHold();
                    this._submitOverride();
                }
            }, 50);
        },

        cancelOverrideHold() {
            this.holdActive = false;
            this.holdProgress = 0;
            if (this._holdTimer) {
                clearInterval(this._holdTimer);
                this._holdTimer = null;
            }
        },

        async _submitOverride() {
            const ht = Alpine.store("ht");
            if (!this.overrideAvailable || ht.controlsDisabled || ht.isBusy("override")) {
                return;
            }
            try {
                const fb = await ht.act("override", {}, "override");
                if (fb?.applied_s || fb?.bonus_s) {
                    ht.playSuccess();
                    ht.pushToast(
                        `Dead-Man Override engaged (+${fb.applied_s || fb.bonus_s}s)`,
                        "success"
                    );
                }
            } catch (_err) {
                // Store handles override_used / override_unsafe toast
            }
        },

        async useReviewToken() {
            const ht = Alpine.store("ht");
            if (ht.controlsDisabled || ht.isBusy("review_token")) {
                return;
            }
            try {
                const fb = await ht.act("review_token", {}, "review_token");
                if (fb?.result === "review_used") {
                    ht.playSuccess();
                    ht.pushToast(
                        `Review token used (${fb.review_tokens_left} left)`,
                        "success"
                    );
                }
            } catch (_err) {
                // Store handles review_limit / review_unavailable toast
            }
        },

        async useTimeBank() {
            const ht = Alpine.store("ht");
            if (ht.controlsDisabled || ht.isBusy("time_bank")) {
                return;
            }
            try {
                const fb = await ht.act("time_bank", {}, "time_bank");
                if (fb?.result === "time_bank_used") {
                    ht.playSuccess();
                    ht.pushToast(
                        `Time Bank: +10s added (${fb.time_bank_left} left)`,
                        "success"
                    );
                }
            } catch (_err) {
                // Toast handled in store
            }
        },
    }));
}

if (typeof window !== "undefined") {
    window.__htRoleRegisters = window.__htRoleRegisters || [];
    window.__htRoleRegisters.push(registerCoordinatorRole);
}
