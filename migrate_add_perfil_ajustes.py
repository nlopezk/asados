# =====================================================================
# migrate_add_perfil_ajustes.py
# Adds the PROFILE SETTINGS to an EXISTING accounts.db, without touching
# anything already in it:
#   * niveles     - the levels ("El camino del fuego")
#   * insignias   - the badges and their goals
# and fills both ONCE with the values the code had until now.
#
# ---------------------------------------------------------------------
# WHY
# ---------------------------------------------------------------------
# The levels were config.py's LEVELS and the badges badges.py's BADGES
# list: changing a threshold or a goal meant editing code and deploying.
# They now live in the site-wide accounts.db, next to the scoring
# weights, and staff change them from the backoffice (/backoffice/perfil,
# ajustes_perfil.py). Same reasoning as migrate_add_backoffice.py and
# docs/adr/0004-scoring-settings-live-in-the-database.md.
#
# RUNS ON accounts.db (TARGET = "accounts"), like migrate_add_backoffice.py,
# and needs it to have run first (the change log, ajustes_registro, is
# that migration's table). Every deploy runs both, oldest first.
#
# ---------------------------------------------------------------------
# THE STARTING VALUES
# ---------------------------------------------------------------------
# Copied by hand from config.py's LEVELS and badges.py's BADGES as they
# stood on 2026-12-17, the day they moved. Written only into EMPTY
# tables - from then on the backoffice owns them, and a re-run must
# never overwrite a goal somebody changed. Also what a brand-new install
# starts with (manage_groups.py calls sembrar()). Like every shipped
# migration, never edit this file once released.
#
# Each badge's RULE and STORY aren't copied: they're written from its
# tipo and goal (ajustes_perfil.regla() / historia()), which reproduce
# the twelve texts badges.py had, word for word (smoke-tested).
#
# ---------------------------------------------------------------------
# SAFETY (the same rules every migration here follows)
# ---------------------------------------------------------------------
#   * ADDITIVE ONLY - two new tables; the only data written is their
#     first fill.
#   * IDEMPOTENT - a second run changes nothing and says so.
#   * ALL OR NOTHING - one transaction.
#   * BACKS UP FIRST, refuses to run if the backup fails.
#   * PROVES NOTHING WAS LOST - every table's row count before and after.
#   * Does NOT read accounts_schema.sql or import app.py.
#
# USAGE
#   python migrate_add_perfil_ajustes.py                  # -> accounts.db
#   python migrate_add_perfil_ajustes.py path/to/copy.db  # -> one isolated copy
#
# ON PYTHONANYWHERE: backup -> git pull -> run every migration (this one
# included) -> THEN Reload. Reload first and every profile page errors
# ("no such table: niveles").
# =====================================================================

import os
import sys

from accounts import ACCOUNTS_DATABASE, connect_existing
from backup_db import backup_database, backup_dir_for

MIGRATION_NAME = "profile settings (niveles, insignias)"

# Tells the smoke test's --real-copy run to aim this one at the copy of
# accounts.db, not at each group's file.
TARGET = "accounts"

# config.py's LEVELS on 2026-12-17: (nombre, desde).
NIVELES_INICIALES = [
    ("Aprendiz", 0),
    ("Ayudante de fuego", 10),
    ("Parrillero", 25),
    ("Maestro asador", 50),
    ("Leyenda de la brasa", 100),
]

# badges.py's BADGES on 2026-12-17, in its order:
# (id, nombre, tipo, meta, medalla, icono).
INSIGNIAS_INICIALES = [
    ("first_asado", "Primer asado", "asados", 1, "bronze", "users"),
    ("ten_asados", "Diez asados", "asados", 10, "silver", "medal"),
    ("silver_jubilee", "Bodas de plata", "asados", 25, "gold", "award"),
    ("half_century", "Medio centenar", "asados", 50, "gold", "trophy"),
    ("first_fire", "Primer fuego", "fire", 1, "bronze", "chef-hat"),
    ("steady_hand", "Mano firme", "fire", 10, "silver", "hand"),
    ("ember_streak", "Racha de brasas", "streak", 3, "bronze", "calendar-check"),
    ("curious_butcher", "Carnicero curioso", "cuts", 5, "silver", "beef"),
    ("globetrotter", "Trotamundos", "places", 5, "silver", "map"),
    ("photographer", "Ojo de fotógrafo", "photos", 10, "bronze", "camera"),
    ("one_year", "Un año de brasas", "tenure", 1, "silver", "cake"),
    ("two_years", "Dos años de brasas", "tenure", 2, "gold", "calendar-heart"),
]


def sembrar(db):
    """Fills EMPTY niveles / insignias with the starting values. Leaves a
    table that already has rows alone. Doesn't commit. Returns how many
    rows it wrote."""
    escritas = 0
    if not db.execute("SELECT 1 FROM niveles LIMIT 1").fetchone():
        for nombre, desde in NIVELES_INICIALES:
            db.execute("INSERT INTO niveles (nombre, desde) VALUES (?, ?)", (nombre, desde))
            escritas += 1
    if not db.execute("SELECT 1 FROM insignias LIMIT 1").fetchone():
        for orden, (id_, nombre, tipo, meta, medalla, icono) in enumerate(INSIGNIAS_INICIALES, start=1):
            db.execute(
                "INSERT INTO insignias (id, nombre, tipo, meta, medalla, icono, activa, orden) "
                "VALUES (?, ?, ?, ?, ?, ?, 1, ?)", (id_, nombre, tipo, meta, medalla, icono, orden))
            escritas += 1
    return escritas


