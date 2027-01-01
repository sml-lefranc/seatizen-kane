"""Articles: one function per analysis, each frozen at the date it was written."""

import json

import altair as alt
import pandas as pd
import streamlit as st

from charts import short
from clean import OUTPUT as DATA_FILE


def doomed_week(data: dict) -> None:
    film, rival, opening = "Avengers: Doomsday", "Dune : Troisième partie", "2026-12-16"
    # only the charts known when the article was written, so that a refresh does not change it
    charts = {week["week"]: {f["title"]: f for f in week["films"]}
              for week in data["weeks"] if "2026-01-01" <= week["week"] <= "2026-12-23"}

    openings = []  # every film of the year whose first two weeks are both known
    for week, films in charts.items():
        following = charts.get(str((pd.Timestamp(week) + pd.Timedelta(weeks=1)).date()), {})
        for title, f in films.items():
            if f["week_number"] == 1 and title in following:
                openings.append({"title": title, "first": f["admissions"], "second": following[title]["admissions"]})
    openings = pd.DataFrame(openings)
    if film not in set(openings.get("title", [])):
        st.info("The data for this article is missing: refresh it on the All Movies page.")
        return
    openings["change"] = (openings["second"] / openings["first"] - 1) * 100
    row = openings.set_index("title")
    biggest = openings.nlargest(10, "first")

    details = charts[opening][film]
    poster_side, text_side = st.columns([1, 4], gap="large")
    with poster_side:
        if details.get("poster"):
            st.image(details["poster"], width="stretch")
        st.markdown(f"Released on **{pd.Timestamp(details['release']):%-d %B %Y}**")
    with text_side:
        first, second, change, total = st.columns(4)
        first.metric("Week 1 admissions", short(row.loc[film, 'first']))
        second.metric("Week 2 admissions", short(row.loc[film, 'second']))
        change.metric("Week 1 to week 2", f"{row.loc[film, 'change']:+.0f}%")
        total.metric("Total after 2 weeks", short(charts['2026-12-23'][film]['total']))

        st.markdown(
            f"**{film}** opened with {row.loc[film, 'first'] / 1e6:.2f} million admissions, then lost "
            f"{-row.loc[film, 'change']:.0f}% in its second week. That is the steepest fall among the 10 biggest openings "
            f"of 2026. **{rival}**, released the same day, lost {-row.loc[rival, 'change']:.0f}%, and the average for "
            f"films in the top 10 two weeks running is {-openings['change'].mean():.0f}%."
        )

    st.subheader("Week 1 to week 2, for the 10 biggest openings of 2026")
    st.altair_chart(
        alt.Chart(biggest).mark_bar().encode(
            x=alt.X("change:Q", title="Change in admissions (%)"),
            y=alt.Y("title:N", sort="x", title=None, axis=alt.Axis(labelLimit=320)),
            color=alt.condition(alt.datum.title == film, alt.value("#f2a600"), alt.value("#338ced")),
            tooltip=[alt.Tooltip("title:N", title="Film"), alt.Tooltip("first:Q", title="Week 1", format=","),
                     alt.Tooltip("second:Q", title="Week 2", format=","),
                     alt.Tooltip("change:Q", title="Change (%)", format="+.0f")],
        ),
        width="stretch",
    )


def analyze_everything(data: dict) -> None:
    st.info("This article is still to be written.")


# title, date, function that writes the article, in the order shown
ARTICLES = [
    ("Avengers : Doomed Week", "1 January 2027", doomed_week),
    ("You can analyze everything", "1 January 2027", analyze_everything),
]

st.title("Articles")
if DATA_FILE.exists():
    data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    for title, date, write in ARTICLES:
        with st.expander(f"**{title}** · {date}", expanded=write is doomed_week):
            write(data)
else:
    st.info("No data yet: open the All Movies page first.")
