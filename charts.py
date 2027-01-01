"""Film data and charts shared by the pages."""

import json

import altair as alt
import pandas as pd
import requests
import streamlit as st

from clean import OUTPUT as DATA_FILE
from films import ratings, saved_films

FEW_POINTS = 6  # films with fewer charted weeks than this can be extrapolated
HORIZON = 10    # week since release up to which they are extrapolated on the graph
LAST_WEEK = 40  # for the end-of-run estimate, a run stops here at the latest...
END_OF_RUN = 10_000  # ...or once a week brings fewer admissions than this
SHARE_WEEKS = 4  # the first week share is shown for films with more weeks in a top 10 than this
SHARE_HELP = (f"Week 1 admissions, previews included, as a share of the total so far. Only shown for films with more "
              f"than {SHARE_WEEKS} weeks in the top 10.")
MIN_FILMS = 5   # with fewer other films in a release year, the typical drop uses every year


def short(admissions: float) -> str:
    """Admissions as 1.2M or 351K."""
    if admissions >= 999_500:
        return f"{admissions / 1e6:.1f}M"
    return f"{admissions / 1e3:.0f}K" if admissions >= 1000 else f"{admissions:.0f}"


def bar_color() -> str:
    return "#338ced" if st.context.theme.type == "dark" else "#257de0"


@st.cache_data
def read_films(path: str, modified: float) -> pd.DataFrame:
    """One row per film and week since release, each film titled with its release year."""
    data = pd.read_json(path, typ="series")
    films = pd.DataFrame([{**film, "week": week["week"]} for week in data["weeks"] for film in week["films"]])
    films["week"] = pd.to_datetime(films["week"])
    if "poster" not in films:  # data collected before posters were saved
        films["poster"] = None
    # a film in its Nth week came out N-1 weeks before the chart's week
    films["release"] = films["week"] - pd.to_timedelta((films["week_number"] - 1) * 7, unit="D")
    films["title"] = films["title"] + " (" + films["release"].dt.year.astype(str) + ")"
    # a preview before the release week is also numbered week 1: add it to that week
    films = films.sort_values("week")
    films["admissions"] = films.groupby(["title", "week_number"])["admissions"].transform("sum")
    films["weeks_in_top"] = films.groupby("title")["week"].transform("nunique")  # counted before merging previews
    return films.drop_duplicates(["title", "week_number"], keep="last")


def load_films() -> pd.DataFrame:
    """The films of every year; stops the page when nothing has been collected."""
    if not DATA_FILE.exists():
        st.info("No data yet: open the All Movies page first.")
        st.stop()
    return read_films(str(DATA_FILE), DATA_FILE.stat().st_mtime)


def ranked_titles(every: pd.DataFrame) -> list[str]:
    """Every film, the biggest first."""
    return every.groupby("title")["total"].max().sort_values(ascending=False).index.tolist()


def segments(df: pd.DataFrame, x: str, step) -> pd.DataFrame:
    """One pair of rows per line segment, flagged when points are missing between its two ends."""
    df = df.sort_values(x)
    pairs = []
    for i in range(len(df) - 1):
        pair = df.iloc[i:i + 2]
        missing = pair[x].iloc[1] - pair[x].iloc[0] > step
        pairs.append(pair.assign(segment=i, missing=bool(missing)))
    return pd.concat(pairs) if pairs else df.assign(segment=0, missing=False).iloc[:0]


def week_ratios(film: pd.DataFrame) -> pd.Series:
    """Admissions of a week divided by the week before, indexed by the earlier week."""
    by_week = film.set_index("week_number")["admissions"].sort_index()
    return (by_week.reindex(by_week.index + 1).set_axis(by_week.index) / by_week).dropna()


@st.cache_data
def every_ratio(every: pd.DataFrame) -> pd.DataFrame:
    """The week-to-week ratios of all films, computed once."""
    return pd.concat([
        week_ratios(film).rename("ratio").rename_axis("week_number").reset_index()
        .assign(title=title, year=film["release"].min().year)
        for title, film in every.groupby("title")
    ])


