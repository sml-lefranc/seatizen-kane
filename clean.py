"""Correct the week numbers of the collected charts, using each film's release date.

AlloCiné's charts sometimes give a wrong week number. This reads the raw file written by
collect.py, looks up each film's release date on its AlloCiné page, recomputes the week
numbers and saves the result to a second file. The raw file is left as it is.
"""

import json
import re
import time
from datetime import date, timedelta

from bs4 import BeautifulSoup
from tqdm import tqdm

from collect import OUTPUT as RAW_FILE, PAUSE, YEAR, get

OUTPUT = RAW_FILE.with_name(f"french_box_office_{YEAR}_clean.json")
RELEASES = RAW_FILE.with_name("release_dates.json")  # looked up once per film
MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()


def release_date(path: str) -> str | None:
    """The release date shown on a film's page, as YYYY-MM-DD."""
    response = get("https://www.allocine.fr" + path)
    if response.status_code == 404:
        return None
    response.raise_for_status()
    info = BeautifulSoup(response.content, "html.parser").select_one(".meta-body-info")
    text = " ".join(info.stripped_strings) if info else ""
    found = re.search(rf"(\d{{1,2}})(?:er)? ({'|'.join(MONTHS)}) (\d{{4}})", text)
    if not found:
        return None
    day, month, year = found.groups()
    return date(int(year), MONTHS.index(month) + 1, int(day)).isoformat()


def week_number(chart_week: str, released: str | None, reported: int) -> int:
    """Weeks from the release week (cinema weeks start on Wednesday) to the chart week.

    The reported number is kept when the date is unknown, later than the chart week
    (previews) or more than a year before it (a re-release of an old film).
    """
    if not released:
        return reported
    release = date.fromisoformat(released)
    release -= timedelta(days=(release.weekday() - 2) % 7)
    number = (date.fromisoformat(chart_week) - release).days // 7 + 1
    return number if 1 <= number <= 52 else reported


def clean(on_progress=None) -> None:
    """Write the corrected file. on_progress(done, total) is called after each film looked up."""
    data = json.loads(RAW_FILE.read_text(encoding="utf-8"))
    releases = json.loads(RELEASES.read_text(encoding="utf-8")) if RELEASES.exists() else {}
    films = [film for week in data["weeks"] for film in week["films"]]
    missing = sorted({film["url"] for film in films} - releases.keys())
    for done, path in enumerate(tqdm(missing, desc="Release dates", unit="film"), start=1):
        releases[path] = release_date(path)
        RELEASES.write_text(json.dumps(releases, indent=2), encoding="utf-8")  # keep progress
        if on_progress:
            on_progress(done, len(missing))
        time.sleep(PAUSE)

    corrected = set()
    for week in data["weeks"]:
        for film in week["films"]:
            film["release"] = releases[film["url"]]
            film["reported_week_number"] = film["week_number"]
            film["week_number"] = week_number(week["week"], film["release"], film["week_number"])
            if film["week_number"] != film["reported_week_number"]:
                corrected.add(film["url"])
    data["corrected_films"] = len(corrected)
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
