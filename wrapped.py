# =====================================================================
# wrapped.py - "Brasa Wrapped" (issue #39)
#
# A Spotify-Wrapped-style summary of the group's half year (in June) or
# whole year (in December), shown as a stack of full-screen cards at
# /wrapped: first the GROUP's cards (everyone sees the same), then the
# logged-in member's own.
#
# This module only CALCULATES. It takes a database connection, a date
# window and a member, and returns plain dicts and lists; app.py's
# /wrapped route renders them with templates/wrapped.html. Same split
# as asado_record.py / profiles: no Flask in here, so the smoke test can
# call every function directly with a fixed "today".
#
# THE DECISIONS (agreed with the committee in the issue, don't change
# them without asking):
#   * June = 1st semester (Jan 1 - Jun 30); December = the whole year.
#   * Each Wrapped can be seen for 30 days, opening 7 days BEFORE its
#     period ends (23 Jun - 22 Jul; 24 Dec - 22 Jan). Dates are
#     CALCULATED (see current_window()), never written down per year.
#   * Calculated LIVE on every visit. No new table, no migration: the
#     points are already frozen in participations.points, so the
#     numbers are stable once the period is over.
#   * Confirmed asados only (ONLY_CONFIRMED), like every other place in
#     the app that adds things up: a planned asado never counts.
#   * Every ranking is by points (SUM(points)), like Resumen, and ties
#     are SHARED (1, 2, 2, 4) - the rule from issue #32.
#   * PRIVACY: never an address or coordinates. People screenshot these
#     cards and send them around, so a place is only shown when it's
#     one of the group's SAVED places (/ubicaciones), and then only by
#     the name the group gave it.
#   * A card with nothing to show returns None and is simply left out;
#     the progress bars and the "N de X" counter are built from the
#     list that's left, so "skip this card" lives in one place.
# =====================================================================

import collections
import hashlib
import os
from dataclasses import dataclass
from datetime import date, timedelta

import asado_record

# The same SQL text app.py uses (defined in asado_record.py so this file
# never has to import app.py - CLAUDE.md: "a new script -> never import
# app"). The queries below say "FROM asados" without an alias because
# this condition names the table.
ONLY_CONFIRMED = asado_record.ONLY_CONFIRMED

ANUAL = "anual"
SEMESTRAL = "semestral"

# A window opens this many days before its period's last day...
OPENS_DAYS_BEFORE_END = 7
# ...and stays open this many days, counting both ends.
WINDOW_DAYS = 30
# Fewer confirmed asados than this in the period, and there's no real
# story to tell: /wrapped shows one "not yet" card and the home banner
# stays hidden.
MIN_ASADOS = 3

# The Rol that means "was in charge of the fire". Same value as
# config.FIRE_ROLE in the Perfil PR (#38); when that lands on main,
# use config.FIRE_ROLE here instead of this copy.
FIRE_ROLE = "Asador"

MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
         "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
MESES_CORTOS = ["ene", "feb", "mar", "abr", "may", "jun",
                "jul", "ago", "sep", "oct", "nov", "dic"]
# For the "Terminaste segundo..." sentence. Past tenth, the sentence
# says "en el lugar 11" instead (see ordinal()).
ORDINALES = ["primero", "segundo", "tercero", "cuarto", "quinto",
             "sexto", "séptimo", "octavo", "noveno", "décimo"]

# Which brand background each card sits on. Every pairing of text and
# background on these cards comes from BRAND.md's contrast table:
# Pergamino text on Burdeo/Nogal, Nogal/Burdeo text on Pergamino, and
# Cuero only on Burdeo or Nogal. The template turns this into a class.
CARD_BACKGROUNDS = {
    "portada": "burdeo",
    "numeros": "pergamino",
    "podio": "burdeo",
    "corte": "pergamino",
    "mes": "nogal",
    "racha": "pergamino",
    "lugar": "burdeo",
    "transicion": "nogal",
    "tu_ano": "pergamino",
    "boleta": "nogal",
    "sin_parrilla": "burdeo",
    "pocos": "burdeo",
}