def typical_ratios(every: pd.DataFrame, title: str) -> pd.Series:
    """The median ratio, for each week since release, of the other films released the same year as this one."""
    ratios = every_ratio(every)
    year = every.loc[every["title"] == title, "release"].min().year
    others = ratios[ratios["title"] != title]
    same_year = others[others["year"] == year]
    chosen = same_year if same_year["title"].nunique() >= MIN_FILMS else others
    return chosen.groupby("week_number")["ratio"].median()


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


def estimates(every: pd.DataFrame, names: list[str]) -> pd.DataFrame:
    """Each film's latest real total and its extrapolated total at the end of its run."""
    table = []
    for name in names:
        film = every[every["title"] == name]
        last = film.loc[film["week_number"].idxmax()]
        final = predict(film, typical_ratios(every, name), until=LAST_WEEK, floor=END_OF_RUN)["total"].iloc[-1]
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
                        scale=alt.Scale(domain=parts, range=[bar_color(), "#f2a600"])),
        order="order:Q",
        tooltip=["title:N", "part:N", alt.Tooltip("admissions:Q", title="Admissions", format=",.0f")],
    ).properties(height=alt.Step(32))


def audience_chart(source: pd.DataFrame, names: list[str], extrapolate: bool = False, height: int = 480,
                   width: int | str = "stretch") -> None:
    """Total admissions by week since release, one line per film of source."""
    start = pd.DataFrame({"title": names, "week_number": 0, "total": 0})
    race = pd.concat([start, source[source["title"].isin(names)]]).assign(millions=lambda d: d["total"] / 1e6)
    race = race[["title", "week_number", "total", "millions"]]
    lines = pd.concat([segments(film, "week_number", 1).assign(segment=lambda d, t=title: t + d["segment"].astype(str))
                       for title, film in race.groupby("title")])
    picked = alt.selection_point(fields=["title"], bind="legend")
    encoding = dict(
        x=alt.X("week_number:Q", title="Week since release", axis=alt.Axis(tickMinStep=1)),
        y=alt.Y("millions:Q", title="Total admissions (millions)"),
        color=alt.Color("title:N", title=None, scale=alt.Scale(domain=names, scheme="tableau10" if len(names) <= 10 else "tableau20"),
                        legend=alt.Legend(orient="top", columns=3, labelLimit=300, symbolLimit=len(names))),
        opacity=alt.condition(picked, alt.value(1), alt.value(0.15)),
    )
    dash = alt.StrokeDash("missing:N", legend=None,
                          scale=alt.Scale(domain=[False, True], range=[[1, 0], [3, 5]]))
    layers = [
        alt.Chart(lines).mark_line(strokeWidth=2).encode(detail="segment:N", strokeDash=dash, **encoding),
        alt.Chart(race).mark_point(filled=True, size=40).encode(
            tooltip=["title:N", "week_number:Q", alt.Tooltip("total:Q", format=",")], **encoding
        ).add_params(picked),
    ]
    if extrapolate:
        short = [film for _, film in source[source["title"].isin(names)].groupby("title")
                 if len(film) < FEW_POINTS and film["week_number"].max() < HORIZON]
        if short:
            predicted = pd.concat([predict(film, typical_ratios(source, film["title"].iloc[0])) for film in short])
            layers += [
                alt.Chart(predicted).mark_line(strokeWidth=2, strokeDash=[10, 5]).encode(**encoding),
                # hollow points mark predictions; the first row of each film is real data
                alt.Chart(predicted[predicted.duplicated("title")]).mark_point(filled=False, size=50).encode(
                    tooltip=["title:N", "week_number:Q",
                             alt.Tooltip("total:Q", title="Predicted total", format=",.0f")],
                    **encoding),
            ]
        else:
            st.info(f"None of these films has fewer than {FEW_POINTS} weeks of data before week {HORIZON}.")
    st.altair_chart(alt.layer(*layers).properties(height=height), width=width)


