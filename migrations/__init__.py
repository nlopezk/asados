"""
migrations - every schema change ever made to a live database, in order,
and the runner behind `python manage.py migrate`.

WHY A RUNNER (Dec 2026 architecture review, session 2)
A deploy used to mean typing seven `python3 migrate_xxx.py` commands in
the right order, and the same list was copied into README, WORKFLOW.md,
CLAUDE.md, the release check and the smoke test - five lists to keep in
step. Now a migration is a file in this folder named `mNNN_<what>.py`,
the number IS the order, and one command runs them all:

    python manage.py migrate            # every migration, every database
    python manage.py migrate --list     # what's here, in order
    python manage.py migrate --only 5 path/to/copy.db   # one, on one file

EVERY MIGRATION MODULE HAS
    NAME    what it does, for the report
    TARGET  "groups" (every group's file) or "accounts" (accounts.db)
    main(database) -> 0 OK / 1 failed or refused
Most build main() on engine.run() (see engine.py). Each must be
additive and idempotent: run on a database that already has it, it
changes nothing and says "ALREADY present". That is what makes running
ALL of them on EVERY deploy safe - and running all of them every time
removes the one dangerous judgement call ("does this release need a
migration?").

THE ORDER OF A RUN
Migrations run oldest first. For each one, every target in turn. The
run STOPS at the first failure: later migrations may depend on earlier
ones, and a failed migration means "don't Reload" - the old code keeps
serving safely until the problem is fixed or the backup restored.

A NEW MIGRATION
Copy .claude/skills/new-migration/migration_template.py to the next
number here (the `new-migration` skill walks through it). Two branches
adding a migration at once must agree who takes which number.
"""

import importlib
import os
import pkgutil
import re

from brasa.accounts import ACCOUNTS_DATABASE, registered_group_paths

MODULE_PATTERN = re.compile(r"^m(\d{3})_\w+$")


def discover():
    """Every migration module here, oldest first: [(number, module)].
    Found by file name, so adding a migration is adding a file. Two
    files with the same number are an error, not a coin toss."""
    found = {}
    for info in pkgutil.iter_modules(__path__):
        match = MODULE_PATTERN.match(info.name)
        if not match:
            continue  # engine.py, archive/, ...
        number = int(match.group(1))
        if number in found:
            raise RuntimeError(f"two migrations share number {number:03d}: {found[number].__name__} and {info.name}")
        found[number] = importlib.import_module(f"{__name__}.{info.name}")
    return sorted(found.items())


def targets_for(module, accounts_path=ACCOUNTS_DATABASE):
    """The database files a migration runs on. The REGISTRY decides what
    counts as a group (never a listing of groups/): a stray file there
    is not a group, and a registered group whose file is missing is an
    error that the migration itself reports."""
    if module.TARGET == "accounts":
        return [accounts_path]
    return [path for _, path in registered_group_paths(accounts_path)]


def run_one(module, paths):
    """One migration on the given files. 0 if every file is OK."""
    for path in paths:
        try:
            result = module.main(path)
        except Exception as e:  # anything unexpected: nothing was committed
            print(f"\nMIGRATION FAILED on {path}: {type(e).__name__}: {e}")
            print("Nothing was committed. The backup printed above is there too.")
            result = 1
        print()
        if result != 0:
            return result
    return 0


def run_all(accounts_path=ACCOUNTS_DATABASE, group_paths=None):
    """
    Every migration, oldest first, on accounts.db and every registered
    group. Stops at the first failure. Returns 0 if all went well.

    `group_paths` replaces the registry's list (the smoke test points
    the run at copies this way); `accounts_path` likewise.
    """
    if not os.path.exists(accounts_path):
        print(f"No {accounts_path} here - nothing to migrate.")
        print("A brand-new site starts with `python manage.py create-group ...`,")
        print("whose databases are created with the current schema already.")
        return 0
    migrations = discover()
    for number, module in migrations:
        print(f"### {number:03d} - {module.NAME}")
        if module.TARGET == "accounts":
            paths = [accounts_path]
        else:
            paths = group_paths if group_paths is not None else targets_for(module, accounts_path)
        result = run_one(module, paths)
        if result != 0:
            print(f"STOPPED at migration {number:03d}. Do NOT Reload the web app;")
            print("fix the problem above (or restore the backup it printed) first.")
            return result
    print(f"All {len(migrations)} migrations OK on every database.")
    return 0


def find(number_or_name):
    """One migration by its number ("5", "005") or part of its name."""
    wanted = str(number_or_name)
    for number, module in discover():
        if wanted.isdigit():
            if int(wanted) == number:
                return module
        elif wanted in module.__name__.rsplit(".", 1)[-1]:
            return module
    return None
