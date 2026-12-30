import csv
from datetime import date

from noplp.create_emissions_database import find_song_page_mismatches
from noplp.scrapers.emission_scrapper import (
    EmissionRecord,
    EmissionSong,
    add_maestro_win_counts,
    parse_global_emission_pages,
    parse_month_emissions,
)


def test_parse_global_emission_pages_expands_year_templates_and_direct_links():
    source = (
        "{{Mois émissions|2027}}\n"
        "{{Mois émissions|2026}}\n"
        "[[Décembre 2026|Émissions de décembre]]\n"
        "[[Janvier 2013|Émissions de janvier]]"
    )

    pages = parse_global_emission_pages(source)

    assert len(pages) == 25
    assert pages[0] == "Janvier 2013"
    assert pages[-1] == "Décembre 2027"
    assert "Décembre 2026" in pages


def test_parse_structured_emissions_and_special_song_entries():
    source = """{{Jour émission|21}}
{{émission format 1 chanson|1
|maestro = Yohann
|challenger = Mélanie
|gagnant = maestro
|thème_1 = {{décennie|2000}}
|chanson_1 = Le chanteur (Daniel Balavoine)
|thème_2 = Johnny Hallyday
|chanson_2 = Vivre pour le meilleur (Johnny Hallyday)
|même_chanson = La dernière séance
|chanson_a_trous = Moi Lolita (Alizée)
}}
{{émission|2
|maestro = Marie
|challenger = Yohann
|gagnant = maestro
|50_choix = 1
|50_chanson1 = Je serai (ta meilleure amie)
|50_chanson2 = Les amis
|même_chanson = Il tape sur des bambous
|finale_choix = 2
|finale_1 = Le chant des colombes
|finale_2 = Maritie et Gilbert Carpentier
}}
* Encore et encore : [[Disparue]]
{{Retour sommaire}}"""

    records = parse_month_emissions("Décembre 2026", source)

    assert len(records) == 2
    assert records[0].date == date(2026, 12, 21)
    assert records[0].winner == "Yohann"
    assert records[0].format_type == "format_1_chanson"
    assert records[0].is_special
    assert ("Chanson cadeau", "Moi Lolita (Alizée)") in {
        (song.phase, song.song) for song in records[0].songs
    }
    assert records[1].special_type == "Encore et encore"
    assert records[1].songs[-1] == EmissionSong(
        "Encore et encore", "Disparue", True
    )
    assert records[1].songs[0] == EmissionSong(
        "50 points", "Je serai (ta meilleure amie)", True, 50
    )
    assert records[1].songs[1] == EmissionSong("50 points", "Les amis", False, 50)


def test_parse_legacy_emission_page_and_selected_songs():
    source = """==Lundi 1er décembre==
<u><big><big>1ère émission</big></big></u>
(Maestro : Angélique '''/''' Challenger : Manon '''/''' Gagnant : Manon)
*50 points (Un prénom) : '''[[Pas là]]''' '''/''' [[Big bisou]]
*Même chanson : '''[[Hymne à l'amour (Édith Piaf)]]'''
"""

    records = parse_month_emissions("Décembre 2025", source)

    assert len(records) == 1
    assert records[0].date == date(2025, 12, 1)
    assert records[0].winner_role == "challenger"
    assert records[0].songs == [
        EmissionSong("50 points", "Pas là", True, 50),
        EmissionSong("50 points", "Big bisou", False, 50),
        EmissionSong("Même chanson", "Hymne à l'amour (Édith Piaf)", True),
    ]


def test_parse_special_broadcast_notice_without_emission_template():
    source = "{{Jour émission|4}}\nTéléthon 2026"

    records = parse_month_emissions("Décembre 2026", source)

    assert len(records) == 1
    assert records[0].date == date(2026, 12, 4)
    assert records[0].is_special
    assert records[0].special_type == "Téléthon"
    assert records[0].format_type == "special_notice"