def comparison(every: pd.DataFrame, default: list[str], key: str) -> None:
    """Compare up to 10 films of any year, starting with the default ones."""
    st.subheader("Compare films")
    chosen = st.multiselect("Films of any year (up to 10)", ranked_titles(every), default=default[:10],
                            max_selections=10, placeholder="Type a film title", key=f"{key}-compare")
    extrapolate = st.toggle("Show predictions for films with little data", key=f"{key}-predict")
    if extrapolate:
        st.caption(f"Long dashes and hollow points are estimates up to week {HORIZON}, for films with fewer than "
                   f"{FEW_POINTS} weeks of data. They assume weekly admissions keep falling at a rate based on the "
                   "film's own weeks and on other films released the same year. Holidays and word of mouth can change "
                   "that a lot.")
    if not chosen:
        st.info("Choose at least one film.")
        return
    chart_side, table_side = st.columns([1, 1])
    with chart_side:
        audience_chart(every, chosen, extrapolate)
    with table_side:
        table = estimates(every, chosen)
        urls = every.drop_duplicates("title").set_index("title").loc[chosen, "url"]
        try:
            with st.spinner("Reading ratings on AlloCiné…"):
                found = ratings(urls.tolist())
        except requests.RequestException as error:
            st.warning(f"Ratings could not be read: {error}")
            found = {}
        # None becomes an empty cell, for a film without a rating
        marks = {name: pd.to_numeric([found.get(url, {}).get(name) for url in urls]) for name in ("critics", "viewers")}
        st.dataframe(
            table.assign(**marks),
            hide_index=True,
            width="stretch",
            column_config={
                "title": "Film",
                "critics": st.column_config.NumberColumn("Critics /5", format="%.1f"),
                "viewers": st.column_config.NumberColumn("Viewers /5", format="%.1f"),
                "total": st.column_config.NumberColumn("So far", format="compact"),
                "as_of": st.column_config.DateColumn("Week of", format="D MMM YYYY"),
                "final": st.column_config.NumberColumn("Est. final", format="compact"),
                "change": st.column_config.NumberColumn("W1→W2", format="%+.0f%%"),
            },
        )
        st.caption("So far: admissions in the latest AlloCiné chart listing the film, for the week shown. "
                   "Est. final: an extrapolation to the end of its run in cinemas, not a real figure. "
                   "W1→W2: change in weekly admissions from week 1 to week 2, empty if either week is missing. "
                   "Critics and viewers: average ratings on the film's AlloCiné page.")
        st.altair_chart(estimate_bars(table), width="stretch")


def landing(every: pd.DataFrame, name: str) -> None:
    """How one film's estimated end-of-run total changed as its weeks came in."""
    st.subheader("How the estimated landing changed week by week")
    film = every[every["title"] == name].sort_values("week_number")
    typical = typical_ratios(every, name)  # without the film, so its later weeks do not leak into early estimates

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
        st.metric(f"Real total, week of {real['week']:%d %B %Y}", short(real['total']))
        st.dataframe(
            pd.DataFrame(landings),
            hide_index=True,
            width="stretch",
            column_config={
                "basis": "Based on",
                "final": st.column_config.NumberColumn("Estimated landing", format="compact"),
                "gap": st.column_config.NumberColumn("Against real total", format="%+.0f%%"),
            },
        )
    st.caption("Grey is the real total. Each dashed line is what the estimate would have been with only the charted "
               "weeks up to then; its end is the landing. Click an entry in the legend to highlight it.")


# metric: (what the axis says, number format)
METRICS = {
    "Admissions": ("Admissions", ",.3s"),
    "Week 1 admissions": ("Week 1 admissions", ",.3s"),
    "First week share": ("Week 1 admissions as a share of the total", ".0%"),
    "Weeks in top 10": ("Weeks in the top 10", "d"),
    "Critics rating": ("Critics rating (out of 5)", ".1f"),
    "Viewers rating": ("Viewers rating (out of 5)", ".1f"),
    "Week 1 to 2 drop": ("Week 2 admissions against week 1", "+.0%"),
}
HIGHLIGHT = "#e0a800"


