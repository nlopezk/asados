# =====================================================================
# migrations/m006_add_backoffice.py (was migrate_add_backoffice.py)
# Adds what the BACKOFFICE needs to an EXISTING accounts.db, without
# touching anything already in it:
#   * accounts.is_staff       - who may open /backoffice
#   * categorias              - every scored option and its weight
#   * ajustes_registro        - the log of every backoffice change
# and fills `categorias` ONCE with the values config.py had until now.
#
# ---------------------------------------------------------------------
# WHY
# ---------------------------------------------------------------------
# The scoring weights (how much "Gas" or "Comensal" is worth) used to be
# Python dictionaries in config.py: changing one meant editing code and
# deploying. They now live in the site-wide accounts.db, and staff
# change them from the backoffice. The FORMULA stays in config.py (it
# runs through eval(), safe only because a developer writes it). The
# decision and its alternatives: docs/adr/0004-scoring-settings-live-in-the-database.md.
#
# THIS MIGRATION RUNS ON accounts.db, NOT ON THE GROUP FILES. It's the
# first one to do so: every earlier migration changed groups/<slug>.db.
# The settings are site-wide (one set for every group), so they belong
# in the one site-wide file - which the app already opens on every
# request and brasa/backup_db.py already backs up.
#
# ---------------------------------------------------------------------
# THE STARTING VALUES (VALORES_INICIALES below)
# ---------------------------------------------------------------------
# Copied by hand from config.py as it stood on 2026-12-17, the day they
# moved. They are written into `categorias` only if that table is EMPTY
# - from then on the backoffice owns them, and re-running this script
# must never overwrite a weight somebody changed there. They're also
# what a brand-new install starts with (brasa/commands/groups.py calls
# sembrar() below when it creates a fresh accounts.db).
#
# Like every shipped migration, this file must never be edited once
# released - so these numbers stay a faithful record of the values on
# the day of the move, whatever the backoffice says later.
#
# ---------------------------------------------------------------------
# HOW THIS SCRIPT STAYS SAFE (the same rules every migration here follows)
# ---------------------------------------------------------------------
#   * ADDITIVE ONLY - two new tables, one new column with a DEFAULT, one
#     index. The only data written is the first fill of `categorias`.
#   * IDEMPOTENT - every step checks first; a second run changes nothing
#     and says so. It WILL be run again: every deploy runs every migration.
#   * ALL OR NOTHING - one transaction.
#   * BACKS UP FIRST (backup_dir_for(), next to the file), refuses to run
#     if the backup fails.
#   * PROVES NOTHING WAS LOST - every table's row count before and after.
#   * Does NOT read accounts_schema.sql or import app.py.
#
# ---------------------------------------------------------------------
# USAGE
# ---------------------------------------------------------------------
#   python manage.py migrate                         # -> part of every run (see migrations/__init__.py)
#   python manage.py migrate --only 6 path/to/copy.db  # -> this one, on one isolated copy
#
# ON PYTHONANYWHERE: backup -> git pull -> run every migration (this one
# included) -> THEN Reload. Reload first and the new code asks for a
# `categorias` table that isn't there yet: every asado form would error.
# =====================================================================

from migrations.engine import column_exists, index_exists, run, table_exists

NAME = "backoffice (accounts.is_staff, categorias, ajustes_registro)"

# Tells the smoke test's --real-copy run (which runs every deploy
# migration on copies) to aim this one at the copy of accounts.db, not
# at each group's file like every older migration.
TARGET = "accounts"

# ---------------------------------------------------------------------
# The values config.py had on 2026-12-17, in its own order.
# (variable, nombre, peso, icono, abre_cortes)
# ---------------------------------------------------------------------
VALORES_INICIALES = [
    # Tipo de Carne (was TIPO_CARNE_WEIGHTS + ICONOS_TIPO_CARNE +
    # CATEGORIAS_CON_DESPIECE)
    ("carne", "Corte de Vacuno (Lomo, Tira, Vacío)", 1, None, 1),
    ("carne", "Cordero", 1, "🐑", 0),
    ("carne", "Corte de Cerdo", 0.7, "🐖", 0),
    ("carne", "Bifes Vacuno o similar", 1, "🥩", 0),
    ("carne", "Chuleta de Cerdo o similar", 0.7, "🍖", 0),
    ("carne", "Pollo", 0.3, "🍗", 0),
    ("carne", "Embutidos (Chori, Morcilla)", 0.3, "🌭", 0),
    ("carne", "Hamburguesa casera", 0.3, "🍔", 0),
    ("carne", "Pescados", 0.2, "🐟", 0),
    # Cocción (was COCCION_WEIGHTS)
    ("coccion", "Leña y/o Carbón", 1, None, 0),
    ("coccion", "Ahumado", 0.8, None, 0),
    ("coccion", "Gas", 0.7, None, 0),
    # Superficie (was SUPERFICIE_WEIGHTS)
    ("superficie", "Parrilla", 1, None, 0),
    ("superficie", "Espada estática", 1, None, 0),
    ("superficie", "Kanka", 1, None, 0),
    ("superficie", "Plancha o Sartén", 0.7, None, 0),
    ("superficie", "Disco", 0.5, None, 0),
    ("superficie", "Horno de barro", 0, None, 0),
    # Local (was LOCAL_WEIGHTS)
    ("local", "Casa o Particular", 1, None, 0),
    ("local", "Restaurante o Parrilla comercial", 0.5, None, 0),
    # Rol (was ROL_WEIGHTS)
    ("rol", "Asador", 1, None, 0),
    ("rol", "Co-parrillero", 0.8, None, 0),
    ("rol", "Comensal", 0.7, None, 0),
]


