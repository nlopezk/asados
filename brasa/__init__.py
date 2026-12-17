"""
brasa - the app's own code, as one Python package.

WHY A PACKAGE (Dec 2026 architecture review, session 2)
Before, every module sat in the repo's root folder next to the
migrations, the command-line scripts, the schemas and the cow drawing:
about fifty files in one place, with nothing saying which were the app
and which were tools. Now the root holds only what you run or read
(app.py, manage.py, the docs), and the code lives here:

  brasa/            the modules the web app is built from
  brasa/commands/   what `python manage.py <command>` runs
  migrations/       the schema migrations (+ their shared engine)
  db/               schema.sql and accounts_schema.sql
  tools/cow/        the cow drawing and its two build/check scripts

Code imports a module as `from brasa import accounts` (or
`from brasa.accounts import connect_existing`). app.py stays in the
root because PythonAnywhere's WSGI file imports it from there.

ROOT is the repository's folder, found from THIS file's location, so a
file that ships with the code (a schema) is found wherever the process
was started from - the smoke test, for one, runs from a temporary
folder. The DATA files (accounts.db, groups/, backups/, secret_key.txt,
cloudinary.txt) are different on purpose: they are looked up in the
current working folder, which on PythonAnywhere the WSGI file sets with
os.chdir(), and which keeps test runs away from the real data.
"""

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB_DIR = ROOT / "db"