def catalogue(every: pd.DataFrame) -> pd.DataFrame:
    """One line per film, indexed by title: total admissions, release year, details and ratings."""
    films = every.sort_values("total").drop_duplicates("title", keep="last").set_index("title")
    saved = saved_films()
    details = [saved.get(url, {}) for url in films["url"]]
    weekly = every.pivot_table(index="title", columns="week_number", values="admissions").reindex(columns=[1, 2])
    return films.assign(
        # empty when the week needed is missing; week 1 includes any preview
        **{"Week 1 admissions": weekly[1], "First week share": (weekly[1] / films["total"]).where(films["weeks_in_top"] > SHARE_WEEKS),
           "Weeks in top 10": films["weeks_in_top"],
           "Week 1 to 2 drop": weekly[2] / weekly[1] - 1},
        year=every.groupby("title")["release"].min().dt.year,
        **{name: [film.get(name) or [] for film in details] for name in ("genres", "directors")},
        **{label: pd.to_numeric(pd.Series([film.get(key) for film in details], index=films.index, dtype=object))
           for label, key in (("Critics rating", "critics"), ("Viewers rating", "viewers"))},
        Admissions=films["total"],
    )


def rating_lines(titles: list[str], critics: list, viewers: list) -> alt.Chart:
    """Critics' and viewers' ratings as two lines down a ranking, to sit beside its bars, one row per title.

    A title without either rating (such as a "skipped" line) keeps its row, and breaks the lines if it is one.
    """
    rows = pd.DataFrame({"title": titles, "Critics": critics, "Viewers": viewers})
    rows["rank"] = range(len(rows))
    rows["part"] = rows["title"].str.startswith("⋮").cumsum()  # the lines do not cross skipped films
    marks = rows.melt(["title", "rank", "part"], ["Critics", "Viewers"], "who", "rating").dropna()
    return alt.Chart(marks).mark_line(strokeWidth=2, point=alt.OverlayMarkDef(size=60)).encode(
        y=alt.Y("title:N", scale=alt.Scale(domain=titles), axis=None),
        x=alt.X("rating:Q", title="Rating (out of 5)", scale=alt.Scale(domain=[0, 5])),
        order="rank:Q",  # join the points down the ranking
        detail="part:N",
        color=alt.Color("who:N", title=None, legend=alt.Legend(orient="top"),
                        scale=alt.Scale(domain=["Critics", "Viewers"], range=["#b279a2", "#54a24b"])),
        tooltip=["title:N", alt.Tooltip("who:N", title="Rating by"),
                 alt.Tooltip("rating:Q", title="Out of 5", format=".1f")],
    ).properties(height=alt.Step(32), width=200)


RATINGS = "Ratings"
EXTRAS = (RATINGS, "Week 1 admissions", "First week share", "Weeks in top 10")  # what can be shown beside a ranking


def extra_choices(key: str) -> list[str]:
    """The tick boxes for what to show beside a ranking; only the ratings are ticked at first."""
    with st.container(horizontal=True, gap="medium"):
        return [name for name in EXTRAS
                if st.checkbox(name, value=name == RATINGS, key=f"{key}-beside-{name}",
                               help=SHARE_HELP if name == "First week share" else None)]


