"""Statistics page for song specific stats."""

from urllib.parse import unquote

import dash
import dash_bootstrap_components as dbc
import plotly.express as px
from dash import Input, Output, callback, dcc, html, clientside_callback
from pages.colors import CHART_COLORS, category_label
from pages.utils import (
    extract_and_format_lyrics,
    filter_date,
    filter_song,
    find_singer,
    get_date_range_object,
    get_song_dropdown_menu,
    return_cat_rankings_df,
    return_global_ranking_df,
    return_lyrics_df,
    song_exists,
)

PAGE_PATH = "/song"


def title(*_, **kwargs):
    if song_title := kwargs.get("song_title"):
        return (
            unquote(song_title)
            + " - NOPLP stats - Statistiques N'oubliez pas les paroles"
        )
    return "Par chanson - NOPLP stats - Statistiques N'oubliez pas les paroles"


dash.register_page(
    __name__,
    path=PAGE_PATH,
    path_template=PAGE_PATH + "/<song_title>",
    title=title,
)


def layout(song_title=None, **_):
    song_title = unquote(song_title) if song_title else None
    first_card = dbc.Card(
        dbc.CardBody(
            [
                html.H5("Sélectionner le titre de la chanson", className="card-title"),
                get_song_dropdown_menu(
                    song_title=song_title,
                    component_id="dropdown-song-by-song"
                ),
                html.Hr(),
                html.Div(
                    [
                        html.P(["Interprète: "]),
                        html.P("Classement global: "),
                        html.P("Classement Même chanson: "),
                        html.P("Classement 50 Points: "),
                        html.P("Classement Maestro: "),
                    ],
                    id="song-details",
                ),
            ]
        )
    )

    return dbc.Container(
        [
            dcc.Location(id="url-song", refresh=False),
            html.H4("Statistiques sur la chanson sélectionnée"),
            dbc.Row(
                [
                    dbc.Col(first_card, lg=6, xs=0),
                    dbc.Col(dcc.Graph(id="categories-graph-song"), lg=6, xs=0),
                ],
                align="center",
                justify="center",
                style={"height": "100%"},
            ),
            get_date_range_object(),
            html.Hr(),
            html.H4("Apparitions de la chanson sur l'émission"),
            dcc.Graph(id="timeline-graph-song"),
            html.Hr(),
            html.H4("Paroles"),
            html.Div(
                id="parent-song-lyrics",
                style={"display": "flex", "justifyContent": "center"},
                children=[html.Div(id="song-lyrics", style={"textAlign": "left"})],
            ),
        ],
        style={"marginTop": 20},
    )


clientside_callback(
    """
    function(song_title) {
        if (song_title === null || song_title === undefined || song_title === '') {
            document.title = "Par chanson - NOPLP stats - Statistiques N'oubliez pas les paroles";
        } else {
            document.title = song_title + " - NOPLP stats - Statistiques N'oubliez pas les paroles";
        }
    }
    """,
    Input("dropdown-song-by-song", "value")
)


@callback(
    Output("url-song", "pathname"),
    Output("dropdown-song-by-song", "value"),
    Input("dropdown-song-by-song", "value"),
    Input("url-song", "pathname"),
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
    Output("categories-graph-song", "figure"),
    Input("dropdown-song-by-song", "value"),
    Input("year_slider", "value"),
)
def update_figure(song_name, date_range):
    """Update the categories graph for selected song.

    Args:
        song_name (str): song title
        date_range (list[int]): data range, in Unix format

    Returns:
        fig: chart graph by value
    """
    fig = px.histogram(height=500)
    fig.update_layout(
        xaxis={"categoryorder": "total descending", "title": "Catégorie"},
        yaxis={"title": "Nombre d'apparitions"},
        legend={"title": {"text": "Catégorie"}},
    )
    if song_name is None:
        return fig
    graph_df = filter_date(date_range)
    graph_df = graph_df[graph_df["name"] == song_name]
    graph_df = graph_df.groupby(by=["name", "category", "points"], as_index=False)[
        "date"
    ].count()
    graph_df["color_label"] = [
        category_label(category, points)
        for category, points in zip(graph_df["category"], graph_df["points"])
    ]
    fig = px.histogram(
        data_frame=graph_df,
        x="category",
        y="date",
        color="color_label",
        color_discrete_map=CHART_COLORS,
    )
    fig.update_layout(
        height=500,
        xaxis={"categoryorder": "total descending", "title": "Catégorie"},
        yaxis={"title": "Nombre d'apparitions"},
        legend={"title": {"text": "Catégorie"}},
    )
    return fig


