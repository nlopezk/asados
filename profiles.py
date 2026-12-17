# =====================================================================
# profiles.py — everything the PROFILE page computes (issue #34)
#
# /perfil tells three things about a member within their group: who
# they are (name, level, since when), what they've achieved (points,
# badges, their history) and what comes next (the closest goal).
#
# Named profiles.py, not profile.py: Python's standard library already
# has a module called `profile`, and `import profile` would pick one or
# the other depending on the folder it runs from.
#
# Like asado_record.py, this module knows nothing about Flask: it takes
# database connections and returns dicts, and app.py only turns them
# into an HTTP response. The smoke test checks the maths directly,
# without parsing HTML.
#
# RULES FOR THIS WHOLE FILE:
#   * Only CONFIRMED asados count (GLOSSARY.md). A planned asado's
#     points are an estimate and add nothing.
#   * No new points system: points are participations.points, already
#     worked out by config.py and FROZEN when the asado was saved. This
#     file only adds them up.
#   * "Today" is Chile's date (asado_record.today()), never the
#     server's, which is UTC on PythonAnywhere.
#
# Identifiers are English (CLAUDE.md's language rule); text members
# read (month names, "Llegó a Brasa.") is Spanish.
# =====================================================================

from datetime import date

import ajustes
import ajustes_perfil
import badges
from config import FIRE_ROLE

ONLY_CONFIRMED = badges.ONLY_CONFIRMED

MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
          "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
MONTHS_SHORT = ["ene", "feb", "mar", "abr", "may", "jun", "jul",
                "ago", "sep", "oct", "nov", "dic"]


def month_year(d, short=False):
    """date -> "marzo 2025" (or "mar 2025" with short=True)."""
    return f"{(MONTHS_SHORT if short else MONTHS)[d.month - 1]} {d.year}"


def day_month(d):
    """date -> "14 de marzo"."""
    return f"{d.day} de {MONTHS[d.month - 1]}"


def format_points(value):
    """1.25 -> "1,3". One decimal and a decimal COMMA, as written in
    Chile. One decimal is enough: at ~0.45 points an asado, two would be
    noise, and none would hide a single asado's progress."""
    return f"{(value or 0):.1f}".replace(".", ",")


def initials(name):
    """ "Don Nicola" -> "DN", "Checo" -> "C". For the round avatars."""
    words = [w for w in (name or "").split() if w]
    return "".join(w[0] for w in words[:2]).upper() or "?"


# ---------------------------------------------------------------------
# SINCE WHEN HAS EACH MEMBER BEEN IN BRASA?
# ---------------------------------------------------------------------
def account_dates(accounts_db, group_id):
    """{member_id: the (Chile) date their account was created}, for one
    group.

    The account (the login) lives in accounts.db and the member in the
    group's own file; memberships joins them (CLAUDE.md, "Groups"). A
    member with no account (their login was deleted) just isn't here."""
    rows = accounts_db.execute(
        """
        SELECT memberships.member_id AS member_id, accounts.created_at AS created_at
        FROM memberships
        JOIN accounts ON accounts.id = memberships.account_id
        WHERE memberships.group_id = ?
        """,
        (group_id,),
    ).fetchall()
    return {r["member_id"]: badges.timestamp_date(r["created_at"]) for r in rows}


def arrival_by_member(db, accounts):
    """
    {member_id: date they arrived at Brasa, or None} for the whole group.

    Arrival is the EARLIER of the account's creation and the first
    confirmed asado. Why not just the account? When the app became
    multi-group (v2.0, migrate_to_groups.py), EVERY existing account
    was stamped with that migration's date: without this rule, someone
    who's been to asados since 2024 would show "en Brasa desde octubre
    2026" and get their anniversary badges years late. For a new
    account, the account always comes first, so nothing changes.
    """
    first_asado = {
        r["user_id"]: badges.parse_date(r["first_date"])
        for r in db.execute(
            f"""
            SELECT participations.user_id AS user_id, MIN(asados.date) AS first_date
            FROM participations
            JOIN asados ON asados.id = participations.asado_id
            WHERE {ONLY_CONFIRMED}
            GROUP BY participations.user_id
            """
        )
    }
    result = {}
    for row in db.execute("SELECT id FROM users"):
        candidates = [d for d in (accounts.get(row["id"]), first_asado.get(row["id"])) if d]
        result[row["id"]] = min(candidates) if candidates else None
    return result