def beside(figure: alt.Chart, films: pd.DataFrame, titles: list[str], chosen: list[str], metric: str,
           height: int | alt.Step) -> None:
    """Draw a ranking with the chosen figures beside it, row for row. films is indexed by title."""
    rows = films.reindex(titles)
    panels = [figure]
    for name in chosen:
        if name == metric:  # already the ranking itself
            continue
        if name == RATINGS:
            notes = rating_lines(titles, rows["Critics rating"].tolist(), rows["Viewers rating"].tolist())
            panels.append(notes.properties(height=height, width=170))
            continue
        label, number_format = METRICS[name]
        values = pd.DataFrame({"title": titles, "value": rows[name].tolist()})
        base = alt.Chart(values).encode(
            y=alt.Y("title:N", scale=alt.Scale(domain=titles), axis=None),
            # room after the longest bar for its figure
            x=alt.X("value:Q", title=name, axis=alt.Axis(format=number_format, tickCount=3),
                    scale=alt.Scale(domain=[0, float(values["value"].max() or 1) * 1.35]
                                    if values["value"].notna().any() else [0, 1])),
            tooltip=["title:N", alt.Tooltip("value:Q", title=name, format=number_format)],
        )
        panels.append(alt.layer(
            base.mark_bar(size=16, cornerRadiusEnd=3, color="#8892b0"),
            base.mark_text(align="left", dx=4, color="#9c9c9c").encode(text=alt.Text("value:Q", format=number_format)),
        ).properties(height=height, width=130))
    st.altair_chart(alt.hconcat(*panels, spacing=20).resolve_scale(color="independent", x="independent",
                                                                  y="independent"), width="content")


def ranked_bars(table: pd.DataFrame, metric: str, highlight: str, films: pd.DataFrame, chosen: list[str]) -> None:
    """One bar per row of table (title, value), in its order, the highlighted film in gold, with the chosen figures beside."""
    label, number_format = METRICS[metric]
    is_mine = f"datum.value == {json.dumps(highlight)}"
    base = alt.Chart(table).encode(
        y=alt.Y("title:N", title=None, scale=alt.Scale(domain=table["title"].tolist()), axis=alt.Axis(
            labelLimit=320,
            labelColor={"condition": {"test": is_mine, "value": HIGHLIGHT}, "value": "#9c9c9c"},
            labelFontWeight={"condition": {"test": is_mine, "value": "bold"}, "value": "normal"})),
        x=alt.X("value:Q", title=label, axis=alt.Axis(format=number_format)),
        tooltip=["title:N", alt.Tooltip("value:Q", title=metric, format=number_format)],
    )
    bars = base.mark_bar(size=20, cornerRadiusEnd=4).encode(
        color=alt.condition(alt.datum.title == highlight, alt.value(HIGHLIGHT), alt.value(bar_color())))
    # the figure goes past the end of its bar: on the left for a negative one
    labels = [
        base.transform_filter(condition).mark_text(align=align, dx=dx, color="#9c9c9c")
        .encode(text=alt.Text("value:Q", format=number_format))
        for condition, align, dx in [("datum.value >= 0", "left", 6), ("datum.value < 0", "right", -6)]
    ]
    figure = alt.layer(bars, *labels).properties(height=alt.Step(32), width=400)
    beside(figure, films, table["title"].tolist(), chosen, metric, alt.Step(32))


def ranking(every: pd.DataFrame, default: list[str], highlight: str, key: str) -> None:
    """Rank chosen films on one metric, the film being looked at in gold."""
    st.subheader("Compare on one figure")
    names = st.multiselect("Films to rank (up to 15)", ranked_titles(every), default=default[:15], max_selections=15,
                           placeholder="Type a film title", key=f"{key}-ranked")
    metric = st.radio("Metric", list(METRICS), horizontal=True, key=f"{key}-metric", help=f"First week share: {SHARE_HELP}")
    extras = extra_choices(key)
    if not names:
        st.info("Choose at least one film.")
        return
    films = catalogue(every)
    table = films.loc[names, metric].rename("value").rename_axis("title").reset_index().dropna()
    if len(table) < len(names):
        st.caption(f"{len(names) - len(table)} film(s) without this figure are left out.")
    if metric == "Week 1 to 2 drop":
        st.caption("The best hold comes first. Only films in the charts in both their week 1 and week 2 have this figure.")
    if not table.empty:
        ranked_bars(table.sort_values("value", ascending=False), metric, highlight, films, extras)


