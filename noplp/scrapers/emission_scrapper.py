"""Parse emission data from the NOPLP Fandom wiki."""

import logging
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date

import dateparser


MONTHS = (
    "Janvier",
    "Février",
    "Mars",
    "Avril",
    "Mai",
    "Juin",
    "Juillet",
    "Août",
    "Septembre",
    "Octobre",
    "Novembre",
    "Décembre",
)
MONTH_NUMBERS = {month.casefold(): number for number, month in enumerate(MONTHS, 1)}
MONTH_TITLE_RE = re.compile(
    rf"^({'|'.join(MONTHS)})\s+(\d{{4}})$", flags=re.IGNORECASE
)


@dataclass
class EmissionSong:
    """A song option or performance recorded for an emission."""

    phase: str
    song: str
    selected: bool
    points: int | None = None
    gain_euros: int | None = None


@dataclass
class MaestroStats:
    """Queryable win and gain statistics associated with a maestro."""

    won: bool | None = None
    consecutive_wins: int | None = None
    global_wins: int | None = None
    gain_euros: int | None = None


@dataclass
class EmissionRecord:
    """An emission and its maestro/challenger result."""

    page: str
    date: date
    number: str
    maestro: str | None = None
    challenger: str | None = None
    winner: str | None = None
    winner_role: str | None = None
    maestro_stats: MaestroStats = field(default_factory=MaestroStats)
    special_type: str | None = None
    format_type: str = "legacy"
    songs: list[EmissionSong] = field(default_factory=list)

    @property
    def is_special(self) -> bool:
        """Return whether this emission has a nonordinary format or event."""
        return self.special_type is not None

    @property
    def maestro_won(self) -> bool | None:
        return self.maestro_stats.won

    @property
    def consecutive_maestro_wins(self) -> int | None:
        return self.maestro_stats.consecutive_wins

    @property
    def global_maestro_wins(self) -> int | None:
        return self.maestro_stats.global_wins

    @property
    def maestro_gain_euros(self) -> int | None:
        return self.maestro_stats.gain_euros

    @property
    def emission_id(self) -> str:
        """Return a stable date-and-number key for CSV joins."""
        return f"{self.date.isoformat()}-{self.number}"


def parse_global_emission_pages(source: str) -> list[str]:
    """Find month pages linked directly or through the year-list template."""
    titles = {
        f"{month} {year}"
        for year in re.findall(r"\{\{\s*Mois émissions\s*\|\s*(\d{4})\s*\}\}", source, re.I)
        for month in MONTHS
    }
    for title in re.findall(r"\[\[\s*([^\]|#]+)", source):
        title = title.strip().replace("_", " ")
        if MONTH_TITLE_RE.fullmatch(title):
            titles.add(title)
    return sorted(titles, key=_month_title_sort_key)


def parse_month_emissions(page_title: str, source: str) -> list[EmissionRecord]:
    """Parse all structured or legacy emission entries on a monthly page."""
    month_year = _parse_month_title(page_title)
    records = _parse_structured_month(page_title, source, month_year)
    return records or _parse_legacy_month(page_title, source, month_year)


def _parse_structured_month(
    page_title: str, source: str, month_year: tuple[int, int]
) -> list[EmissionRecord]:
    templates = list(_iter_templates(source))
    records: list[EmissionRecord] = []
    current_date: date | None = None
    day_special: str | None = None
    template_record_positions: list[tuple[int, EmissionRecord]] = []
    heading_markers = _date_heading_markers(page_title, source, month_year)
    day_markers = list(heading_markers)
    heading_index = 0
    invalid_day_section = False

    for start, end, content in templates:
        while (
            heading_index < len(heading_markers)
            and heading_markers[heading_index][0] <= start
        ):
            _, current_date, day_special = heading_markers[heading_index]
            invalid_day_section = False
            heading_index += 1
        name, positional, parameters = _parse_template(content)
        if name == "jour émission":
            try:
                current_date, day_special = _parse_day_template(
                    month_year, positional, parameters
                )
            except ValueError as error:
                logging.warning(
                    "%s: ignoring invalid emission day: %s", page_title, error
                )
                current_date, day_special = None, None
                invalid_day_section = True
            else:
                invalid_day_section = False
            if current_date is not None:
                day_markers.append((end, current_date, day_special))
            continue
        if name not in {"émission", "émission format 1 chanson"}:
            continue
        if current_date is None:
            if invalid_day_section:
                continue
            raise ValueError(f"{page_title}: emission template is missing its day.")

        record = _parse_emission_template(
            page_title,
            current_date,
            day_special,
            name=name,
            positional=positional,
            parameters=parameters,
        )
        records.append(record)
        template_record_positions.append((end, record))

    day_markers.sort(key=lambda marker: marker[0])
    _attach_encore_entries(source, template_record_positions)
    _attach_special_notices(
        page_title, source, day_markers, records, template_record_positions
    )
    return records


