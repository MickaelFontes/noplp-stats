"""Training page to guess songs lyrics."""

from urllib.parse import unquote

import dash
import dash_bootstrap_components as dbc
from dash import dcc, Input, Output, State, clientside_callback, callback, html

from pages.utils import get_song_dropdown_menu, serialize_song_lyrics, song_exists

PAGE_PATH = "/training/type"


def title(*_, **kwargs):
    if song_title := kwargs.get("song_title"):
        return (
            unquote(song_title)
            + " - Entraînement clavier - NOPLP stats - Statistiques N'oubliez pas les paroles"
        )
    return "Entraînement clavier - NOPLP stats - Statistiques N'oubliez pas les paroles"


dash.register_page(
    __name__,
    path=PAGE_PATH,
    path_template=f"{PAGE_PATH}/<song_title>",
    title=title,
)


def layout(song_title=None):
    song_title = unquote(song_title) if song_title else None
    return dbc.Container(
        [
            dcc.Location(id="url-training-type", refresh=False),
            html.H5("Zone d'entraînement pour apprendre les paroles"),
            html.P(
                "Choisissez une chanson et tapez ses paroles pour vérifier si vous les connaissez !"
            ),
            get_song_dropdown_menu(
                song_title=song_title, component_id="dropdown-song-training-type"
            ),
            html.Div(id="training-type-data", **{"data-lyrics": ""}),
            html.Hr(),
            dbc.Textarea(
                id="user-lyrics",
                className="mb-3",
                placeholder="Tapez les paroles de la chanson...",
                style={"height": 200},
            ),
            html.Div(id="verified-lyrics"),
            dbc.Progress(id="user-lyrics-progress", value=0),
            html.Hr(),
            dbc.Button(
                "Montrer les paroles vérifiées",
                id="collapse-button",
                className="mb-3",
                color="primary",
                n_clicks=0,
            ),
            dbc.Collapse(
                dbc.Card(id="collasped-verified-lyrics"),
                id="collapse",
                is_open=False,
            ),
        ],
        style={"marginTop": 20},
    )


clientside_callback(
    """
    function(song_title) {
        if (song_title === null || song_title === undefined || song_title === '') {
            document.title = "Entraînement clavier - NOPLP stats - Statistiques N'oubliez pas les paroles";
        } else {
            document.title = song_title + " - Entraînement clavier - NOPLP stats - Statistiques N'oubliez pas les paroles";
        }
    }
    """,
    Input("dropdown-song-training-type", "value"),
)


@callback(
    Output("url-training-type", "pathname"),
    Output("dropdown-song-training-type", "value"),
    Input("dropdown-song-training-type", "value"),
    Input("url-training-type", "pathname"),
)
def update_url_from_dropdown(song_title, url_pathname):
    if song_title is None:
        return PAGE_PATH, dash.no_update
    len_song_prefix = len(PAGE_PATH)
    if url_pathname[:len_song_prefix] == PAGE_PATH:
        param = unquote(url_pathname)[len_song_prefix + 1 :]
        if param and not song_exists(param):
            return PAGE_PATH, None
        if param == song_title:
            return dash.no_update, dash.no_update
        song_url = f"{PAGE_PATH}/{song_title}"
        return song_url, dash.no_update
    return dash.no_update, dash.no_update


@callback(
    Output("training-type-data", "data-lyrics"),
    Input("dropdown-song-training-type", "value"),
)
def load_selected_song_lyrics(song_title):
    """Send only the selected song's lyrics to the browser."""
    return serialize_song_lyrics(song_title)


clientside_callback(
    """
    function(nb_clicks, is_open) {
        return nb_clicks ? !is_open : is_open;
    }
    """,
    Output("collapse", "is_open"),
    Input("collapse-button", "n_clicks"),
    State("collapse", "is_open"),
)