# ---------------------------------------------------------------------
# THE WINDOW: which Wrapped (if any) can be seen today
# ---------------------------------------------------------------------
@dataclass(frozen=True)
class Window:
    kind: str       # ANUAL or SEMESTRAL
    year: int       # the year it summarises
    start: date     # first day of the period (always Jan 1)
    end: date       # last day of the period (Jun 30 or Dec 31)
    opens: date     # first day it can be seen
    closes: date    # last day it can be seen

    @property
    def noun(self):
        """'año' or 'semestre', for every sentence on the cards."""
        return "año" if self.kind == ANUAL else "semestre"

    @property
    def label(self):
        """'2026' or '1er semestre 2026' - the name of the period."""
        return str(self.year) if self.kind == ANUAL else f"1er semestre {self.year}"

    @property
    def title(self):
        return f"Wrapped {self.label}"

    @property
    def file_slug(self):
        """For the downloaded image's name: brasa-wrapped-<this>.png."""
        return str(self.year) if self.kind == ANUAL else f"1er-semestre-{self.year}"

    def range_end(self, today):
        """The last day that counts right now. In the first 7 days of the
        window the period hasn't ended yet, so the Wrapped covers
        "1 ene - hoy" and grows on every visit; after that, the full
        period."""
        return min(self.end, today)

    def in_progress(self, today):
        return today < self.end


def _window(kind, year):
    """The window for one period, worked out from its last day, so it's
    right every year (leap years included) without a table of dates."""
    end = date(year, 12, 31) if kind == ANUAL else date(year, 6, 30)
    opens = end - timedelta(days=OPENS_DAYS_BEFORE_END)
    # WINDOW_DAYS counts both ends: opening on the 24th and closing on
    # the 22nd of next month is 30 days of Wrapped.
    closes = opens + timedelta(days=WINDOW_DAYS - 1)
    return Window(kind=kind, year=year, start=date(year, 1, 1), end=end, opens=opens, closes=closes)


def current_window(today):
    """The Wrapped that can be seen on `today`, or None. Three periods
    can be "near" any date: LAST year's annual one (its window runs into
    January), this year's semester and this year's annual one. The
    windows never overlap, so at most one matches."""
    for kind, year in ((ANUAL, today.year - 1), (SEMESTRAL, today.year), (ANUAL, today.year)):
        window = _window(kind, year)
        if window.opens <= today <= window.closes:
            return window
    return None


def next_opening(today):
    """The next day a Wrapped opens, for "El Wrapped vuelve el ..."."""
    candidates = [_window(kind, year).opens
                  for year in (today.year, today.year + 1) for kind in (SEMESTRAL, ANUAL)]
    return min(d for d in candidates if d > today)


# ---------------------------------------------------------------------
# "TODAY", and the WRAPPED_HOY preview switch
# ---------------------------------------------------------------------
def is_live_site(environ=None):
    """True on PythonAnywhere. Same test app.py already uses to switch
    the Secure cookie on (CLAUDE.md, "The session cookie's Secure flag"):
    PythonAnywhere sets PYTHONANYWHERE_DOMAIN in every web app's
    environment."""
    environ = os.environ if environ is None else environ
    return bool(environ.get("PYTHONANYWHERE_DOMAIN"))


def effective_today(environ=None):
    """(today, simulated). Normally Chile's date (asado_record.today(),
    never date.today() - the server's clock is UTC).

    WRAPPED_HOY=YYYY-MM-DD in the environment pretends today is that
    date, FOR THE WRAPPED ONLY (the rest of the app, confirming asados
    included, keeps the real date). It exists so the Wrapped can be
    looked at on a PC outside its window. It's IGNORED on the live site,
    so a stray setting there can't open the Wrapped early; and whenever
    it's in effect the page says so ("Fecha simulada"), so nobody
    mistakes a simulated Wrapped for the real one. A value that isn't a
    real date is ignored too, rather than breaking the page."""
    environ = os.environ if environ is None else environ
    raw = (environ.get("WRAPPED_HOY") or "").strip()
    if raw and not is_live_site(environ):
        try:
            return date.fromisoformat(raw), True
        except ValueError:
            pass
    return asado_record.today(), False


# ---------------------------------------------------------------------
# FORMATTING - Chilean numbers and Spanish dates
# ---------------------------------------------------------------------
# Numbers are formatted HERE (not with the browser's locale) because the
# canvas image of the Boleta must print exactly what the page shows, and
# browsers don't agree on Spanish digit grouping (some write "1234",
# some "1.234"). wrapped.html's JavaScript has a twin of this function
# for the count-up animation; both always group thousands with "." and
# use "," for decimals.
def fmt_num(value, decimals=0):
    """1234.5 -> '1.234,5' (decimals=1)."""
    text = f"{float(value or 0):,.{decimals}f}"
    return text.replace(",", "\x00").replace(".", ",").replace("\x00", ".")


