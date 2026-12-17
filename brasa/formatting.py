"""
formatting.py - how numbers, dates and names are WRITTEN for the group:
Spanish month names, a decimal comma, "14 de marzo".

WHY THIS MODULE EXISTS (Dec 2026 architecture review)
Before it, seven month-name tables lived in three files (app.py had
four on its own: "Enero", "ene", "Ene", ...), and two functions called
fmt_num() wrote numbers in two different ways. Each new page copied
the nearest table, so a typo fixed in one would have stayed in the
others. Now there is one list of months and one place per number
style. Pages that need a capital letter call .capitalize() on the name.

No Flask and no database: plain functions, tested directly by the
smoke test. app.py exposes the ones templates need as filters
(`|points`, `|day_month`, `|month_year`, `|initials`).

TWO NUMBER STYLES, ON PURPOSE (both with a decimal COMMA, as in Chile):
  number(1234.5, 1)  -> "1.234,5"   fixed decimals, thousands grouped.
                                    The Wrapped: its canvas image must
                                    print exactly what the page shows,
                                    and browsers disagree on Spanish
                                    thousands grouping. wrapped.html has
                                    a JavaScript twin for the count-up.
  compact(4.0)       -> "4"         at most 1 decimal, no ",0".
  compact(3.26)      -> "3,3"       The Calculadora's quantities.
  points(1.26)       -> "1,3"       always 1 decimal: the profile's points.
"""

# Lowercase, as Spanish writes them mid-sentence ("14 de marzo"). A
# title or a chart label capitalises: month_name(3).capitalize().
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
MONTHS_SHORT = ["ene", "feb", "mar", "abr", "may", "jun", "jul",
                "ago", "sep", "oct", "nov", "dic"]


def month_name(month, short=False):
    """3 -> "marzo" ("mar" with short=True). `month` is 1..12."""
    return (MONTHS_SHORT if short else MONTHS)[month - 1]


def month_year(d, short=False):
    """date -> "marzo 2025" ("mar 2025" with short=True)."""
    return f"{month_name(d.month, short)} {d.year}"


def day_month(d):
    """date -> "14 de marzo"."""
    return f"{d.day} de {month_name(d.month)}"


def short_day(d):
    """date -> "3 mar"."""
    return f"{d.day} {month_name(d.month, short=True)}"


def number(value, decimals=0):
    """1234.5 -> "1.234,5" (decimals=1); 42 -> "42". Thousands with a
    point, decimals with a comma. Python's format writes the reverse
    ("1,234.5"), so the two marks are swapped through a placeholder."""
    text = f"{float(value or 0):,.{decimals}f}"
    return text.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def compact(value):
    """At most 1 decimal and no ",0": 3.5 -> "3,5", 4.0 -> "4". How
    people say a quantity out loud ("2,5 kg", "4 L")."""
    rounded = round(value, 1)
    if rounded == int(rounded):
        return str(int(rounded))
    return f"{rounded:.1f}".replace(".", ",")


def points(value):
    """1.26 -> "1,3". One decimal and a decimal comma (issue #34). One
    decimal is enough: at ~0.45 points an asado, two would be noise,
    and none would hide a single asado's progress."""
    return f"{(value or 0):.1f}".replace(".", ",")


def initials(name):
    """ "Don Nicola" -> "DN", "Checo" -> "C". For the round avatars."""
    words = [w for w in (name or "").split() if w]
    return "".join(w[0] for w in words[:2]).upper() or "?"
