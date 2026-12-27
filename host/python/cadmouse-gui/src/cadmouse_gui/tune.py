"""The tune page: first find the limits, then try the two powers."""

from dash import dcc, html

from .common import choice
from .limits_view import limits_section
from .try_view import try_section


def tune_page():
    """Build the tune page."""
    return [
        html.Div([
            choice("tune-tab-limits", "1 · Find your limits",
                   "Do a set of moves so that full speed matches how far your hand goes."),
            choice("tune-tab-try", "2 · Try isolation and response",
                   "Move a cube and change the feel while you do. Nothing is saved until you say so."),
        ], className="choices"),
        html.Div(limits_section(), id="tune-limits"),
        html.Div(try_section(), id="tune-try", style={"display": "none"}),
        dcc.Store(id="tune-tab", data="limits"),
    ]