def fmt_day(d):
    """date -> '14 de marzo'."""
    return f"{d.day} de {MESES[d.month - 1]}"


def fmt_short(d):
    """date -> '3 mar'."""
    return f"{d.day} {MESES_CORTOS[d.month - 1]}"


def join_names(names, limit=3):
    """['A'] -> 'A'; ['A', 'B'] -> 'A y B'; ['A', 'B', 'C'] -> 'A, B y C'.
    Ties are shown, never broken (#32), so several winners are named -
    but at most `limit` of them: past that, 'A, B, C y 7 más'. Found on
    test data where ten cuts tied at one asado each and the card's title
    became a ten-line list. The tie is still TOLD (the count says how
    many share it); it just doesn't drown the card."""
    names = list(names)
    if len(names) > limit:
        return ", ".join(names[:limit]) + f" y {len(names) - limit} más"
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " y " + names[-1]


def ordinal(rank):
    """2 -> 'segundo'. Past the list: 'en el lugar 11' reads better than
    'undécimo', which nobody says."""
    return ORDINALES[rank - 1] if 1 <= rank <= len(ORDINALES) else f"en el lugar {rank}"


def plural(n, one, many):
    return one if n == 1 else many


def range_text(window, today):
    """'1 ene – 31 dic 2026', or '1 ene – hoy' while the period is still
    running (the first 7 days of the window)."""
    if window.in_progress(today):
        return f"1 ene {window.year} – hoy"
    return f"1 ene – {fmt_short(window.end)} {window.year}"


# ---------------------------------------------------------------------
# RANKING - shared places, like sports tables
# ---------------------------------------------------------------------
def competition_ranks(points):
    """
    "Standard competition" ranking: 1, 2, 2, 4. People with the same
    points share a place, and the place after a tie is skipped. Ties are
    SHARED, never broken by name or anything else (the rule decided in
    #32); the list still has to be printed in SOME order, so the caller
    sorts tied people by name, for display only.

    Points are compared ROUNDED to 2 decimals, the precision the app
    stores them at, so float noise in a sum (33.0 vs 32.99999) can't
    split a tie that everyone can see is a tie.

    This is a COPY of competition_ranks() from the Resumen PR (#32), and
    the Perfil PR (#38) has its own ranking too. When either is on main,
    import that one here and delete this copy - two copies of "who's
    ahead" is exactly what issue #14 wants to end.
    """
    rounded = [round(p, 2) for p in points]
    return [1 + sum(1 for other in rounded if other > mine) for mine in rounded]


def ranking(participations):
    """Everyone who took part in the period, best first:
    [{user_id, name, points, asados, rank}]. points are rounded to 2
    decimals before ranking (see competition_ranks)."""
    totals = collections.defaultdict(float)
    counts = collections.Counter()
    names = {}
    for p in participations:
        totals[p["user_id"]] += p["points"] or 0
        counts[p["user_id"]] += 1
        names[p["user_id"]] = p["name"]
    entries = [{"user_id": uid, "name": names[uid], "points": round(total, 2), "asados": counts[uid]}
               for uid, total in totals.items()]
    entries.sort(key=lambda e: (-e["points"], e["name"].casefold(), e["user_id"]))
    for entry, rank in zip(entries, competition_ranks([e["points"] for e in entries])):
        entry["rank"] = rank
    return entries


def top(counter):
    """Everything tied for the highest count in a Counter, and that
    count: (['Lomo', 'Picana'], 7). ([], 0) when it's empty. The names
    come back sorted, so the result doesn't depend on query order."""
    if not counter:
        return [], 0
    best = max(counter.values())
    return sorted((k for k, v in counter.items() if v == best), key=str.casefold), best


def top_ids(counter, names):
    """Like top(), for a Counter keyed by MEMBER ID: the ids tied for the
    highest count, and that count. Sorted by display name (then id, so two
    members with the same name still come back in a fixed order). Counting
    by id matters because names aren't unique - see card_tu_ano."""
    if not counter:
        return [], 0
    best = max(counter.values())
    winners = [k for k, v in counter.items() if v == best]
    return sorted(winners, key=lambda uid: (names[uid].casefold(), uid)), best


