"""
manage.py - every terminal command for this app, in one place.

    python manage.py --help                  what's here
    python manage.py <command> --help        how one command is used

Run it from the project folder (where app.py is), on your PC or in a
PythonAnywhere Bash console (there: `python3`). It works on the data
files in the CURRENT folder - accounts.db, groups/, backups/ - exactly
like the app does.

WHY ONE FILE (Dec 2026 architecture review, session 2)
There used to be a separate script per job (manage_groups.py,
create_user.py, backup_db.py, seed_random_asados.py, cleanup_fotos.py,
and a migrate_*.py per schema change), each with its own way of taking
arguments, all loose in the root folder. Now this file only READS the
command line and calls a plain function that does the work (in
brasa/commands/, brasa/backup_db.py and migrations/). Those functions
are what the smoke test calls too, so the test and the terminal run
exactly the same code.

Like every script here, it never imports app.py: nothing typed in a
terminal should start the web app or depend on its request machinery.
"""

import argparse
import sys


def cmd_migrate(args):
    import migrations
    if args.list:
        for number, module in migrations.discover():
            print(f"{number:03d}  {module.TARGET:<8}  {module.NAME}")
        return 0
    if args.only is not None:
        module = migrations.find(args.only)
        if module is None:
            print(f"No migration matches '{args.only}' (python manage.py migrate --list).")
            return 1
        paths = args.paths or migrations.targets_for(module)
        return migrations.run_one(module, paths)
    if args.paths:
        print("Paths go with --only (one migration on one copy). To migrate the")
        print("real databases, run `python manage.py migrate` with no paths.")
        return 1
    return migrations.run_all()


def cmd_backup(args):
    from brasa.backup_db import backup_everything
    return backup_everything(args.retention_days)


def cmd_create_group(args):
    from brasa.commands import groups
    return groups.create(args.slug, args.name, args.admin_username, args.admin_password, args.admin_name)


def cmd_groups(args):
    from brasa.commands import groups
    result = groups.list_groups()
    groups.list_staff()
    return result


def cmd_rename_group(args):
    from brasa.commands import groups
    return groups.rename(args.slug, args.name)


def cmd_staff(args):
    from brasa.commands import groups
    return groups.set_staff(args.username, args.value)


def cmd_create_staff(args):
    from brasa.commands import groups
    return groups.create_staff(args.username, args.password)


def cmd_create_user(args):
    from brasa.commands import users
    return users.create_user(args.slug, args.username, args.password, args.name, args.role)


def cmd_seed(args):
    from brasa.commands import seed
    if args.count < 1:
        print("Error: <count> must be at least 1.")
        return 1
    seed.seed_random_asados(args.slug, args.count)
    return 0


def cmd_cleanup_fotos(args):
    from brasa.commands import fotos_cleanup
    return fotos_cleanup.main(delete=args.delete)


def build_parser():
    """The command line, described once. argparse writes the --help text
    and the error messages from this, so they can't go stale."""
    parser = argparse.ArgumentParser(
        prog="python manage.py",
        description="Brasa: commands for the site owner (run from the project folder).",
    )
    sub = parser.add_subparsers(dest="command", metavar="<command>", required=True)

    def add(name, func, help_text):
        p = sub.add_parser(name, help=help_text, description=help_text)
        p.set_defaults(func=func)
        return p

    # --- deploys ---
    p = add("migrate", cmd_migrate,
            "apply every schema migration to accounts.db and every group (run on EVERY deploy, before Reload)")
    p.add_argument("--list", action="store_true", help="only list the migrations, in order")
    p.add_argument("--only", metavar="N", help="run just migration N (number or part of its name)")
    p.add_argument("paths", nargs="*", help="with --only: the database file(s) to run it on, e.g. a test copy")

    p = add("backup", cmd_backup, "back up accounts.db and every group, into backups/")
    p.add_argument("retention_days", nargs="?", type=int, default=14,
                   help="delete backups older than this many days (default 14)")

    # --- groups and people ---
    p = add("create-group", cmd_create_group, "create a NEW group: its empty database and its first admin")
    p.add_argument("slug", help="permanent short id: lowercase letters, digits, hyphens (e.g. los-del-sur)")
    p.add_argument("name", help='the group\'s name, e.g. "Los del Sur"')
    p.add_argument("admin_username")
    p.add_argument("admin_password")
    p.add_argument("admin_name", help='the admin\'s display name, e.g. "Don Pedro"')

    add("groups", cmd_groups, "list the groups, their member counts and export tokens, and the staff")

    p = add("rename-group", cmd_rename_group, "change a group's display name (the slug never changes)")
    p.add_argument("slug")
    p.add_argument("name")

    p = add("create-user", cmd_create_user, "add a login to a group (admins can also do this from /config)")
    p.add_argument("slug", help="the group (see `python manage.py groups`)")
    p.add_argument("username", help="unique across the whole site")
    p.add_argument("password")
    p.add_argument("name", help='display name, e.g. "Don Nicola"')
    p.add_argument("role", nargs="?", default="normal", choices=["normal", "admin"])

    p = add("staff", cmd_staff, "turn the backoffice (staff) flag on or off for a login")
    p.add_argument("username")
    p.add_argument("value", choices=["on", "off"])

    p = add("create-staff", cmd_create_staff, "create a login that only opens the backoffice (no group)")
    p.add_argument("username")
    p.add_argument("password")

    # --- testing and housekeeping ---
    p = add("seed", cmd_seed, "fill a TEST group with random asados (never a real group)")
    p.add_argument("slug")
    p.add_argument("count", type=int)

    p = add("cleanup-fotos", cmd_cleanup_fotos, "list photos on Cloudinary that no asado uses")
    p.add_argument("--delete", action="store_true", help="after listing, ask and then delete them")

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
