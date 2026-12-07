/**
 * Shared one-step view/layer history manager (`appStepHistory`) for HalfTruth.
 * Pops only one step per Back invocation, verifies same-origin referrer before calling
 * `window.history.back()`, syncs hash/URL via `replaceState` without duplicate entries,
 * restores keyboard focus, handles bfcache (`pageshow`), and auto-wires `[data-ht-back]`.
 */

const UNSAFE_HISTORY_PATHS = ["/room/create/", "/room/join/"];

export function isSameOriginReferrer(referrer, currentOrigin) {
    if (!referrer || !currentOrigin || typeof referrer !== "string" || typeof currentOrigin !== "string") {
        return false;
    }
    try {
        const refUrl = new URL(referrer);
        return refUrl.origin === currentOrigin;
    } catch (_err) {
        return false;
    }
}

export function isSafeHistoryReferrer(referrer, currentOrigin, avoidPaths = UNSAFE_HISTORY_PATHS) {
    if (!isSameOriginReferrer(referrer, currentOrigin)) {
        return false;
    }
    try {
        const refUrl = new URL(referrer);
        const path = refUrl.pathname || "/";
        return !avoidPaths.some((prefix) => path.startsWith(prefix));
    } catch (_err) {
        return false;
    }
}

export function syncUrlHash(windowObj, hash) {
    if (!windowObj || !windowObj.location || !windowObj.history || typeof windowObj.history.replaceState !== "function") {
        return;
    }
    const base = `${windowObj.location.pathname || "/"}${windowObj.location.search || ""}`;
    const normalized = hash
        ? hash.startsWith("#")
            ? hash
            : `#${hash}`
        : "";
    const targetUrl = `${base}${normalized}`;
    const currentUrl = `${base}${windowObj.location.hash || ""}`;
    if (targetUrl !== currentUrl) {
        try {
            windowObj.history.replaceState(windowObj.history.state, "", targetUrl);
        } catch (_err) {
            // Ignore restricted history environments
        }
    }
}

export function focusElementSafely(target, documentObj) {
    if (!target || !documentObj) {
        return false;
    }
    let el = null;
    if (typeof target === "string") {
        try {
            el = documentObj.querySelector(target);
        } catch (_err) {
            el = null;
        }
    } else if (typeof target === "object" && typeof target.focus === "function") {
        el = target;
    }
    if (!el || typeof el.focus !== "function") {
        return false;
    }
    const tag = String(el.tagName || "").toUpperCase();
    const nativelyFocusable =
        tag === "A" ||
        tag === "BUTTON" ||
        tag === "INPUT" ||
        tag === "SELECT" ||
        tag === "TEXTAREA" ||
        (typeof el.hasAttribute === "function" && el.hasAttribute("tabindex"));
    if (!nativelyFocusable && typeof el.setAttribute === "function") {
        el.setAttribute("tabindex", "-1");
    }
    try {
        el.focus({ preventScroll: true });
    } catch (_err) {
        try {
            el.focus();
        } catch (_err2) {
            return false;
        }
    }
    return true;
}