def longest_week_streak(dates):
    """
    The longest run of CONSECUTIVE WEEKS (Monday to Sunday) that each
    hold at least one of `dates`: (length, [monday, monday, ...]).
    (0, []) when there are no dates. On a tie the EARLIER run wins: a
    record is set the first time it's reached.

    Weeks, not days: a group meets on weekends, so "days in a row" would
    almost always be 1 or 2. A week is keyed by its Monday
    (date - weekday()), so a Saturday and the following Sunday land in
    the same week and Sunday-to-Monday starts a new one.
    """
    weeks = sorted({d - timedelta(days=d.weekday()) for d in dates})
    best = []
    run = []
    for monday in weeks:
        if run and monday - run[-1] == timedelta(weeks=1):
            run.append(monday)
        else:
            run = [monday]
        if len(run) > len(best):
            best = list(run)
    return len(best), best


def authorization_code(group_slug, member_id, window):
    """The Boleta's "Cód. autorización", e.g. '2026-4821'. Pure fun, but
    STABLE: the same person sees the same code on every visit and in the
    downloaded image, which a random number wouldn't give. It's a hash of
    who + which Wrapped, so it reveals nothing and guards nothing."""
    digest = hashlib.sha256(f"{group_slug}:{member_id}:{window.kind}:{window.year}".encode()).hexdigest()
    return f"{window.year}-{int(digest, 16) % 10000:04d}"


# ---------------------------------------------------------------------
# LOADING THE PERIOD - a handful of queries, then plain Python
# ---------------------------------------------------------------------
# Everything below is counted in Python from six small queries, rather
# than one SQL query per number. A friend group's year is a few hundred
# rows at most, and Python's Counter makes rules like "ties are shared"
# or "only saved places count" readable in one line each, where SQL
# would need a window function per card.
@dataclass
class Period:
    asados: list            # rows: id, date (a date), nombre, people, total_weight, location
    participations: list    # rows: asado_id, user_id, rol, points, name
    cortes: dict            # asado_id -> set of cut names
    tipos: dict             # asado_id -> set of Tipo de Carne names
    fotos: list             # rows: asado_id, added_by
    place_names: dict       # saved address -> the place's saved NAME


def load_period(db, start, end):
    """Every confirmed asado dated start..end (inclusive), with what
    hangs off it."""
    params = (start.isoformat(), end.isoformat())
    # The one definition of "the period's asados", reused as a subquery
    # by the child-table queries so they can't disagree with it.
    in_period = f"SELECT asados.id FROM asados WHERE {ONLY_CONFIRMED} AND asados.date BETWEEN ? AND ?"

    asados = []
    for row in db.execute(
        f"""SELECT id, date, nombre, people, total_weight, location FROM asados
            WHERE {ONLY_CONFIRMED} AND asados.date BETWEEN ? AND ? ORDER BY date, id""", params
    ).fetchall():
        asado = dict(row)
        asado["date"] = date.fromisoformat(row["date"])
        asados.append(asado)

    participations = [dict(r) for r in db.execute(
        f"""SELECT participations.asado_id, participations.user_id, participations.rol,
                   participations.rol_weight, participations.points, users.name
            FROM participations JOIN users ON users.id = participations.user_id
            WHERE participations.asado_id IN ({in_period})""", params).fetchall()]

    cortes = collections.defaultdict(set)
    for r in db.execute(f"SELECT asado_id, corte FROM asado_cortes WHERE asado_id IN ({in_period})", params):
        cortes[r["asado_id"]].add(r["corte"])

    tipos = collections.defaultdict(set)
    for r in db.execute(f"SELECT asado_id, tipo_carne FROM asado_tipo_carne WHERE asado_id IN ({in_period})", params):
        tipos[r["asado_id"]].add(r["tipo_carne"])

    fotos = [dict(r) for r in db.execute(
        f"SELECT asado_id, added_by FROM asado_fotos WHERE asado_id IN ({in_period})", params).fetchall()]

    # PRIVACY: the only way a place reaches a card is through this map.
    # An asado whose free-typed location isn't EXACTLY one of the saved
    # addresses simply has no place here (strip() only forgives stray
    # spaces). Picking a saved place on the asado form copies its address
    # verbatim (CLAUDE.md, "Recurring locations"), which is why exact
    # matching works for the asados that should count.
    place_names = {r["address"].strip(): r["name"]
                   for r in db.execute("SELECT name, address FROM locations").fetchall()}

    return Period(asados, participations, cortes, tipos, fotos, place_names)


