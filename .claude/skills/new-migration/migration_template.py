# =====================================================================
# migrations/mNNN_<what>.py        <-- copy to the NEXT free number, e.g. m008_add_comentarios.py
# <ONE LINE: what this adds, e.g. "Adds the asado_comentarios table and its index">
# to EXISTING databases WITHOUT touching anything already in them.
#
# ---------------------------------------------------------------------
# WHY  <-- the reason for the change, in plain words. Someone reading
#          this in a year should understand what feature needed it.
# ---------------------------------------------------------------------
#
# ---------------------------------------------------------------------
# HOW THIS STAYS SAFE
# ---------------------------------------------------------------------
# This file only says WHAT changes (the STEPS list below).
# migrations/engine.py's run() does the rest the same way for every
# migration: backs up first (no backup, no migration), opens the file
# without ever creating it, runs only the steps not yet applied inside
# ONE transaction, checks foreign keys before COMMIT, counts EVERY
# table's rows before and after, and says "Migration OK" or
# "MIGRATION FAILED". Read engine.py's docstring once; don't copy its
# machinery in here.
#
# The rules that are still YOURS to keep, writing the steps:
#   * ADDITIVE ONLY - create tables, columns, indexes; never drop,
#     rename or rewrite. (NOT NULL on an existing column, a dropped
#     column or a changed type is a table REBUILD - see
#     m002_fix_schema_drift.py's rebuild_locations() for the 12-step
#     recipe, and talk it through first: it moves every row.)
#   * Every step has a real is_applied check, so a second run is a
#     no-op that says "already present". It WILL run twice: every
#     deploy runs every migration (`python3 manage.py migrate`).
#   * Never read db/schema.sql. Copy the CREATE statements from it by
#     hand: reading the file would drag its DROP TABLE lines along.
#   * Never import app.py. brasa/ modules are fine.
#   * Never edit this file once it has shipped. A later change is a
#     NEW numbered file.
#
# ---------------------------------------------------------------------
# USAGE
# ---------------------------------------------------------------------
#   python manage.py migrate                             # every migration, every database
#   python manage.py migrate --only NNN path/to/copy.db  # just this one, on one copy (test here first)
#
# ON PYTHONANYWHERE, ORDER MATTERS: backup -> git pull -> migrate ->
# THEN Reload. Reloading first would put new code live against a
# database without the new table/column.
# =====================================================================

from migrations.engine import column_exists, index_exists, run, table_exists

# What the report calls this migration.
NAME = "<WHAT, e.g. add asado_comentarios (issue #NN)>"

# Which files it runs on: "groups" (every registered group's database,
# i.e. db/schema.sql's tables) or "accounts" (accounts.db, i.e.
# db/accounts_schema.sql's tables).
TARGET = "groups"


# --- THE CHANGE ITSELF -----------------------------------------------
# One entry per step, in order:
#   describe   - what gets printed ("table asado_comentarios")
#   is_applied - True if this step is already done
#   sql        - the statement that does it, copied from db/schema.sql
# or, instead of "sql", "run": a function(db) that does its own writes
# and returns the text to print (e.g. filling a new table with starting
# values; see m006_add_backoffice.py).
#
# Why an explicit is_applied when CREATE ... IF NOT EXISTS exists:
# ALTER TABLE ... ADD COLUMN has NO "if not exists" form in SQLite - run
# twice, it errors. The check makes every kind of step idempotent the
# same way.
#
# EXAMPLES - delete the ones you don't need (and their unused imports):
STEPS = [
    {
        "describe": "table asado_EXAMPLE",
        "is_applied": lambda db: table_exists(db, "asado_EXAMPLE"),
        "sql": """
            CREATE TABLE IF NOT EXISTS asado_EXAMPLE (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asado_id INTEGER NOT NULL,
                value TEXT NOT NULL,
                FOREIGN KEY (asado_id) REFERENCES asados (id)
            )
        """,
    },
    {
        # Every foreign key gets an index: SQLite only auto-indexes
        # PRIMARY KEY and UNIQUE columns, so without this every
        # "WHERE asado_id = ?" is a full table scan (the v1.0.0 audit).
        "describe": "index idx_asado_EXAMPLE_asado_id",
        "is_applied": lambda db: index_exists(db, "idx_asado_EXAMPLE_asado_id"),
        "sql": "CREATE INDEX IF NOT EXISTS idx_asado_EXAMPLE_asado_id ON asado_EXAMPLE (asado_id)",
    },
    {
        # A new column on an existing table. It must be NULLable or have
        # a DEFAULT - SQLite can't add a NOT NULL column without one,
        # because the existing rows would have nothing to put there.
        "describe": "column asados.EXAMPLE",
        "is_applied": lambda db: column_exists(db, "asados", "EXAMPLE"),
        "sql": "ALTER TABLE asados ADD COLUMN EXAMPLE TEXT",
    },
]


def main(database):
    # Optional extras run() accepts (see engine.py):
    #   refuse=fn(db)    -> a message to stop WITHOUT changing anything
    #                       (e.g. duplicates a new UNIQUE index would reject;
    #                       see m003), or None to go ahead
    #   fills=("table",) -> tables this migration fills from empty, so
    #                       their count moving 0 -> N isn't a failure
    #   summary=fn(db)   -> one extra line for the report
    return run(database, NAME, STEPS)
