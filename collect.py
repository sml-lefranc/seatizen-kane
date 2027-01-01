"""Read AlloCiné's weekly French box office charts for 2026.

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

YEAR = 2026
PAUSE = 2  # seconds between requests, to be gentle with the site
URL = "https://www.allocine.fr/boxoffice/france/sem-{}/"
OUTPUT = Path(__file__).parent / "data" / f"french_box_office_{YEAR}.json"


def get(url: str) -> requests.Response:
    """Request a page, waiting and trying again when the site says there were too many requests."""
    for attempt in range(3):
        response = requests.get(url, headers={"User-Agent": "box-office-dashboard/1.0"}, timeout=30)
        if response.status_code != 429 or attempt == 2:
            return response
        wait = response.headers.get("Retry-After", "")
        time.sleep(min(int(wait) if wait.isdigit() else 60, 300))


def year_weeks() -> list[date]:
    """The Wednesdays (start of a French cinema week) of YEAR, up to today."""
    start = date(YEAR, 1, 1)
    start += timedelta(days=(2 - start.weekday()) % 7)
    end = min(date.today(), date(YEAR, 12, 31))
    return [start + timedelta(weeks=i) for i in range((end - start).days // 7 + 1)]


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


def collect(on_progress=None) -> None:
    """Read the charts and save them. on_progress(done, total) is called after each week."""
    wanted = year_weeks()
    weeks, pages = [], []
    for done, week in enumerate(tqdm(wanted, desc="AlloCiné charts", unit="week"), start=1):
        films = read_chart(week)
        used = False
        # an unpublished week can show the latest chart again
        if films and (not weeks or films != weeks[-1]["films"]):
            weeks.append({"week": week.isoformat(), "films": films})
            used = True
        pages.append({"url": URL.format(week.isoformat()), "week": week.isoformat(),
                      "films": len(films), "used": used})
        if on_progress:
            on_progress(done, len(wanted))
        time.sleep(PAUSE)

    if not weeks:
        raise RuntimeError("No weekly chart could be read; the page layout may have changed.")
    OUTPUT.parent.mkdir(exist_ok=True)
    OUTPUT.write_text(
        json.dumps({"collected_on": date.today().isoformat(), "weeks": weeks, "pages": pages},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
