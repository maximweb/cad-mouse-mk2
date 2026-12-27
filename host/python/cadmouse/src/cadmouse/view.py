"""Text drawing of the six outputs: a moving cube and one bar per axis."""

import math

# Braille cells hold 2 x 4 dots; these are the bits by (column, row).
_DOT_BITS = ((0x01, 0x02, 0x04, 0x40), (0x08, 0x10, 0x20, 0x80))
# Label, pose axis, and what negative and positive values mean.
BARS = (
    ("slide", 0, "left", "right"),
    ("slide", 1, "toward", "away"),
    ("push", 2, "press", "lift"),
    ("tilt", 4, "left", "right"),
    ("tilt", 3, "away", "toward"),
    ("twist", 5, "cw", "ccw"),
)
_SHIFT = 0.9            # cube half edges moved at full translation
_TURN = math.radians(45)  # cube angle at full rotation
# A level camera, so that moving away cannot pass for lifting: it only changes the size.
_PITCH = 0.0
_DISTANCE = 6.0
# Speed mode: what full output does per second, in cube half edges and radians.
_MOVE_PER_S = 1.7       # crosses the view in about 1.5 s
_TURN_PER_S = math.pi
_BOUNDS = (1.3, 1.5, 0.8)  # farthest the centre goes along x, y, z so that the cube stays visible
_SMALL = 0.6            # the cube is smaller in speed mode to leave room for travelling

_CORNERS = [(x, y, z) for x in (-1, 1) for y in (-1, 1) for z in (-1, 1)]
_EDGES = [(a, b) for a in _CORNERS for b in _CORNERS
          if a < b and sum(i != j for i, j in zip(a, b)) == 1]
_CROSS = [((-1, -1, 1), (1, 1, 1)), ((-1, 1, 1), (1, -1, 1))]  # marks the top face without color
_RING = [(0.6 * math.cos(i * math.pi / 8), 0.6 * math.sin(i * math.pi / 8), -1) for i in range(16)]
_CIRCLE = list(zip(_RING, _RING[1:] + _RING[:1]))  # marks the bottom face
_TIP, _LEFT, _RIGHT = (0, -1, 0.55), (-0.55, -1, -0.4), (0.55, -1, -0.4)
_ARROW = [(_LEFT, _TIP), (_TIP, _RIGHT), (_RIGHT, _LEFT)]  # marks the front face and its upper side
_FACES = [(axis, sign) for axis in range(3) for sign in (-1, 1)]
# Faces drawn in color: (axis, sign) to ANSI code. Earlier entries win on shared cells.
_COLORS = {(2, 1): "\x1b[93m", (1, -1): "\x1b[96m"}  # top yellow, front cyan
_CAMERA = (0.0, -_DISTANCE * math.cos(_PITCH), _DISTANCE * math.sin(_PITCH))


def _rotate(point, angles):
    """Rotate about x (right), y (away) and z (up), right handed."""
    x, y, z = point
    rx, ry, rz = angles
    y, z = y * math.cos(rx) - z * math.sin(rx), y * math.sin(rx) + z * math.cos(rx)
    x, z = x * math.cos(ry) + z * math.sin(ry), -x * math.sin(ry) + z * math.cos(ry)
    x, y = x * math.cos(rz) - y * math.sin(rz), x * math.sin(rz) + y * math.cos(rz)
    return x, y, z


def _project(point, width, height):
    """Return dot coordinates of a point in the cube's space."""
    x, y, z = point
    depth = y * math.cos(_PITCH) - z * math.sin(_PITCH)
    up = y * math.sin(_PITCH) + z * math.cos(_PITCH)
    scale = min(width, height) * 0.27 * _DISTANCE / (_DISTANCE + depth)
    # Terminal cells are about twice as high as wide, which makes braille dots roughly square.
    return width / 2 + x * scale, height / 2 - up * scale