export function createStepHistory(options = {}) {
    const windowObj =
        options.windowObj !== undefined
            ? options.windowObj
            : typeof window !== "undefined"
              ? window
              : null;
    const documentObj =
        options.documentObj !== undefined
            ? options.documentObj
            : typeof document !== "undefined"
              ? document
              : null;
    const maxEntries = Number.isFinite(options.maxEntries) ? Math.max(1, options.maxEntries) : 32;

    const appStepHistory = [];
    const listeners = new Set();
    let restoring = false;

    function emit(detail) {
        if (typeof options.onChange === "function") {
            try {
                options.onChange(detail);
            } catch (_err) {
                // Keep step navigation isolated from subscriber errors
            }
        }
        listeners.forEach((fn) => {
            try {
                fn(detail);
            } catch (_err) {
                // Keep step navigation isolated from subscriber errors
            }
        });
        if (windowObj && typeof windowObj.dispatchEvent === "function") {
            const Ctor =
                windowObj.CustomEvent || (typeof CustomEvent !== "undefined" ? CustomEvent : null);
            if (Ctor) {
                try {
                    windowObj.dispatchEvent(new Ctor("ht:stepchange", { detail }));
                } catch (_err) {
                    // Ignore non-DOM mock window objects without EventTarget
                }
            }
        }
    }

    function canGoBackInStack() {
        return appStepHistory.length > 0;
    }

    function hasSameOriginHistory(avoidPaths = UNSAFE_HISTORY_PATHS) {
        if (!windowObj || !windowObj.history || !windowObj.location) {
            return false;
        }
        if (Number(windowObj.history.length || 0) <= 1) {
            return false;
        }
        const referrer = documentObj ? documentObj.referrer : "";
        return isSafeHistoryReferrer(referrer, windowObj.location.origin, avoidPaths);
    }

    function peek() {
        return appStepHistory.length ? appStepHistory[appStepHistory.length - 1] : null;
    }

    function push(entry) {
        if (restoring || !entry || typeof entry !== "object") {
            return false;
        }
        const top = peek();
        if (entry.dedupeKey && top && top.dedupeKey === entry.dedupeKey) {
            return false;
        }
        const normalized = {
            id: String(entry.id || "step"),
            label: String(entry.label || "Previous view"),
            dedupeKey: entry.dedupeKey ? String(entry.dedupeKey) : "",
            previousState: entry.previousState !== undefined ? entry.previousState : null,
            restore: typeof entry.restore === "function" ? entry.restore : null,
            focusTarget: entry.focusTarget || null,
            hash: entry.hash !== undefined ? entry.hash : null,
            previousHash: entry.previousHash !== undefined ? entry.previousHash : null,
        };
        appStepHistory.push(normalized);
        if (appStepHistory.length > maxEntries) {
            appStepHistory.shift();
        }
        if (normalized.hash !== null) {
            syncUrlHash(windowObj, normalized.hash);
        }
        emit({
            action: "push",
            depth: appStepHistory.length,
            step: normalized,
            previousStep: normalized.previousState,
            source: "stack",
        });
        return true;
    }

    function pop() {
        if (!appStepHistory.length) {
            return { handled: false, source: "none", step: null };
        }
        const step = appStepHistory.pop();
        restoring = true;
        try {
            if (typeof step.restore === "function") {
                step.restore(step.previousState);
            }
            if (step.previousHash !== null) {
                syncUrlHash(windowObj, step.previousHash);
            }
            if (step.focusTarget) {
                focusElementSafely(step.focusTarget, documentObj);
            }
        } finally {
            restoring = false;
        }
        emit({
            action: "back",
            depth: appStepHistory.length,
            step: peek(),
            popped: step,
            previousStep: step.previousState,
            source: "stack",
        });
        return { handled: true, source: "stack", step };
    }

    function popIf(predicate) {
        if (!appStepHistory.length || typeof predicate !== "function") {
            return null;
        }
        const top = peek();
        if (!predicate(top)) {
            return null;
        }
        const popped = appStepHistory.pop();
        emit({
            action: "trim",
            depth: appStepHistory.length,
            step: peek(),
            popped,
            source: "stack",
        });
        return popped;
    }

    function clear() {
        if (!appStepHistory.length) {
            return;
        }
        appStepHistory.length = 0;
        emit({
            action: "clear",
            depth: 0,
            step: null,
            source: "stack",
        });
    }

    function back(backOptions = {}) {
        if (appStepHistory.length > 0) {
            return pop();
        }
        if (hasSameOriginHistory(backOptions.avoidReferrerPaths)) {
            emit({
                action: "history_back",
                depth: 0,
                step: null,
                source: "history",
            });
            windowObj.history.back();
            return { handled: true, source: "history", step: null };
        }
        if (typeof backOptions.fallback === "function") {
            restoring = true;
            try {
                backOptions.fallback();
            } finally {
                restoring = false;
            }
        } else if (backOptions.fallbackUrl && windowObj && windowObj.location) {
            windowObj.location.assign(backOptions.fallbackUrl);
        } else if (backOptions.fallbackAnchor && documentObj) {
            const anchorEl = documentObj.querySelector(backOptions.fallbackAnchor);
            if (anchorEl) {
                if (typeof anchorEl.scrollIntoView === "function") {
                    anchorEl.scrollIntoView({ behavior: "smooth", block: "start" });
                }
                syncUrlHash(windowObj, backOptions.fallbackAnchor);
                focusElementSafely(anchorEl, documentObj);
            }
        }
        emit({
            action: "fallback",
            depth: appStepHistory.length,
            step: null,
            fallbackAnchor: backOptions.fallbackAnchor || null,
            fallbackUrl: backOptions.fallbackUrl || null,
            source: "fallback",
        });
        return { handled: true, source: "fallback", step: null };
    }

    function attachKeyboardShortcuts(handler) {
        if (!windowObj || typeof windowObj.addEventListener !== "function") {
            return () => {};
        }
        const onKeyDown = (event) => {
            if (!event || !event.altKey || event.key !== "ArrowLeft" || event.ctrlKey || event.metaKey) {
                return;
            }
            const tag = event.target && event.target.tagName ? event.target.tagName.toUpperCase() : "";
            if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") {
                return;
            }
            event.preventDefault();
            if (typeof handler === "function") {
                handler(event);
            } else {
                back();
            }
        };
        windowObj.addEventListener("keydown", onKeyDown);
        return () => {
            if (typeof windowObj.removeEventListener === "function") {
                windowObj.removeEventListener("keydown", onKeyDown);
            }
        };
    }

    return {
        get appStepHistory() {
            return [...appStepHistory];
        },
        get depth() {
            return appStepHistory.length;
        },
        isRestoring() {
            return restoring;
        },
        canGoBackInStack,
        hasSameOriginHistory,
        canGoBack(extra = {}) {
            return canGoBackInStack() || hasSameOriginHistory() || Boolean(extra && extra.inSecondaryView);
        },
        peek,
        push,
        pop,
        popIf,
        clear,
        back,
        attachKeyboardShortcuts,
        subscribe(fn) {
            if (typeof fn === "function") {
                listeners.add(fn);
                return () => listeners.delete(fn);
            }
            return () => {};
        },
    };
}

