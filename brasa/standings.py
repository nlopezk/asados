"""
standings.py - "who's ahead": the ONE place that turns confirmed
participations into a ranked list of people.

WHY THIS MODULE EXISTS (issue #14, Dec 2026)
Before it, four pages each worked out the standings on their own:
Resumen's ranking, the Wrapped, the profile's "Posición" and the home
page's "Resumen del Grupo" strip. They had drifted apart in small ways
nobody chose: the home strip compared UNrounded float sums (so two
people both shown as "33,9" could be split by 33.900000001), and tied
people were listed in a different order on each page. Now every page
asks this module, so the rules below are written once:

  1. Only CONFIRMED asados count (issue #17). Callers never write that
     condition themselves: a Period always adds it.
  2. Totals are rounded to 2 decimals BEFORE anything compares them -
     the precision the app stores and shows. Adding stored 2-decimal
     values as binary floats can land on 9.999999999999998; rounding
     gives back the exact total the stored values add up to.
  3. Ties SHARE a place: 1, 2, 2, 4 (standard competition ranking).
     The owner's rule (Dec 2026): a tie is never broken by asados,
     account age or anything else - only points decide.
  4. People who share a place are LISTED alphabetically by display
     name, ignoring capital letters, and if two names are identical,
     whoever joined the group first (the lower member id). The owner's
     choice: a neutral listing order that doesn't look like a
     tie-break.
  5. "A cargo del fuego" is the Rol config.FIRE_ROLE ("Asador").

No Flask here (like profiles.py and wrapped.py): it takes an open group
database and returns plain data, so it's tested directly, without
starting the web app.

THE INTERFACE
  Period(year=, semester=, start=, end=)   which asados count
  load(db, period)                         the participation rows, oldest first
  table(rows)                              -> ranked entries (the standings)
  totals(db, period)                       load + table in one call
  ranks(points)                            the 1, 2, 2, 4 rule on a list
  place(points_by_member, member_id)       one person's place
"""

from dataclasses import dataclass
from datetime import date

from brasa.asado_record import ONLY_CONFIRMED
from brasa.config import FIRE_ROLE


@dataclass(frozen=True)
class Period:
    """
    Which confirmed asados count. Every field is optional and they
    combine (AND); an empty Period means "the whole history".

      year      "2026": only that calendar year (Resumen's Año filter)
      semester  "1" = January-June, "2" = July-December, in every year
                unless `year` narrows it (Resumen's Semestre filter)
      start     a date: on or after it (the Wrapped's periods)
      end       a date: on or before it

    Values only ever travel as SQL PARAMETERS (`?`), never pasted into
    the query text, so nothing a person types can change the SQL.
    """
    year: str = None
    semester: str = None
    start: date = None
    end: date = None

    def where(self):
        """(sql, params): a WHERE clause for a query joining `asados`,
        ALWAYS including the confirmed-only condition."""
        conditions, params = [ONLY_CONFIRMED], []
        if self.year:
            conditions.append("strftime('%Y', asados.date) = ?")
            params.append(str(self.year))
        # A semester is matched on the MONTH alone, so "1st semester"
        # without a year means the first half of every year - exactly
        # what Resumen's Semestre filter has always meant.
        if self.semester == "1":
            conditions.append("strftime('%m', asados.date) <= '06'")
        elif self.semester == "2":
            conditions.append("strftime('%m', asados.date) >= '07'")
        if self.start:
            conditions.append("asados.date >= ?")
            params.append(self.start.isoformat())
        if self.end:
            conditions.append("asados.date <= ?")
            params.append(self.end.isoformat())
        return " WHERE " + " AND ".join(conditions), params


# The whole confirmed history: what the home strip and the profile use.
ALL_TIME = Period()


def load(db, period=ALL_TIME):
    """
    Every confirmed participation in the period, OLDEST FIRST (by date,
    then asado id), each with what the standings and their extras need:
    asado_id, nombre, date, user_id, name, rol, points.

    One query; everything else is plain Python over these rows. A
    friend group's whole history is a few hundred rows, and the pages
    that need more than totals (Resumen's movement and season replay)
    need these same rows in this same order.
    """
    where_sql, params = period.where()
    return db.execute(
        f"""
        SELECT asados.id AS asado_id, asados.nombre AS nombre, asados.date AS date,
               users.id AS user_id, users.name AS name,
               participations.rol AS rol, participations.points AS points
        FROM participations
        JOIN users ON users.id = participations.user_id
        JOIN asados ON asados.id = participations.asado_id
        {where_sql}
        ORDER BY asados.date, asados.id
        """,
        params,
    ).fetchall()


def listing_key(entry):
    """How people are LISTED: more points first; people with the same
    (rounded) points alphabetically ignoring capitals, then by who
    joined first. Rule 4 above - used by every list in this module."""
    return (-entry["points"], entry["name"].casefold(), entry["user_id"])


def table(rows):
    """
    The standings from participation rows (from load(), or any rows
    with user_id, name, points and optionally rol): one entry per person
    who took part, best first -

        {"user_id", "name", "points", "asados", "fire", "rank"}

    `points` is rounded to 2 decimals; `fire` counts the times they were
    a cargo del fuego (0 when the rows carry no rol); `rank` is their
    place, shared on a tie.
    """
    people = {}
    for row in rows:
        person = people.setdefault(row["user_id"], {
            "user_id": row["user_id"], "name": row["name"],
            "points": 0.0, "asados": 0, "fire": 0,
        })
        person["points"] += row["points"] or 0
        person["asados"] += 1
        # Rows built by hand (tests, the Wrapped's own loader) may not
        # carry a rol; then nobody counts as a cargo del fuego.
        if "rol" in row.keys() and row["rol"] == FIRE_ROLE:
            person["fire"] += 1
    entries = list(people.values())
    for person in entries:
        person["points"] = round(person["points"], 2)
    entries.sort(key=listing_key)
    for person, rank in zip(entries, ranks([p["points"] for p in entries])):
        person["rank"] = rank
    return entries


def totals(db, period=ALL_TIME):
    """The standings for a period, straight from the database."""
    return table(load(db, period))


def ranks(points):
    """
    Places for a list of point totals ALREADY SORTED best first, ties
    shared: [10, 8, 8, 5] -> [1, 2, 2, 4]. Totals are compared at 2
    decimals, so float noise (33.0 vs 32.9999999) can't split a tie
    everyone sees as equal.
    """
    places, previous = [], None
    for position, value in enumerate(points, start=1):
        value = round(value, 2)
        if previous is not None and value == previous[0]:
            places.append(previous[1])
        else:
            places.append(position)
            previous = (value, position)
    return places


def place(points_by_member, member_id):
    """
    One member's place among {member_id: points}: 1 + how many people
    have MORE points (at 2 decimals). Exactly what ranks() gives that
    member, without sorting everyone. None if they have no points.
    """
    if member_id not in points_by_member:
        return None
    mine = round(points_by_member[member_id], 2)
    return 1 + sum(1 for pts in points_by_member.values() if round(pts, 2) > mine)
