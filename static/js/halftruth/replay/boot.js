/**
 * Bootstrapper for the forensic Replay Viewer page.
 */

import { formatTime } from "../ui.js";
import { createReplayStore } from "./store.js";

function bootstrapReplay(Alpine) {
    const el = document.getElementById("ht-replay-bootstrap");
    if (!el) {
        return;
    }
    const bootstrap = JSON.parse(el.textContent);
    const store = createReplayStore(bootstrap);
    Alpine.store("replay", store);
    Alpine.magic("htFormatTime", () => formatTime);
    store.init();
}

if (typeof document !== "undefined") {
    document.addEventListener("alpine:init", () => {
        if (window.Alpine) {
            bootstrapReplay(window.Alpine);
        }
    });
}
