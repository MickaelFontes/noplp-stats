# Repository guide for coding agents

## What this project does

NOPLP Stats is a Python web application that presents statistics and lyric
training for *N'oubliez pas les paroles*. It uses data from the French Fandom
wiki; the web application is MIT-licensed, while wiki-derived data is
CC-BY-SA.

## How the code is organized

- `app.py` creates the Flask server and Dash application and defines the public
  page routes.
- `pages/` contains the Dash pages, shared data and date utilities, templates,
  and static assets. Browser-side training behavior lives in
  `pages/assets/js/`.
- `noplp/` contains the wiki scraper, song model, exceptions, and scripts for
  creating and comparing datasets.
- `data/` contains the CSV datasets consumed by the application. The scraping
  pipeline writes song and lyric CSVs and derives ranking and coverage CSVs.
- `tests/` contains pytest and browser-based tests; CI also builds and starts
  the Docker image.
- `.devcontainer/` contains the development container configuration.

## Working agreements

- Follow the existing Python, Dash, Flask, and JavaScript patterns. Keep
  changes focused and update tests when behavior changes.
- Write commit messages using Conventional Commits (`type(scope): subject`).
  Choose a scope from `conventionalCommits.scopes` in
  `.vscode/settings.json`, preferring the most specific area (for example,
  `training/type` for keyboard training). Use a standard type such as `feat`,
  `fix`, `docs`, `test`, `refactor`, `perf`, `build`, `ci`, or `chore`.
- Keep dependencies managed through Poetry and respect the Python version in
  `pyproject.toml`.
- Treat the checked-in CSVs under `data/` as application inputs: do not
  regenerate, reformat, or replace them unless the task explicitly asks for a
  data update.
- The scraper makes requests to the Fandom wiki. Do not run scraping or other
  network-dependent data-generation tasks unless explicitly requested.
- Preserve attribution and licensing when changing documentation or handling
  wiki-derived data.
- Avoid changing deployment, container, or CI configuration unless it is part
  of the requested work.

## Useful commands

- Install project dependencies: `poetry sync`
- Run the test suite: `poetry run pytest`
- Run the development server: `poetry run make app-debug`
- Run the production-style server: `poetry run make app`
- Run the CI linters: `poetry run make lint-flake8` and
  `poetry run make lint-pylint`

The browser tests use Selenium and require a working browser/driver. The
development and CI workflows configure their runtime separately.
