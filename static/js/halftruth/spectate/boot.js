/**
 * Bootstrapper for the read-only Judge / Spectator dashboard.
 */

import { formatTime } from "../ui.js";
import { createJudgeStore } from "./store.js";

function bootstrapJudge(Alpine) {
    const el = document.getElementById("ht-judge-bootstrap");
    if (!el) {
        return;
    }
    const bootstrap = JSON.parse(el.textContent);
    const store = createJudgeStore(bootstrap);
    Alpine.store("judge", store);
    Alpine.magic("htFormatTime", () => formatTime);
    store.init();
}

if (typeof document !== "undefined") {
    document.addEventListener("alpine:init", () => {
        if (window.Alpine) {
            bootstrapJudge(window.Alpine);
        }
    });
}
