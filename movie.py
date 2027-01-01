"""The search tab of one film: its details, comparisons, then how its estimate changed."""

import pandas as pd
import streamlit as st

from charts import SHARE_HELP, SHARE_WEEKS, comparison, landing, load_films, ranked_titles, short, similar_ranking
from films import saved_films


def movie_tab() -> None:
    every = load_films()
    name = st.selectbox("Film", ranked_titles(every), width=400, key="movie")
    film = every[every["title"] == name].sort_values("week_number").iloc[-1]
    details = saved_films().get(film["url"], {})

    poster_side, text_side = st.columns([1, 5], gap="large")
    with poster_side:
        if pd.notna(film["poster"]):
            st.image(film["poster"], width=170)
    with text_side:
        total, weeks, first, critics, viewers = st.columns(5)
        total.metric("Admissions", short(film['total']))
        # week 1 includes any preview; unknown when the film was not in a top 10 that week
        week_one = every[(every["title"] == name) & (every["week_number"] == 1)]["admissions"]
        weeks.metric("Weeks in top 10", film["weeks_in_top"])
        shown = len(week_one) and film["weeks_in_top"] > SHARE_WEEKS
        first.metric("First week share", f"{week_one.iloc[0] / film['total']:.0%}" if shown else "–", help=SHARE_HELP)
        for column, label, key in ((critics, "Critics", "critics"), (viewers, "Viewers", "viewers")):
            column.metric(f"{label} rating", f"{details[key]:.1f} / 5" if details.get(key) is not None else "–")
        facts = {
            "Released": f"{pd.Timestamp(details['release']):%d %B %Y}" if details.get("release") else None,
            "Duration": f"{details['minutes'] // 60}h {details['minutes'] % 60:02d}min" if details.get("minutes") else None,
            "Genres": ", ".join(details.get("genres", [])),
            "Directed by": ", ".join(details.get("directors", [])),
            "Written by": ", ".join(details.get("writers", [])),
            "Starring": ", ".join(details.get("actors", [])),
            "Distributor": film["distributor"],
        }
        st.markdown("\n".join(f"- **{label}:** {value}" for label, value in facts.items() if value))

    similar_ranking(every, name)
    comparison(every, [name], f"movie-{name}")
    landing(every, name)
