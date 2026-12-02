/**
 * Bootstrapper loaded before Alpine initializes: registers $store.ht and active role component.
 */

import { createHalfTruthStore } from "./store.js";
import { formatRelativeTime, formatTime } from "./ui.js";

function bootstrapHalfTruth(Alpine) {
    const el = document.getElementById("ht-bootstrap");
    if (!el) {
        return;
    }
    const bootstrap = JSON.parse(el.textContent);
    const store = createHalfTruthStore(bootstrap);
    Alpine.store("ht", store);
    Alpine.magic("htFormatTime", () => formatTime);
    Alpine.magic("htRelativeTime", () => formatRelativeTime);

    const registers = window.__htRoleRegisters || [];
    for (const registerFn of registers) {
        registerFn(Alpine);
    }

    store.init();
}

if (typeof document !== "undefined") {
    document.addEventListener("alpine:init", () => {
        if (window.Alpine) {
            bootstrapHalfTruth(window.Alpine);
        }
    });
}
