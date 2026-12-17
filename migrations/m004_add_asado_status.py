# =====================================================================
# migrations/m004_add_asado_status.py (was migrate_add_asado_status.py)
# Adds the `status` column to the asados table ('planificado' or
# 'confirmado') in EXISTING databases, without touching anything else.
#
# ---------------------------------------------------------------------
# WHY
# ---------------------------------------------------------------------
# Asados can now be added ahead of time (the calendar, issue #5). Plans
# change, so an asado dated in the future is an "Asado Planificado": it
# earns NO points and appears in no standings until a member saves it on
# or after its date, which confirms it (issue #17, GLOSSARY.md,
# docs/adr/0001-planned-asados-score-on-confirmation.md). The app needs
# to remember which asados are confirmed, hence this column.
#
# WHAT EXISTING ASADOS BECOME - the one judgement in this migration:
#   * dated TODAY OR EARLIER -> 'confirmado'. That's every asado the
#     group has actually held, so every points total, the standings and
#     the charts come out EXACTLY as they were before this migration.
#   * dated AFTER TODAY      -> 'planificado'. Before this feature, the
#     app accepted future dates and scored them straight away; such an
#     asado hasn't happened yet, so by the new rule it doesn't count yet.
#     The script prints how many it marked and which ones, so you can
#     check that number on PythonAnywhere (normally 0).
# "Today" is Chile's date (asado_record.today()), the same one the app
# uses, so this script and the app agree on where "the future" starts.
#
# ---------------------------------------------------------------------
# HOW THIS SCRIPT STAYS SAFE (the same rules every migration here follows)
# ---------------------------------------------------------------------
#   * ADDITIVE ONLY - one new column with a DEFAULT, which SQLite can add
#     in place (ALTER TABLE ... ADD COLUMN) without rebuilding the table
#     or moving a single row. The only data it writes is that column's
#     value for future-dated asados.
#   * IDEMPOTENT - if the column is already there, it does nothing at all
#     (it does NOT re-mark anything: from then on the APP owns the
#     column, and a re-run must never overwrite what members confirmed).
#     It WILL be run again: every deploy runs every migration.
#   * ALL OR NOTHING - one transaction; a failure leaves the file as it was.
#   * BACKS UP FIRST, next to the database (backup_dir_for()), and refuses
#     to run if the backup fails.
#   * PROVES NOTHING WAS LOST - every table's row count, before and after.
#   * Does NOT read schema.sql (it starts with DROP TABLE) and does NOT
#     import app.py. It imports asado_record only for today(); that module
#     uses nothing outside Python's standard library, so this still runs
#     on PythonAnywhere without activating the virtualenv.
#
# ---------------------------------------------------------------------
# USAGE
# ---------------------------------------------------------------------
#   python manage.py migrate                         # -> part of every run (see migrations/__init__.py)
#   python manage.py migrate --only 4 path/to/copy.db  # -> this one, on one isolated copy
#
# ON PYTHONANYWHERE: backup -> git pull -> run every migration (this one
# included) -> THEN Reload. Reload first and the new code asks for a
# column that isn't there yet: every page with asados would error.
# =====================================================================

from brasa.asado_record import today
from migrations.engine import run

NAME = "asados.status (planificado / confirmado)"
TARGET = "groups"

# Copied character for character from schema.sql's asados table.
ADD_COLUMN_SQL = (
    "ALTER TABLE asados ADD COLUMN status TEXT NOT NULL DEFAULT 'confirmado' "
    "CHECK (status IN ('planificado', 'confirmado'))"
)


def has_status_column(db):
    """True if asados already has a `status` column - read from
    PRAGMA table_info, SQLite's own description of the table."""
    return any(col[1] == "status" for col in db.execute("PRAGMA table_info(asados)"))


def mark_planned(db):
    """Asados dated after today (Chile's date) become 'planificado';
    the column's DEFAULT already made every other one 'confirmado'.
    Runs only in the same run that adds the column: once the column
    exists, the app owns it and nothing here re-marks anything."""
    cutoff = today().isoformat()
    planned = db.execute(
        "SELECT id, date, nombre FROM asados WHERE date > ? ORDER BY date", (cutoff,)
    ).fetchall()
    db.execute("UPDATE asados SET status = 'planificado' WHERE date > ?", (cutoff,))
    lines = [f"{len(planned)} (dated after {cutoff})"]
    lines += [f"      #{asado_id}  {asado_date}  {nombre}" for asado_id, asado_date, nombre in planned]
    return "\n".join(lines)


STEPS = [
    {"describe": "status column on asados", "is_applied": has_status_column, "sql": ADD_COLUMN_SQL},
    {"describe": "future asados -> planificado", "is_applied": has_status_column, "run": mark_planned},
]


def status_counts(db):
    counts = dict(db.execute("SELECT status, COUNT(*) FROM asados GROUP BY status").fetchall())
    return f"asados by status: {counts}"


def main(database):
    return run(database, NAME, STEPS, summary=status_counts)
