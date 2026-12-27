"""Panel for the guided limit search; the rules live in cadmouse.limits."""

from dash import dcc, html

from cadmouse import limits

from .common import card, heading, tip

_MESSAGES = {
    "accepted": "OK, let go.",
    "too_weak": "Too small, please go a little further.",
    "too_short": "Too short, hold it for about a second.",
    "redo": "Redoing the previous move.",
    "skipped": "Skipped.",
}


def guide_text(state):
    """Return (headline, detail) for a session snapshot."""
    if state["kind"] != "limits":
        return "Not running.", ""
    guide = state["guide"]
    if state["state"] == "failed":
        return "The session failed.", state["error"]
    if state["state"] == "finished":
        detail = "" if guide["complete"] else "It ended early; only the recorded moves are covered."
        return "Session finished.", f"Saved to {state['path']}. {detail}".strip()
    if guide["reviewing"]:
        return "All moves recorded.", "Press Finish, or Redo to repeat the last move."
    if guide["move"] is None:
        return "Waiting for the device...", "Do not touch the knob until the first move is shown."
    return (
        limits.MOVES[guide["move"]][0],
        f"Move {guide['index'] + 1} of {guide['total']}, round {guide['round']}. {guide['message']}".strip(),
    )


def event_message(event):
    """Return the feedback for a session event."""
    if event["kind"] == "wrong_move":
        return f"That looked like '{event['seen'].replace('_', ' ')}', please try again."
    if event["kind"] == "repeat":
        names = ", ".join(name.replace("_", " ") for name in event["move"])
        return f"These varied a lot and are asked again: {names}."
    return _MESSAGES.get(event["kind"], "")


def suggestion_table(rows):
    """Build the table of suggested limits."""
    header = ("Setting", "Move", "Current", "Suggested", "Held per round", "Notes")
    body = []
    for row in rows:
        body.append(html.Tr([html.Td(value) for value in (
            row["setting"],
            row["move"].replace("_", " "),
            "-" if row["current"] is None else f"{row['current']:g}",
            "-" if row["suggested"] is None else f"{row['suggested']:g}",
            " ".join(f"{value:.2f}" for value in row["held"]) or "-",
            "; ".join(row["notes"]),
        )]))
    return html.Table([html.Thead(html.Tr([html.Th(name) for name in header])), html.Tbody(body)],
                      className="limits-table")


def limits_section():
    """Build the limit search card."""
    return card(
        heading("Find your limits", tip(
            f"Measures how far you move the knob in each direction: {len(limits.MOVES)} moves, several rounds. "
            "The buttons match the keys r and s.",
            ("ENTER_CAPTURE_MODE", "EXIT_CAPTURE_MODE", "SET_PARAMETER NORMALIZATION_<axis>_<MAX|MIN>=<value>"),
            ("cadmouse limits record --rounds <rounds>", "cadmouse limits suggest <session>.csv",
             "cadmouse limits apply <session>.csv"),
        )),
        html.Div([
            html.Ol([
                html.Li("Close programs and drivers that use the device."),
                html.Li("Start each move from rest, hold it for about a second, then let go."),
                html.Li("Go only as far as you would for full speed."),
                html.Li(html.Strong("Never force the twist or the lift: don't break the 3D-printed spring.")),
            ]),
            html.Div([
                html.Label([html.Span(f"Rounds (at least {limits.ROUNDS})"), dcc.Input(
                    id="limits-rounds", type="number", min=limits.ROUNDS, step=1, value=limits.ROUNDS,
                )], className="field"),
                html.Button("Start", id="limits-start", className="primary-action"),
            ], className="row bottom"),
        ], id="limits-idle"),
        html.P(id="limits-message", className="muted"),
        html.Div([
            html.H2("Not running.", id="limits-move", className="move", **{"aria-live": "polite"}),
            html.P(id="limits-detail", className="muted"),
        ], id="limits-move-block", className="move-block", style={"display": "none"}),
        html.Div([
            html.Progress(id="limits-progress", value="0", max="1"),
            html.Canvas(id="limits-canvas", width=640, height=600),
            html.Div([
                html.Button("Redo (r)", id="limits-redo", disabled=True),
                html.Button("Skip (s)", id="limits-skip", disabled=True),
                html.Button("Finish", id="limits-finish", disabled=True, className="primary-action"),
                html.Button("Stop", id="limits-stop", disabled=True),
            ], className="row centered"),
        ], id="limits-running", style={"display": "none"}),
        html.Div([
            html.Div([
                html.Label([html.Span("Recent sessions"),
                            dcc.Dropdown(id="limits-recent", searchable=False)], className="field wide"),
                html.Label([html.Span("Saved session (.csv or .json)"),
                            dcc.Input(id="limits-session", type="text")], className="field wide"),
                html.Button("Show suggestion", id="limits-show"),
            ], className="row bottom"),
            dcc.Loading(html.Div(id="limits-result"), type="dot"),  # a long session takes a moment to read
            html.Div(html.Button("Apply limits", id="limits-apply", disabled=True, className="primary-action"),
                     className="row"),
            html.Div(id="limits-apply-result"),
        ], id="limits-saved"),
        dcc.Store(id="limits-suggestion"),
        dcc.Store(id="limits-filled"),
        id="limits-panel",
    )
