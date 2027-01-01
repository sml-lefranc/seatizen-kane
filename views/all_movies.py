"""Graphs of the French box office, for one year or all of them. Data is collected when the page first loads."""

import json
import time
from datetime import date

import altair as alt
import pandas as pd
import requests
import streamlit as st

from charts import SHARE_HELP, SHARE_WEEKS, audience_chart, bar_color, beside, extra_choices
from clean import OUTPUT as DATA_FILE, clean
from collect import OUTPUT as RAW_FILE, URL, collect
from films import saved_films
from settings import LOCAL

def progress(bar, label: str):
    """A callback for collect and clean that shows the step's progress and the time it has left."""
    start = time.monotonic()

    def update(done: int, total: int) -> None:
        seconds = round((time.monotonic() - start) / done * (total - done))
        left = f"about {round(seconds / 60)} min" if seconds >= 90 else f"about {seconds} s"
        bar.progress(done / total, text=f"{label} {done} of {total}, {left} left for this step")

    return update


st.title("A year in Movies")

refresh = st.button("Refresh data")

# raw files collected before film links were saved cannot be cleaned
has_raw = RAW_FILE.exists() and '"url"' in RAW_FILE.read_text(encoding="utf-8")
stale = not (has_raw and DATA_FILE.exists()) or DATA_FILE.stat().st_mtime < RAW_FILE.stat().st_mtime

# Collect then clean on first load; after a failure, wait for the button rather than retrying
if refresh or (stale and "french_tried" not in st.session_state):
    st.session_state.french_tried = True
    half, _ = st.columns(2)
    bar = half.progress(0.0, text="Reading AlloCiné…")
    try:
        if refresh or not has_raw:
            collect(progress(bar, "Weekly chart"))
        clean(progress(bar, "Film page"))
    except (requests.RequestException, RuntimeError) as error:
        st.error(f"Collection failed: {error}")
    bar.empty()

if not DATA_FILE.exists():
    st.stop()

ALL_ADMISSIONS = {2026: 190_000_000}  # every cinema ticket of a year, all films, for the years we have it

COVID_INFO = {
    2020: """**Cinemas closed because of COVID-19**

- **14 March 2020:** administrative closure of the whole network (about 2,000 cinemas, 6,000 screens).
- **21 June 2020:** reopening after the first lockdown.
- **30 October 2020:** new administrative closure for the second lockdown (decree of 29 October 2020), extended
  beyond the end of the lockdown.""",
    2021: """**Cinemas closed because of COVID-19**

- **Since 30 October 2020:** closed since the second lockdown.
- **19 May 2021:** reopening with capacity limits and a curfew (35% of capacity, then 65% on 9 June).
- **21 July 2021:** health pass introduced.""",
}

data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
years = sorted({int(week["week"][:4]) for week in data["weeks"]}, reverse=True)
ALL_YEARS = "All years"
# the current year, or the latest one collected while it has no chart yet
default = date.today().year if date.today().year in years else years[0]
year = st.selectbox("Year", [ALL_YEARS, *years], index=years.index(default) + 1, width=200)
every_year = year == ALL_YEARS
period = "all years" if every_year else str(year)
for closed_year in COVID_INFO if every_year else [year]:
    if closed_year in COVID_INFO:
        st.info(COVID_INFO[closed_year], icon="🦠")
if LOCAL:
    dashboard, sources = st.tabs(["Dashboard", "Sources"])
    with sources:
        st.subheader("Weekly chart pages")
        # data collected before the pages were recorded only lists the weeks that were kept
        charts = data.get("pages") or [
            {"url": URL.format(week["week"]), "week": week["week"], "films": len(week["films"]), "used": True}
            for week in data["weeks"]
        ]
        st.dataframe(
            pd.DataFrame(charts)[["week", "url", "films", "used"]],
            hide_index=True,
            width="stretch",
            column_config={"week": "Week of", "url": st.column_config.LinkColumn("Page"),
                           "films": "Films read", "used": "Used"},
        )
        st.subheader("Film pages (release dates)")
        film_pages = pd.DataFrame([film for week in data["weeks"] for film in week["films"]])
        film_pages = film_pages.drop_duplicates("url").sort_values("title")
        st.dataframe(
            film_pages.assign(url="https://www.allocine.fr" + film_pages["url"])[["title", "url", "release"]],
            hide_index=True,
            width="stretch",
            column_config={"title": "Film", "url": st.column_config.LinkColumn("Page"), "release": "Release date"},
        )
else:
    dashboard = st.container()

