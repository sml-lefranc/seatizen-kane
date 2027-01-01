"""Graphs of the 2026 French box office. Data is collected when the page first loads."""

import json

import altair as alt
import pandas as pd
import requests
import streamlit as st

from clean import OUTPUT as DATA_FILE, clean
from collect import OUTPUT as RAW_FILE, URL, YEAR, collect

st.title(f"French box office {YEAR}")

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
            collect(lambda done, total: bar.progress(done / total, text=f"Weekly chart {done} of {total}"))
        clean(lambda done, total: bar.progress(done / total, text=f"Release date {done} of {total}"))
    except (requests.RequestException, RuntimeError) as error:
        st.error(f"Collection failed: {error}")
    bar.empty()

if not DATA_FILE.exists():
    st.stop()

ALL_ADMISSIONS = 190_000_000  # every cinema ticket of the year, all films

data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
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

with dashboard:
    dark = st.context.theme.type == "dark"
    BAR_COLOR = "#338ced" if dark else "#257de0"


    def segments(df: pd.DataFrame, x: str, step) -> pd.DataFrame:
        """One pair of rows per line segment, flagged when points are missing between its two ends."""
        df = df.sort_values(x)
        pairs = []
        for i in range(len(df) - 1):
            pair = df.iloc[i:i + 2]
            missing = pair[x].iloc[1] - pair[x].iloc[0] > step
            pairs.append(pair.assign(segment=i, missing=bool(missing)))
        return pd.concat(pairs)


    DASH = alt.StrokeDash("missing:N", legend=None,
                          scale=alt.Scale(domain=[False, True], range=[[1, 0], [3, 5]]))

    rows = pd.DataFrame([{**film, "week": week["week"]} for week in data["weeks"] for film in week["films"]])
    rows["week"] = pd.to_datetime(rows["week"])
    if "poster" not in rows:  # data collected before posters were saved
        rows["poster"] = None
    # every film of each week's chart, so this series has no gaps
    weekly = rows.groupby("week", as_index=False)["admissions"].sum()
    # keep films released in YEAR: a film in its Nth week came out N-1 weeks before the chart's week
    released = rows["week"] - pd.to_timedelta((rows["week_number"] - 1) * 7, unit="D")
    rows = rows.assign(release=released)[released.dt.year == YEAR]
    top = (rows.sort_values("total").groupby("title", as_index=False)
           .agg({"distributor": "last", "total": "last", "release": "min", "poster": "last"})
           .sort_values("total", ascending=False))

    st.caption(
        f"Admissions (entrées) from AlloCiné weekly top 10 charts, weeks of {rows['week'].min():%d %B} "
        f"to {rows['week'].max():%d %B %Y}, for films released in {YEAR}. A film's total counts from its "
        "release up to its last week in these charts. "
        f"Films with a corrected week number: {data['corrected_films']}."
    )

    for rank, (column, film) in enumerate(zip(st.columns(10), top.head(10).itertuples()), start=1):
        with column:
            if pd.notna(film.poster):
                st.image(film.poster, width="stretch")
            st.caption(f"{rank}. {film.title}")

    count = st.number_input("Films in the ranking", min_value=10, max_value=len(top), value=10, step=5, width=200)
    top10, top = top.head(10), top.head(count)

    left, right = st.columns(2)
    with left:
        st.subheader(f"Top {count} films by admissions")
        # still in cinemas: released less than two months before the data was collected
        cutoff = pd.Timestamp(data["collected_on"]) - pd.DateOffset(months=2)
        runs = ["Older release", "Under 2 months old"]
        base = alt.Chart(top.assign(millions=top["total"] / 1e6,
                                   run=top["release"].gt(cutoff).map({False: runs[0], True: runs[1]}))).encode(
            y=alt.Y("title:N", sort=top["title"].tolist(), title=None, axis=alt.Axis(labelLimit=270)),
            x=alt.X("millions:Q", title="Admissions (millions)",
                    scale=alt.Scale(domain=[0, top["total"].max() / 1e6 * 1.12])),
            tooltip=["title:N", "distributor:N", alt.Tooltip("release:T", title="Released", format="%d %B %Y"),
                     alt.Tooltip("total:Q", title="Admissions", format=",")],
        )
        st.altair_chart(
            base.mark_bar(cornerRadiusEnd=4, size=20).encode(
                color=alt.Color("run:N", title=None, legend=alt.Legend(orient="top", labelLimit=300),
                                scale=alt.Scale(domain=runs, range=[BAR_COLOR, "#f2a600"])))
            + base.mark_text(align="left", dx=6, color="#9c9c9c").encode(text=alt.Text("millions:Q", format=".2f")).properties(height=38 * len(top)),
            width="stretch",
        )

    with right:
        st.subheader("Release dates")
        st.dataframe(
            top[["title", "release"]],
            hide_index=True,
            width="stretch",
            height="content",
            column_config={
                "title": "Film",
                "release": st.column_config.DateColumn("Release date", format="D MMM YYYY"),
            },
        )

    st.subheader("How the top 10 films built their audience")
    st.caption("Week 0 is before release. A dotted line spans weeks with no data. "
               "Click a film in the legend to highlight it.")
    FEW_POINTS = 6  # films with fewer charted weeks than this can be extrapolated
    HORIZON = 10    # week since release up to which they are extrapolated on the graph
    LAST_WEEK = 40  # for the end-of-run estimate, a run stops here at the latest...
    END_OF_RUN = 10_000  # ...or once a week brings fewer admissions than this


    def week_ratios(film: pd.DataFrame) -> pd.Series:
        """Admissions of a week divided by the week before, indexed by the earlier week."""
        by_week = film.set_index("week_number")["admissions"].sort_index()
        return (by_week.reindex(by_week.index + 1).set_axis(by_week.index) / by_week).dropna()


    def predict(film: pd.DataFrame, typical: pd.Series, until: int = HORIZON, floor: int = 0) -> pd.DataFrame:
        """Extend a film's total week by week, each week's admissions a fraction of the one before.

        The fraction is the median of the film's own observed ones and the typical one for that week.
        The first row is the last real point, so that the predicted line starts from it.
        """
        last = film.loc[film["week_number"].idxmax()]
        own = week_ratios(film).tolist()
        week, admissions, total = last["week_number"], last["admissions"], last["total"]
        points = [(week, total)]
        while week < until:
            usual = typical.get(week, typical.median())
            admissions *= min(pd.Series(own + [usual]).median(), 0.95)
            if admissions < floor:
                break
            total += admissions
            week += 1
            points.append((week, total))
        return pd.DataFrame(points, columns=["week_number", "total"]).assign(
            title=last["title"], millions=lambda d: d["total"] / 1e6
        )


    def typical_ratios(without: str | None = None) -> pd.Series:
        """The median week-to-week ratio of this year's films, for each week since release."""
        return pd.concat([week_ratios(film) for title, film in rows.groupby("title") if title != without]
                         ).groupby(level=0).median()


    def estimates(names: list[str]) -> pd.DataFrame:
        """Each film's latest real total and its extrapolated total at the end of its run."""
        table = []
        for name in names:
            typical = typical_ratios(without=name)
            film = rows[rows["title"] == name]
            last = film.loc[film["week_number"].idxmax()]
            final = predict(film, typical, until=LAST_WEEK, floor=END_OF_RUN)["total"].iloc[-1]
            table.append({"title": name, "total": last["total"], "as_of": last["week"], "final": round(final, -4),
                          "change": (week_ratios(film).get(1, float("nan")) - 1) * 100})
        return pd.DataFrame(table)


    def estimate_bars(table: pd.DataFrame) -> alt.Chart:
        """One bar per film: admissions so far, then what the extrapolation adds to them."""
        parts = ["Admissions so far", "Extrapolated"]
        extra = (table["final"] - table["total"]).clip(lower=0)
        bars = pd.concat([
            table.assign(part=parts[0], order=0, admissions=table["total"]),
            table.assign(part=parts[1], order=1, admissions=extra),
        ])
        return alt.Chart(bars.assign(millions=bars["admissions"] / 1e6)).mark_bar(size=20).encode(
            y=alt.Y("title:N", sort=table["title"].tolist(), title=None, axis=alt.Axis(labelLimit=180)),
            x=alt.X("millions:Q", title="Admissions (millions)"),
            color=alt.Color("part:N", title=None, legend=alt.Legend(orient="top"),
                            scale=alt.Scale(domain=parts, range=[BAR_COLOR, "#f2a600"])),
            order="order:Q",
            tooltip=["title:N", "part:N", alt.Tooltip("admissions:Q", title="Admissions", format=",.0f")],
        ).properties(height=alt.Step(32))


    def audience_chart(names: list[str], extrapolate: bool = False) -> None:
        """Total admissions by week since release, one line per film."""
        start = pd.DataFrame({"title": names, "week_number": 0, "total": 0})
        race = pd.concat([start, rows[rows["title"].isin(names)]]).assign(millions=lambda d: d["total"] / 1e6)
        race = race[["title", "week_number", "total", "millions"]]
        lines = pd.concat([segments(film, "week_number", 1).assign(segment=lambda d, t=title: t + d["segment"].astype(str))
                           for title, film in race.groupby("title")])
        picked = alt.selection_point(fields=["title"], bind="legend")
        encoding = dict(
            x=alt.X("week_number:Q", title="Week since release", axis=alt.Axis(tickMinStep=1)),
            y=alt.Y("millions:Q", title="Total admissions (millions)"),
            color=alt.Color("title:N", title=None, scale=alt.Scale(domain=names, scheme="tableau10"),
                            legend=alt.Legend(orient="top", columns=3, labelLimit=300, symbolLimit=10)),
            opacity=alt.condition(picked, alt.value(1), alt.value(0.15)),
        )
        layers = [
            alt.Chart(lines).mark_line(strokeWidth=2).encode(detail="segment:N", strokeDash=DASH, **encoding),
            alt.Chart(race).mark_point(filled=True, size=40).encode(
                tooltip=["title:N", "week_number:Q", alt.Tooltip("total:Q", format=",")], **encoding
            ).add_params(picked),
        ]
        if extrapolate:
            typical = typical_ratios()
            short = [film for _, film in rows[rows["title"].isin(names)].groupby("title")
                     if len(film) < FEW_POINTS and film["week_number"].max() < HORIZON]
            if short:
                predicted = pd.concat([predict(film, typical) for film in short])
                layers += [
                    alt.Chart(predicted).mark_line(strokeWidth=2, strokeDash=[10, 5]).encode(**encoding),
                    # hollow points mark predictions; the first row of each film is real data
                    alt.Chart(predicted[predicted.duplicated("title")]).mark_point(
                        filled=False, size=50
                    ).encode(tooltip=["title:N", "week_number:Q",
                                      alt.Tooltip("total:Q", title="Predicted total", format=",.0f")],
                             **encoding),
                ]
            else:
                st.info(f"None of these films has fewer than {FEW_POINTS} weeks of data before week {HORIZON}.")
        st.altair_chart(alt.layer(*layers).properties(height=480), width="stretch")


    audience_chart(top10["title"].tolist())

    st.subheader("Compare the films you choose")
    films = rows.groupby("title")["total"].max().sort_values(ascending=False).index.tolist()
    chosen = st.multiselect("Films (up to 10)", films, default=films[:3], max_selections=10,
                            placeholder="Type a film title")
    extrapolate = st.toggle("Show predictions for films with little data")
    if extrapolate:
        st.caption(f"Long dashes and hollow points are estimates up to week {HORIZON}, for films with fewer than "
                   f"{FEW_POINTS} weeks of data. They assume weekly admissions keep falling at a rate based on the "
                   "film's own weeks and on other 2026 films. Holidays and word of mouth can change that a lot.")
    if chosen:
        chart_side, table_side = st.columns([1, 1])
        with chart_side:
            audience_chart(chosen, extrapolate)
        with table_side:
            chosen_estimates = estimates(chosen)
            st.dataframe(
                chosen_estimates,
                hide_index=True,
                width="stretch",
                column_config={
                    "title": "Film",
                    "total": st.column_config.NumberColumn("So far", format="localized"),
                    "as_of": st.column_config.DateColumn("Week of", format="D MMM"),
                    "final": st.column_config.NumberColumn("Est. final", format="compact"),
                    "change": st.column_config.NumberColumn("W1→W2", format="%+.0f%%"),
                },
            )
            st.caption("So far: admissions in the latest AlloCiné chart listing the film, for the week shown. "
                       "Est. final: an extrapolation to the end of its run in cinemas, not a real figure. "
                       "W1→W2: change in weekly admissions from week 1 to week 2, empty if either week is missing.")
            st.altair_chart(estimate_bars(chosen_estimates), width="stretch")
    else:
        st.info("Choose at least one film.")

    st.subheader("How the estimated landing changed week by week")
    name = st.selectbox("Film", films)
    film = rows[rows["title"] == name].sort_values("week_number")
    typical = typical_ratios(without=name)  # so the film's later weeks do not leak into early estimates

    real = film.iloc[-1]
    curves, landings = [], []
    for count, week in enumerate(film["week_number"], start=1):
        basis = "Week 1" if week == 1 else f"Weeks 1–{week}"
        curve = predict(film.iloc[:count], typical, until=LAST_WEEK, floor=END_OF_RUN)
        curves.append(curve.assign(basis=basis))
        final = curve["total"].iloc[-1]
        landings.append({"basis": basis, "final": round(final, -4), "gap": (final / real["total"] - 1) * 100})
    bases = [landing["basis"] for landing in landings]

    actual = pd.concat([pd.DataFrame({"week_number": [0], "total": [0]}), film[["week_number", "total"]]])
    actual = actual.assign(millions=actual["total"] / 1e6)
    week_axis = alt.X("week_number:Q", title="Week since release", axis=alt.Axis(tickMinStep=1))
    total_axis = alt.Y("millions:Q", title="Total admissions (millions)")
    picked = alt.selection_point(fields=["basis"], bind="legend")

    chart_side, table_side = st.columns([3, 2])
    with chart_side:
        st.altair_chart(
            alt.layer(
                alt.Chart(pd.concat(curves)).mark_line(strokeWidth=2, strokeDash=[10, 5]).encode(
                    x=week_axis, y=total_axis,
                    color=alt.Color("basis:N", title="Estimate based on", scale=alt.Scale(domain=bases, scheme="plasma"),
                                    legend=alt.Legend(orient="top", columns=4, symbolLimit=LAST_WEEK)),
                    opacity=alt.condition(picked, alt.value(0.9), alt.value(0.1)),
                    tooltip=[alt.Tooltip("basis:N", title="Based on"), "week_number:Q",
                             alt.Tooltip("total:Q", title="Predicted total", format=",.0f")],
                ).add_params(picked),
                alt.Chart(actual).mark_line(strokeWidth=4, color="#9c9c9c",
                                            point=alt.OverlayMarkDef(size=60, color="#9c9c9c")).encode(
                    x=week_axis, y=total_axis,
                    tooltip=["week_number:Q", alt.Tooltip("total:Q", title="Real total", format=",")],
                ),
            ).properties(height=480),
            width="stretch",
        )
    with table_side:
        st.metric(f"Real total, week of {real['week']:%d %B}", f"{real['total']:,}")
        st.dataframe(
            pd.DataFrame(landings),
            hide_index=True,
            width="stretch",
            column_config={
                "basis": "Based on",
                "final": st.column_config.NumberColumn("Estimated landing", format="localized"),
                "gap": st.column_config.NumberColumn("Against real total", format="%+.0f%%"),
            },
        )
    st.caption("Grey is the real total. Each dashed line is what the estimate would have been with only the charted "
               "weeks up to then; its end is the landing. Click an entry in the legend to highlight it.")

    st.subheader("From week 1 to week 2")
    pairs = rows[rows["week_number"].isin([1, 2])].pivot_table(index="title", columns="week_number", values="admissions")
    drops = pairs.dropna().rename(columns={1: "week1", 2: "week2"}).reset_index()
    drops["change"] = (drops["week2"] / drops["week1"] - 1) * 100
    drops = drops.sort_values("change", ascending=False)  # best hold first
    st.caption(f"Change in weekly admissions, for the {len(drops)} films of {YEAR} that were in the charts in both "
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
                "week1": st.column_config.NumberColumn("Week 1", format="localized"),
                "week2": st.column_config.NumberColumn("Week 2", format="localized"),
                "change": st.column_config.NumberColumn("Change", format="%+.0f%%"),
            },
        )

    st.subheader("Bombshell")
    st.caption(f"Films of {YEAR} that opened in the top 5 of their first week and were out of the top 10 the week "
               "after, biggest opening first. The minimum drop assumes the film made one admission less than the last film "
               "of that next top 10; the real drop may be bigger.")
    charts = {pd.Timestamp(week["week"]): week["films"] for week in data["weeks"]}
    bombshells = []
    for week, films_that_week in charts.items():
        following = charts.get(week + pd.Timedelta(weeks=1))
        if following is None or week.year != YEAR:  # without the next chart, nothing can be said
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
                "admissions": st.column_config.NumberColumn("Week 1 admissions", format="localized"),
                "min_drop": st.column_config.NumberColumn("Minimum drop to week 2", format="%+.1f%%"),
            },
        )
    else:
        st.info("No film matches.")

    st.subheader("Weekly admissions of each week's top 10")
    st.caption("All films in that week's chart, including ones released before 2026. "
               "A dotted line spans weeks with no data.")
    total = weekly["admissions"].sum()
    with st.container(horizontal=True, gap="large"):
        st.metric(f"Total admissions of the weekly top 10s, {len(weekly)} weeks", f"{total / 1e6:.1f}M",
                  width="content")
        st.metric(f"Share of all {ALL_ADMISSIONS / 1e6:.0f}M admissions", f"{total / ALL_ADMISSIONS:.1%}",
                  width="content")
    weekly = weekly.assign(millions=weekly["admissions"] / 1e6)
    base = alt.Chart(weekly).encode(x=alt.X("week:T", title=None),
                                    y=alt.Y("millions:Q", title="Admissions (millions)"))
    st.altair_chart(
        alt.layer(
            alt.Chart(segments(weekly, "week", pd.Timedelta(weeks=1)))
            .mark_line(color=BAR_COLOR, strokeWidth=2)
            .encode(x="week:T", y="millions:Q", detail="segment:N", strokeDash=DASH),
            base.mark_point(filled=True, size=60, color=BAR_COLOR).encode(
                tooltip=[alt.Tooltip("week:T", title="Week of"), alt.Tooltip("admissions:Q", format=",")]
            ),
        ),
        width="stretch",
    )

    st.caption(f"Collected on {data['collected_on']}.")