def _place_counts(period, asado_ids=None):
    """Counter of saved place NAME -> asados there (all of the period's,
    or only `asado_ids`). Asados at an unsaved place don't count."""
    counts = collections.Counter()
    for a in period.asados:
        if asado_ids is not None and a["id"] not in asado_ids:
            continue
        name = period.place_names.get((a["location"] or "").strip())
        if name:
            counts[name] += 1
    return counts


def _cut_counts(period, asado_ids=None, source="cortes"):
    """Counter of cut (or Tipo de Carne) -> how many ASADOS had it. A
    set per asado, so one asado can't count a cut twice."""
    mapping = period.cortes if source == "cortes" else period.tipos
    counts = collections.Counter()
    for asado_id, names in mapping.items():
        if asado_ids is None or asado_id in asado_ids:
            counts.update(names)
    return counts


# ---------------------------------------------------------------------
# THE GROUP'S CARDS (1-7) - everyone sees the same
# ---------------------------------------------------------------------
def card_portada(window, today, group_name):
    return {"group_name": group_name, "range": range_text(window, today)}


def card_numeros(window, today, period):
    count = len(period.asados)
    kg = sum(a["total_weight"] or 0 for a in period.asados)
    platos = sum(a["people"] or 0 for a in period.asados)
    # Days the period has covered so far (it may still be running), one
    # decimal: "un asado cada 8,7 días".
    days = (window.range_end(today) - window.start).days + 1
    return {
        "count": count,
        # A block with nothing recorded (nobody typed kilos or people) is
        # left out rather than shown as a proud "0 kg".
        "kg": round(kg) if kg else None,
        "platos": platos or None,
        "every_days": round(days / count, 1),
        "fotos": len(period.fotos),
    }


def card_podio(ranked):
    if not ranked:
        return None
    leaders = [e for e in ranked if e["rank"] == 1]
    podium = ranked[:3]
    # Shown 2-1-3, like a real podium: the leader in the middle. With
    # ties, the slots keep their SHARED place (two people tied first
    # both get a 1st-place medal).
    order = [podium[i] for i in (1, 0, 2) if i < len(podium)]
    return {
        "leaders": [e["name"] for e in leaders],
        "leader_names": join_names(e["name"] for e in leaders),
        "points": leaders[0]["points"],
        "tied": len(leaders) > 1,
        "podium": [{**e, "medal": min(e["rank"], 3)} for e in order],
    }


def card_corte(period):
    """The cut in the most asados; if nobody recorded cuts in the
    period, the most repeated Tipo de Carne instead; if not even that
    (can't really happen: an asado needs one), no card."""
    counts, kind = _cut_counts(period), "corte"
    if not counts:
        counts, kind = _cut_counts(period, source="tipos"), "tipo"
    if not counts:
        return None
    names, best = top(counts)
    top4 = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].casefold()))[:4]
    return {
        "kind": kind,
        "names": join_names(names),
        "tied": len(names) > 1,
        "count": best,
        "total": len(period.asados),
        "bars": [{"name": n, "count": c, "fill": round(c / best, 3)} for n, c in top4],
    }


def card_mes(window, period):
    months = range(1, 13) if window.kind == ANUAL else range(1, 7)
    counts = collections.Counter(a["date"].month for a in period.asados)
    best = max(counts.values())
    winners = [m for m in months if counts[m] == best]
    return {
        "names": join_names(MESES[m - 1].capitalize() for m in winners),
        "tied": len(winners) > 1,
        "count": best,
        "bars": [{"label": MESES_CORTOS[m - 1].capitalize(), "count": counts[m],
                  "fill": round(counts[m] / best, 3), "max": counts[m] == best} for m in months],
    }


