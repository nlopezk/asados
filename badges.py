# =====================================================================
# badges.py — the profile's BADGES ("insignias", issue #34)
#
# A badge is something a member earns from what's already recorded:
# how many confirmed asados they've been to, how many times they were
# in charge of the fire, how many different cuts they've had, etc.
#
# TWO DECISIONS WORTH KNOWING BEFORE TOUCHING THIS FILE:
#
# 1. BADGES ARE NEVER STORED: they're COMPUTED every time someone opens
#    a profile, from data that already exists. No new table, no
#    migration. They can't drift out of sync with the asados (if
#    someone deletes or fixes an asado, the badge follows by itself),
#    and adding a badge is one more line in BADGES below, with no
#    database change. The cost is a few queries per group member on
#    every visit, which for friend groups (tens of people, hundreds of
#    asados) is nothing.
#
# 2. ONLY CONFIRMED ASADOS COUNT (see GLOSSARY.md). A planned asado
#    hasn't happened yet, so it can't earn a badge, just as it earns no
#    points. Every query below includes ONLY_CONFIRMED.
#
# A badge's DATE is that of the asado (or event) that completed it:
# "Diez asados" is dated on the member's 10th confirmed asado.
#
# This module knows nothing about Flask or HTML: it takes a connection
# to the group's database and returns plain dicts, so the smoke test
# can test it directly, like asado_record.py.
#
# Identifiers are English (CLAUDE.md's language rule); the names and
# sentences members READ are Spanish, like every user-facing text.
# =====================================================================

from collections import namedtuple
from datetime import date, datetime

from asado_record import GROUP_TIMEZONE
from config import FIRE_ROLE

# The same literal as app.py's ONLY_CONFIRMED. Repeated rather than
# imported because importing app.py would start the whole web app just
# to read one string. Keep the two identical.
ONLY_CONFIRMED = "asados.status = 'confirmado'"

# ---------------------------------------------------------------------
# THE BADGE LIST — the ONLY place badges are defined
# ---------------------------------------------------------------------
# Each field, and what it's for:
#   id        fixed identifier (never shown; used for HTML ids and the
#             tests). Don't change it once published.
#   name      what members see.
#   tier      "gold", "silver" or "bronze": decides the medal's colour.
#   icon      a name from templates/_icons.html (Lucide). No flames or
#             crossed knives: the brand avoids them.
#   kind      what gets counted (see _progress() below): "asados",
#             "fire", "cuts", "places", "photos", "streak" or "tenure".
#   target    how many of that are needed (asados, times, months in a
#             row, years...).
#   unit      how what's missing is said, singular and plural:
#             ("asado", "asados") -> "Te faltan 2 asados".
#   rule      the rule in one sentence, shown in the detail sheet while
#             the badge isn't earned yet.
#   story     the sentence that tells how it was earned. {asado} is
#             replaced with the name of the asado that completed it.
#   milestone how it shows in "Su historia": "prize" (burgundy dot),
#             "first" (green, first times) or "anniversary" (copper).
Badge = namedtuple("Badge", "id name tier icon kind target unit rule story milestone")