@callback(
    Output("timeline-graph-song", "figure"), Input("dropdown-song-by-song", "value")
)
def update_timeline(song_name):
    """Update the timeline graph of selected song.

    Args:
        song_name (str): song title

    Returns:
        fig: timeline graph
    """
    fig = px.scatter()
    fig.update_layout(
        showlegend=False, yaxis={"title": "Catégorie"}, xaxis={"title": "Date"}
    )
    if song_name is None:
        return fig
    graph_df = filter_song(song_name)
    graph_df.insert(5, "nb", 1)
    # fix view VS copy
    graph_df = graph_df.astype({"points": "string"})
    graph_df["category"] = [
        category_label(category, points)
        for category, points in zip(graph_df["category"], graph_df["points"])
    ]
    fig = px.scatter(
        graph_df,
        x=graph_df["date"],
        y=graph_df["category"],
        color=graph_df["category"],
        hover_data={"date": "|%B %d, %Y", "nb": False, "points": True},
        color_discrete_map=CHART_COLORS,
    )
    fig.update_layout(
        showlegend=False, yaxis={"title": "Catégorie"}, xaxis={"title": "Date"}
    )
    return fig


@callback(
    Output("song-details", "children"),
    Output("song-lyrics", "children"),
    Input("dropdown-song-by-song", "value"),
)
def update_song_details(song_title: str) -> tuple[list[html.P], list[html.P]]:
    """Query and return song details.

    Args:
        song_title (str): song title

    Returns:
        list[html.P]: Dash elements with the details
    """
    if song_title is None:
        return [
            html.P(["Interprète: ", dcc.Markdown(id="singer-field")]),
            html.P("Classement global: ", id="global-rank"),
            html.P(
                "Classement Même chanson: ", id="meme-chanson-rank"
            ),
            html.P("Classement 50 Points: " , id="50-points-rank"),
            html.P("Classement Maestro: ", id="maestro-rank"),
        ], ""
    global_df = return_global_ranking_df()
    global_df = global_df[global_df["name"] == song_title]
    singer = find_singer(song_title)
    global_rank = global_df["rank"].values[0]
    cats_df = return_cat_rankings_df()
    cats_df = cats_df[cats_df["name"] == song_title]

    meme_chanson_rank = (
        cats_df[cats_df["category"] == "Même chanson"]["rank"].values[0]
        if not cats_df[cats_df["category"] == "Même chanson"].empty
        else "NA"
    )
    fifty_points_rank = (
        cats_df[cats_df["category"] == "50 Points"]["rank"].values[0]
        if not cats_df[cats_df["category"] == "50 Points"].empty
        else "NA"
    )

    maestro_rank = (
        cats_df[cats_df["category"] == "Maestro"]["rank"].values[0]
        if not cats_df[cats_df["category"] == "Maestro"].empty
        else "NA"
    )

    lyrics_df = return_lyrics_df()
    lyrics = extract_and_format_lyrics(
        lyrics_df[lyrics_df["name"] == song_title]["lyrics"].values[0]
    )

    return [
        html.P(["Interprète: " + singer, dcc.Markdown(id="singer-field")]),
        html.P("Classement global: " + str(global_rank), id="global-rank"),
        html.P(
            "Classement Même chanson: " + str(meme_chanson_rank), id="meme-chanson-rank"
        ),
        html.P("Classement 50 Points: " + str(fifty_points_rank), id="50-points-rank"),
        html.P("Classement Maestro: " + str(maestro_rank), id="maestro-rank"),
    ], lyrics
