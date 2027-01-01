# 🎈 Blank app template

A Streamlit dashboard of the French box office for films released in 2026, from AlloCiné's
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

### Pages

- **All Movies** (`views/all_movies.py`): the graphs and tables on every film.
- **Articles** (`views/articles.py`): dated analyses. To add one, write a function like `doomed_week` and add it
  to `ARTICLES` at the bottom of the file.

### Data

An internet connection is needed. On first load the dashboard runs two steps, with a progress bar:

1. `collect.py` reads AlloCiné's weekly charts and saves them, unchanged, to
   `data/french_box_office_2026.json`.
2. `clean.py` looks up each film's release date on its AlloCiné page, recomputes the week numbers
   (the charts sometimes give wrong ones) and saves `data/french_box_office_2026_clean.json`,
   which the dashboard reads. `reported_week_number` keeps the original value.

Release dates are saved in `data/release_dates.json`, so later runs only look up new films.
Click **Refresh data** to read the charts again. The `data/` folder is not committed.
