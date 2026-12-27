// Draws the try view. The server sends the visible faces in space; this only projects them.
(function () {
    const DISTANCE = 6;          // camera distance, as in cadmouse.view
    const FILL = { top: "#e3b21c", front: "#1f9ed1", bottom: "#9a6fc4" };
    const SIDE = "#8d949c";
    // label, output axis, meaning of negative and positive values
    const BARS = [
        ["slide", 0, "left", "right"], ["slide", 1, "toward", "away"], ["push", 2, "press", "lift"],
        ["tilt", 4, "left", "right"], ["tilt", 3, "away", "toward"], ["twist", 5, "cw", "ccw"],
    ];

    // The cube area is 640 x 600, ten pixels for each unit of the 64 x 60 grid of the text view.
    function project([x, y, z]) {
        const scale = 0.27 * 600 * DISTANCE / (DISTANCE + y);
        return [320 + x * scale, 300 - z * scale];
    }

    function path(context, points) {
        context.beginPath();
        points.map(project).forEach(([x, y], index) => context[index ? "lineTo" : "moveTo"](x, y));
    }

    // Twice a second: noticeable, and below the rate at which flashing gets uncomfortable.
    function pulse() {
        return 0.5 - 0.5 * Math.cos(Date.now() / 500 * 2 * Math.PI);
    }

    // Fills the cube area to show a limit in depth: drawn behind the cube for away, over it for toward.
    function flash(context, strength) {
        context.save();
        context.globalAlpha = strength;
        context.fillStyle = "#e3b21c";
        context.fillRect(0, 0, 640, 600);
        context.restore();
    }

    function draw(canvas, scene, running) {
        const context = canvas.getContext("2d");
        const ink = getComputedStyle(canvas).color;
        context.clearRect(0, 0, canvas.width, canvas.height);
        context.lineJoin = context.lineCap = "round";
        context.globalAlpha = running ? 1 : 0.4;

        if (running && scene.sides.includes("away")) {
            flash(context, 0.15 + 0.45 * pulse());
        }
        for (const face of scene.faces) {
            path(context, face.corners);
            context.closePath();
            context.fillStyle = FILL[face.name] || SIDE;
            context.fill();
            context.strokeStyle = ink;
            context.lineWidth = 2;
            context.stroke();
            context.strokeStyle = "#20242a";
            context.lineWidth = 4;
            for (const segment of face.marks) {
                path(context, segment);
                context.stroke();
            }
        }

        if (running && scene.sides.includes("toward")) {
            flash(context, 0.1 + 0.3 * pulse());  // weaker, so the cube stays visible through it
        }

        if (scene.framed) {
            const sides = { left: [2, 2, 2, 598], right: [638, 2, 638, 598], top: [2, 2, 638, 2], bottom: [2, 598, 638, 598] };
            for (const [name, [x1, y1, x2, y2]] of Object.entries(sides)) {
                const lit = scene.sides.includes(name);
                context.strokeStyle = lit ? "#e3b21c" : ink;
                context.lineWidth = lit ? 8 : 1;
                context.beginPath();
                context.moveTo(x1, y1);
                context.lineTo(x2, y2);
                context.stroke();
            }
        }

        if (!scene.output) {
            return;  // a move shown by the limit search has no values to list
        }
        context.font = "16px system-ui, sans-serif";
        context.textBaseline = "middle";
        BARS.forEach(([label, axis, negative, positive], row) => {
            const y = 110 + row * 75;
            const value = scene.output[axis];
            context.fillStyle = ink;
            context.textAlign = "left";
            context.fillText(`${label}  ${value >= 0 ? "+" : ""}${value.toFixed(2)}`, 670, y - 22);
            context.fillText(negative, 670, y + 22);
            context.textAlign = "right";
            context.fillText(positive, 930, y + 22);
            if (scene.stopped.includes(axis)) {
                context.fillStyle = "#c62828";
                context.fillRect(874, y - 35, 58, 24);
                context.fillStyle = "#fff";
                context.fillText("STOP", 924, y - 22);
                context.fillStyle = ink;
            }
            context.strokeStyle = ink;
            context.lineWidth = 1;
            context.strokeRect(670, y - 10, 260, 20);
            context.fillStyle = "#1f9ed1";
            const length = 130 * Math.max(-1, Math.min(1, value));
            context.fillRect(length < 0 ? 800 + length : 800, y - 10, Math.abs(length), 20);
            context.fillStyle = ink;
            context.fillRect(799, y - 14, 2, 28);
        });
    }

    // One request at a time, so a slow server is never queued up behind.
    async function update() {
        const canvas = document.getElementById("try-canvas");
        let delay = 500;
        if (canvas && canvas.offsetParent !== null) {
            try {
                const { running, scene } = await (await fetch("try/scene", { cache: "no-store" })).json();
                if (scene) {
                    draw(canvas, scene, running);
                }
                delay = running ? 30 : 500;
            } catch (error) {
                delay = 1000;  // the server is stopping or restarting
            }
        }
        setTimeout(update, delay);
    }

    // The limit search shows the asked move, played over and over.
    async function showMove() {
        const canvas = document.getElementById("limits-canvas");
        let delay = 500;
        if (canvas && canvas.offsetParent !== null) {
            try {
                const { scene } = await (await fetch("limits/scene", { cache: "no-store" })).json();
                if (scene) {
                    draw(canvas, { ...scene, sides: [], stopped: [] }, true);
                    delay = 40;
                }
            } catch (error) {
                delay = 1000;
            }
        }
        setTimeout(showMove, delay);
    }

    update();
    showMove();
})();
