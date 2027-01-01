"""Correct the week numbers of the collected charts, using each film's release date.

AlloCiné's charts sometimes give a wrong week number. This reads the raw file written by
collect.py, looks up each film's release date on its AlloCiné page, recomputes the week
numbers and saves the result to a second file. The raw file is left as it is.
"""

import json
import time
from datetime import date, timedelta

from tqdm import tqdm

from collect import OUTPUT as RAW_FILE, PAUSE
from films import read_film, saved_films

OUTPUT = RAW_FILE.with_name("french_box_office_clean.json")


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
    saved = saved_films()
    films = [film for week in data["weeks"] for film in week["films"]]
    # the charts are oldest first: look up the films of the most recent ones first
    missing = [url for url in dict.fromkeys(film["url"] for film in reversed(films)) if url not in saved]
    for done, path in enumerate(tqdm(missing, desc="Film pages", unit="film"), start=1):
        read_film(path, saved)  # saved at once, to keep progress
        if on_progress:
            on_progress(done, len(missing))
        time.sleep(PAUSE)

    corrected = set()
    for week in data["weeks"]:
        for film in week["films"]:
            film["release"] = saved[film["url"]]["release"]
            film["reported_week_number"] = film["week_number"]
            film["week_number"] = week_number(week["week"], film["release"], film["week_number"])
            if film["week_number"] != film["reported_week_number"]:
                corrected.add(film["url"])
    data["corrected_films"] = len(corrected)
    OUTPUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
