/**
 * Shared UI helpers: time formatting, toasts, synthesized Web Audio, focus helpers.
 */

export function formatTime(ms) {
    const safeMs = typeof ms === "number" && Number.isFinite(ms) ? Math.max(0, ms) : 0;
    const totalSeconds = Math.ceil(safeMs / 1000);
    const minutes = Math.floor(totalSeconds / 60);
    const seconds = totalSeconds % 60;
    return `${String(minutes).padStart(2, "0")}:${String(seconds).padStart(2, "0")}`;
}

export function formatRelativeTime(timestampMs, nowMs = Date.now()) {
    const diffSec = Math.max(0, Math.floor((nowMs - timestampMs) / 1000));
    if (diffSec < 5) {
        return "just now";
    }
    if (diffSec < 60) {
        return `${diffSec}s ago`;
    }
    const mins = Math.floor(diffSec / 60);
    return `${mins}m ago`;
}

export function addToastToList(list, toast, maxVisible = 3) {
    const next = [...list, toast];
    return next.length > maxVisible ? next.slice(next.length - maxVisible) : next;
}

export function removeToastFromList(list, id) {
    return list.filter((item) => item.id !== id);
}

export function focusElementById(id) {
    if (typeof document === "undefined") {
        return;
    }
    const el = document.getElementById(id);
    if (el && typeof el.focus === "function") {
        el.focus();
    }
}

export class SoundManager {
    constructor(storage = null) {
        this.storage = storage || (typeof window !== "undefined" ? window.localStorage : null);
        this.ctx = null;
        this.unlocked = false;
        this.muted = this._loadMuted();
    }

    _loadMuted() {
        try {
            const raw = this.storage ? this.storage.getItem("ht_muted") : null;
            return raw === null ? true : raw === "true";
        } catch (_err) {
            return true;
        }
    }

    toggleMute() {
        this.muted = !this.muted;
        try {
            if (this.storage) {
                this.storage.setItem("ht_muted", String(this.muted));
            }
        } catch (_err) {
            // Ignore storage unavailability
        }
        if (!this.muted) {
            this.unlock();
            this.click();
        }
        return this.muted;
    }

    unlock() {
        this.unlocked = true;
        if (typeof window === "undefined") {
            return;
        }
        const AudioCtx = window.AudioContext || window.webkitAudioContext;
        if (!AudioCtx) {
            return;
        }
        if (!this.ctx) {
            this.ctx = new AudioCtx();
        }
        if (this.ctx.state === "suspended") {
            this.ctx.resume().catch(() => {});
        }
    }

    _tone(freq, durationSec, type = "sine", gainPeak = 0.08, delaySec = 0) {
        if (this.muted || !this.unlocked || !this.ctx) {
            return;
        }
        try {
            const now = this.ctx.currentTime + delaySec;
            const osc = this.ctx.createOscillator();
            const gain = this.ctx.createGain();
            osc.type = type;
            osc.frequency.setValueAtTime(freq, now);
            gain.gain.setValueAtTime(0.0001, now);
            gain.gain.exponentialRampToValueAtTime(gainPeak, now + 0.01);
            gain.gain.exponentialRampToValueAtTime(0.0001, now + durationSec);
            osc.connect(gain);
            gain.connect(this.ctx.destination);
            osc.start(now);
            osc.stop(now + durationSec + 0.02);
        } catch (_err) {
            // Ignore audio scheduling failures
        }
    }

    click() {
        this._tone(660, 0.04, "triangle", 0.05);
    }

    success() {
        this._tone(523.25, 0.11, "sine", 0.08, 0);
        this._tone(783.99, 0.18, "sine", 0.09, 0.09);
    }

    strike() {
        this._tone(145, 0.22, "sawtooth", 0.1, 0);
        this._tone(110, 0.24, "sawtooth", 0.08, 0.11);
    }

    tick() {
        this._tone(880, 0.03, "square", 0.035);
    }

    end(won) {
        if (won) {
            this._tone(523.25, 0.14, "sine", 0.09, 0);
            this._tone(659.25, 0.14, "sine", 0.09, 0.11);
            this._tone(783.99, 0.28, "sine", 0.1, 0.22);
        } else {
            this._tone(311.13, 0.16, "sawtooth", 0.08, 0);
            this._tone(246.94, 0.16, "sawtooth", 0.08, 0.14);
            this._tone(185.0, 0.3, "sawtooth", 0.09, 0.28);
        }
    }
}
