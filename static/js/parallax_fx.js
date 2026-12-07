/**
 * Cursor-tracking spotlight CSS variables (--mx, --my) for HalfTruth aurora backdrop.
 */

if (typeof document !== "undefined") {
    document.addEventListener(
        "mousemove",
        (event) => {
            document.body.style.setProperty("--mx", `${event.clientX}px`);
            document.body.style.setProperty("--my", `${event.clientY}px`);
        },
        { passive: true }
    );
}
