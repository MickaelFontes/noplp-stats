# NOPLP Stats: Latest statistics about *N'oubliez Pas Les Paroles*

## About this app

Python project to exploit and present lastest statistics and data about NOPLP from dedicated [Fandom Wiki](https://n-oubliez-pas-les-paroles.fandom.com/fr/).

See the app here: [https://noplp-stats.fr/](https://noplp-stats.fr/).

## What can I find?

General statistics about *N'oubliez Pas Les Paroles*, including:

* Most popular songs (choose top list size and timeframe)
* Coverage scores: number of songs to know a whole category!
* Singer and song specific stats:
  * Songs ranking for each singer
  * Graph of all occurrences of a song
  * NOPLP Fandom lyrics, checked on the show (when available)
* Training playground: write the song lyrics to learn them or check your knowledge (match against NOPLP Fandom lyrics)

## Emission data refresh

Run `poetry run python noplp/create_emissions_database.py` to read the global
emission list and its month pages. The script writes three queryable tables:

* `data/db_emissions.csv`: emission participants, winner, maestro win streak and
  lifetime win count by maestro name, special-event metadata, and any
  explicitly published maestro gain.
* `data/db_emission_songs.csv`: song choices and performances by emission and
  phase, including whether each song was selected.
* `data/db_emission_mismatches.csv`: missing song-page occurrences and
  differences in category, points, or emission number.

Both wiki scrapers share the same API client and start at one request per
second. When Cloudflare or the wiki API answers 429 (or a transient 5xx), the
scrapers honor `Retry-After`, pause all concurrent requests together, and
temporarily slow down before recovering gradually.

Refresh `data/db_songs.csv` with the song database scraper before comparing
pages. Maestro gain values stay blank when the emission page does not publish
an explicit amount; they are not inferred from song selections. Wiki-derived
CSV data remains under CC-BY-SA.

## Graph color convention

Chart colors are defined centrally in `pages/colors.py`. Point categories keep
the same blue hue in progressively darker shades for 10, 20, 30, 40, and 50
points. Other game categories use separate hues (for example, orange for
`Maestro` and purple for `Même chanson`) so category identity remains distinct.
Add a new category or point label to `CATEGORY_COLORS` or `CHART_COLORS`; do not
use a one-off Plotly palette in a page.

## Screenshots

### Global statistics page

* Most popular songs on specific time window
* Top 10, 20, 50, etc.

![Global statistics page](docs/noplp-stats-global.png)

### Song statistics page

* Most popular song ranking in each category (Points, Maestro, Même chanson, etc.)
* Dot chart of song occurences in the show
* Song lyrics, based on the [Fandom Wiki](https://n-oubliez-pas-les-paroles.fandom.com/fr/) lyrics, **verified on the show when written in bold**

![Song statistics page](docs/noplp-stats-song.png)

### Singer statistics page

* All songs of the same singer, sorted by popularity on the show!
* Dot chart of all songs occurences in the show, for the given singer

![Singer statistics page](docs/noplp-stats-singer.png)

### Training page

* You think you remember the lyrics? Check your knwoledge of a song on the training page!
* Song lyrics based on the [Fandom Wiki](https://n-oubliez-pas-les-paroles.fandom.com/fr/) lyrics, **verified on the show when written in bold!**

![Singer statistics page](docs/noplp-stats-singer.png)

## License

The data, from [Fandom Wiki](https://n-oubliez-pas-les-paroles.fandom.com/fr/), is under CC-BY-SA license.  
The web app code is under MIT license.
