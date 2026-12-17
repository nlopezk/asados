# =====================================================================
# migrations/m007_add_perfil_ajustes.py (was migrate_add_perfil_ajustes.py)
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
# ajustes_perfil.py). Same reasoning as m006_add_backoffice.py and
# docs/adr/0004-scoring-settings-live-in-the-database.md.
#
# RUNS ON accounts.db (TARGET = "accounts"), like m006_add_backoffice.py,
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
# starts with (brasa/commands/groups.py calls sembrar()). Like every shipped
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
#   python manage.py migrate                         # -> part of every run (see migrations/__init__.py)
#   python manage.py migrate --only 7 path/to/copy.db  # -> this one, on one isolated copy
#
# ON PYTHONANYWHERE: backup -> git pull -> run every migration (this one
# included) -> THEN Reload. Reload first and every profile page errors
# ("no such table: niveles").
# =====================================================================

from migrations.engine import run, table_exists

NAME = "profile settings (niveles, insignias)"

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
        "run": lambda db: f"WRITTEN ({sembrar(db)} rows)",
    },
]


def refuse_wrong_file(db):
    """Only accounts.db, and only after migration 006 (whose change log
    this one's settings write into)."""
    if not table_exists(db, "accounts"):
        return "ERROR: this file has no `accounts` table - is it really accounts.db?"
    if not table_exists(db, "ajustes_registro"):
        return "ERROR: run migration 006 (backoffice) first - this one logs into its table."
    return None


def main(database):
    return run(database, NAME, STEPS, refuse=refuse_wrong_file, fills=("niveles", "insignias"))
