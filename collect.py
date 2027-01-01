"""Read AlloCiné's weekly French box office charts since 2018, the most recent first.

Called by the dashboard in streamlit_app.py.
"""

import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

import requests
from bs4 import BeautifulSoup
from tqdm import tqdm

FIRST_DAY = date(2018, 1, 1)  # the charts are collected from here to today
# COVID-19: first and last day all French cinemas were closed
CLOSURES = [(date(2020, 3, 14), date(2020, 6, 20)), (date(2020, 10, 30), date(2021, 5, 18))]
PAUSE = 1.5  # seconds between requests, to be gentle with the site
URL = "https://www.allocine.fr/boxoffice/france/sem-{}/"
OUTPUT = Path(__file__).parent / "data" / "french_box_office.json"


def get(url: str) -> requests.Response:
    """Request a page, waiting and trying again when the site says there were too many requests."""
    for attempt in range(3):
        response = requests.get(url, headers={"User-Agent": "box-office-dashboard/1.0"}, timeout=30)
        if response.status_code != 429 or attempt == 2:
            return response
        wait = response.headers.get("Retry-After", "")
        time.sleep(min(int(wait) if wait.isdigit() else 60, 300))


def chart_weeks() -> list[date]:
    """The Wednesdays (start of a French cinema week) from FIRST_DAY up to today, oldest first."""
    start = FIRST_DAY + timedelta(days=(2 - FIRST_DAY.weekday()) % 7)
    return [start + timedelta(weeks=i) for i in range((date.today() - start).days // 7 + 1)]


def closed(week: date) -> bool:
    """Whether cinemas were closed during the whole cinema week starting on this Wednesday."""
    return any(first <= week and week + timedelta(days=6) <= last for first, last in CLOSURES)


def number(text: str) -> int:
    return int(re.sub(r"\D", "", text))


def read_chart(week: date) -> list[dict]:
    response = get(URL.format(week.isoformat()))
    if response.status_code == 404:  # week not published yet
        return []
    response.raise_for_status()

    films = []
    for row in BeautifulSoup(response.content, "html.parser").find_all("tr"):
        # read by element: the trailer link's label varies, so counting texts would skip films
        link = row.select_one("a.meta-title-link")
        numbers = [cell.get_text(strip=True) for cell in row.select("td.entries")]
        if not link or len(numbers) != 3:  # the heading row
            continue
        admissions, total, week_number = numbers
        distributor = row.select_one(".meta-body")
        image = row.find("img", class_="thumbnail-img")
        poster = image and (image.get("data-src") or image.get("src"))
        films.append({
            "title": link.get_text(strip=True),
            "url": link["href"],
            "poster": poster if poster and poster.startswith("https://") else None,
            "distributor": distributor.get_text(strip=True) if distributor else "",
            "admissions": number(admissions), "total": number(total),
            "week_number": number(week_number),
        })
    return films


def saved_charts() -> tuple[dict, dict]:
    """The weeks already saved with their films, and the page records, both by week."""
    if not OUTPUT.exists():
        return {}, {}
    data = json.loads(OUTPUT.read_text(encoding="utf-8"))
    # weeks saved without film links cannot be cleaned, so they are read again
    weeks = {week["week"]: week["films"] for week in data["weeks"]
             if week["films"] and all("url" in film for film in week["films"])}
    return weeks, {page["week"]: page for page in data.get("pages", [])}


def save(charts: dict, pages: dict) -> int:
    """Write the charts and page records, oldest first. Returns the number of weeks kept."""
    weeks = []
    for day in sorted(charts):
        # an unpublished week can show the latest chart again
        used = not weeks or charts[day] != weeks[-1]["films"]
        if used:
            weeks.append({"week": day, "films": charts[day]})
        pages[day] = {"url": URL.format(day), "week": day, "films": len(charts[day]), "used": used}
    OUTPUT.parent.mkdir(exist_ok=True)
    partial = OUTPUT.with_suffix(".tmp")  # replaced in one step, so that stopping cannot cut the file
    partial.write_text(
        json.dumps({"collected_on": date.today().isoformat(), "weeks": weeks,
                    "pages": [pages[day] for day in sorted(pages)]}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    partial.replace(OUTPUT)
    return len(weeks)


def collect(on_progress=None) -> None:
    """Read the charts of the weeks that have no films saved yet, the most recent first.

    The file is saved after each week, so a stopped run carries on where it was.
    on_progress(done, total) is called after each week read.
    """
    charts, pages = saved_charts()
    missing = [week for week in reversed(chart_weeks())
               if week.isoformat() not in charts and not closed(week)]
    for done, week in enumerate(tqdm(missing, desc="AlloCiné charts", unit="week"), start=1):
        day = week.isoformat()
        films = read_chart(week)
        pages[day] = {"url": URL.format(day), "week": day, "films": len(films), "used": False}
        if films:
            charts[day] = films
            save(charts, pages)
        if on_progress:
            on_progress(done, len(missing))
        time.sleep(PAUSE)

    if not charts or not save(charts, pages):
        raise RuntimeError("No weekly chart could be read; the page layout may have changed.")