with dashboard:
    # later charts are kept: films released late in the year are still running in them
    weeks = [week for week in data["weeks"] if every_year or week["week"] >= f"{year}-01-01"]
    corrected = {film["url"] for week in weeks if every_year or week["week"].startswith(str(year)) for film in week["films"]
                 if film["week_number"] != film["reported_week_number"]}
    BAR_COLOR = bar_color()


    rows = pd.DataFrame([{**film, "week": week["week"]} for week in weeks for film in week["films"]])
    rows["week"] = pd.to_datetime(rows["week"])
    if "poster" not in rows:  # data collected before posters were saved
        rows["poster"] = None
    # every film of each week's chart, so this series has no gaps
    in_period = pd.Series(True, index=rows.index) if every_year else rows["week"].dt.year == year
    weekly = rows[in_period].groupby("week", as_index=False)["admissions"].sum()
    weekly["charted"] = weekly["week"].map(rows.groupby("week").size())
    # films in their first week; one with a preview also numbered 1 counts once, in its release week
    openings = rows[in_period & (rows["week_number"] == 1)].drop_duplicates("url", keep="last")
    weekly["films"] = weekly["week"].map(openings.groupby("week").size()).fillna(0).astype(int)
    # keep films released that year: a film in its Nth week came out N-1 weeks before the chart's week
    released = rows["week"] - pd.to_timedelta((rows["week_number"] - 1) * 7, unit="D")
    rows = rows.assign(release=released)
    if every_year:  # two films of different years can share a title
        rows["title"] = rows["title"] + " (" + released.dt.year.astype(str) + ")"
    else:
        rows = rows[released.dt.year == year]
    if rows.empty:
        st.info(f"No film released in {year} in the charts yet.")
        st.stop()
    # a preview before the release week is also numbered week 1: add it to that week
    rows = rows.sort_values("week")
    rows["weeks_in_top"] = rows.groupby("title")["week"].transform("nunique")  # before merging previews
    rows["admissions"] = rows.groupby(["title", "week_number"])["admissions"].transform("sum")
    rows = rows.drop_duplicates(["title", "week_number"], keep="last")
    top = (rows.sort_values("total").groupby("title", as_index=False)
           .agg({"distributor": "last", "total": "last", "release": "min", "poster": "last"})
           .sort_values("total", ascending=False))

    st.caption(
        f"Admissions (entrées) from AlloCiné weekly top 10 charts, weeks of {rows['week'].min():%d %B %Y} "
        f"to {rows['week'].max():%d %B %Y}, for {'all films' if every_year else f'films released in {year}'}. "
        "A film's total counts from its "
        "release up to its last week in these charts. "
        f"Films with a corrected week number: {len(corrected)}."
    )

    for rank, (column, film) in enumerate(zip(st.columns(10), top.head(10).itertuples()), start=1):
        with column:
            if pd.notna(film.poster):
                st.image(film.poster, width="stretch")
            st.caption(f"{rank}. {film.title}")

    # every figure of every film: one line each, from its latest chart for the total
    figures = rows.drop_duplicates("title", keep="last").set_index("title")[["total", "weeks_in_top", "distributor", "url"]]
    weeks_1_2 = rows.pivot_table(index="title", columns="week_number", values="admissions").reindex(columns=[1, 2])
    weeks_1_2 = weeks_1_2.reindex(figures.index)  # empty when the film was not in a top 10 that week
    saved = saved_films()
    figures = figures.assign(
        release=rows.groupby("title")["release"].min(),
        week1=weeks_1_2[1],
        share=(weeks_1_2[1] / figures["total"] * 100).where(figures["weeks_in_top"] > SHARE_WEEKS),
        drop=(weeks_1_2[2] / weeks_1_2[1] - 1) * 100,
        **{name: pd.to_numeric(pd.Series([saved.get(url, {}).get(name) for url in figures["url"]],
                                         index=figures.index, dtype=object))
           for name in ("critics", "viewers")},
    ).rename_axis("title").reset_index()

    top10 = top.head(10)
    st.subheader("Ranking")
    indicators = {  # label: column of figures, axis title, number format of the bars
        "Admissions": ("total", "Admissions (millions)", ".2f"),
        "First week admissions": ("week1", "First week admissions (millions)", ".2f"),
        "First week share": ("share", "First week share (%)", ".0f"),
        "Weeks in top 10": ("weeks_in_top", "Weeks in the top 10", "d"),
    }
    indicator = st.radio("Indicator", list(indicators), horizontal=True, help=f"First week share: {SHARE_HELP}")
    count = st.number_input("Films in the ranking", min_value=min(10, len(top)), max_value=len(top),
                            value=min(10, len(top)), step=5, width=200)
    column, axis_title, number_format = indicators[indicator]
    extras = extra_choices("dashboard")
    ranked = figures.dropna(subset=column).sort_values([column, "total"], ascending=False).head(count)
    if ranked.empty:
        st.info("No film has this figure.")
    else:
        # still in cinemas: released less than two months before the data was collected
        cutoff = pd.Timestamp(data["collected_on"]) - pd.DateOffset(months=2)
        runs = ["Older release", "Under 2 months old"]
        value = ranked[column] / 1e6 if column in ("total", "week1") else ranked[column]
        base = alt.Chart(ranked.assign(value=value,
                                       run=ranked["release"].gt(cutoff).map({False: runs[0], True: runs[1]}))
                         ).encode(
            y=alt.Y("title:N", sort=ranked["title"].tolist(), title=None, axis=alt.Axis(labelLimit=270)),
            x=alt.X("value:Q", title=axis_title, scale=alt.Scale(domain=[0, float(value.max()) * 1.12])),
            tooltip=["title:N", "distributor:N", alt.Tooltip("release:T", title="Released", format="%d %B %Y"),
                     alt.Tooltip("total:Q", title="Admissions", format=","),
                     alt.Tooltip("week1:Q", title="First week", format=","),
                     alt.Tooltip("weeks_in_top:Q", title="Weeks in top 10"),
                     alt.Tooltip("critics:Q", title="Critics /5", format=".1f"),
                     alt.Tooltip("viewers:Q", title="Viewers /5", format=".1f")],
        )
        figure = alt.layer(
            base.mark_bar(cornerRadiusEnd=4, size=20).encode(
                color=alt.Color("run:N", title=None, legend=alt.Legend(orient="top", labelLimit=300),
                                scale=alt.Scale(domain=runs, range=[BAR_COLOR, "#f2a600"]))),
            base.mark_text(align="left", dx=6, color="#9c9c9c").encode(text=alt.Text("value:Q", format=number_format)),
        ).properties(height=38 * len(ranked), width=400)
        # the figures that can be shown beside, under the names the Search page uses
        films = figures.set_index("title").rename(columns={
            "critics": "Critics rating", "viewers": "Viewers rating", "week1": "Week 1 admissions",
            "share": "First week share", "weeks_in_top": "Weeks in top 10"})
        films["First week share"] /= 100
        same = {"First week admissions": "Week 1 admissions"}.get(indicator, indicator)
        beside(figure, films, ranked["title"].tolist(), extras, same, 38 * len(ranked))

    with st.expander("All films, all figures"):
        st.dataframe(
            figures.sort_values("total", ascending=False)[
                ["title", "release", "total", "week1", "share", "weeks_in_top", "drop", "critics", "viewers", "distributor"]],
            hide_index=True,
            width="stretch",
            column_config={
                "title": "Film",
                "release": st.column_config.DateColumn("Release date", format="D MMM YYYY"),
                "total": st.column_config.NumberColumn("Admissions", format="compact"),
                "week1": st.column_config.NumberColumn("First week", format="compact"),
                "share": st.column_config.NumberColumn("First week share", format="%.0f%%", help=SHARE_HELP),
                "weeks_in_top": "Weeks in top 10",
                "drop": st.column_config.NumberColumn("Week 1 to 2", format="%+.0f%%"),
                "critics": st.column_config.NumberColumn("Critics /5", format="%.1f"),
                "viewers": st.column_config.NumberColumn("Viewers /5", format="%.1f"),
                "distributor": "Distributor",
            },
        )

    st.subheader("How the top 10 films built their audience")
    st.caption("Week 0 is before release. A dotted line spans weeks with no data. "
               "Click a film in the legend to highlight it.")
    audience_chart(rows, top10["title"].tolist())

    st.subheader("From week 1 to week 2")
    pairs = rows[rows["week_number"].isin([1, 2])].pivot_table(index="title", columns="week_number", values="admissions")
    drops = pairs.reindex(columns=[1, 2]).dropna().rename(columns={1: "week1", 2: "week2"}).reset_index()
    drops["change"] = (drops["week2"] / drops["week1"] - 1) * 100
    drops = drops.sort_values("change", ascending=False)  # best hold first
    st.caption(f"Change in weekly admissions, for the {len(drops)} films ({period}) that were in the charts in both "
               "weeks. Films that left the top 10 after week 1 are missing, so real drops are often steeper. "
               "Week 1 can include previews.")
    # both charts share one scale, so that their bars can be compared
    change_scale = alt.Scale(domain=[min(drops["change"].min() * 1.2, 0), max(drops["change"].max() * 1.2, 0)], nice=False)
    sides = zip(st.columns(2), ["10 best holds", "10 biggest drops"],
                [drops.head(10), drops.tail(10).iloc[::-1]], [BAR_COLOR, "#f2a600"])
    for column, heading, part, color in sides:
        base = alt.Chart(part.assign(label=part["change"].map("{:+.0f}%".format))).encode(
            y=alt.Y("title:N", sort=part["title"].tolist(), title=None, axis=alt.Axis(labelLimit=220)),
            x=alt.X("change:Q", title="Week 2 against week 1 (%)", scale=change_scale),
            tooltip=["title:N", alt.Tooltip("week1:Q", title="Week 1", format=","),
                     alt.Tooltip("week2:Q", title="Week 2", format=","), alt.Tooltip("label:N", title="Change")],
        )
        text = [
            base.transform_filter(condition).mark_text(align=align, dx=dx, color="#9c9c9c").encode(text="label:N")
            for condition, align, dx in [("datum.change < 0", "right", -4), ("datum.change >= 0", "left", 4)]
        ]
        layers = [base.mark_bar(color=color, size=20), *text]
        if heading == "10 biggest drops":  # a reference: the average over every film compared
            average = drops["change"].mean()
            line = alt.Chart(pd.DataFrame({"change": [average], "label": [f"Average of all films: {average:+.0f}%"]}))
            layers += [
                line.mark_rule(color="#ffffff", strokeDash=[6, 4], strokeWidth=2)
                .encode(x="change:Q", tooltip="label:N"),
                line.mark_text(align="left", dx=6, dy=-8, color="#9c9c9c")
                .encode(x="change:Q", y=alt.value(0), text="label:N"),
            ]
        with column:
            st.markdown(f"**{heading}**")
            st.altair_chart(alt.layer(*layers).properties(height=380), width="stretch")
    with st.expander("All films: week 1 and week 2"):
        st.dataframe(
            drops[["title", "week1", "week2", "change"]],
            hide_index=True,
            width="stretch",
            column_config={
                "title": "Film",
                "week1": st.column_config.NumberColumn("Week 1", format="compact"),
                "week2": st.column_config.NumberColumn("Week 2", format="compact"),
                "change": st.column_config.NumberColumn("Change", format="%+.0f%%"),
            },
        )

    st.subheader("Bombshell")
    st.caption(f"Films ({period}) that opened in the top 5 of their first week and were out of the top 10 the week "
               "after, biggest opening first. The minimum drop assumes the film made one admission less than the last film "
               "of that next top 10; the real drop may be bigger.")
    charts = {pd.Timestamp(week["week"]): week["films"] for week in weeks}
    bombshells = []
    for week, films_that_week in charts.items():
        following = charts.get(week + pd.Timedelta(weeks=1))
        if following is None or not (every_year or week.year == year):  # without the next chart, nothing can be said
            continue
        stayed = {film["title"] for film in following}
        most_possible = min(film["admissions"] for film in following) - 1  # one less than the last of the chart
        for rank, film in enumerate(films_that_week[:5], start=1):  # charts are in rank order
            if film["week_number"] == 1 and film["title"] not in stayed:
                bombshells.append({"poster": film.get("poster"), "title": film["title"], "week": week, "rank": rank,
                                   "admissions": film["admissions"],
                                   "min_drop": (most_possible / film["admissions"] - 1) * 100})
    if bombshells:
        st.dataframe(
            pd.DataFrame(bombshells).sort_values("admissions", ascending=False),
            hide_index=True,
            width="stretch",
            row_height=90,
            column_config={
                "poster": st.column_config.ImageColumn("Poster"),
                "title": "Film",
                "week": st.column_config.DateColumn("First week", format="D MMM YYYY"),
                "rank": "Rank that week",
                "admissions": st.column_config.NumberColumn("Week 1 admissions", format="compact"),
                "min_drop": st.column_config.NumberColumn("Minimum drop to week 2", format="%+.1f%%"),
            },
        )
    else:
        st.info("No film matches.")

    st.subheader("Admissions, ratings and week 2 drop")
    saved = saved_films()
    rated = rows.sort_values("total").drop_duplicates("title", keep="last")[["title", "url", "total"]]
    rated = rated.assign(millions=rated["total"] / 1e6,
                         **{name: pd.to_numeric([saved.get(url, {}).get(name) for url in rated["url"]])
                            for name in ("critics", "viewers")})
    weeks_1_2 = rows.pivot_table(index="title", columns="week_number", values="admissions").reindex(columns=[1, 2])
    rated["drop"] = rated["title"].map(weeks_1_2[2] / weeks_1_2[1] - 1)
    st.caption(f"One point per film ({period}): its admissions in these charts against its average rating on AlloCiné, "
               "or against the change from week 1 to week 2. "
               "The line is the linear trend; r is the correlation, from -1 to 1 (0 means no linear link).")
    panels = [  # column of rated, heading, axis title, number format
        ("critics", "Critics rating", "Critics rating (out of 5)", ".1f"),
        ("viewers", "Viewers rating", "Viewers rating (out of 5)", ".1f"),
        ("drop", "Week 1 to 2 drop", "Week 2 against week 1", "+.0%"),
    ]
    for column, (name, heading, axis_title, number_format) in zip(st.columns(3), panels):
        points = rated.dropna(subset=name)
        with column:
            st.markdown(f"**{heading}**")
            if len(points) < 3:
                st.info("Not enough films with this figure.")
                continue
            base = alt.Chart(points).encode(
                x=alt.X(f"{name}:Q", title=axis_title, scale=alt.Scale(zero=False),
                        axis=alt.Axis(format=number_format)),
                y=alt.Y("millions:Q", title="Admissions (millions)"),
            )
            st.altair_chart(
                base.mark_circle(size=60, color=BAR_COLOR, opacity=0.7).encode(
                    tooltip=["title:N", alt.Tooltip(f"{name}:Q", title=heading, format=number_format),
                             alt.Tooltip("total:Q", title="Admissions", format=",")],
                )
                + base.transform_regression(name, "millions").mark_line(color="#f2a600", strokeWidth=2),
                width="stretch",
            )
            st.caption(f"r = {points[name].corr(points['total']):.2f}, on {len(points)} of {len(rated)} films.")

    st.subheader("Weekly admissions of each week's top 10")
    st.caption("All films in that week's chart, whenever they were released. Weeks with no data are left empty.")
    total = weekly["admissions"].sum()
    with st.container(horizontal=True, gap="large"):
        st.metric(f"Total admissions of the weekly top 10s, {len(weekly)} weeks", f"{total / 1e6:.1f}M",
                  width="content")
        if year in ALL_ADMISSIONS:
            st.metric(f"Share of all {ALL_ADMISSIONS[year] / 1e6:.0f}M admissions", f"{total / ALL_ADMISSIONS[year]:.1%}",
                      width="content")
    # each bar covers its week; the axis spans the whole year, up to the end of its last cinema week
    weekly = weekly.assign(millions=weekly["admissions"] / 1e6,
                           end=weekly["week"] + pd.Timedelta(days=6))
    first_year, last_year = (min(years), max(years)) if every_year else (year, year)
    first_day = pd.Timestamp(first_year, 1, 1)
    last_day = pd.date_range(first_day, pd.Timestamp(last_year, 12, 31), freq="W-WED")[-1] + pd.Timedelta(weeks=1)
    domain = [alt.DateTime(year=day.year, month=day.month, date=day.day) for day in (first_day, last_day)]
    metric = st.radio("Metric", ["Admissions", "Number of films", "Number of new films"], horizontal=True)
    if metric == "Admissions":
        shown = alt.Y("millions:Q", title="Admissions (millions)")
    elif metric == "Number of films":
        st.caption("Films listed in each week's chart, which holds 10 at most.")
        shown = alt.Y("charted:Q", title="Films in the chart", axis=alt.Axis(tickMinStep=1, format="d"))
    else:
        st.caption("Films in their first week among each week's top 10. Releases that did not reach it are not counted.")
        shown = alt.Y("films:Q", title="New films in the top 10", axis=alt.Axis(tickMinStep=1, format="d"))
    st.altair_chart(
        alt.Chart(weekly).mark_bar(color=BAR_COLOR).encode(
            x=alt.X("week:T", title=None, scale=alt.Scale(domain=domain, nice=False),
                    axis=alt.Axis(format="%Y", tickCount="year") if every_year
                    else alt.Axis(format="%b", tickCount="month")),
            x2="end:T",
            y=shown,
            tooltip=[alt.Tooltip("week:T", title="Week of", format="%d %B %Y"),
                     alt.Tooltip("admissions:Q", title="Admissions", format=","),
                     alt.Tooltip("charted:Q", title="Films"), alt.Tooltip("films:Q", title="New films")],
        ),
        width="stretch",
    )

    st.caption(f"Collected on {data['collected_on']}.")