if (typeof window !== "undefined") {
    const controller = createStepHistory();
    const api = {
        createStepHistory,
        isSameOriginReferrer,
        isSafeHistoryReferrer,
        syncUrlHash,
        focusElementSafely,
        controller,
    };
    window.HalfTruthStepNav = api;

    let alpineRegistered = false;
    function registerAlpineHelpers() {
        if (alpineRegistered || !window.Alpine || typeof window.Alpine.data !== "function") {
            return;
        }
        alpineRegistered = true;

        window.Alpine.data("howToPlayNav", () => ({
            roleTab: "hacker",
            stepDepth: 0,
            backLabel: "",
            _nav: controller,
            _unsub: null,
            _detachKeys: null,
            _scrollHandler: null,
            inSecondarySection: false,

            init() {
                this._unsub = this._nav.subscribe(() => this.syncState());
                this._detachKeys = this._nav.attachKeyboardShortcuts(() => this.stepBack());
                this._scrollHandler = () => {
                    this.inSecondarySection = window.scrollY > 180;
                };
                window.addEventListener("scroll", this._scrollHandler, { passive: true });
                this.syncState();
            },

            destroy() {
                if (this._unsub) this._unsub();
                if (this._detachKeys) this._detachKeys();
                if (this._scrollHandler) window.removeEventListener("scroll", this._scrollHandler);
            },

            syncState() {
                this.stepDepth = this._nav.depth;
                const top = this._nav.peek();
                if (top) {
                    this.backLabel = top.label;
                } else if (this._nav.hasSameOriginHistory()) {
                    this.backLabel = "Previous page";
                } else {
                    this.backLabel = "Home";
                }
            },

            get backAriaLabel() {
                return this.backLabel ? `Go back one step to ${this.backLabel}` : "Go back one step";
            },

            setRoleTab(nextTab) {
                if (!nextTab || nextTab === this.roleTab) {
                    return;
                }
                const prevTab = this.roleTab;
                const names = {
                    hacker: "Hacker tab",
                    analyst: "Analyst tab",
                    agent: "Field Agent tab",
                    coordinator: "Coordinator tab",
                };
                this._nav.push({
                    id: "how-to-play-role-tab",
                    label: names[prevTab] || prevTab,
                    dedupeKey: `htp-tab:${prevTab}->${nextTab}`,
                    previousState: { roleTab: prevTab },
                    previousHash: "#htp-roles",
                    hash: `#htp-role-${nextTab}`,
                    focusTarget: `#htp-tab-${prevTab}`,
                    restore: (prev) => {
                        if (prev && prev.roleTab) {
                            this.roleTab = prev.roleTab;
                        }
                    },
                });
                this.roleTab = nextTab;
            },

            stepBack() {
                this._nav.back({
                    fallback: () => {
                        if (window.scrollY > 180) {
                            const topEl = document.getElementById("htp-manual-top");
                            if (topEl) {
                                topEl.scrollIntoView({ behavior: "smooth", block: "start" });
                                focusElementSafely(topEl, document);
                                return;
                            }
                        }
                        window.location.assign("/");
                    },
                });
            },
        }));
    }

    function wireDeclarativeBackButtons() {
        if (typeof document === "undefined") {
            return;
        }
        const buttons = document.querySelectorAll("[data-ht-back]");
        if (!buttons.length) {
            return;
        }
        const updateAll = () => {
            const top = controller.peek();
            buttons.forEach((btn) => {
                const hintEl = btn.querySelector("[data-ht-back-hint]");
                const fallbackLabel = btn.dataset.fallbackLabel || "";
                const label = top
                    ? top.label
                    : controller.hasSameOriginHistory()
                      ? "Previous page"
                      : fallbackLabel;
                if (hintEl) {
                    hintEl.textContent = label;
                    hintEl.hidden = !label;
                }
                btn.setAttribute(
                    "aria-label",
                    label ? `Go back one step to ${label}` : "Go back one step"
                );
            });
        };

        buttons.forEach((btn) => {
            if (btn.dataset.htBackBound === "1") {
                return;
            }
            btn.dataset.htBackBound = "1";
            btn.addEventListener("click", () => {
                const fallbackUrl = btn.dataset.fallbackUrl || "/";
                controller.back({
                    fallbackUrl,
                });
            });
        });

        controller.subscribe(updateAll);
        controller.attachKeyboardShortcuts(() => {
            const first = buttons[0];
            if (first) {
                first.click();
            }
        });
        updateAll();
    }

    if (typeof document !== "undefined") {
        registerAlpineHelpers();
        document.addEventListener("alpine:init", registerAlpineHelpers);
        if (document.readyState === "loading") {
            document.addEventListener("DOMContentLoaded", wireDeclarativeBackButtons);
        } else {
            wireDeclarativeBackButtons();
        }
    }

    window.addEventListener("pageshow", () => {
        if (typeof document !== "undefined") {
            wireDeclarativeBackButtons();
        }
        window.dispatchEvent(
            new CustomEvent("ht:stepchange", {
                detail: {
                    action: "pageshow",
                    depth: controller.depth,
                    step: controller.peek(),
                    source: "pageshow",
                },
            })
        );
    });

    window.dispatchEvent(new CustomEvent("ht:stepnav-ready", { detail: api }));
}