def _date_heading_markers(
    page_title: str, source: str, month_year: tuple[int, int]
) -> list[tuple[int, date, str]]:
    markers = []
    date_pattern = re.compile(r"(\d{1,2})(?:er|e)?\s+([A-Za-zÀ-ÿ]+)", re.I)
    for heading in re.finditer(r"(?m)^==\s*(.*?)\s*==\s*$", source):
        if match := date_pattern.search(heading.group(1)):
            day, month_name = match.groups()
            if MONTH_NUMBERS.get(month_name.casefold()) is None:
                continue
            emission_date = _parse_date(
                f"{day} {month_name} {month_year[0]}", page_title
            )
            markers.append((heading.end(), emission_date, heading.group(1)))
    return markers


def _parse_day_template(
    month_year: tuple[int, int],
    positional: list[str],
    parameters: dict[str, str],
) -> tuple[date | None, str | None]:
    day = positional[0] if positional else parameters.get("1", "")
    if not day.isdigit():
        return None, None
    subtitle = positional[1] if len(positional) > 1 else parameters.get("2")
    return date(month_year[0], month_year[1], int(day)), subtitle


def _parse_emission_template(
    page_title: str,
    emission_date: date,
    day_special: str | None,
    *,
    name: str,
    positional: list[str],
    parameters: dict[str, str],
) -> EmissionRecord:
    raw_number = positional[0] if positional else parameters.get("1", "")
    number = _emission_number(raw_number)
    format_type = (
        "format_1_chanson" if name == "émission format 1 chanson" else "standard"
    )
    special_type = _detect_special(
        day_special,
        raw_number,
        parameters.get("spécial"),
        parameters.get("special"),
        parameters.get("émission"),
    )
    if format_type == "format_1_chanson":
        special_type = special_type or "format 1 chanson"
    return _make_emission(
        page_title,
        emission_date,
        number,
        parameters=parameters,
        format_type=format_type,
        special_type=special_type,
    )


def _attach_encore_entries(
    source: str,
    template_record_positions: list[tuple[int, EmissionRecord]],
) -> None:
    for match in re.finditer(
        r"(?im)^\s*\*\s*Encore et encore\s*:\s*(.*?)\s*$", source
    ):
        if not (
            preceding := [
                item for item in template_record_positions if item[0] < match.start()
            ]
        ):
            raise ValueError(
                "Encore et encore entry has no preceding emission."
            )
        record = preceding[-1][1]
        for song in _extract_links(match.group(1)):
            record.songs.append(EmissionSong("Encore et encore", song, True))
        record.special_type = _append_special(record.special_type, "Encore et encore")


def _attach_special_notices(
    page_title: str,
    source: str,
    day_markers: list[tuple[int, date, str | None]],
    records: list[EmissionRecord],
    template_record_positions: list[tuple[int, EmissionRecord]],
) -> None:
    for index, (start, emission_date, subtitle) in enumerate(day_markers):
        if any(record.date == emission_date for record in records):
            continue
        end = day_markers[index + 1][0] if index + 1 < len(day_markers) else len(source)
        if (
            special_type := _detect_special(subtitle, source[start:end][:1000])
        ) is None:
            continue
        record = EmissionRecord(
            page=page_title,
            date=emission_date,
            number=special_type,
            special_type=special_type,
            format_type="special_notice",
        )
        records.append(record)
        template_record_positions.append((start, record))


def add_maestro_win_counts(records: list[EmissionRecord]) -> None:
    """Attach current-reign streaks and lifetime wins to emissions in order."""
    totals: Counter[str] = Counter()
    current_maestro: str | None = None
    consecutive_wins = 0

    for record in sorted(records, key=_emission_sort_key):
        if not record.maestro:
            continue
        if (maestro_key := record.maestro.casefold()) != current_maestro:
            current_maestro = maestro_key
            consecutive_wins = 0

        if record.winner_role == "maestro":
            consecutive_wins += 1
            totals[maestro_key] += 1
            record.maestro_stats.won = True
            record.maestro_stats.consecutive_wins = consecutive_wins
        elif record.winner_role in {"challenger", "tie"}:
            record.maestro_stats.won = False
            consecutive_wins = 0
            record.maestro_stats.consecutive_wins = 0
        else:
            record.maestro_stats.won = None
            record.maestro_stats.consecutive_wins = None
            consecutive_wins = 0
        record.maestro_stats.global_wins = totals[maestro_key]


