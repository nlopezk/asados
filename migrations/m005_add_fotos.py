# =====================================================================
# migrations/m005_add_fotos.py (was migrate_add_fotos.py)
# Adds the asado_fotos table and its two indexes (issue #28, photos)
# to EXISTING databases WITHOUT touching anything already in them.
#
# ---------------------------------------------------------------------
# WHY
# ---------------------------------------------------------------------
# Every asado can now hold a Galería of photos. The photos themselves
# live on Cloudinary (docs/adr/0003-photos-live-on-cloudinary.md), so
# this table only records which Cloudinary photo belongs to which
# asado, who added it and when. It's a brand-new table, so nothing that
# already exists is changed: every existing row count must come out the
# same before and after, and the table below proves it.
#
# ---------------------------------------------------------------------
# HOW THIS SCRIPT STAYS SAFE (the same rules every migration here follows)
# ---------------------------------------------------------------------
#   * ADDITIVE ONLY - it creates tables, columns and indexes; it never
#     drops, renames or rewrites. (Need NOT NULL on an existing column,
#     a dropped column or a changed type? That's a table REBUILD - see
#     m002_fix_schema_drift.py's rebuild_locations() for the 12-step
#     recipe, and talk it through first: it moves every row.)
#   * IDEMPOTENT - every step checks "is this already applied?" first,
#     so running it twice is a no-op that says so. It WILL be run twice:
#     every deploy runs every migration (see README, "Deploying an update").
#   * ALL OR NOTHING - the steps run inside one transaction, so a failure
#     halfway leaves the database exactly as it was, not half-migrated.
#   * BACKS UP FIRST, next to the database being migrated (backup_dir_for()),
#     so migrating a test copy never drops a snapshot into the real backups/.
#   * PROVES NOTHING WAS LOST - counts every table's rows before and after
#     and prints them side by side. Reading "asados: 239 -> 239" is the
#     proof; trusting IF NOT EXISTS is not.
#   * It does NOT read schema.sql. The CREATE statements below are copied
#     from it by hand, because reading that file would drag its DROP TABLE
#     lines along - the one thing this script exists to never do. If the
#     two ever drift, schema.sql is authoritative for FRESH databases and
#     this file for already-migrated ones.
#   * It does NOT import app.py - no path, however indirect, from running
#     this to app-level setup. sqlite3 is standard library, so it also
#     runs on PythonAnywhere without activating the virtualenv.
#
# ---------------------------------------------------------------------
# USAGE
# ---------------------------------------------------------------------
#   python manage.py migrate                         # -> part of every run (see migrations/__init__.py)
#   python manage.py migrate --only 5 path/to/copy.db  # -> this one, on one isolated copy
#
# ON PYTHONANYWHERE, ORDER MATTERS: backup -> git pull -> run this ->
# THEN Reload. Reloading first would put new code live against a
# database without the new table/column, and the pages using it would
# error until this ran.
# =====================================================================

from migrations.engine import index_exists, run, table_exists

NAME = "add asado_fotos (issue #28)"
TARGET = "groups"


# --- THE CHANGE ITSELF -----------------------------------------------
# One entry per step, in order. Each has:
#   describe   - what gets printed ("table asado_fotos")
#   is_applied - a function returning True if this step is already done
#   sql        - the statement that does it, copied from schema.sql
#
# Why an explicit is_applied check when CREATE ... IF NOT EXISTS exists:
# ALTER TABLE ... ADD COLUMN has NO "if not exists" form in SQLite - run
# twice, it errors. The check makes every kind of step idempotent the
# same way, and lets the output say "already present" vs "CREATED".
#
# Copied character for character from schema.sql (asado_fotos and its
# two indexes) - see the header for why this file never reads schema.sql.
STEPS = [
    {
        "describe": "table asado_fotos",
        "is_applied": lambda db: table_exists(db, "asado_fotos"),
        "sql": """
            CREATE TABLE IF NOT EXISTS asado_fotos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                asado_id INTEGER NOT NULL,
                public_id TEXT NOT NULL UNIQUE,
                width INTEGER,
                height INTEGER,
                added_by INTEGER,
                added_at TEXT NOT NULL,

                FOREIGN KEY (asado_id) REFERENCES asados (id),
                FOREIGN KEY (added_by) REFERENCES users (id) ON DELETE SET NULL
            )
        """,
    },
    {
        # Every foreign key gets an index: SQLite only auto-indexes
        # PRIMARY KEY and UNIQUE columns, so without these every
        # "WHERE asado_id = ?" would be a full table scan (the v1.0.0 audit).
        "describe": "index idx_asado_fotos_asado_id",
        "is_applied": lambda db: index_exists(db, "idx_asado_fotos_asado_id"),
        "sql": "CREATE INDEX IF NOT EXISTS idx_asado_fotos_asado_id ON asado_fotos (asado_id)",
    },
    {
        "describe": "index idx_asado_fotos_added_by",
        "is_applied": lambda db: index_exists(db, "idx_asado_fotos_added_by"),
        "sql": "CREATE INDEX IF NOT EXISTS idx_asado_fotos_added_by ON asado_fotos (added_by)",
    },
]


def main(database):
    return run(database, NAME, STEPS)