def card_racha(period):
    length, mondays = longest_week_streak(a["date"] for a in period.asados)
    per_week = collections.Counter(a["date"] - timedelta(days=a["date"].weekday()) for a in period.asados)
    # The record: the asado with the most people, then the most kilos;
    # if still tied, the earliest one (it set the record first). An
    # asado with neither number recorded can't be a record.
    candidates = [a for a in period.asados if (a["people"] or 0) or (a["total_weight"] or 0)]
    record = None
    if candidates:
        best = max(candidates, key=lambda a: ((a["people"] or 0), (a["total_weight"] or 0), -a["date"].toordinal()))
        record = {
            "nombre": best["nombre"],
            "date": fmt_day(best["date"]),
            "people": best["people"],
            "kg": fmt_num(best["total_weight"], 1) if best["total_weight"] else None,
        }
    return {
        "weeks": length,
        "from": fmt_day(mondays[0]),
        "to": fmt_day(mondays[-1] + timedelta(days=6)),
        "chips": [{"label": fmt_short(m), "count": per_week[m]} for m in mondays],
        "record": record,
    }


def card_lugar(period):
    counts = _place_counts(period)
    if not counts:
        return None
    names, best = top(counts)
    top3 = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0].casefold()))[:3]
    return {"names": join_names(names), "tied": len(names) > 1, "count": best,
            "list": [{"name": n, "count": c} for n, c in top3]}


# ---------------------------------------------------------------------
# THE MEMBER'S OWN CARDS (8-10)
# ---------------------------------------------------------------------
def card_tu_ano(window, period, ranked, member_id, member_name):
    mine = [p for p in period.participations if p["user_id"] == member_id]
    my_ids = {p["asado_id"] for p in mine}
    me = next(e for e in ranked if e["user_id"] == member_id)
    leaders = [e for e in ranked if e["rank"] == 1 and e["user_id"] != member_id]
    tied_with = [e["name"] for e in ranked if e["rank"] == me["rank"] and e["user_id"] != member_id]

    # How far behind the leader. One decimal like every other points
    # figure here, except when the gap is under 0,05: one decimal would
    # print "a 0,0 puntos", which reads as a tie that isn't one.
    gap = None
    if leaders and me["rank"] > 1:
        diff = round(leaders[0]["points"] - me["points"], 2)
        gap = fmt_num(diff, 1 if diff >= 0.05 else 2)

    # Your Rol estrella: the one you had most; on a tie, the one worth
    # more points, so Asador beats Comensal. "Worth" is the weight FROZEN
    # on your own participations (participations.rol_weight), not today's
    # setting: since 3.3.0 the weights live in accounts.db (the
    # backoffice) and this module never opens that file. The frozen value
    # is also the honest one - it's what those asados actually scored.
    roles = collections.Counter(p["rol"] for p in mine)
    rol_weight = {}
    for p in mine:
        rol_weight[p["rol"]] = max(rol_weight.get(p["rol"], 0), p.get("rol_weight") or 0)
    star = max(roles, key=lambda r: (roles[r], rol_weight[r]))

    places, place_count = top(_place_counts(period, my_ids))
    cuts, _ = top(_cut_counts(period, my_ids))
    # The yunta is counted by MEMBER ID, and only turned into a name at
    # the end. Display names aren't unique: two members both called
    # "Tito" would pool their asados under one key if we counted by name,
    # and a "Tito" who was at 1 asado with you plus another "Tito" at 1
    # would beat someone who was really at 2 with you.
    mates = collections.Counter()
    mate_names = {}
    for p in period.participations:
        if p["asado_id"] in my_ids and p["user_id"] != member_id:
            mates[p["user_id"]] += 1
            mate_names[p["user_id"]] = p["name"]
    yunta_ids, together = top_ids(mates, mate_names)
    yunta = [mate_names[uid] for uid in yunta_ids]

    return {
        "name": member_name,
        "initial": (member_name.strip()[:1] or "?").upper(),
        "rank": me["rank"],
        "rank_from": len(ranked),           # the animation counts down from last place
        "ordinal": ordinal(me["rank"]),
        "tied_with": join_names(tied_with),
        "leaders": join_names(e["name"] for e in leaders),
        "gap": gap,
        "asados": len(my_ids),
        "total": len(period.asados),
        "star_role": star,
        "star_count": roles[star],
        "is_fire": star == FIRE_ROLE,
        "place": join_names(places) if places else None,
        "place_count": place_count,
        "cut": join_names(cuts) if cuts else None,
        "yunta": join_names(yunta) if yunta else None,
        "together": together,
    }