def _make_emission(
    page: str,
    emission_date: date,
    number: str,
    *,
    parameters: dict[str, str],
    format_type: str,
    special_type: str | None,
) -> EmissionRecord:
    maestro = _clean_value(parameters.get("maestro", "")) or None
    challenger = _clean_value(parameters.get("challenger", "")) or None
    winner_value = _clean_value(parameters.get("gagnant", ""))
    winner_role: str | None = None
    winner: str | None = None
    if winner_value.casefold() == "maestro":
        winner_role, winner = "maestro", maestro
    elif winner_value.casefold() == "challenger":
        winner_role, winner = "challenger", challenger
    elif winner_value.casefold() in {"égalité", "egalite"}:
        winner_role, winner = "tie", "Égalité"
    elif winner_value:
        winner = winner_value
        if maestro and winner_value.casefold() == maestro.casefold():
            winner_role = "maestro"
        elif challenger and winner_value.casefold() == challenger.casefold():
            winner_role = "challenger"

    record = EmissionRecord(
        page=page,
        date=emission_date,
        number=number,
        maestro=maestro,
        challenger=challenger,
        winner=winner,
        winner_role=winner_role,
        maestro_stats=MaestroStats(gain_euros=_extract_gain(parameters)),
        special_type=special_type,
        format_type=format_type,
    )
    if format_type == "format_1_chanson":
        _add_one_song_format_songs(record, parameters)
    else:
        _add_standard_format_songs(record, parameters)
    return record


def _add_standard_format_songs(
    record: EmissionRecord, parameters: dict[str, str]
) -> None:
    for round_number in (50, 40, 30, 20, 10):
        chosen = parameters.get(f"{round_number}_choix", "").strip()
        points = round_number
        if parameters.get("aller_simple", "").casefold() == "oui":
            points = {40: 50, 20: 30}.get(round_number, round_number)
        for option in (1, 2):
            if title := _clean_value(
                parameters.get(f"{round_number}_chanson{option}", "")
            ):
                record.songs.append(
                    EmissionSong(
                        f"{points} points",
                        title,
                        chosen == str(option),
                        points,
                    )
                )
    if same_song := _clean_value(parameters.get("même_chanson", "")):
        record.songs.append(EmissionSong("Même chanson", same_song, True))
    finale_choice = parameters.get("finale_choix", "").strip()
    for option in (1, 2):
        if title := _clean_value(parameters.get(f"finale_{option}", "")):
            record.songs.append(
                EmissionSong("Maestro", title, finale_choice == str(option))
            )


def _add_one_song_format_songs(
    record: EmissionRecord, parameters: dict[str, str]
) -> None:
    for index, points in enumerate((50, 50, 30, 30, 10, 10), start=1):
        if title := _clean_value(parameters.get(f"chanson_{index}", "")):
            record.songs.append(
                EmissionSong(f"{points} points", title, True, points)
            )
    if same_song := _clean_value(parameters.get("même_chanson", "")):
        record.songs.append(EmissionSong("Même chanson", same_song, True))
    if gift_song := _clean_value(parameters.get("chanson_a_trous", "")):
        record.songs.append(EmissionSong("Chanson cadeau", gift_song, True))


def _parse_legacy_month(
    page_title: str, source: str, month_year: tuple[int, int]
) -> list[EmissionRecord]:
    headings = list(re.finditer(r"(?m)^==\s*(.*?)\s*==\s*$", source))
    records: list[EmissionRecord] = []
    date_heading_pattern = re.compile(r"(\d{1,2})(?:er|e)?\s+([A-Za-zÀ-ÿ]+)", re.I)
    show_heading_pattern = re.compile(
        r"<u>\s*<big>\s*<big>(.*?)</big>\s*</big>\s*</u>", re.I
    )

    for heading_index, heading in enumerate(headings):
        if not (
            day_match := date_heading_pattern.search(heading.group(1))
        ):
            continue
        day, month_name = day_match.groups()
        if month_name.casefold() not in MONTH_NUMBERS:
            continue
        block_end = (
            headings[heading_index + 1].start()
            if heading_index + 1 < len(headings)
            else len(source)
        )
        day_block = source[heading.end() : block_end]
        show_headings = list(show_heading_pattern.finditer(day_block))
        day_date = _parse_date(
            f"{day} {month_name} {month_year[0]}", page_title
        )
        if show_headings:
            sections = [
                (
                    match.group(1).strip(),
                    day_block[
                        match.start() : (
                            show_headings[index + 1].start()
                            if index + 1 < len(show_headings)
                            else len(day_block)
                        )
                    ],
                )
                for index, match in enumerate(show_headings)
            ]
        else:
            sections = [("1", day_block)]

        for emission_label, section in sections:
            number = _emission_number(emission_label)
            special_type = _detect_special(heading.group(1), emission_label, section[:250])
            record = _parse_legacy_emission(
                page_title,
                day_date,
                number,
                section,
                special_type,
            )
            records.append(record)
    return records


