"""Building blocks shared by the dashboard pages."""

from dash import html


def tip(text, protocol=(), cli=(), label="Show commands"):
    """Build the (?) tooltip that names the commands behind a control or section.

    Args:
        text: What the control or section does.
        protocol: Settings CLI commands, verbatim.
        cli: `cadmouse` commands, verbatim.
        label: Accessible name of the (?) button.

    Returns:
        A disclosure that also opens on hover and keyboard focus.
    """
    content = [html.P(text)]
    for heading, commands in (("Protocol", protocol), ("cadmouse", cli)):
        if commands:
            content += [html.B(heading), *[html.Code(command) for command in commands]]
    return html.Details([
        html.Summary("?", title=label, **{"aria-label": label}),
        html.Div(content, className="setting-tooltip-content"),
    ], className="setting-help")


def heading(title, help_tip=None, level=html.H2):
    """Build a section title with its tooltip."""
    return html.Div([level(title), help_tip], className="card-heading")


def card(*children, **properties):
    """Build one bordered section; `className` adds to the card style."""
    properties["className"] = f"card {properties.get('className', '')}".strip()
    return html.Section(list(children), **properties)


def result_line(text, ok=True):
    """Build the feedback shown inside the section whose button was pressed."""
    if not text:
        return None
    return html.P(f"{'✓' if ok else '✕'} {text}", className=f"result {'ok' if ok else 'bad'}", role="status")


def choice(identifier, title, description):
    """Build one of the cards that switch between the parts of a page."""
    return html.Button([html.Strong(title), html.Span(description)], id=identifier, className="choice", type="button")
