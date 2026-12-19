"""Training page to guess songs lyrics, step-by-step interactive version."""

import json
from urllib.parse import unquote

import dash
import dash_bootstrap_components as dbc
from dash import Input, Output, callback, html, dcc, clientside_callback
from pages.utils import get_song_dropdown_menu, return_lyrics_df, song_exists

PAGE_PATH = "/training/yes_no"


def title(*_, **kwargs):
    if song_title := kwargs.get("song_title"):
        return (
            unquote(song_title)
            + " - Entraînement oui-non - NOPLP stats - Statistiques N'oubliez pas les paroles"
        )
    return "Entraînement oui-non - NOPLP stats - Statistiques N'oubliez pas les paroles"


dash.register_page(
    __name__,
    path=PAGE_PATH,
    path_template=PAGE_PATH + "/<song_title>",
    title=title,
)


def layout(song_title=None, **_):
    song_title = unquote(song_title) if song_title else None
    return dbc.Container(
        [
            dcc.Location(id="url-training", refresh=False),
            html.H5("Zone d'entraînement pour apprendre les paroles"),
            html.P("Choisissez une chanson et devinez les paroles ligne par ligne !"),
            get_song_dropdown_menu(
                song_title, component_id="dropdown-song-training-yes-no"
            ),
            html.Hr(),
            dcc.Store(id="user-training-stats", storage_type="local"),
            html.Div(
                id="training-step",
                **{"data-lyrics": "", "data-training-stats": "[]"},
            ),
        ],
        style={"marginTop": 20},
    )


clientside_callback(
    """
    function(song_title) {
        if (song_title === null || song_title === undefined || song_title === '') {
            document.title = "Entraînement oui-non - NOPLP stats - Statistiques N'oubliez pas les paroles";
        } else {
            document.title = song_title + " - Entraînement oui-non - NOPLP stats - Statistiques N'oubliez pas les paroles";
        }
    }
    """,
    Input("dropdown-song-training-yes-no", "value"),
)


clientside_callback(
    """
    function(stats) {
        return JSON.stringify(stats || []);
    }
    """,
    Output("training-step", "data-training-stats"),
    Input("user-training-stats", "data"),
)


@callback(
    Output("training-step", "data-lyrics"),
    Input("dropdown-song-training-yes-no", "value"),
)
def load_selected_song_lyrics(song_title):
    """Send only the selected song's lyrics to the browser."""
    if not song_title:
        return ""
    lyrics_df = return_lyrics_df()
    lyrics_rows = lyrics_df[lyrics_df["name"] == song_title]
    if lyrics_rows.empty:
        return json.dumps(
            {"song_title": song_title, "error": "Paroles non disponibles."},
            ensure_ascii=False,
        )
    lines = lyrics_rows["lyrics"].values[0].split("\\n")
    return json.dumps({"song_title": song_title, "lines": lines}, ensure_ascii=False)


@callback(
    Output("url-training", "pathname"),
    Output("dropdown-song-training-yes-no", "value"),
    Input("dropdown-song-training-yes-no", "value"),
    Input("url-training", "pathname"),
)
def update_url_from_dropdown(song_title, url_pathname):
    if song_title is None:
        return PAGE_PATH, dash.no_update
    len_training_prefix = len(PAGE_PATH)
    if url_pathname[:len_training_prefix] == PAGE_PATH:
        param = unquote(url_pathname)[len_training_prefix + 1 :]
        if param and not song_exists(param):
            return PAGE_PATH, None
        if param == song_title:
            return dash.no_update, dash.no_update
        training_url = f"{PAGE_PATH}/{song_title}"
        return training_url, dash.no_update
    return dash.no_update, dash.no_update
