# 🎈 Blank app template

A Streamlit dashboard of the French box office, year by year since 2018, from AlloCiné's
weekly top 10 charts.

[![Open in Streamlit](https://static.streamlit.io/badges/streamlit_badge_black_white.svg)](https://blank-app-template.streamlit.app/)

### How to run it on your own machine

Prerequisite: install `uv` if you don't already have it.

On macOS, with [Homebrew](https://brew.sh):

```
$ brew install uv
```

Or with the official installer (macOS and Linux):

```
$ curl -LsSf https://astral.sh/uv/install.sh | sh
```

1. Sync the dependencies

   ```
   $ uv sync
   ```

2. Run the app

   ```
   $ uv run streamlit run streamlit_app.py
   ```

   To also show the developer content (the **Sources** tab and the **TODO** page), create a `.env` file at the
   project root (it is not committed):

   ```
   ENVIRONMENT=local
   ```

### Pages

- **All Movies** (`views/all_movies.py`): the graphs and tables on every film.
- **Week** (`views/week.py`): a week's top 10, and how the films in a top 10 that week or the four before built their audience.
- **Search** (`views/search.py`), with three tabs:
  - **Movie** (`movie.py`): one film's details, a ranking against similar films (genres, year, director,
    distributor), a comparison of audiences, and how its estimated total changed.
  - **Actor** and **Director** (`person.py`): a person's films, with the same charts.
- **Articles** (`views/articles.py`): dated analyses. To add one, write a function like `doomed_week` and add it
  to `ARTICLES` at the bottom of the file.

- **TODO** (`views/todo.py`): a task list saved to `todo.json`, only with `ENVIRONMENT=local`.

### Data

An internet connection is needed. On first load the dashboard runs two steps, with a progress bar:

1. `collect.py` reads AlloCiné's weekly charts from 2018 to today, the most recent first, and saves them to
   `data/french_box_office.json`. The dashboard shows the year picked in the dropdown; the **Sources** tab (local only) lists every week read.
2. `clean.py` looks up each film's release date on its AlloCiné page, recomputes the week numbers
   (the charts sometimes give wrong ones) and saves `data/french_box_office_clean.json`,
   which the dashboard reads. `reported_week_number` keeps the original value.

Collecting everything takes a while (more than 300 weeks, then each film's page). Both steps save as they go, so a
stopped run carries on where it was. Weeks when cinemas were closed for COVID-19 (`CLOSURES` in `collect.py`) are not
requested; any other week with no chart is read again on each refresh.

Each film's page is saved in `data/films.json` (release date, duration, genres, directors, writers, actors and
ratings), so later runs only look up new films.
Click **Refresh data** to read the weeks that have no films saved yet, such as newly published ones. Weeks already
saved are not read again; to collect everything from scratch, delete `data/french_box_office.json`.
When you compare films, their pages are read again if saved more than 7 days ago, to update the ratings.

The `data/` folder is committed, so a fresh clone starts with the collected data.
