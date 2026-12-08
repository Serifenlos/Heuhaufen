"""Artikelmerkmale, die die Plattform in einer Kategorie nicht filtert, prüft Heuhaufen selbst.

eBay kennt Merkmale je Kategorie. In einer Oberkategorie wie „Herrenmode“ gibt es „Marke“, aber keine
„Größe“: Die gibt es erst eine Ebene tiefer, in „Pullover & Strick“, „Shirts & Hemden“ usw., weil Hemden,
Jeans und Socken ganz verschiedene Größen haben. Einen Filter auf ein Merkmal, das die Kategorie nicht kennt,
übergeht eBay stillschweigend (ohne Warnung) und liefert alle Größen.

* Ob die Plattform ein Merkmal in einer Kategorie anwendet, stellt sie selbst fest (bei eBay: Trefferzahl
  mit und ohne Filter vergleichen). Das Ergebnis gilt für alle Konten und wird CHECK_EVERY lang gemerkt
  (Tabelle aspect_support).
* Angebote aus so einer Suche prüft Heuhaufen selbst: Die Merkmale eines Angebots holt es einmal (bei eBay
  getItem, eine Abfrage) und merkt sie sich KEEP_FOR lang (Tabelle item_aspects), auch für andere Gesuche.
* Hat das Angebot das Merkmal, zählt nur sein Wert. Fehlt es, zählt der Titel: „Größe M“, „Gr. M“,
  „Size M“, Groß-/Kleinschreibung egal. Sonst fällt das Angebot weg.
"""
from __future__ import annotations

import json
import re
import time

from . import db

CHECK_EVERY = 7 * 86400     # so lange gilt, ob ein Merkmal in einer Kategorie wirkt
KEEP_FOR = 30 * 86400       # so lange gelten die Merkmale eines Angebots, danach einmal neu holen

# Andere Schreibweisen für Größe im Titel (nach casefold: „Größe“ → „grösse“)
SIZE_WORDS = ("grösse", "groesse", "gröse", "gr", "size")


def _key(text: str | None) -> str:
    """Zum Vergleichen: Groß-/Kleinschreibung egal (ß wie ss), Leerraum einfach."""
    return " ".join((text or "").casefold().split())


# ---------------------------------------------------------------- Wirkt ein Merkmal in einer Kategorie?

def support(platform: str, category: str, name: str, now: float | None = None) -> bool | None:
    """True: Die Plattform filtert das Merkmal in der Kategorie. False: Sie übergeht es. None: noch nicht
    geprüft oder zu lange her."""
    row = db.q1("SELECT applies, checked_at FROM aspect_support WHERE platform = ? AND category = ? AND name = ?",
                (platform, category, _key(name)))
    if not row or (now or time.time()) - row["checked_at"] >= CHECK_EVERY:
        return None
    return bool(row["applies"])


def remember_support(platform: str, category: str, name: str, applies: bool, now: float | None = None) -> None:
    db.ex("INSERT INTO aspect_support(platform, category, name, applies, checked_at) VALUES (?, ?, ?, ?, ?) "
          "ON CONFLICT(platform, category, name) DO UPDATE SET applies = excluded.applies, "
          "checked_at = excluded.checked_at",
          (platform, category, _key(name), int(applies), now or time.time()))


# ---------------------------------------------------------------- Merkmale eines Angebots

def known(item_id: str, now: float | None = None) -> list[tuple[str, str]] | None:
    """Gemerkte Merkmale eines Angebots als [(Name, Wert), …], None: noch nicht geholt (oder zu alt)."""
    row = db.q1("SELECT aspects, fetched_at FROM item_aspects WHERE item_id = ?", (item_id,))
    if not row or (now or time.time()) - row["fetched_at"] >= KEEP_FOR:
        return None
    try:
        return [(str(n), str(v)) for n, v in json.loads(row["aspects"] or "[]")]
    except (ValueError, TypeError):
        return None


def store(item_id: str, aspects: list[tuple[str, str]], now: float | None = None) -> None:
    clean = [[str(n).strip(), str(v).strip()] for n, v in aspects if str(n or "").strip() and str(v or "").strip()]
    db.ex("INSERT INTO item_aspects(item_id, aspects, fetched_at) VALUES (?, ?, ?) "
          "ON CONFLICT(item_id) DO UPDATE SET aspects = excluded.aspects, fetched_at = excluded.fetched_at",
          (item_id, json.dumps(clean, ensure_ascii=False), now or time.time()))


def prune(now: float | None = None) -> None:
    now = now or time.time()
    db.ex("DELETE FROM item_aspects WHERE fetched_at < ?", (now - KEEP_FOR,))
    db.ex("DELETE FROM aspect_support WHERE checked_at < ?", (now - CHECK_EVERY,))


# ---------------------------------------------------------------- Passt ein Angebot?

def _word(value: str) -> str:
    """Wert als eigenes Wort: „m“ passt auf „M/L“ oder „M (48)“, aber nicht auf „MM“; „xl“ nicht auf „2XL“."""
    return r"(?<!\w)" + re.escape(_key(value)) + r"(?!\w)"


def _labels(name: str) -> list[str]:
    """Wörter, nach denen der Wert im Titel stehen darf: der Name des Merkmals, bei Größen auch Gr. und Size."""
    n = _key(name)
    labels = [n]
    if "grösse" in n or "groesse" in n or n.endswith("size"):
        labels += [w for w in SIZE_WORDS if w != n]
    return sorted(set(labels), key=len, reverse=True)


def in_title(title: str, name: str, values: list[str]) -> bool:
    """Steht im Titel „<Merkmal> <Wert>“? Etwa „Größe M“, „Gr. M“, „Gr.M“, „Size: m“ oder „Gr. S/M“."""
    text = _key(title)
    label = "|".join(re.escape(w) for w in _labels(name))
    for value in values:
        if _key(value) and re.search(r"(?<!\w)(?:" + label + r")[.:\s]+(?:\w+\s*/\s*)*" + _word(value), text):
            return True
    return False


def fits(aspects: list[tuple[str, str]], title: str, wanted: list[dict]) -> bool:
    """Passt das Angebot zu allen gewünschten Merkmalen ([{"name": "Größe", "values": ["M", "L"]}, …])?
    Hat es das Merkmal, zählt dessen Wert (ein gewünschter Wert reicht), sonst der Titel."""
    for a in wanted:
        name = _key(a["name"])
        have = [v for n, v in aspects if _key(n) == name]
        if have:
            if not any(re.search(_word(w), _key(v)) for v in have for w in a["values"] if _key(w)):
                return False
        elif not in_title(title, a["name"], a["values"]):
            return False
    return True