def _parse_legacy_emission(
    page: str,
    emission_date: date,
    number: str,
    section: str,
    special_type: str | None,
) -> EmissionRecord:
    plain = _plain_wikitext(section)
    metadata = re.search(
        r"Maestro\s*:\s*(.*?)\s*/\s*Challenger\s*:\s*(.*?)\s*/\s*"
        r"Gagnant\s*:\s*([^\n)]+)",
        plain,
        re.I,
    )
    parameters: dict[str, str] = {}
    if metadata:
        parameters = {
            "maestro": metadata.group(1).strip(),
            "challenger": metadata.group(2).strip(),
            "gagnant": metadata.group(3).strip(),
        }
    record = _make_emission(
        page,
        emission_date,
        number,
        parameters=parameters,
        format_type="legacy",
        special_type=special_type,
    )
    for line in section.splitlines():
        if not line.lstrip().startswith("*"):
            continue
        if not (phase := _legacy_song_phase(line)):
            continue
        points = int(match.group(1)) if (match := re.search(r"(\d+)\s*points?", phase, re.I)) else None
        for title, selected in _extract_link_choices(line):
            gain = _parse_euros(phase) if "€" in phase else None
            record.songs.append(EmissionSong(phase, title, selected, points, gain))
        if phase.casefold() == "encore et encore":
            record.special_type = _append_special(record.special_type, phase)
    record.maestro_stats.gain_euros = _extract_legacy_gain(section)
    return record


def _iter_templates(source: str):
    index = 0
    while index < len(source) - 1:
        if not source.startswith("{{", index):
            index += 1
            continue
        start = index
        depth = 1
        index += 2
        while index < len(source) - 1 and depth:
            if source.startswith("{{", index):
                depth += 1
                index += 2
            elif source.startswith("}}", index):
                depth -= 1
                index += 2
            else:
                index += 1
        if depth:
            raise ValueError("Unclosed template in emission page.")
        yield start, index, source[start + 2 : index - 2]


def _parse_template(content: str) -> tuple[str, list[str], dict[str, str]]:
    fields = _split_top_level(content, "|")
    name = _clean_value(fields[0]).casefold()
    positional: list[str] = []
    parameters: dict[str, str] = {}
    for field_value in fields[1:]:
        name_value = _split_top_level(field_value, "=", maxsplit=1)
        if len(name_value) == 2:
            parameters[name_value[0].strip().casefold()] = name_value[1].strip()
        else:
            positional.append(field_value.strip())
    return name, positional, parameters


def _split_top_level(value: str, separator: str, maxsplit: int = -1) -> list[str]:
    parts: list[str] = []
    start = 0
    curly_depth = 0
    link_depth = 0
    index = 0
    splits = 0
    while index < len(value):
        if value.startswith("{{", index):
            curly_depth += 1
            index += 2
        elif value.startswith("}}", index):
            curly_depth = max(0, curly_depth - 1)
            index += 2
        elif value.startswith("[[", index):
            link_depth += 1
            index += 2
        elif value.startswith("]]", index):
            link_depth = max(0, link_depth - 1)
            index += 2
        elif (
            value.startswith(separator, index)
            and curly_depth == 0
            and link_depth == 0
            and (maxsplit < 0 or splits < maxsplit)
        ):
            parts.append(value[start:index])
            index += len(separator)
            start = index
            splits += 1
        else:
            index += 1
    parts.append(value[start:])
    return parts


def _extract_links(value: str) -> list[str]:
    return [
        _clean_value(_split_top_level(link, "|", maxsplit=1)[0])
        for link in re.findall(r"\[\[(.*?)\]\]", value)
        if _clean_value(_split_top_level(link, "|", maxsplit=1)[0])
    ]