BADGES = [
    Badge("first_asado", "Primer asado", "bronze", "users", "asados", 1,
          ("asado", "asados"),
          "Se gana con el primer asado confirmado.",
          "Su primer asado confirmado fue «{asado}».", "first"),
    Badge("ten_asados", "Diez asados", "silver", "medal", "asados", 10,
          ("asado", "asados"),
          "Se gana con 10 asados confirmados.",
          "Llegó a los 10 asados en «{asado}».", "prize"),
    Badge("silver_jubilee", "Bodas de plata", "gold", "award", "asados", 25,
          ("asado", "asados"),
          "Se gana con 25 asados confirmados.",
          "Cumplió 25 asados en «{asado}».", "prize"),
    Badge("half_century", "Medio centenar", "gold", "trophy", "asados", 50,
          ("asado", "asados"),
          "Se gana con 50 asados confirmados.",
          "Cumplió 50 asados en «{asado}».", "prize"),
    Badge("first_fire", "Primer fuego", "bronze", "chef-hat", "fire", 1,
          ("vez a cargo del fuego", "veces a cargo del fuego"),
          "Se gana la primera vez que estás a cargo del fuego (rol Asador).",
          "Estuvo a cargo del fuego por primera vez en «{asado}».", "first"),
    Badge("steady_hand", "Mano firme", "silver", "hand", "fire", 10,
          ("vez a cargo del fuego", "veces a cargo del fuego"),
          "Se gana estando 10 veces a cargo del fuego (rol Asador).",
          "Estuvo a cargo del fuego por décima vez en «{asado}».", "prize"),
    Badge("ember_streak", "Racha de brasas", "bronze", "calendar-check", "streak", 3,
          ("mes seguido", "meses seguidos"),
          "Se gana yendo a asados 3 meses seguidos.",
          "Fue a asados 3 meses seguidos; la racha se completó en «{asado}».", "prize"),
    Badge("curious_butcher", "Carnicero curioso", "silver", "beef", "cuts", 5,
          ("corte distinto", "cortes distintos"),
          "Se gana estando en asados con 5 cortes de vacuno distintos.",
          "Llegó a 5 cortes distintos en «{asado}».", "prize"),
    Badge("globetrotter", "Trotamundos", "silver", "map", "places", 5,
          ("lugar distinto", "lugares distintos"),
          "Se gana yendo a asados en 5 lugares distintos.",
          "Llegó a 5 lugares distintos en «{asado}».", "prize"),
    Badge("photographer", "Ojo de fotógrafo", "bronze", "camera", "photos", 10,
          ("foto", "fotos"),
          "Se gana subiendo 10 fotos a asados confirmados.",
          "Subió su décima foto en «{asado}».", "prize"),
    Badge("one_year", "Un año de brasas", "silver", "cake", "tenure", 1,
          ("día", "días"),
          "Se gana al cumplir un año en Brasa.",
          "Cumplió un año en Brasa.", "anniversary"),
    Badge("two_years", "Dos años de brasas", "gold", "calendar-heart", "tenure", 2,
          ("día", "días"),
          "Se gana al cumplir dos años en Brasa.",
          "Cumplió dos años en Brasa.", "anniversary"),
]

# The tier names members read ("Insignia de oro").
TIER_LABELS = {"gold": "Oro", "silver": "Plata", "bronze": "Cobre"}


# ---------------------------------------------------------------------
# ONE MEMBER'S DATA — three queries, always the same
# ---------------------------------------------------------------------
def member_data(db, member_id):
    """
    Everything the badges need to know about one member, in three
    queries. Each list is ordered in TIME (date, then id, so two asados
    on the same day keep a fixed order): "the 10th asado" is then
    simply element number 10.
    """
    participations = db.execute(
        f"""
        SELECT asados.id AS asado_id, asados.date AS date, asados.nombre AS nombre,
               asados.location AS location, participations.rol AS rol
        FROM participations
        JOIN asados ON asados.id = participations.asado_id
        WHERE participations.user_id = ? AND {ONLY_CONFIRMED}
        ORDER BY asados.date, asados.id
        """,
        (member_id,),
    ).fetchall()

    # The cuts of the asados they WERE AT (not ones they chose: cuts
    # belong to the asado, not to a person).
    cuts = db.execute(
        f"""
        SELECT asado_cortes.corte AS corte, asados.date AS date, asados.nombre AS nombre
        FROM asado_cortes
        JOIN asados ON asados.id = asado_cortes.asado_id
        JOIN participations ON participations.asado_id = asados.id
        WHERE participations.user_id = ? AND {ONLY_CONFIRMED}
        ORDER BY asados.date, asados.id, asado_cortes.corte
        """,
        (member_id,),
    ).fetchall()

    # The photos they ADDED (asado_fotos.added_by), on confirmed asados
    # only, in the order they added them.
    photos = db.execute(
        f"""
        SELECT asado_fotos.added_at AS added_at, asados.nombre AS nombre
        FROM asado_fotos
        JOIN asados ON asados.id = asado_fotos.asado_id
        WHERE asado_fotos.added_by = ? AND {ONLY_CONFIRMED}
        ORDER BY asado_fotos.added_at, asado_fotos.id
        """,
        (member_id,),
    ).fetchall()

    return {"participations": participations, "cuts": cuts, "photos": photos}


