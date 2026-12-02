/**
 * Shared pure environment math helpers reused across live Coordinator UI, Spectator, and Replay.
 */

export function extrapolateHeat(heatBlock, nowEstMs) {
    if (!heatBlock || typeof heatBlock.value !== "number") {
        return 0;
    }
    const baseMs = typeof heatBlock.at_ms === "number" ? heatBlock.at_ms : nowEstMs;
    const elapsedS = Math.max(0, (nowEstMs - baseMs) / 1000);
    const raw = heatBlock.value + (heatBlock.rate_per_s || 0) * elapsedS;
    return Math.max(0, Math.min(100, raw));
}
