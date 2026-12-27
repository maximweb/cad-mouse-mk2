// r and s press the Redo and Skip buttons, so a hand can stay on the knob.
document.addEventListener("keydown", function (event) {
    const id = { r: "limits-redo", s: "limits-skip" }[event.key.toLowerCase()];
    const typing = event.target.closest && event.target.closest("input, textarea, select");
    if (!id || typing || event.repeat || event.ctrlKey || event.metaKey || event.altKey) {
        return;
    }
    const button = document.getElementById(id);
    if (button && !button.disabled) {
        event.preventDefault();
        button.click();
    }
});