def parse_date(text):
    """'YYYY-MM-DD' -> date. For asados.date, which is already a plain
    calendar date in Chile (the member picked it)."""
    return date.fromisoformat(text[:10])


def timestamp_date(text):
    """'YYYY-MM-DD HH:MM:SS' -> the CHILE date of that moment.

    accounts.created_at and asado_fotos.added_at come from
    activity_log.now_timestamp(), which writes the SERVER's local time
    with no zone: UTC on PythonAnywhere, Chile on a dev PC. Cutting the
    text at [:10] would give the UTC date, so an account created at
    22:30 in Chile would count as "tomorrow" and its anniversary would
    arrive a day late. astimezone() on a zone-less datetime reads it as
    the server's local time (right in both places) and converts it to
    the group's zone, the same one asado_record.today() uses."""
    return datetime.fromisoformat(text).astimezone(GROUP_TIMEZONE).date()


def _normalize_place(text):
    """For "Trotamundos": "Casa de Pedro" and " casa  de pedro " are the
    SAME place. The text is compared without case or extra spaces;
    there's no other way to tell two asados were in the same spot,
    because asados.location is free text (deliberately not linked to
    the locations table: see CLAUDE.md, "Recurring locations")."""
    return " ".join((text or "").split()).casefold()


def add_years(start, years):
    """The date `years` years after `start`. 29 February becomes the
    28th in non-leap years (date.replace() would fail otherwise)."""
    try:
        return start.replace(year=start.year + years)
    except ValueError:
        return start.replace(year=start.year + years, day=28)


def _first_of_each(rows, key):
    """From a list ordered in time, keep only the FIRST time each
    distinct value (by `key`) appears. Used for cuts and places: the
    5th element of the result is when five distinct ones were reached."""
    seen, firsts = set(), []
    for row in rows:
        value = key(row)
        if value and value not in seen:
            seen.add(value)
            firsts.append(row)
    return firsts


def _month_number(d):
    """Months counted from year 0, so "the next month" is always +1,
    across year boundaries too."""
    return d.year * 12 + d.month