def _cells(segments, columns, rows):
    cells = [[0] * columns for _ in range(rows)]
    for (ax, ay), (bx, by) in segments:
        steps = max(1, int(max(abs(bx - ax), abs(by - ay))))
        for step in range(steps + 1):
            x = int(ax + (bx - ax) * step / steps)
            y = int(ay + (by - ay) * step / steps)
            if 0 <= x < columns * 2 and 0 <= y < rows * 4:
                cells[y // 4][x // 2] |= _DOT_BITS[x % 2][y % 4]
    return cells


class Motion:
    """A cube moved the way CAD programs read the device: the output is a speed."""

    def __init__(self):
        self.recentre()

    def recentre(self):
        """Put the cube back in the middle, unturned."""
        self.position = [0.0, 0.0, 0.0]
        self.axes = [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]  # the cube's own x, y, z

    def advance(self, output, seconds, speed=1.0):
        """Move and turn the cube.

        Args:
            output: Six values in -1..1 in pose order.
            seconds: Time the values lasted.
            speed: Factor on both speeds.
        """
        step = speed * seconds
        self.position = [
            min(max(value + out * _MOVE_PER_S * step, -bound), bound)
            for value, out, bound in zip(self.position, output[:3], _BOUNDS)
        ]
        # Turning about the screen's axes keeps "tilt left" meaning left after a twist.
        angles = [value * _TURN_PER_S * step for value in output[3:]]
        x, y, z = (_rotate(axis, angles) for axis in self.axes)
        x = _unit(x)  # rounding errors would slowly distort the cube
        y = _unit([b - sum(i * j for i, j in zip(x, y)) * a for a, b in zip(x, y)])
        z = [x[1] * y[2] - x[2] * y[1], x[2] * y[0] - x[0] * y[2], x[0] * y[1] - x[1] * y[0]]
        self.axes = [x, y, z]

    def blocked(self, output):
        """Return the translation axes on which the outputs push against a limit."""
        return {
            axis for axis, (value, out, bound) in enumerate(zip(self.position, output, _BOUNDS))
            if abs(value) >= bound and value * out > 0
        }

    def place(self, corner):
        """Return where a corner of the cube is."""
        return [
            self.position[i] + _SMALL * sum(corner[a] * self.axes[a][i] for a in range(3))
            for i in range(3)
        ]


def _unit(vector):
    length = math.hypot(*vector)
    return [value / length for value in vector]


def _visible_faces(moved):
    """Return the faces pointing at the camera, as {(axis, sign): edges}."""
    faces = {}
    for axis, sign in _FACES:
        corners = [c for c in _CORNERS if c[axis] == sign]
        centre = [sum(moved[c][i] for c in corners) / 4 for i in range(3)]
        middle = [sum(moved[c][i] for c in _CORNERS) / 8 for i in range(3)]
        outwards = [a - b for a, b in zip(centre, middle)]
        if sum(n * (eye - at) for n, eye, at in zip(outwards, _CAMERA, centre)) > 0:
            faces[axis, sign] = [edge for edge in _EDGES if edge[0] in corners and edge[1] in corners]
    return faces


def cube(output, columns=34, rows=15, braille=True, motion=None, color=False):
    """Draw the cube displaced and turned by the outputs, or where a Motion has taken it.

    Args:
        output: Six values in -1..1 in pose order.
        columns: Width in characters.
        rows: Height in characters.
        braille: Draw with braille dots; otherwise with "#".
        motion: Motion to draw instead of the outputs.
        color: Color the top and front faces with ANSI codes.

    Returns:
        A list of rows strings showing columns characters each. Edges behind the cube are left out.
    """
    place = _placement(output, motion)
    moved = {corner: place(corner) for corner in _CORNERS}
    width, height = columns * 2, rows * 4
    faces = _visible_faces(moved)

    def draw(edges):
        return _cells([(_project(place(a), width, height), _project(place(b), width, height)) for a, b in edges],
                      columns, rows)

    marks = [edge for face, mark in (((2, 1), _CROSS), ((2, -1), _CIRCLE), ((1, -1), _ARROW))
             if face in faces for edge in mark]
    plain = draw([edge for edges in faces.values() for edge in edges] + marks)
    painted = [(code, draw(faces[face])) for face, code in _COLORS.items() if color and face in faces]
    lines = []
    for y, line in enumerate(plain):
        text = ""
        for x, bits in enumerate(line):
            char = (chr(0x2800 + bits) if braille else "#") if bits else " "
            code = next((code for code, cells in painted if cells[y][x]), None)
            text += f"{code}{char}\x1b[39m" if code else char
        lines.append(text)
    return lines


def _framed(lines, columns, blocked, output, braille, color):
    """Put a frame around the drawing and highlight the sides that are pushed against."""
    flat, upright, corners = ("\u2500", "\u2502", "\u250c\u2510\u2514\u2518") if braille else ("-", "|", "++++")
    heavy_flat, heavy_upright = ("\u2501", "\u2503") if braille else ("=", "#")

    def side(axis, sign, thin, heavy):
        if axis not in blocked or output[axis] * sign <= 0:
            return thin
        return f"\x1b[93m{heavy}\x1b[39m" if color else heavy

    def edge(sign, left, right):
        # Coloring the whole run at once keeps the escape codes short.
        return left + side(2, sign, flat * columns, heavy_flat * columns) + right

    left, right = side(0, -1, upright, heavy_upright), side(0, 1, upright, heavy_upright)
    return [edge(1, corners[0], corners[1]), *(left + line + right for line in lines), edge(-1, *corners[2:])]


_FACE_NAMES = {(2, 1): "top", (2, -1): "bottom", (1, -1): "front", (1, 1): "back", (0, -1): "left", (0, 1): "right"}
_MARKS = {(2, 1): _CROSS, (2, -1): _CIRCLE, (1, -1): _ARROW}


def faces(output, motion=None):
    """Return the faces of the cube that point at the camera, for drawing it elsewhere.

    The camera is level, _DISTANCE (6) units in front of the origin, looking along +y.

    Args:
        output: Six values in -1..1 in pose order.
        motion: Motion to place the cube with, instead of the outputs.

    Returns:
        A list of {"name", "corners", "marks"}: four corners in drawing order and the line segments
        marking the face, all as x (right), y (away), z (up).
    """
    place = _placement(output, motion)
    moved = {corner: place(corner) for corner in _CORNERS}
    result = []
    for axis, sign in _visible_faces(moved):
        corners = []
        for first, second in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            corner = [first, second]
            corner.insert(axis, sign)
            corners.append(moved[tuple(corner)])
        marks = [[place(a), place(b)] for a, b in _MARKS.get((axis, sign), [])]
        result.append({"name": _FACE_NAMES[axis, sign], "corners": corners, "marks": marks})
    return result


def _placement(output, motion):
    """Return the function that places a point of the cube."""
    if motion is not None:
        return motion.place
    angles = [value * _TURN for value in output[3:]]
    return lambda point: [a + _SHIFT * b for a, b in zip(_rotate(point, angles), output[:3])]


def bar(value, half=6, full="\u2588", empty="\u2591", middle="\u2502"):
    """Draw a value in -1..1 as a bar growing from the middle."""
    filled = round(min(abs(value), 1.0) * half)
    left = filled if value < 0 else 0
    right = filled if value > 0 else 0
    return empty * (half - left) + full * left + middle + full * right + empty * (half - right)


def scene(output, braille=True, motion=None, color=False):
    """Draw the cube next to the bars, at most 80 characters wide.

    With a motion the cube area has a frame, and a limit that is pushed against is marked: the side
    of the frame for left, right, lift and press, and STOP next to the bar for those and depth.

    Args:
        output: Six values in -1..1 in pose order.
        braille: False limits the drawing to ASCII.
        motion: Motion to draw the cube from; the bars always show the outputs.
        color: Color two faces of the cube.

    Returns:
        A list of lines.
    """
    marks = {} if braille else {"full": "=", "empty": ".", "middle": "|"}
    columns = 32
    lines = cube(output, columns=columns, braille=braille, motion=motion, color=color)
    blocked = set()
    if motion is None:
        lines = [f" {line} " for line in ["".ljust(columns), *lines, "".ljust(columns)]]
    else:
        blocked = motion.blocked(output)
        lines = _framed(lines, columns, blocked, output, braille, color)
    for row, (label, axis, negative, positive) in enumerate(BARS):
        index = 3 + row * 2
        value = output[axis]
        stop = " STOP" if axis in blocked else ""
        lines[index] += f" {label:5} {negative:>6} {bar(value, **marks)} {positive:6} {value:+.2f}{stop}"
    return lines
