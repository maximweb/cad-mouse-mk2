"""Panel for the guided limit search; the rules live in cadmouse.limits."""

from dash import dcc, html

from cadmouse import limits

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
    """Build the collapsible limit search section."""
    return html.Details([
        html.Summary("Find your limits", className="settings-panel-heading"),
        html.P(f"Measures how far you move the knob in each direction: {len(limits.MOVES)} moves, several rounds, "
               "a few minutes. The device reboots into capture mode and the pointer stops working meanwhile."),
        html.Ul([
            html.Li("Start each move from rest, hold it for about a second, then let go."),
            html.Li("Go only as far as you would for full speed."),
            html.Li("Never force the twist or the lift: don't break the 3D-printed spring."),
            html.Li("Keys r and s redo the previous move and skip the current one."),
        ]),
        html.Div([
            html.Div([
                html.Label(f"Rounds (at least {limits.ROUNDS})"),
                dcc.Input(id="limits-rounds", type="number", min=limits.ROUNDS, step=1, value=limits.ROUNDS),
            ], className="monitoring-field"),
            html.Div([
                html.Button("Start", id="limits-start", className="primary-action"),
                html.Button("Redo", id="limits-redo", disabled=True),
                html.Button("Skip", id="limits-skip", disabled=True),
                html.Button("Finish", id="limits-finish", disabled=True),
                html.Button("Stop", id="limits-stop", disabled=True),
            ], className="monitoring-actions"),
        ], className="monitoring-controls"),
        html.Pre(id="limits-message"),
        html.H2("Not running.", id="limits-move", **{"aria-live": "polite"}),
        html.P(id="limits-detail"),
        html.Div([
            html.Div([
                html.Label("Saved session (.csv or .json)"),
                dcc.Input(id="limits-session", type="text", style={"width": "28rem", "maxWidth": "100%"}),
            ], className="monitoring-field"),
            html.Div([
                html.Button("Show suggestion", id="limits-show"),
                html.Button("Apply limits", id="limits-apply", disabled=True),
            ], className="monitoring-actions"),
        ], className="monitoring-controls"),
        html.Div(id="limits-result"),
        dcc.Store(id="limits-suggestion"),
    ], id="limits-panel", className="settings-panel")