def _progress(badge, data, since, today):
    """
    How far a member is towards a badge. Returns
    (current, target, date_earned, asado_name, shows_missing):
      * current/target drive the progress bar and "what's missing";
      * date_earned is None while it isn't earned;
      * shows_missing is False when "Te faltan N ..." would be a false
        statement (see "tenure" below), so the sheet only shows the rule.
    """
    target = badge.target

    if badge.kind in ("asados", "fire", "photos", "cuts", "places"):
        if badge.kind == "asados":
            events = data["participations"]
        elif badge.kind == "fire":
            events = [p for p in data["participations"] if p["rol"] == FIRE_ROLE]
        elif badge.kind == "photos":
            events = data["photos"]
        elif badge.kind == "cuts":
            events = _first_of_each(data["cuts"], lambda r: r["corte"])
        else:
            events = _first_of_each(data["participations"], lambda r: _normalize_place(r["location"]))
        if len(events) >= target:
            event = events[target - 1]
            when = timestamp_date(event["added_at"]) if badge.kind == "photos" else parse_date(event["date"])
            return len(events), target, when, event["nombre"], True
        return len(events), target, None, None, True

    if badge.kind == "streak":
        # Calendar months in a row with at least one asado. Walked asado
        # by asado; as soon as a run reaches the target, that asado is
        # the one that completed it (the first of the 3rd month).
        run, previous = 0, None
        for p in data["participations"]:
            d = parse_date(p["date"])
            month = _month_number(d)
            if month == previous:
                continue                          # another asado in the same month doesn't lengthen the run
            run = run + 1 if previous is not None and month == previous + 1 else 1
            previous = month
            if run >= target:
                return target, target, d, p["nombre"], True
        # Not earned. Progress is the run that is STILL ALIVE: one whose
        # last month is this month or last month, so one more month can
        # extend it. An old run can't be extended, and counting it would
        # make "Te falta 1 mes seguido" a lie for someone whose 2-month
        # run was two years ago.
        alive = previous is not None and _month_number(today) - previous <= 1
        return (run if alive else 0), target, None, None, True

    if badge.kind == "tenure":
        # Measured in DAYS, so the bar moves a little every day. `since`
        # is the arrival at Brasa (see profiles.arrival_by_member()).
        if since is None:
            # No arrival date at all (no account and no confirmed asado):
            # the clock hasn't started, so there's no honest "N days to
            # go". The sheet shows the rule instead.
            return 0, 1, None, None, False
        anniversary = add_years(since, target)
        total = (anniversary - since).days
        elapsed = min(max((today - since).days, 0), total)
        return elapsed, total, (anniversary if anniversary <= today else None), None, True

    raise ValueError(f"unknown badge kind: {badge.kind}")


def compute(data, since, today):
    """Every badge of ONE member, earned or not, in BADGES order. Each is
    a dict ready for the template."""
    results = []
    for badge in BADGES:
        current, target, earned_on, asado, shows_missing = _progress(badge, data, since, today)
        earned = earned_on is not None
        missing = 0 if earned else max(target - current, 1)
        results.append({
            "id": badge.id,
            "name": badge.name,
            "tier": badge.tier,
            "tier_label": TIER_LABELS[badge.tier],
            "icon": badge.icon,
            "milestone": badge.milestone,
            "rule": badge.rule,
            "earned": earned,
            "date": earned_on,
            "story": badge.story.format(asado=asado or "") if earned else None,
            "progress": 1.0 if earned else (current / target if target else 0.0),
            # What's missing, WITHOUT a subject ("2 asados", "1 vez a
            # cargo del fuego"): the template puts "Te falta(n)" in front
            # on your own profile and "Le falta(n)" on someone else's.
            # None when there's nothing true to say (see _progress()).
            "missing_count": missing,
            "missing_text": (f"{missing} {badge.unit[0] if missing == 1 else badge.unit[1]}"
                             if not earned and shows_missing else None),
            "rarity": None,  # filled by compute_group(), which sees the whole group
        })
    return results


def compute_group(db, arrivals, today):
    """
    The badges of EVERY member of the group, plus each badge's RARITY
    (the % of the group that has it). Rarity needs everyone, so it's all
    computed at once.

    `arrivals` is {member_id: arrival date or None}, from
    profiles.arrival_by_member(). Returns {member_id: [badges...]}.
    """
    members = [r["id"] for r in db.execute("SELECT id FROM users ORDER BY id")]
    by_member = {m: compute(member_data(db, m), arrivals.get(m), today) for m in members}

    total = len(members)
    for i in range(len(BADGES)):
        holders = sum(1 for m in members if by_member[m][i]["earned"])
        percent = round(100 * holders / total) if total else 0
        for m in members:
            by_member[m][i]["rarity"] = percent
    return by_member


def next_badge(badges):
    """The UNEARNED badge with the most progress: the "?" in the row and
    the goal in "Lo que viene". On a tie, the first in BADGES wins (max()
    keeps the first). None once every badge is earned."""
    pending = [b for b in badges if not b["earned"]]
    return max(pending, key=lambda b: b["progress"]) if pending else None