# ---------------------------------------------------------------------
# POINTS AND POSITION
# ---------------------------------------------------------------------
def group_stats(db, today):
    """
    One entry per member with at least one confirmed asado: total
    points, asados, times in charge of the fire, and points this month.
    ONE query for the whole group (used both for the profile itself and
    for the position).

    Points are rounded to 2 decimals HERE, once, for everything below.
    Each stored value has 2 decimals, but adding them up as binary
    floats can land on 9.999999999999998 instead of 10.0: shown as
    "10,0", yet one level too low with "Te faltan 0,0". Rounding the
    sum gives back the exact 2-decimal total the stored values add up to.
    """
    month = today.strftime("%Y-%m")
    rows = db.execute(
        f"""
        SELECT participations.user_id AS user_id,
               SUM(participations.points) AS points,
               COUNT(*) AS asados,
               SUM(CASE WHEN participations.rol = ? THEN 1 ELSE 0 END) AS fire,
               COALESCE(SUM(CASE WHEN strftime('%Y-%m', asados.date) = ?
                                 THEN participations.points END), 0) AS points_month
        FROM participations
        JOIN asados ON asados.id = participations.asado_id
        WHERE {ONLY_CONFIRMED}
        GROUP BY participations.user_id
        """,
        (FIRE_ROLE, month),
    ).fetchall()
    stats = {}
    for r in rows:
        stats[r["user_id"]] = {
            "points": round(r["points"], 2),
            "asados": r["asados"],
            "fire": r["fire"],
            "points_month": round(r["points_month"], 2),
        }
    return stats


def position(stats, member_id):
    """
    The member's place in the group, with ties SHARED: 1, 2, 2, 4 - the
    same rule as Resumen's ranking (#32, app.competition_ranks) and the
    Wrapped (wrapped.competition_ranks), so one person can't be "2nd" on
    Resumen and "3rd" on their own profile. The owner decided this in
    Dec 2026 (issue #14): ties are never broken by asados, account age
    or anything else, because that would quietly decide the competition
    on a technicality.

    The place is 1 + how many members have MORE points, which is exactly
    standard competition ranking. Points arrive already rounded to 2
    decimals (group_stats()), the precision the app stores and shows, so
    a float sum a hair apart still counts as the tie everyone can see.

    Members with no confirmed asado aren't ranked (None), like Resumen:
    a position among people who never came says nothing.
    """
    if member_id not in stats:
        return None
    mine = stats[member_id]["points"]
    return 1 + sum(1 for m in stats if stats[m]["points"] > mine)


# ---------------------------------------------------------------------
# LEVELS ("El camino del fuego")
# ---------------------------------------------------------------------
# `levels` below is a list of (number, name, from-how-many-points),
# lowest first - levels_from() turns the backoffice's `niveles` table
# (ajustes_perfil.cargar_niveles) into it. Until Dec 2026 it was
# config.py's LEVELS, which had exactly this shape.
def levels_from(niveles):
    return [(n.numero, n.nombre, n.desde) for n in niveles]


def level_for(points, levels):
    """
    The level for a number of points, plus what the progress bar needs:
    how far between this level and the next (0 to 1), and how many
    points are missing. On the last level the bar is full.
    The lowest level starts at 0 (ajustes_perfil refuses anything else),
    so there is always a level.
    """
    index = max(i for i, (_, _, start) in enumerate(levels) if points >= start)
    number, name, start = levels[index]
    following = levels[index + 1] if index + 1 < len(levels) else None
    if following is None:
        progress, missing = 1.0, 0
    else:
        span = following[2] - start
        progress = min(max((points - start) / span, 0.0), 1.0)
        missing = following[2] - points
    return {
        "number": number,
        "name": name,
        "next_name": following[1] if following else None,
        "progress": progress,
        "missing": missing,
    }


def fire_path(points, levels):
    """The levels for the "El camino del fuego" sheet, each with a state:
    "passed", "current" or "upcoming" (and how much is missing)."""
    current = level_for(points, levels)["number"]
    path = []
    for number, name, start in levels:
        if number < current:
            state = "passed"
        elif number == current:
            state = "current"
        else:
            state = "upcoming"
        path.append({"number": number, "name": name, "start": start,
                     "start_text": ajustes_perfil.fmt_desde(start),
                     "state": state, "missing": max(start - points, 0)})
    return path


# ---------------------------------------------------------------------
# "SU HISTORIA" (the milestone timeline)
# ---------------------------------------------------------------------
def milestones(arrival, member_badges):
    """
    A member's important moments, newest first. Each has a kind, which
    decides its dot's colour: "arrival" and "anniversary" (copper),
    "first" (green, first times) and "prize" (burgundy, a badge earned).

    They come from:
      * the arrival at Brasa;
      * every badge earned, with its date. The first-time badges (first
        asado, first fire) and the anniversaries keep their own colour
        instead of "prize": that way the first asado and the first time
        in charge of the fire show ONCE, not twice (as a milestone and
        again as a badge).
    """
    items = []
    if arrival is not None:
        items.append({"date": arrival, "kind": "arrival", "text": "Llegó a Brasa."})
    for b in member_badges:
        if b["earned"] and b["milestone"]:
            kind = b["milestone"]
            text = b["story"] if kind != "prize" else f"Ganó «{b['name']}». {b['story']}"
            items.append({"date": b["date"], "kind": kind, "text": text})
    # Newest first. On the same date, the one added later goes first
    # (hence reversing the insertion order before the stable sort).
    items.reverse()
    items.sort(key=lambda m: m["date"], reverse=True)
    return items