def card_boleta(window, period, ranked, member_id, member_name, group_slug):
    """The Boleta: the only card that's shared. This dict is BOTH what
    the page prints and what the canvas draws (passed to the page as
    JSON with |tojson), so the image can't say something the page
    doesn't. Values are already formatted strings for that reason."""
    mine = [p for p in period.participations if p["user_id"] == member_id]
    my_ids = {p["asado_id"] for p in mine}
    my_asados = [a for a in period.asados if a["id"] in my_ids]
    me = next(e for e in ranked if e["user_id"] == member_id)
    kg = sum(a["total_weight"] or 0 for a in my_asados)
    cuts = set().union(*(period.cortes.get(i, set()) for i in my_ids)) if my_ids else set()
    streak, _ = longest_week_streak(a["date"] for a in my_asados)
    return {
        "title": f"Boleta del {window.noun} {window.year}" if window.kind == ANUAL
                 else f"Boleta del {window.label}",
        "client": member_name,
        "rows": [
            ["Asados", fmt_num(len(my_ids))],
            ["Veces de asador", fmt_num(sum(1 for p in mine if p["rol"] == FIRE_ROLE))],
            ["Kg de carne compartidos", fmt_num(kg, 1)],
            ["Cortes distintos", fmt_num(len(cuts))],
            ["Fotos subidas por ti", fmt_num(sum(1 for f in period.fotos if f["added_by"] == member_id))],
            ["Semanas de racha personal", fmt_num(streak)],
        ],
        "total_label": "TOTAL PUNTOS",
        "total": fmt_num(me["points"], 1),
        "total_value": me["points"],
        "code": authorization_code(group_slug, member_id, window),
        "thanks": "Gracias por su asado",
        "filename": f"brasa-wrapped-{window.file_slug}.png",
    }


# ---------------------------------------------------------------------
# PUTTING THE DECK TOGETHER
# ---------------------------------------------------------------------
def build(db, window, today, member_id, member_name, group_slug, group_name):
    """
    The whole Wrapped for one member:
      {"enough": bool, "count": int, "cards": [{"id", "bg", "data"}], "boleta": dict | None}
    `cards` is already in order and already without the cards that had
    nothing to show, so the page just renders the list.
    """
    period = load_period(db, window.start, window.range_end(today))
    count = len(period.asados)

    def card(card_id, data):
        return {"id": card_id, "bg": CARD_BACKGROUNDS[card_id], "data": data}

    if count < MIN_ASADOS:
        return {"enough": False, "count": count, "boleta": None,
                "cards": [card("pocos", {"count": count, "needed": MIN_ASADOS})]}

    ranked = ranking(period.participations)
    cards = [
        card("portada", card_portada(window, today, group_name)),
        card("numeros", card_numeros(window, today, period)),
        card("podio", card_podio(ranked)),
        card("corte", card_corte(period)),
        card("mes", card_mes(window, period)),
        card("racha", card_racha(period)),
        card("lugar", card_lugar(period)),
    ]

    boleta = None
    if any(e["user_id"] == member_id for e in ranked):
        boleta = card_boleta(window, period, ranked, member_id, member_name, group_slug)
        cards += [
            card("transicion", {"name": member_name}),
            card("tu_ano", card_tu_ano(window, period, ranked, member_id, member_name)),
            card("boleta", boleta),
        ]
    else:
        # Didn't take part in a single confirmed asado this period: the
        # group's cards, then a friendly closing card - no personal ones.
        cards.append(card("sin_parrilla", {}))

    cards = [c for c in cards if c["data"] is not None]
    return {"enough": True, "count": count, "cards": cards, "boleta": boleta}


def banner(db, window, today):
    """What the home page's banner needs, or None when there's no banner
    (no window today, or fewer than MIN_ASADOS asados to tell about).
    One COUNT query, since it runs on every visit to the home page."""
    if window is None:
        return None
    count = db.execute(
        f"SELECT COUNT(*) FROM asados WHERE {ONLY_CONFIRMED} AND asados.date BETWEEN ? AND ?",
        (window.start.isoformat(), window.range_end(today).isoformat()),
    ).fetchone()[0]
    if count < MIN_ASADOS:
        return None
    return {"count": count, "noun": window.noun, "closes": fmt_day(window.closes)}
