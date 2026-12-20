"""Shared color convention for charts."""

CATEGORY_COLORS = {
    "Points": "#3182BD",
    "Maestro": "#F28E2B",
    "Même chanson": "#9467BD",
    "Ancienne formule": "#9C9C9C",
    "Mots": "#17BECF",
    "Tirée": "#BCBD22",
    "Chanson piégée": "#FF9896",
    "Chanson à trou": "#98DF8A",
    "Chanson mots imposés": "#C49C94",
}

POINT_COLORS = {
    "-1": "#7F7F7F",
    "2": "#1F77B4",
    "4": "#FF7F0E",
    "6": "#9467BD",
    "8": "#8C564B",
    "10": "#9ECAE1",
    "12": "#E377C2",
    "14": "#7F7F7F",
    "16": "#BCBD22",
    "20": "#6BAED6",
    "30": "#3182BD",
    "40": "#08519C",
    "50": "#08306B",
    "250": "#17BECF",
    "500": "#AEC7E8",
    "1000": "#FFBB78",
    "2500": "#98DF8A",
    "5000": "#FF9896",
    "10000": "#C5B0D5",
    "20000": "#C49C94",
    "35000": "#F7B6D2",
    "50000": "#DBDB8D",
    "100000": "#9EDAE5",
    "Maestro": "#E15759",
}

# The keys below cover every chart label, while CATEGORY_COLORS and
# POINT_COLORS document the conventions used by the application.
CHART_COLORS = {
    **CATEGORY_COLORS,
    **POINT_COLORS,
    "10 Points": POINT_COLORS["10"],
    "20 Points": POINT_COLORS["20"],
    "30 Points": POINT_COLORS["30"],
    "40 Points": POINT_COLORS["40"],
    "50 Points": POINT_COLORS["50"],
    "Maestro": POINT_COLORS["Maestro"],
}


def category_label(category: str, points) -> str:
    """Build a stable chart label for a category and optional points value."""
    if points is not None and category == "Points":
        try:
            normalized_points = int(float(points))
        except (TypeError, ValueError):
            return category
        if normalized_points != -1:
            return f"{normalized_points} Points"
    return category


def category_labels(categories, points_values):
    """Build stable chart labels for paired categories and points values."""
    return [
        category_label(category, points)
        for category, points in zip(categories, points_values)
    ]