def sample(ranked: pd.DataFrame, name: str, around: int) -> pd.DataFrame:
    """The top 3, the bottom 3 and the neighbours of the film, with a line saying how many are skipped in between."""
    count = len(ranked)
    keep = set(range(min(3, count))) | set(range(max(count - 3, 0), count))
    for position in ranked.index[ranked["title"] == name]:
        keep |= set(range(max(position - around // 2, 0), min(position + around // 2 + 1, count)))
    parts, previous, gaps = [], -1, 0
    for position in sorted(keep):
        skipped = position - previous - 1
        if skipped == 1:  # a line saying so would take as much room as the film
            parts.append(ranked.iloc[[position - 1]])
        elif skipped:
            gaps += 1
            # the zero-width spaces keep two lines with the same count apart
            text = f"⋮ {skipped} films skipped ⋮" + "\u200b" * gaps
            parts.append(pd.DataFrame({"title": [text], "value": [float("nan")]}))
        parts.append(ranked.iloc[[position]])
        previous = position
    return pd.concat(parts, ignore_index=True)


def similar_ranking(every: pd.DataFrame, name: str) -> None:
    """Rank a film among those that share its genres, year, director or distributor, as chosen."""
    st.subheader("Compare with similar movies")
    films = catalogue(every)
    me = films.loc[name]
    keep = pd.Series(True, index=films.index)

    left, right, _ = st.columns([2, 2, 3])
    if left.checkbox("Same genres (must have all of these)", value=bool(me["genres"]), disabled=not me["genres"]):
        wanted = right.multiselect("Genres", me["genres"], default=me["genres"][:1], label_visibility="collapsed")
        keep &= films["genres"].map(lambda genres: set(wanted) <= set(genres))
    left, right, _ = st.columns([2, 2, 3])
    if left.checkbox(f"Same year ({me['year']})"):
        keep &= films["year"] == me["year"]
    else:
        window = right.slider("Release year ± (years)", 0, 10, 2)
        keep &= (films["year"] - me["year"]).abs() <= window
    if st.checkbox("Same director", disabled=not me["directors"]):
        keep &= films["directors"].map(lambda people: bool(set(people) & set(me["directors"])))
    if st.checkbox(f"Same distributor ({me['distributor']})", disabled=not me["distributor"]):
        keep &= films["distributor"] == me["distributor"]

    shown = st.radio("Movies shown", ["Sample around this movie", "Cut top-N", "All"], horizontal=True,
                     help="Sample: the top and bottom of the ranking plus the neighbours of this film, skipping the middle.")
    if shown == "Cut top-N":
        top = st.slider("Top N", 3, 100, 15, width=300)
    elif shown != "All":
        around = st.slider("Movies around this one", 2, 20, 6, step=2, width=300,
                           help="Total number of neighbours shown: half above, half below.")
    metric = st.radio("Metric", list(METRICS), horizontal=True, help=f"First week share: {SHARE_HELP}")
    extras = extra_choices("similar")

    keep[name] = True  # the film itself is always shown
    table = films.loc[keep, metric].dropna().sort_values(ascending=False).rename("value").rename_axis("title").reset_index()
    mine = table.index[table["title"] == name]
    rank = f"{name} ranks #{mine[0] + 1} of {len(table)} on {metric.lower()}. " if len(mine) else ""
    st.caption(f"{rank}{keep.sum() - 1} other film(s) match the filters.")
    if not len(mine):
        st.caption(f"{name} has no {metric.lower()}.")
    if metric == "Week 1 to 2 drop":
        st.caption("The best hold comes first. Only films in the charts in both their week 1 and week 2 have this figure.")
    if table.empty:
        return
    if shown == "Cut top-N":
        table = pd.concat([table.head(top), table[table["title"] == name]]).drop_duplicates("title")
    elif shown != "All":
        table = sample(table, name, around)
    ranked_bars(table, metric, name, films, extras)
