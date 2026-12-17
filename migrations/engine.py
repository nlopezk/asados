"""
migrations/engine.py - what EVERY migration does, written once.

WHY THIS EXISTS (Dec 2026 architecture review, session 2)
Each migration used to carry its own ~80-line copy of the same routine:
back up, open, check, apply in one transaction, count every table
before and after, integrity check, print the verdict. The copies had
already drifted (one checked foreign keys, one didn't; two listed the
tables to count by hand and missed newer ones). Now a migration only
says WHAT it changes - a list of steps - and this module does the rest
the same way every time.

A STEP is a small dict:

    {"describe":   "table asado_fotos",          # what the report calls it
     "is_applied": lambda db: table_exists(db, "asado_fotos"),
     "sql":        "CREATE TABLE IF NOT EXISTS asado_fotos (...)"}

or, for something SQL alone can't say (filling a new table with its
starting values, marking rows), "run" instead of "sql": a function that
gets the open connection, does its writes, and returns the text to show
in the report ("WRITTEN (12 rows)").

THE RULES THE ENGINE KEEPS (each was a lesson; see CLAUDE.md):
  * Back up FIRST, with SQLite's own backup (never a file copy). No
    backup, no migration: the backup is the undo button.
  * Open with connect_existing(): a typo in a path must be an error,
    never a new empty database that then "migrates successfully".
  * Only the steps not yet applied run, all inside ONE transaction
    (explicit BEGIN, because Python's sqlite3 would otherwise commit
    each CREATE/ALTER on its own), with a foreign-key check before
    COMMIT so a violation can still be rolled back. Run it twice and
    the second run changes nothing and says so.
  * Every table is counted before and after - discovered from the file
    itself, not listed by hand, so a newer table can't be left out of
    the proof. Any count that moves is a FAILURE, except a table the
    migration says it fills (`fills`) going from empty to its first
    rows.
"""

import os

from brasa.accounts import connect_existing
from brasa.backup_db import backup_database, backup_dir_for


# ---------------------------------------------------------------------
# Small questions every migration asks about the file it's looking at.
# ---------------------------------------------------------------------
def table_exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone() is not None


def column_exists(db, table, column):
    return any(r[1] == column for r in db.execute(f"PRAGMA table_info({table})"))


def index_exists(db, name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type = 'index' AND name = ?", (name,)).fetchone() is not None


def count_all_tables(db):
    """Row count for EVERY table in the file, discovered from
    sqlite_master. (Table names come from the file itself, never from
    input, which is why pasting them into the SQL is safe here.)"""
    names = [r[0] for r in db.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {n: db.execute(f"SELECT COUNT(*) FROM {n}").fetchone()[0] for n in names}


# ---------------------------------------------------------------------
# THE ROUTINE
# ---------------------------------------------------------------------
def run(database, name, steps, *, refuse=None, fills=(), summary=None):
    """
    Applies `steps` to `database`. Returns 0 (OK, or already applied)
    or 1 (refused or failed - nothing committed, and the backup it
    printed is there to restore from).

      name     the migration's name, for the report
      refuse   optional: a function(db) returning a message when this
               file must NOT be migrated (the wrong kind of database, or
               data that has to be fixed by hand first), else None
      fills    tables a "run" step may fill for the first time; going
               from 0 rows to some is reported as "first fill", not as
               a change
      summary  optional: a function(db) returning one extra line for
               the report (e.g. "asados by status: ...")
    """
    print(f"Migration: {name}  ->  {database}")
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
        problem = refuse(db) if refuse else None
        if problem:
            print(problem)
            return 1
        before = count_all_tables(db)
        # Decided ONCE, before anything runs: a later step can't be
        # skipped because an earlier one in the same run "applied" it.
        pending = [s for s in steps if not s["is_applied"](db)]
        for s in steps:
            if s not in pending:
                print(f"  {s['describe']:<44} already present")
        if pending:
            db.execute("BEGIN")
            try:
                for s in pending:
                    if "run" in s:
                        print(f"  {s['describe']:<44} {s['run'](db)}")
                    else:
                        db.execute(s["sql"])
                        print(f"  {s['describe']:<44} CREATED")
                violations = db.execute("PRAGMA foreign_key_check").fetchall()
                if violations:
                    raise RuntimeError(f"foreign_key_check failed: {violations}")
                db.execute("COMMIT")
            except Exception:
                db.execute("ROLLBACK")
                raise
        after = count_all_tables(db)
        all_applied = all(s["is_applied"](db) for s in steps)
        integrity = db.execute("PRAGMA integrity_check").fetchone()[0]
        extra = summary(db) if summary else None
    finally:
        db.close()

    if not pending:
        print("\nEverything was ALREADY present - this run changed nothing.")

    # --- prove nothing was lost ---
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
        elif table in fills and b == 0:
            print(f"{table:<24} {b:>8} {a:>8}   first fill")
        else:
            unchanged = False
            print(f"{table:<24} {b:>8} {str(a):>8}   *** CHANGED - INVESTIGATE ***")
    print("-" * 62)
    if extra:
        print(extra)
    print(f"integrity_check: {integrity}")
    if unchanged and all_applied and integrity == "ok":
        print(f"\nMigration OK: {name} applied, every existing table untouched.")
        return 0
    print("\nMIGRATION FAILED - restore from the backup printed above.")
    return 1
