/**
 * Pure deterministic playback engine for HalfTruth forensic replay.
 * Zero DOM dependencies — unit tested directly in Node 22.
 */

import { extrapolateHeat } from "../env_helpers.js";

export const SPEED_STEPS = [0.5, 1, 2, 4, 8];

export function expandFrames(frames, mode = "3P") {
    const roles = mode === "4P"
        ? ["hacker", "analyst", "agent", "coordinator"]
        : ["hacker", "analyst", "agent"];
    const carry = {};
    const expanded = [];
    for (const frame of frames || []) {
        const delta = frame?.views || {};
        for (const r of roles) {
            if (Object.prototype.hasOwnProperty.call(delta, r)) {
                carry[r] = delta[r];
            }
        }
        const snap = {};
        for (const r of roles) {
            if (Object.prototype.hasOwnProperty.call(carry, r)) {
                snap[r] = carry[r];
            }
        }
        expanded.push(snap);
    }
    return expanded;
}

export function findFrameIndexAt(frames, tMs) {
    if (!frames || frames.length === 0) {
        return -1;
    }
    if (tMs <= (frames[0].at_ms ?? 0)) {
        return 0;
    }
    const lastIdx = frames.length - 1;
    if (tMs >= (frames[lastIdx].at_ms ?? 0)) {
        return lastIdx;
    }
    let lo = 0;
    let hi = lastIdx;
    while (lo <= hi) {
        const mid = (lo + hi) >> 1;
        const midT = frames[mid].at_ms ?? 0;
        if (midT <= tMs) {
            lo = mid + 1;
        } else {
            hi = mid - 1;
        }
    }
    return Math.max(0, Math.min(lastIdx, hi));
}

export function remainingMsAt(deadlineSegments, tMs, endedMs = null, endReason = null) {
    if (!deadlineSegments || deadlineSegments.length === 0) {
        return 0;
    }
    const clampedT = endedMs !== null && endedMs !== undefined ? Math.min(tMs, endedMs) : tMs;
    if (endReason === "timeout" && endedMs !== null && endedMs !== undefined && tMs >= endedMs) {
        return 0;
    }
    let active = deadlineSegments[0];
    for (const seg of deadlineSegments) {
        if ((seg.from_ms ?? 0) <= clampedT) {
            active = seg;
        } else {
            break;
        }
    }
    return Math.max(0, (active.to_ms ?? 0) - clampedT);
}

export function heatAtPlayhead(coordEnv, tMs, startedMs = 0) {
    const heat = coordEnv?.heat;
    if (!heat || typeof heat.value !== "number") {
        return 0;
    }
    const evalMs = heat.at_ms >= 1e11 ? startedMs + tMs : tMs;
    return extrapolateHeat(heat, evalMs);
}

export function buildSparklinePolyline(pointsList, width = 120, height = 26) {
    if (!pointsList || pointsList.length === 0) {
        return `0,${height - 2} ${width},${height - 2}`;
    }
    const maxT = Math.max(1, pointsList[pointsList.length - 1].tMs || 1);
    return pointsList
        .map((pt, idx) => {
            const frac =
                pointsList.length === 1 ? 0.5 : (pt.tMs >= 0 && maxT > 0 ? pt.tMs / maxT : idx / (pointsList.length - 1));
            const x = Math.round(Math.max(0, Math.min(1, frac)) * width);
            const hClamped = Math.max(0, Math.min(100, Number(pt.heat || 0)));
            const y = Math.round((height - 2) - (hClamped / 100) * (height - 6));
            return `${x},${y}`;
        })
        .join(" ");
}

export function extractHeatSeries(expandedViews, frames, startedMs = 0) {
    const points = [];
    for (let i = 0; i < (frames || []).length; i += 1) {
        const frm = frames[i];
        const coordEnv = expandedViews?.[i]?.coordinator?.environment;
        if (coordEnv && coordEnv.heat) {
            points.push({
                i: frm.i,
                tMs: Number(frm.at_ms || 0),
                heat: Number(coordEnv.heat.value || 0),
                rate: Number(coordEnv.heat.rate_per_s || 0),
            });
        }
    }
    return points;
}

export function createPlaybackController({ maxMs = 0, initialSpeed = 1 } = {}) {
    return {
        tMs: 0,
        maxMs: Math.max(0, Number(maxMs) || 0),
        playing: false,
        speed: SPEED_STEPS.includes(initialSpeed) ? initialSpeed : 1,
        loopRange: null, // { fromMs, toMs } | null

        setBounds(nextMaxMs) {
            this.maxMs = Math.max(0, Number(nextMaxMs) || 0);
            this.tMs = Math.max(0, Math.min(this.maxMs, this.tMs));
        },

        play() {
            if (this.tMs >= this.maxMs && this.maxMs > 0 && !this.loopRange) {
                this.tMs = 0;
            }
            if (this.loopRange && (this.tMs < this.loopRange.fromMs || this.tMs >= this.loopRange.toMs)) {
                this.tMs = this.loopRange.fromMs;
            }
            this.playing = true;
        },

        pause() {
            this.playing = false;
        },

        toggle() {
            if (this.playing) {
                this.pause();
            } else {
                this.play();
            }
            return this.playing;
        },

        seek(targetMs) {
            const clamped = Math.max(0, Math.min(this.maxMs, Number(targetMs) || 0));
            this.tMs = clamped;
            return this.tMs;
        },

        setSpeed(nextSpeed) {
            if (SPEED_STEPS.includes(nextSpeed)) {
                this.speed = nextSpeed;
            }
            return this.speed;
        },

        stepSpeed(delta) {
            const idx = SPEED_STEPS.indexOf(this.speed);
            const cur = idx === -1 ? SPEED_STEPS.indexOf(1) : idx;
            const nextIdx = Math.max(0, Math.min(SPEED_STEPS.length - 1, cur + delta));
            this.speed = SPEED_STEPS[nextIdx];
            return this.speed;
        },

        setLoopRange(fromMs, toMs) {
            if (fromMs === null || toMs === null) {
                this.loopRange = null;
                return null;
            }
            const lo = Math.max(0, Math.min(this.maxMs, Number(fromMs) || 0));
            const hi = Math.max(lo, Math.min(this.maxMs, Number(toMs) || 0));
            if (hi <= lo) {
                this.loopRange = null;
                return null;
            }
            this.loopRange = { fromMs: lo, toMs: hi };
            if (this.tMs < lo || this.tMs > hi) {
                this.tMs = lo;
            }
            return this.loopRange;
        },

        advance(deltaRealMs) {
            if (!this.playing) {
                return false;
            }
            const dt = Math.max(0, Number(deltaRealMs) || 0) * this.speed;
            let nextT = this.tMs + dt;
            if (this.loopRange) {
                if (nextT >= this.loopRange.toMs) {
                    const span = Math.max(1, this.loopRange.toMs - this.loopRange.fromMs);
                    nextT = this.loopRange.fromMs + ((nextT - this.loopRange.fromMs) % span);
                }
                this.tMs = nextT;
                return true;
            }
            if (nextT >= this.maxMs) {
                this.tMs = this.maxMs;
                this.playing = false;
                return true;
            }
            this.tMs = nextT;
            return true;
        },
    };
}