def test_parse_structured_emissions_with_legacy_date_headings():
    source = """==Vendredi 1er mai==
{{Émission|1
|maestro = Sandy
|challenger = Anthony
|gagnant = maestro
|thème_40 = {{Décennie|90}}
|40_choix = 1
|40_chanson1 = Qui a le droit (Patrick Bruel)
|40_chanson2 = Tandem (Vanessa Paradis)
}}"""

    records = parse_month_emissions("Mai 2026", source)

    assert len(records) == 1
    assert records[0].date == date(2026, 5, 1)
    assert records[0].maestro == "Sandy"
    assert records[0].songs[0] == EmissionSong(
        "40 points", "Qui a le droit (Patrick Bruel)", True, 40
    )


def test_skip_placeholder_emissions_for_invalid_calendar_days(caplog):
    source = """{{Jour émission|28}}
{{émission|1|maestro=Marie}}
{{Jour émission|29}}
{{émission|1|maestro=Placeholder}}
{{Jour émission|1}}
{{émission|1|maestro=Julie}}"""

    records = parse_month_emissions("Février 2027", source)

    assert [record.date for record in records] == [
        date(2027, 2, 28),
        date(2027, 2, 1),
    ]
    assert "ignoring invalid emission day" in caplog.text


def test_parse_emission_gain_when_the_page_publishes_an_amount():
    source = """{{Jour émission|1}}
{{émission|1
|maestro = Marie
|challenger = Julie
|gagnant = maestro
|cagnotte_maestro = 40 000 €
}}"""

    records = parse_month_emissions("Janvier 2026", source)

    assert records[0].maestro_gain_euros == 40000


def test_parse_early_emissions_and_money_value_song_phases():
    source = """==Samedi 15 décembre==
Candidat : Dominique
*250 € (Amour) : [[Pas toi]] '''/''' '''[[Savoir aimer]]'''
"""

    records = parse_month_emissions("Décembre 2007", source)

    assert records[0].date == date(2007, 12, 15)
    assert records[0].songs == [
        EmissionSong("250 €", "Pas toi", False, gain_euros=250),
        EmissionSong("250 €", "Savoir aimer", True, gain_euros=250),
    ]


def test_add_maestro_win_counts_tracks_streak_and_lifetime_wins():
    records = [
        EmissionRecord("Janvier 2026", date(2026, 1, 1), "1", "Marie", winner_role="maestro"),
        EmissionRecord("Janvier 2026", date(2026, 1, 2), "1", "Marie", winner_role="maestro"),
        EmissionRecord("Janvier 2026", date(2026, 1, 3), "1", "Marie", winner_role="challenger"),
        EmissionRecord("Janvier 2026", date(2026, 1, 4), "1", "Julie", winner_role="maestro"),
    ]

    add_maestro_win_counts(records)

    assert [record.consecutive_maestro_wins for record in records] == [1, 2, 0, 1]
    assert [record.global_maestro_wins for record in records] == [1, 2, 2, 1]
    assert [record.maestro_won for record in records] == [True, True, False, True]


def test_find_song_page_mismatches_reports_missing_occurrences(tmp_path):
    song_database = tmp_path / "db_songs.csv"
    with song_database.open("w", encoding="utf-8", newline="") as file:
        writer = csv.DictWriter(
            file, fieldnames=("name", "date", "category", "points", "emissions")
        )
        writer.writeheader()
        writer.writerow(
            {
                "name": "Disparue",
                "date": "2026-12-21",
                "category": "Encore et encore",
                "emissions": 2,
            }
        )
        writer.writerow(
            {
                "name": "Moi Lolita",
                "date": "2026-12-21",
                "category": "Maestro",
                "points": -1,
                "emissions": 1,
            }
        )
        writer.writerow(
            {
                "name": "Song only on song page",
                "date": "2026-12-21",
                "category": "Points",
                "emissions": 2,
            }
        )
    encore_record = EmissionRecord("Décembre 2026", date(2026, 12, 21), "2")
    encore_record.songs = [EmissionSong("Encore et encore", "Disparue", True)]
    gift_record = EmissionRecord("Décembre 2026", date(2026, 12, 21), "1")
    gift_record.songs = [EmissionSong("Chanson cadeau", "Moi Lolita", True)]

    mismatches = find_song_page_mismatches([encore_record, gift_record], song_database)

    assert [(row["song"], row["issue"]) for row in mismatches] == [
        ("Moi Lolita", "category_mismatch"),
        ("Song only on song page", "missing_emission_occurrence"),
    ]
