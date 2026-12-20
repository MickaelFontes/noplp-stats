import pandas as pd

from pages import by_category
from pages.colors import CHART_COLORS, POINT_COLORS, category_label, category_labels


def test_point_colors_are_shared_by_chart_labels():
    for points in ("10", "20", "30", "40", "50"):
        assert CHART_COLORS[f"{points} Points"] == POINT_COLORS[points]
    assert len({POINT_COLORS[value] for value in ("10", "20", "30", "40", "50")}) == 5


def test_point_tints_are_distinct_from_game_categories():
    assert POINT_COLORS["50"] != CHART_COLORS["Même chanson"]
    assert POINT_COLORS["50"] != CHART_COLORS["Maestro"]


def test_category_label_is_stable_for_points_and_special_categories():
    assert category_label("Points", 30) == "30 Points"
    assert category_label("Points", "30") == "30 Points"
    assert category_label("Points", "30.0") == "30 Points"
    assert category_label("Maestro", -1) == "Maestro"
    assert category_label("Même chanson", -1) == "Même chanson"
    assert category_labels(["Points", "Maestro"], [30, -1]) == [
        "30 Points",
        "Maestro",
    ]


def test_category_graph_uses_category_color_for_unsegmented_categories(monkeypatch):
    songs = pd.DataFrame(
        {
            "name": ["Song A", "Song B"],
            "category": ["Chanson à trou", "Chanson piégée"],
            "date": ["2024-01-01", "2024-01-02"],
        }
    )
    monkeypatch.setattr(by_category, "filter_date", lambda _: songs)
    monkeypatch.setattr(by_category, "filter_top_songs", lambda frame, _: frame)
    monkeypatch.setattr(by_category, "compare_to_global", lambda *_: None)

    figure, _, _ = by_category.update_figure2(
        [0, 1], "Chanson à trou", [], 10
    )

    assert figure.data[0].marker.color == CHART_COLORS["Chanson à trou"]
