"""What each film's AlloCiné page says about it: release, credits and average ratings (out of 5).

Everything is saved in data/films.json, one entry per film. "Mes amis" is left out, as it
depends on who is signed in.
"""

import json
import re
import time
from datetime import date

from bs4 import BeautifulSoup

from collect import OUTPUT as RAW_FILE, PAUSE, get

FILMS = RAW_FILE.with_name("films.json")
MAX_AGE = 7  # days before a film's ratings are read again, as viewers keep voting
MONTHS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()


def names(soup: BeautifulSoup, line: str, label: str) -> list[str]:
    """The names following a label ("De", "Par", "Avec") in the film card."""
    for item in soup.select(line):
        heading = item.select_one(".light")
        if heading and heading.get_text(strip=True) == label:
            return [name.get_text(strip=True) for name in item.select(".dark-grey-link")]
    return []


def number(text: str | None) -> float | None:
    """A rating such as "4,3"; None for "--" or nothing."""
    return float(text.replace(",", ".")) if text and re.fullmatch(r"\d(,\d)?", text) else None


def count(text: str, word: str) -> int | None:
    found = re.search(rf"(\d+) {word}", text)
    return int(found.group(1)) if found else None


def parse(html: bytes | str) -> dict:
    """The details of a film page; None or an empty list for what it does not show."""
    soup = BeautifulSoup(html, "html.parser")
    info = soup.select_one(".meta-body-info")
    text = " ".join(info.stripped_strings) if info else ""
    released = re.search(rf"(\d{{1,2}})(?:er)? ({'|'.join(MONTHS)}) (\d{{4}})", text)
    duration = re.search(r"(\d+)h(?: (\d+)min)?|(\d+)min", text)
    stars = {}
    for item in soup.select(".rating-item"):
        title, note, review = (item.select_one(part) for part in (".rating-title", ".stareval-note", ".stareval-review"))
        if title and note:
            stars[title.get_text(strip=True)] = (note.get_text(strip=True), review.get_text(" ", strip=True) if review else "")
    press, viewers = stars.get("Presse", (None, "")), stars.get("Spectateurs", (None, ""))
    return {
        "release": date(int(released[3]), MONTHS.index(released[2]) + 1, int(released[1])).isoformat() if released else None,
        "minutes": int(duration[1] or 0) * 60 + int(duration[2] or duration[3] or 0) if duration else None,
        "genres": [genre.get_text(strip=True) for genre in info.select(".dark-grey-link")] if info else [],
        "directors": names(soup, ".meta-body-direction", "De"),
        "writers": names(soup, ".meta-body-direction", "Par"),
        "actors": names(soup, ".meta-body-actor", "Avec"),
        "critics": number(press[0]),
        "critics_reviews": count(press[1], "critique"),
        "viewers": number(viewers[0]),
        "viewers_notes": count(viewers[1], "note"),
        "viewers_reviews": count(viewers[1], "critique"),
    }


def saved_films() -> dict[str, dict]:
    return json.loads(FILMS.read_text(encoding="utf-8")) if FILMS.exists() else {}


def read_film(path: str, saved: dict) -> None:
    """Read a film's page and save it with the others."""
    response = get("https://www.allocine.fr" + path)
    if response.status_code != 404:
        response.raise_for_status()
    page = response.content if response.status_code != 404 else ""
    saved[path] = {**parse(page), "read_on": date.today().isoformat()}
    FILMS.parent.mkdir(exist_ok=True)
    FILMS.write_text(json.dumps(saved, ensure_ascii=False, indent=2), encoding="utf-8")


def ratings(paths: list[str]) -> dict[str, dict]:
    """The details of these films, reading again those saved more than MAX_AGE days ago."""
    saved = saved_films()
    for path in paths:
        if path in saved and (date.today() - date.fromisoformat(saved[path]["read_on"])).days < MAX_AGE:
            continue
        read_film(path, saved)
        time.sleep(PAUSE)
    return {path: saved[path] for path in paths}
