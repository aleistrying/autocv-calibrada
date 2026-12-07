"""Dates for a fact, read from its evidence quote with a few plain regular expressions (no LLM).

The CV prompt does not return dates, so instead of changing it we read them from the line the fact was
quoted from, and the user can fix or add them on the Profile page. What it understands:

- ranges: "Jun 2021 - Present", "2019–2023", "03/2020 to 06/2022", "2020-03 – 2022-06";
- an open start: "since 2021", "from Mar 2020" (ongoing, no end);
- licences and permits: "expires Jun 2027", "valid until 2027", "(expired June 2025)" -> valid_until,
  and "issued 2022" or a bare year -> start (the issue date);
- education: a single year ("Example University, 2021") is the graduation year -> end.

Conventions, shared with the frontend (src/pages/profile/dates.ts):
- a year with no month is stored as 1 January of that year, and a date on 1 January is shown as the year only;
- a month with no day is stored as the 1st of that month;
- `valid_until` with no day is the LAST day of that month (or 31 December), because a licence that
  "expires June 2025" is still valid during June.
"""

from __future__ import annotations

import calendar
import re
from dataclasses import dataclass
from datetime import date

MONTHS = {m: i for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], start=1)}

# One date: "Mar 2021", "March 2021", "03/2021", "2021-03" or "2021".
TOKEN = re.compile(
    r"(?:\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+|\b(0?[1-9]|1[0-2])/)?"
    r"\b((?:19|20)\d\d)(?:-(0[1-9]|1[0-2])(?!\d))?\b",
    re.I,
)
RANGE_SEP = re.compile(r"^\s*(?:-|–|—|to|until|through)\s*$", re.I)
OPEN_END = re.compile(r"^\s*(?:-|–|—|to)\s*(?:present|current|now|today)\b", re.I)
SINCE = re.compile(r"\b(?:since|from|starting)\s*$", re.I)
EXPIRES = re.compile(r"\b(?:expires?|expired|expiry|expiring|valid (?:until|through|to)|until)\s*:?\s*(?:on\s*)?$",
                     re.I)
ISSUED = re.compile(r"\b(?:issued|obtained|earned|certified|awarded|licensed)\s*(?:in|on)?\s*:?\s*$", re.I)


@dataclass(frozen=True)
class FactDates:
    start_date: date | None = None
    end_date: date | None = None
    valid_until: date | None = None

    def __bool__(self) -> bool:
        return any((self.start_date, self.end_date, self.valid_until))


@dataclass(frozen=True)
class _Token:
    begin: int
    end: int
    year: int
    month: int | None


def _tokens(text: str) -> list[_Token]:
    out = []
    for m in TOKEN.finditer(text):
        name, num, year, iso_month = m.groups()
        month = MONTHS[name.lower()[:3]] if name else int(num) if num else int(iso_month) if iso_month else None
        out.append(_Token(m.start(), m.end(), int(year), month))
    return out


def _first_day(t: _Token) -> date:
    """Start or end of a span: the 1st of the month, or 1 January when only the year is known."""
    return date(t.year, t.month or 1, 1)


def _last_day(t: _Token) -> date:
    """Validity: the last day of the month, or 31 December when only the year is known."""
    month = t.month or 12
    return date(t.year, month, calendar.monthrange(t.year, month)[1])


def dates_from_quote(quote: str | None, kind: str) -> FactDates:
    """Best-effort dates for one fact. Returns an empty FactDates when the quote states none."""
    if not quote:
        return FactDates()
    tokens = _tokens(quote)
    if not tokens:
        return FactDates()

    # Licences and permits: an expiry word in front of a date sets valid_until; an issue word sets start.
    valid_until = start = None
    if kind in ("licence", "authorization"):
        for t in tokens:
            before = quote[max(0, t.begin - 30):t.begin]
            if EXPIRES.search(before):
                valid_until = valid_until or _last_day(t)
            elif ISSUED.search(before) or (kind == "licence" and start is None and valid_until is None):
                start = start or _first_day(t)
        return FactDates(start_date=start, valid_until=valid_until)

    # A range between two dates, or an open range ("2021 - Present").
    for i, t in enumerate(tokens):
        after = quote[t.end:]
        if OPEN_END.match(after):
            return FactDates(start_date=_first_day(t))
        if i + 1 < len(tokens) and RANGE_SEP.match(quote[t.end:tokens[i + 1].begin]):
            begin, end = _first_day(t), _first_day(tokens[i + 1])
            return FactDates(start_date=begin, end_date=end if end >= begin else None)
    # "since 2021": started then, still going.
    for t in tokens:
        if SINCE.search(quote[max(0, t.begin - 12):t.begin]):
            return FactDates(start_date=_first_day(t))
    # One year on an education line is the graduation year.
    if kind == "education":
        return FactDates(end_date=_first_day(tokens[-1]))
    return FactDates()


def fill_missing(fields: dict, kind: str) -> dict:
    """Return `fields` with start/end/valid_until filled from its evidence quote where they are empty.
    Never overwrites a date that is already set (the user's own dates always win)."""
    found = dates_from_quote(fields.get("evidence_quote"), kind)
    out = dict(fields)
    for key in ("start_date", "end_date", "valid_until"):
        if out.get(key) is None and getattr(found, key) is not None:
            out[key] = getattr(found, key)
    return out
