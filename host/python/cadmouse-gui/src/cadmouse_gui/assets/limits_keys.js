// Keys press buttons, so a hand can stay on the knob: r and s redo and skip in the limit search,
// c compares and space recentres in the try view.
document.addEventListener("keydown", function (event) {
    const id = { r: "limits-redo", s: "limits-skip", c: "try-compare", " ": "try-recentre" }[event.key.toLowerCase()];
    const typing = event.target.closest && event.target.closest("input, textarea, select");
    if (!id || typing || event.repeat || event.ctrlKey || event.metaKey || event.altKey) {
        return;
    }
    const button = document.getElementById(id);
    // A button on a page that is not shown must not react, nor keep the key from scrolling.
    if (button && !button.disabled && button.offsetParent !== null) {
        event.preventDefault();
        button.click();
    }
});
