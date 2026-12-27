// Gives the + and - buttons of number fields a step that suits the value. The inputs' own `step`
// attribute cannot do that: a value between two steps would count as invalid and be dropped, and the
// device may well hold such a value. The two powers only take halves, so they use `step` instead.
(function () {
    // [step, lowest, highest]
    const SETTINGS = [
        [/^LED_STATUS_DIM_BRIGHTNESS$/, [1, 0, 255]],
        [/^LED_.*BRIGHTNESS$/, [5, 0, 255]],
        [/^RUNNING_STATE_INACTIVITY_TIMEOUT_MS$/, [10, 0, 3600]],  // shown in seconds
        [/^AXIS_LIMIT$/, [10, 1, 350]],
        [/^DEADZONE_/, [0.01, 0, 0.95]],
        [/^EKF_PROCESS_NOISE_STD$/, [0.1, 0.1, 100]],
        [/^EKF_SENSOR_NOISE_STD$/, [0.5, 0.5, 100]],
        [/^NORMALIZATION_R/, [0.1, 0.1, 180]],  // degrees
        [/^NORMALIZATION_/, [0.05, 0.1, 100]],  // mm
    ];
    const FIELDS = { "capture-limit": [10, 1, Infinity] };

    function rule(id) {
        if (FIELDS[id]) {
            return FIELDS[id];
        }
        if (!id.startsWith("{")) {
            return null;
        }
        const { type, name } = JSON.parse(id);
        const match = type === "setting" && SETTINGS.find(([pattern]) => pattern.test(name));
        return match ? match[1] : null;
    }

    const decimals = (number) => (String(number).split(".")[1] || "").length;

    // Capture phase, so that this runs instead of the input's own handler.
    document.addEventListener("click", function (event) {
        const button = event.target.closest && event.target.closest(".dash-input-stepper");
        const input = button && button.parentElement.querySelector("input");
        const found = input && rule(input.id);
        if (!found) {
            return;
        }
        event.stopPropagation();
        const [step, lowest, highest] = found;
        const current = parseFloat(input.value) || 0;
        const direction = button.classList.contains("dash-stepper-increment") ? 1 : -1;
        const next = Math.min(highest, Math.max(lowest, current + direction * step));
        input.focus();
        // React only notices a value written through the element's own setter.
        const setter = Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set;
        setter.call(input, String(Number(next.toFixed(Math.max(decimals(step), decimals(current))))));
        input.dispatchEvent(new Event("input", { bubbles: true }));
        input.blur();  // the field reports its value when it loses the focus
    }, true);
})();
