# =====================================================================
# migrations/m001_add_cortes.py (was migrate_add_cortes.py)
# Adds the asado_cortes table (and its index) to an EXISTING database
# WITHOUT touching anything already in it.
#
# ---------------------------------------------------------------------
# WHY THIS FILE EXISTS AT ALL
# ---------------------------------------------------------------------
# This project has no migration system. schema.sql opens with DROP
# TABLE, and app.py's init_db() runs it verbatim. That was harmless
# when the database held randomly-seeded test data — you'd just
# re-seed. It is NOT harmless now: asados.db holds the group's real,
# irreplaceable history (239 asados / 269 participations as of this
# writing), locally AND on PythonAnywhere. Running init_db() would
# destroy it.
#
# So from now on, a schema change ships as a script like this one:
#   * ADDITIVE ONLY — it creates, it never drops or alters,
#   * IDEMPOTENT — safe to run twice, because you will,
#   * and it reports what it did, in row counts, so you can SEE that
#     nothing was lost rather than trusting that it wasn't.
#
# It deliberately does NOT read schema.sql, even though schema.sql
# contains the same CREATE TABLE text. Reading it would drag those DROP
# TABLE statements along, which is the exact disaster this script
# exists to avoid. The duplicated CREATE below is a knowing violation
# of this project's usual "one place decides the shape" rule (see
# CLAUDE.md) — accepted because the only way to avoid the copy is to
# execute the file that destroys the data. Six duplicated lines is the
# cheaper risk by a wide margin. If the two ever drift, schema.sql is
# authoritative for FRESH databases and this file for already-migrated
# ones.
#
# It also deliberately does not import app.py — so there is no path,
# however indirect, from running this to running init_db(). That also
# means it works from a PythonAnywhere Bash console without activating
# the virtualenv, since sqlite3 is part of the standard library.
#
# ---------------------------------------------------------------------
# RUNNING IT (since Dec 2026: migrations/, one runner)
# ---------------------------------------------------------------------
#   python manage.py migrate            # every migration, every group
#   python manage.py migrate --only 1 path/to/copy.db
#
# ON PYTHONANYWHERE, ORDER MATTERS: git pull -> migrate -> Reload.
# Reloading first would put the new code live against a database with
# no asado_cortes table, and every asado page would throw "no such
# table" until the migration ran. Pulling doesn't restart the app, so
# the old code keeps serving safely until you reload.
# =====================================================================


from migrations.engine import index_exists, run, table_exists

NAME = "add asado_cortes (the beef cuts, 1.6.0)"
TARGET = "groups"

STEPS = [
    {
        "describe": "table asado_cortes",
        "is_applied": lambda db: table_exists(db, "asado_cortes"),
        # No corte_weight column, on purpose: cuts are descriptive only
        # and never score (CLAUDE.md, "Cortes de vacuno").
        "sql": """
            CREATE TABLE IF NOT EXISTS asado_cortes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asado_id INTEGER NOT NULL,
                corte TEXT NOT NULL,
                FOREIGN KEY (asado_id) REFERENCES asados (id)
            )
        """,
    },
    {
        "describe": "index idx_asado_cortes_asado_id",
        "is_applied": lambda db: index_exists(db, "idx_asado_cortes_asado_id"),
        "sql": "CREATE INDEX IF NOT EXISTS idx_asado_cortes_asado_id ON asado_cortes (asado_id)",
    },
]


def main(database):
    return run(database, NAME, STEPS)