def table_exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def filled(db):
    return (table_exists(db, "niveles") and table_exists(db, "insignias")
            and db.execute("SELECT 1 FROM niveles LIMIT 1").fetchone() is not None
            and db.execute("SELECT 1 FROM insignias LIMIT 1").fetchone() is not None)


# Copied character for character from accounts_schema.sql (comments aside).
STEPS = [
    {
        "describe": "table niveles",
        "is_applied": lambda db: table_exists(db, "niveles"),
        "sql": """
            CREATE TABLE IF NOT EXISTS niveles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nombre TEXT NOT NULL,
                desde REAL NOT NULL UNIQUE CHECK (desde >= 0)
            )
        """,
    },
    {
        "describe": "table insignias",
        "is_applied": lambda db: table_exists(db, "insignias"),
        "sql": """
            CREATE TABLE IF NOT EXISTS insignias (
                id TEXT PRIMARY KEY,
                nombre TEXT NOT NULL COLLATE NOCASE UNIQUE,
                tipo TEXT NOT NULL CHECK (tipo IN ('asados', 'fire', 'cuts', 'places', 'photos', 'streak', 'tenure')),
                meta INTEGER NOT NULL CHECK (meta >= 1 AND meta <= 1000),
                medalla TEXT NOT NULL CHECK (medalla IN ('gold', 'silver', 'bronze')),
                icono TEXT NOT NULL,
                activa INTEGER NOT NULL DEFAULT 1 CHECK (activa IN (0, 1)),
                orden INTEGER NOT NULL
            )
        """,
    },
    {
        # Not SQL but a function: the first fill of both tables.
        "describe": "niveles + insignias: starting values",
        "is_applied": filled,
        "run": sembrar,
    },
]


def count_all_tables(db):
    names = [r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {n: db.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in names}


def main(database):
    print(f"Migration: {MIGRATION_NAME}  ->  {database}")
    print("=" * 62)
    if not os.path.exists(database):
        print(f"ERROR: '{database}' not found - nothing was changed.")
        return 1
    if not backup_database(database=database, backup_dir=backup_dir_for(database)):
        print("ERROR: the backup failed, so the migration was NOT run.")
        return 1
    print()

    db = connect_existing(database)
    db.isolation_level = None  # explicit BEGIN/COMMIT: DDL included, all or nothing
    try:
        if not table_exists(db, "accounts"):
            print("ERROR: this file has no `accounts` table - is it really accounts.db?")
            return 1
        if not table_exists(db, "ajustes_registro"):
            print("ERROR: run migrate_add_backoffice.py first (this one logs into its table).")
            return 1
        before = count_all_tables(db)
        pending = [s for s in STEPS if not s["is_applied"](db)]
        for s in STEPS:
            if s not in pending:
                print(f"  {s['describe']:<44} already present")
        seeded = 0
        if pending:
            db.execute("BEGIN")
            try:
                for s in pending:
                    if "run" in s:
                        seeded = s["run"](db)
                        print(f"  {s['describe']:<44} WRITTEN ({seeded} rows)")
                    else:
                        db.execute(s["sql"])
                        print(f"  {s['describe']:<44} CREATED")
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        after = count_all_tables(db)
        all_applied = all(s["is_applied"](db) for s in STEPS)
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
    finally:
        db.close()

    if not pending:
        print("\nEverything was ALREADY present - this run changed nothing.")

    print()
    print(f"{'table':<24} {'before':>8} {'after':>8}   status")
    print("-" * 62)
    unchanged = True
    for table in sorted(set(before) | set(after)):
        b, a = before.get(table), after.get(table)
        if b is None:
            print(f"{table:<24} {'-':>8} {a:>8}   new table")
        elif b == a:
            print(f"{table:<24} {b:>8} {a:>8}   ok")
        elif table in ("niveles", "insignias") and b == 0:
            # Existed already but empty (created by a newer
            # accounts_schema.sql), and got its first fill now.
            print(f"{table:<24} {b:>8} {a:>8}   first fill")
        else:
            unchanged = False
            print(f"{table:<24} {b:>8} {str(a):>8}   *** CHANGED - INVESTIGATE ***")
    print("-" * 62)
    print(f"integrity_check: {integrity}")

    if unchanged and all_applied and integrity == "ok":
        print(f"\nMigration OK: {MIGRATION_NAME} applied, every existing table untouched.")
        return 0
    print("\nMIGRATION FAILED - restore from the backup printed above.")
    return 1


if __name__ == "__main__":
    # No argument = this site's accounts.db (the relative path the app
    # itself uses). One argument = that file, e.g. a test copy.
    target = sys.argv[1] if len(sys.argv) > 1 else ACCOUNTS_DATABASE
    if len(sys.argv) <= 1 and not os.path.exists(target):
        print(f"No {target} here (fresh checkout?). Nothing done.")
        sys.exit(0)
    try:
        sys.exit(main(target))
    except Exception as e:
        print(f"\nMIGRATION FAILED on {target}: {type(e).__name__}: {e}")
        print("Nothing was committed. The backup printed above is there too.")
        sys.exit(1)
