# =====================================================================
# migrations/m003_locations_unique_name.py (was migrate_locations_unique_name.py)
# Makes locations.name UNIQUE in every group database that doesn't have
# it yet, WITHOUT touching any data.
#
# ---------------------------------------------------------------------
# WHY
# ---------------------------------------------------------------------
# Two saved locations with the same name would be indistinguishable in
# the asado form's "Ubicación guardada" dropdown, so the app refuses a
# duplicate name in create_location(), edit_location() and
# maybe_save_location(). The database was meant to back that up with a
# UNIQUE constraint - and in the original group ("Parrilla y Alma") it
# does: m002_fix_schema_drift.py added it when it rebuilt the table.
#
# But schema.sql's own `locations` table never got the word UNIQUE.
# schema.sql is what `manage.py create-group` uses for every NEW group,
# so every group created since v2.0 has been missing the constraint.
# Found by compare_schema.py (the new-migration skill), not by any
# error: the app-level checks were still holding, so nothing visible
# went wrong - the backstop simply wasn't there.
#
# ---------------------------------------------------------------------
# WHY A UNIQUE INDEX, NOT A TABLE REBUILD
# ---------------------------------------------------------------------
# SQLite can't add a column-level UNIQUE to an existing table without
# rebuilding it (copy every row into a new table, drop the old one,
# rename). But inside SQLite a UNIQUE constraint IS a unique index -
# enforced exactly the same way. So this script adds
#     CREATE UNIQUE INDEX idx_locations_name_unique ON locations (name)
# instead: purely additive, no row moves anywhere. Groups that already
# have the constraint (Parrilla y Alma) are detected and left alone, so
# they don't end up with a second, redundant index.
#
# Case: the constraint is case-SENSITIVE ("Casa" and "casa" are
# different to it), exactly like the one Parrilla y Alma already has.
# The app's own checks are the stricter, case-insensitive layer.
#
# If a group already HAS two locations with the same name, creating the
# index would fail - so the script checks first and STOPS with a list of
# the duplicates, rather than guessing which one to delete or rename.
# Rename one on /ubicaciones, then re-run.
#
# ---------------------------------------------------------------------
# SAFETY (the rules every migration here follows)
# ---------------------------------------------------------------------
#   * additive only; idempotent (an already-applied group says "already
#     present"); one transaction; backs up first, next to the database
#     (backup_dir_for()), and refuses to run if the backup fails; prints
#     every table's row count before and after.
#   * does NOT read schema.sql (it starts with DROP TABLE) and does NOT
#     import app.py. sqlite3 is standard library, so it runs on
#     PythonAnywhere without activating the virtualenv.
#
# ---------------------------------------------------------------------
# USAGE
# ---------------------------------------------------------------------
#   python manage.py migrate                         # -> part of every run (see migrations/__init__.py)
#   python manage.py migrate --only 3 path/to/copy.db  # -> this one, on one isolated copy
#
# ON PYTHONANYWHERE: backup -> git pull -> run every migration (this one
# included) -> THEN Reload. See README, "Deploying an update".
# =====================================================================

from migrations.engine import run

NAME = "locations.name UNIQUE"
TARGET = "groups"


def has_unique_on_name(db):
    """True if ANY unique index covers exactly locations(name) - either
    the auto-index behind a column's UNIQUE constraint (what Parrilla y
    Alma has) or the index this script creates. Read from PRAGMAs,
    SQLite's own view of the schema."""
    for idx in db.execute("PRAGMA index_list(locations)"):
        unique, name = idx[2], idx[1]
        if unique and [c[2] for c in db.execute(f"PRAGMA index_info({name})")] == ["name"]:
            return True
    return False


STEPS = [
    {
        "describe": "unique index on locations(name)",
        "is_applied": has_unique_on_name,
        "sql": "CREATE UNIQUE INDEX IF NOT EXISTS idx_locations_name_unique ON locations (name)",
    },
]


def duplicate_names(db):
    return db.execute("""
        SELECT name, COUNT(*) FROM locations GROUP BY name HAVING COUNT(*) > 1 ORDER BY name
    """).fetchall()


def refuse_duplicates(db):
    """A UNIQUE index can't be built while two places share a name, and
    choosing which one to rename is a person's call, not a script's."""
    dups = duplicate_names(db)
    if not dups:
        return None
    lines = ["STOPPED: these location names appear more than once, so they",
             "can't be made unique yet. Rename one of each on /ubicaciones,",
             "then run `python manage.py migrate` again:"]
    lines += [f"    '{name}' x{n}" for name, n in dups]
    return "\n".join(lines)


def main(database):
    return run(database, NAME, STEPS, refuse=refuse_duplicates)
