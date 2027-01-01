"""One cinema week: its top 10, then how the films of the last weeks built their audience."""

import json
from datetime import date, timedelta

import pandas as pd
import streamlit as st

from charts import audience_chart, load_films
from clean import OUTPUT as DATA_FILE

PREVIOUS_WEEKS = 4

st.title("Week")
every = load_films()
charts = {date.fromisoformat(week["week"]): week["films"]
          for week in json.loads(DATA_FILE.read_text(encoding="utf-8"))["weeks"]}
weeks = sorted(charts, reverse=True)

# cinema weeks start on Wednesday; the latest chart is shown while the current week has none
today = date.today()
current = today - timedelta(days=(today.weekday() - 2) % 7)
week = st.selectbox("Week", weeks, index=weeks.index(current) if current in weeks else 0, width=300,
                    format_func=lambda day: f"Week of {day:%d %B %Y}")
if current not in charts:
    st.caption(f"The current week, of {current:%d %B %Y}, has no chart yet.")

st.subheader("Top 10")
before = {film["url"]: film["admissions"] for film in charts.get(week - timedelta(weeks=1), [])}
st.dataframe(
    pd.DataFrame([{
        "rank": rank, "poster": film.get("poster"), "title": film["title"], "week_number": film["week_number"],
        "admissions": film["admissions"],
        "change": (film["admissions"] / before[film["url"]] - 1) * 100 if film["url"] in before else None,
        "total": film["total"], "distributor": film["distributor"],
    } for rank, film in enumerate(charts[week], start=1)]),
    hide_index=True,
    width=900,
    height="content",
    row_height=45,
    column_config={
        "rank": "#",
        "poster": st.column_config.ImageColumn("Poster"),
        "title": "Film",
        "week_number": "Week in cinemas",
        "admissions": st.column_config.NumberColumn("Admissions that week", format="compact"),
        "change": st.column_config.NumberColumn("Against the week before", format="%+.0f%%"),
        "total": st.column_config.NumberColumn("Total", format="compact"),
        "distributor": "Distributor",
    },
)

st.subheader("How the films of the last weeks built their audience")
choice = st.radio("Films", ["All, including older releases", "Only those released in these weeks"], horizontal=True)
st.caption("Films in a top 10 the selected week or the four before, up to the selected week. Week 0 is before release. "
           "A dotted line spans weeks with no data. Click a film in the legend to highlight it.")
rows = every[every["week"] <= pd.Timestamp(week)]
oldest = pd.Timestamp(week - timedelta(weeks=PREVIOUS_WEEKS))
# the charts themselves, as a preview is merged into the release week in rows
charted = {film["url"] for day, films in charts.items() if oldest <= pd.Timestamp(day) <= pd.Timestamp(week)
           for film in films}
shown = rows[rows["url"].isin(charted)]
if choice != "All, including older releases":
    released = every.groupby("title")["release"].min()
    shown = shown[shown["title"].map(released) >= oldest]
totals = shown.groupby("title")["total"].max()
if totals.empty:
    st.info("No film matches.")
else:
    audience_chart(rows, totals.sort_values(ascending=False).index.tolist(), height=650, width=900)