def _extract_link_choices(line: str) -> list[tuple[str, bool]]:
    choices = []
    for match in re.finditer(r"\[\[(.*?)\]\]", line):
        link = _split_top_level(match.group(1), "|", maxsplit=1)[0]
        title = _clean_value(link)
        if not title or ":" in title:
            continue
        before = line[: match.start()]
        after = line[match.end() :]
        choices.append((title, before.endswith("'''") and after.startswith("'''")))
    return choices


def _legacy_song_phase(line: str) -> str | None:
    plain = _plain_wikitext(line).lstrip("* ").strip()
    if re.search(r"Encore et encore", plain, re.I):
        return "Encore et encore"
    if re.search(r"Chanson cadeau", plain, re.I):
        return "Chanson cadeau"
    if re.search(r"Même chanson", plain, re.I):
        return "Même chanson"
    if re.search(r"Maestro", plain, re.I):
        return "Maestro"
    if re.search(r"\d+\s*points?", plain, re.I):
        match = re.search(r"\d+\s*points?", plain, re.I)
        return match.group(0) if match else None
    if re.search(r"\d[\d\s]*\s*€", plain):
        match = re.search(r"\d[\d\s]*\s*€", plain)
        return match.group(0) if match else None
    return None


def _extract_gain(parameters: dict[str, str]) -> int | None:
    for key, value in parameters.items():
        if re.search(r"gain|cagnotte", key, re.I):
            if (parsed := _parse_euros(value)) is not None:
                return parsed
    return None


def _extract_legacy_gain(section: str) -> int | None:
    match = re.search(r"(?:gain|cagnotte)\D{0,30}(\d[\d\s.,]*)\s*€", section, re.I)
    return _parse_euros(match.group(1)) if match else None


def _parse_euros(value: str) -> int | None:
    if not (match := re.search(r"\d[\d\s.,]*", value)):
        return None
    amount = match.group(0).strip()
    if re.search(r"[.,]\d{1,2}$", amount):
        amount = re.sub(r"[.,]\d{1,2}$", "", amount)
    digits = re.sub(r"\D", "", amount)
    return int(digits) if digits else None


def _parse_month_title(page_title: str) -> tuple[int, int]:
    if not (
        match := MONTH_TITLE_RE.fullmatch(page_title.strip().replace("_", " "))
    ):
        raise ValueError(f"Unrecognized emission month page title: {page_title}")
    month_name, year = match.groups()
    return int(year), MONTH_NUMBERS[month_name.casefold()]


def _month_title_sort_key(title: str) -> tuple[int, int]:
    year, month = _parse_month_title(title)
    return year, month


def _parse_date(value: str, page_title: str) -> date:
    if (parsed := dateparser.parse(value, languages=["fr"])) is None:
        raise ValueError(f"{page_title}: could not parse emission date {value!r}.")
    return parsed.date()


def _emission_number(label: str) -> str:
    if number := re.search(r"\d+", label):
        return number.group(0)
    return label.strip() or "1"


def _detect_special(*values: str | None) -> str | None:
    text = " ".join(value for value in values if value).casefold()
    for keyword, label in (
        ("n'oubliez pas les enfants", "N'oubliez pas les Enfants"),
        ("téléthon", "Téléthon"),
        ("masters", "Masters"),
        ("tournoi", "Tournoi"),
        ("rencontre", "Rencontre"),
        ("ligue", "Ligue"),
        ("prime", "Prime"),
        ("spécial", "Spécial"),
        ("special", "Spécial"),
    ):
        if keyword in text:
            return label
    return None


def _clean_value(value: str) -> str:
    value = re.sub(r"<[^>]*>", "", value)
    value = re.sub(r"\{\{.*?\}\}", "", value)
    value = value.replace("'''", "").replace("''", "")
    value = value.strip()
    if value.startswith("[[") and value.endswith("]]"):
        value = _split_top_level(value[2:-2], "|", maxsplit=1)[0]
    return re.sub(r"\s+", " ", value).strip()


def _plain_wikitext(value: str) -> str:
    value = re.sub(r"<[^>]*>", " ", value)
    value = re.sub(r"\[\[([^\]|]+)(?:\|[^\]]*)?\]\]", r"\1", value)
    value = re.sub(r"\{\{.*?\}\}", "", value)
    value = value.replace("'''", "").replace("''", "")
    return re.sub(r"\s+", " ", value).strip()


def _append_special(current: str | None, special: str) -> str:
    if not current:
        return special
    if special.casefold() in current.casefold():
        return current
    return f"{current}; {special}"


def _emission_sort_key(record: EmissionRecord) -> tuple[date, int, str]:
    number = int(record.number) if record.number.isdigit() else 0
    return record.date, number, record.number
