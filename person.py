"""The search tab of one actor or one director: their films, then the same charts as for a movie."""

import pandas as pd
import streamlit as st

from charts import comparison, landing, load_films, ranking, short
from films import saved_films


def person_tab(field: str, label: str, note: str) -> None:
    """field is the list of names in a film's details: "actors" or "directors"."""
    every = load_films()
    saved = saved_films()
    # one line per film, with its latest total
    films = every.sort_values("total").drop_duplicates("title", keep="last")
    people = {}
    for film in films.itertuples():
        for name in saved.get(film.url, {}).get(field, []):
            people.setdefault(name, []).append(film.title)
    if not people:
        st.info("No film details yet: click Refresh data on the All Movies page.")
        return

    totals = films.set_index("title")["total"]
    ranked = sorted(people, key=lambda name: -totals[people[name]].sum())
    name = st.selectbox(label.capitalize(), ranked, width=400, key=field)
    st.caption(note)
    theirs = films[films["title"].isin(people[name])].sort_values("total", ascending=False)

    # their posters, ten to a row, the biggest film first
    for start in range(0, len(theirs), 10):
        for column, film in zip(st.columns(10), theirs.iloc[start:start + 10].itertuples()):
            with column:
                if pd.notna(film.poster):
                    st.image(film.poster, width="stretch")
                st.caption(film.title)

    count, total, best = st.columns(3)
    count.metric("Films in the charts", len(theirs))
    total.metric("Total admissions", short(theirs['total'].sum()))
    best.metric("Biggest film", theirs["title"].iloc[0])
    details = [saved.get(url, {}) for url in theirs["url"]]
    st.dataframe(
        pd.DataFrame({
            "title": theirs["title"].tolist(),
            "total": theirs["total"].tolist(),
            "critics": pd.to_numeric([film.get("critics") for film in details]),
            "viewers": pd.to_numeric([film.get("viewers") for film in details]),
        }),
        hide_index=True,
        width="stretch",
        column_config={
            "title": "Film",
            "total": st.column_config.NumberColumn("Admissions", format="compact"),
            "critics": st.column_config.NumberColumn("Critics /5", format="%.1f"),
            "viewers": st.column_config.NumberColumn("Viewers /5", format="%.1f"),
        },
    )

    titles = theirs["title"].tolist()
    # keys hold the name, so that choosing someone else starts again from their films
    key = f"{field}-{name}"
    film = st.selectbox("Film to highlight", titles, width=400, key=f"{key}-film")
    ranking(every, titles, film, key)
    comparison(every, titles, key)
    landing(every, film)
