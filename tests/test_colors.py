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