def sembrar(db):
    """Writes VALORES_INICIALES into an EMPTY categorias table (orden =
    position within its variable). Does nothing if the table already has
    rows - the backoffice owns them from then on. Doesn't commit: the
    caller's transaction decides."""
    if db.execute("SELECT 1 FROM categorias LIMIT 1").fetchone():
        return 0
    orden = {}
    for variable, nombre, peso, icono, abre_cortes in VALORES_INICIALES:
        orden[variable] = orden.get(variable, 0) + 1
        db.execute(
            "INSERT INTO categorias (variable, nombre, peso, icono, abre_cortes, activa, orden) "
            "VALUES (?, ?, ?, ?, ?, 1, ?)",
            (variable, nombre, peso, icono, abre_cortes, orden[variable]),
        )
    return len(VALORES_INICIALES)


def categorias_filled(db):
    return table_exists(db, "categorias") and db.execute("SELECT 1 FROM categorias LIMIT 1").fetchone() is not None


# Copied character for character from accounts_schema.sql (comments aside).
STEPS = [
    {
        "describe": "column accounts.is_staff",
        "is_applied": lambda db: column_exists(db, "accounts", "is_staff"),
        "sql": "ALTER TABLE accounts ADD COLUMN is_staff INTEGER NOT NULL DEFAULT 0 CHECK (is_staff IN (0, 1))",
    },
    {
        "describe": "table categorias",
        "is_applied": lambda db: table_exists(db, "categorias"),
        "sql": """
            CREATE TABLE IF NOT EXISTS categorias (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                variable TEXT NOT NULL CHECK (variable IN ('carne', 'coccion', 'superficie', 'local', 'rol')),
                nombre TEXT NOT NULL COLLATE NOCASE,
                peso REAL NOT NULL CHECK (peso >= 0 AND peso <= 10),
                icono TEXT,
                abre_cortes INTEGER NOT NULL DEFAULT 0 CHECK (abre_cortes IN (0, 1)),
                activa INTEGER NOT NULL DEFAULT 1 CHECK (activa IN (0, 1)),
                orden INTEGER NOT NULL,
                UNIQUE (variable, nombre)
            )
        """,
    },
    {
        "describe": "table ajustes_registro",
        "is_applied": lambda db: table_exists(db, "ajustes_registro"),
        "sql": """
            CREATE TABLE IF NOT EXISTS ajustes_registro (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                account_id INTEGER REFERENCES accounts (id) ON DELETE SET NULL,
                actor TEXT NOT NULL,
                seccion TEXT NOT NULL,
                objeto TEXT NOT NULL,
                campo TEXT NOT NULL,
                antes TEXT,
                despues TEXT
            )
        """,
    },
    {
        "describe": "index idx_ajustes_registro_account_id",
        "is_applied": lambda db: index_exists(db, "idx_ajustes_registro_account_id"),
        "sql": "CREATE INDEX IF NOT EXISTS idx_ajustes_registro_account_id ON ajustes_registro (account_id)",
    },
    {
        # Not SQL text but a function: the first fill of categorias.
        "describe": "categorias: starting values (config.py)",
        "is_applied": categorias_filled,
        "run": lambda db: f"WRITTEN ({sembrar(db)} rows)",
    },
]


def refuse_group_file(db):
    """Pointed at a GROUP file by mistake? Refuse rather than add tables
    to the wrong file."""
    if not table_exists(db, "accounts"):
        return "ERROR: this file has no `accounts` table - is it really accounts.db?"
    return None


def main(database):
    return run(database, NAME, STEPS, refuse=refuse_group_file, fills=("categorias",))