def next_anniversary(arrival, today):
    """(date, years) of the next anniversary in Brasa, or None. If today
    IS the anniversary, the next one is next year's."""
    if arrival is None:
        return None
    years = today.year - arrival.year
    while True:
        when = badges.add_years(arrival, years)
        if when > today and years >= 1:
            return when, years
        years += 1


# ---------------------------------------------------------------------
# "COMPARTE PARRILLA CON"
# ---------------------------------------------------------------------
def grill_mates(db, member_id, limit=4):
    """Up to `limit` members they've shared the most CONFIRMED asados
    with. Ties: by name, so the order is stable."""
    return db.execute(
        f"""
        SELECT others.user_id AS user_id, users.name AS name, COUNT(*) AS together
        FROM participations AS mine
        JOIN participations AS others
             ON others.asado_id = mine.asado_id AND others.user_id != mine.user_id
        JOIN asados ON asados.id = mine.asado_id
        JOIN users ON users.id = others.user_id
        WHERE mine.user_id = ? AND {ONLY_CONFIRMED}
        GROUP BY others.user_id
        ORDER BY together DESC, users.name
        LIMIT ?
        """,
        (member_id, limit),
    ).fetchall()


# ---------------------------------------------------------------------
# THE "?" SHEETS: how levels and badges work
# ---------------------------------------------------------------------
def help_sheets(stats, levels, badge_list, puntos):
    """
    What the profile's two "?" sheets explain, from the SAME settings
    the page itself uses (so the explanation can't disagree with it):

      * average      the group's average points per confirmed asado
                     (None before anyone has one): the honest answer to
                     "how fast do I level up?", since points per asado
                     depend on what was cooked and how.
      * roles        each ACTIVE Rol and its weight ("Asador 1"): the
                     one part of the points a member controls.
      * levels       every level with its threshold, and about how many
                     asados that is at the group's average.
      * badges       every active badge: name, medal, and how to get it.
    """
    total_points = sum(m["points"] for m in stats.values())
    total_asados = sum(m["asados"] for m in stats.values())
    average = round(total_points / total_asados, 2) if total_asados else None
    return {
        "average": average,
        # "0,45": two decimals here (one, as elsewhere, would show most
        # groups' average as "0,5" and hide the difference between roles).
        "average_text": f"{average:.2f}".replace(".", ",") if average else None,
        "roles": [(c.nombre, ajustes.fmt_peso(c.peso)) for c in puntos.de("rol", incluir_retiradas=False)],
        "levels": [{"number": number, "name": name, "start": start,
                    "start_text": ajustes_perfil.fmt_desde(start),
                    "asados": ajustes_perfil.asados_aproximados(start, average)}
                   for number, name, start in levels],
        "badges": [{"name": b.name, "tier": b.tier, "tier_label": badges.TIER_LABELS[b.tier],
                    "icon": b.icon, "rule": b.rule} for b in badge_list],
    }


# ---------------------------------------------------------------------
# EVERYTHING TOGETHER
# ---------------------------------------------------------------------
def build(db, accounts_db, group, member_id, today):
    """
    Everything templates/profile.html needs for ONE member, or None if
    that member id isn't in this group (the route answers 404).

    No query filters by group: `db` is ONE group's file, so a member of
    another group simply isn't there (CLAUDE.md, "Isolation is by file,
    not by filter").
    """
    member = db.execute("SELECT id, name FROM users WHERE id = ?", (member_id,)).fetchone()
    if member is None:
        return None

    accounts = account_dates(accounts_db, group["id"])
    arrivals = arrival_by_member(db, accounts)
    stats = group_stats(db, today)
    own = stats.get(member_id, {"points": 0, "asados": 0, "fire": 0, "points_month": 0})

    # The settings staff edit in the backoffice (Perfil and Puntos), read
    # once for this page.
    levels = levels_from(ajustes_perfil.cargar_niveles(accounts_db))
    badge_list = badges.badges_from(ajustes_perfil.cargar_insignias(accounts_db, incluir_retiradas=False))
    puntos = ajustes.cargar_puntos(accounts_db)

    member_badges = badges.compute_group(db, arrivals, today, badge_list)[member_id]
    earned = sorted((b for b in member_badges if b["earned"]), key=lambda b: b["date"], reverse=True)
    arrival = arrivals.get(member_id)

    return {
        "id": member["id"],
        "name": member["name"],
        "initials": initials(member["name"]),
        "arrival": arrival,
        "points": own["points"],
        "points_month": own["points_month"],
        "asados": own["asados"],
        "fire": own["fire"],
        "position": position(stats, member_id),
        "level": level_for(own["points"], levels),
        "fire_path": fire_path(own["points"], levels),
        "help": help_sheets(stats, levels, badge_list, puntos),
        "badges": member_badges,
        "recent_badges": earned[:4],
        "earned_count": len(earned),
        "next_badge": badges.next_badge(member_badges),
        "milestones": milestones(arrival, member_badges),
        "anniversary": next_anniversary(arrival, today),
        "grill_mates": grill_mates(db, member_id),
    }
