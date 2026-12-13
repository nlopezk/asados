# =====================================================================
# smoke_test.py  (part of the `smoke-test` Claude skill)
# One reusable "is it really done?" check for the whole app, replacing
# the ad-hoc test_client() scripts that used to be rewritten from
# scratch after every change.
#
#   python .claude/skills/smoke-test/smoke_test.py              # functional checks
#   python .claude/skills/smoke-test/smoke_test.py --real-copy  # + every page against a COPY of your real data
#   python .claude/skills/smoke-test/smoke_test.py --browser    # + Playwright layout sweep
#   python .claude/skills/smoke-test/smoke_test.py --all        # everything
#   (--keep leaves the throwaway folder behind so you can poke at it)
#
# Exit code 0 = every check passed, 1 = at least one FAIL.
#
# ---------------------------------------------------------------------
# THE ONE RULE THIS FILE IS BUILT AROUND: IT NEVER TOUCHES REAL DATA
# ---------------------------------------------------------------------
# CLAUDE.md says "a new script -> never import app". This file HAS to
# import app (that's the only way to drive it with test_client()), so
# it's the one deliberate exception, and it earns it like this:
#   1. Before importing anything from the project, it chdir()s into a
#      brand-new empty temp folder. app.py finds accounts.db, groups/,
#      backups/ and secret_key.txt by RELATIVE path (see CLAUDE.md,
#      "How the live deployment is actually wired up"), so from in
#      there every one of them resolves to a throwaway file.
#   2. It ALSO overwrites app.py's module-level path settings with
#      absolute temp paths (app.py keeps them module-level precisely so
#      a test can do this) - belt and braces, in case a path ever stops
#      being relative.
#   3. --real-copy never opens your real files for writing: it copies
#      them with SQLite's own backup API (same reason as backup_db.py -
#      a consistent snapshot, not a raw file copy) into the temp folder
#      and only ever runs GET requests against the copy.
#   4. At the very end it fingerprints (size + SHA-256) every real
#      database file it can see and FAILS LOUDLY if any changed during
#      the run. That's the proof, rather than trusting points 1-3.
# =====================================================================

import argparse
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import sys
import tempfile
import threading
import traceback
import secrets
import urllib.error
from pathlib import Path
from urllib.parse import unquote, urlparse

# .claude/skills/smoke-test/smoke_test.py -> up three folders is the repo.
REPO_ROOT = Path(__file__).resolve().parents[3]

# Windows consoles default to a legacy code page and would crash on the
# Spanish text (ñ, á) that app.py prints or that error messages contain.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Routes that are allowed to answer WITHOUT a login. Exactly the three
# legitimate exceptions CLAUDE.md lists (plus Flask's own /static).
# Anything else that answers an anonymous request is a bug - the v1.0.0
# audit found /api/points sitting unprotected exactly like that.
PUBLIC_ENDPOINTS = {"static", "login", "logout", "base_asados_csv_export"}

# Viewport widths for the --browser sweep. The navbar breakpoint and the
# pixel just above it are ADDED at run time (navbar_breakpoint() reads
# the number out of style.css), so this list can't go stale when the
# breakpoint moves - a hard-coded 1168/1169 here did exactly that.
SWEEP_WIDTHS = [320, 375, 480, 768, 1024, 1280, 1440, 1600]

# The browser sweep runs with this as the logged-in display name: longer
# than .nav-username's 14ch cap, i.e. the WORST case for the navbar's
# width. The 1168px breakpoint was once measured with a 4-letter name
# and failed for everyone with a longer one.
LONG_DISPLAY_NAME = "Administrador Con Un Nombre Larguisimo"

# Same idea for the GROUP's name, which sits in the header since Brasa
# (3.0.0): longer than .nav-group-name's 18ch cap.
LONG_GROUP_NAME = "Parrilla de los Amigos de Siempre del Barrio"


def navbar_breakpoint():
    """The max-width of the @media block that turns on .nav-toggle (the
    hamburger) - i.e. the navbar's breakpoint, read from style.css."""
    css = (REPO_ROOT / "static" / "style.css").read_text(encoding="utf-8")
    blocks = re.split(r"(?=@media\s*\()", css)
    for block in blocks:
        m = re.match(r"@media\s*\(max-width:\s*(\d+)px\)", block)
        if m and re.search(r"\.nav-toggle\s*\{\s*display:\s*block", block):
            return int(m.group(1))
    raise RuntimeError("couldn't find the navbar's @media block in style.css")


# ---------------------------------------------------------------------
# REPORTING - every check goes through check(), so the summary at the
# end can't miss one.
# ---------------------------------------------------------------------
RESULTS = []  # (status, section, name, detail)
SECTION = ["setup"]


def section(name):
    SECTION[0] = name
    print(f"\n== {name} " + "=" * max(0, 60 - len(name)))


def check(name, ok, detail=""):
    status = "PASS" if ok else "FAIL"
    RESULTS.append((status, SECTION[0], name, detail))
    line = f"  [{status}] {name}"
    if detail and not ok:
        line += f"\n         -> {detail}"
    print(line)
    return ok


def note(name, detail=""):
    """Not a failure - something worth a human glance (e.g. a route this
    script doesn't know how to build a URL for yet)."""
    RESULTS.append(("NOTE", SECTION[0], name, detail))
    print(f"  [NOTE] {name}" + (f" - {detail}" if detail else ""))


# ---------------------------------------------------------------------
# SAFETY NET: fingerprint the real files before and after
# ---------------------------------------------------------------------
def real_data_files():
    files = [REPO_ROOT / "accounts.db", REPO_ROOT / "asados.db"]
    files += sorted((REPO_ROOT / "groups").glob("*.db")) if (REPO_ROOT / "groups").exists() else []
    return [f for f in files if f.exists()]


def fingerprint(paths):
    out = {}
    for p in paths:
        h = hashlib.sha256(p.read_bytes()).hexdigest()
        out[str(p)] = (p.stat().st_size, h)
    return out


# ---------------------------------------------------------------------
# BUILDING THE THROWAWAY SITE
# ---------------------------------------------------------------------
def build_throwaway_site():
    """Two groups (so isolation can be tested), each with an admin, and
    group A also gets a normal user (so admin-only can be tested).
    Uses the project's OWN creation code (manage_groups.create and
    accounts.create_member_account) rather than hand-written INSERTs,
    so this also exercises the real "new group" path."""
    import manage_groups
    from accounts import connect_existing, create_member_account, find_group_by_slug, group_db_path
    from werkzeug.security import generate_password_hash

    quiet = io.StringIO()  # manage_groups prints friendly messages; keep the report readable
    with contextlib.redirect_stdout(quiet):
        rc_a = manage_groups.create("grupo-a", "Grupo A", "admin_a", "pw-a", "Admin A")
        rc_b = manage_groups.create("grupo-b", "Grupo B", "admin_b", "pw-b", "Admin B")
    check("manage_groups.py create works for two fresh groups", rc_a == 0 and rc_b == 0, quiet.getvalue())

    accounts_db = connect_existing("accounts.db")
    group_a = find_group_by_slug(accounts_db, "grupo-a")
    group_db = connect_existing(group_db_path("grupo-a"))
    _, normal_member_id = create_member_account(
        accounts_db, group_db, group_a["id"], "normal_a",
        generate_password_hash("pw-n"), "Normal A", "normal",
    )
    admin_a_member = group_db.execute("SELECT id FROM users WHERE username = 'admin_a'").fetchone()["id"]
    tokens = {r["slug"]: r["export_token"] for r in accounts_db.execute("SELECT slug, export_token FROM asado_groups")}
    group_db.close()
    accounts_db.close()
    return {"admin_a": admin_a_member, "normal_a": normal_member_id, "tokens": tokens}


def import_app(tmp):
    """Import app.py from INSIDE the temp folder, then pin its paths to
    absolute temp paths as well (point 2 of the header)."""
    sys.path.insert(0, str(REPO_ROOT))
    import app as app_module
    app_module.ACCOUNTS_DATABASE = os.path.join(tmp, "accounts.db")
    app_module.GROUPS_DIR = os.path.join(tmp, "groups")
    app_module.BACKUP_ROOT = os.path.join(tmp, "backups")
    app_module.app.config["TESTING"] = True
    # The Secure cookie flag is switched on by an env var (see CLAUDE.md);
    # the test client talks plain http, where a Secure cookie would never
    # be sent back and every login would silently "not stick".
    app_module.app.config["SESSION_COOKIE_SECURE"] = False
    for p in (app_module.ACCOUNTS_DATABASE, app_module.GROUPS_DIR, app_module.BACKUP_ROOT):
        if not os.path.abspath(p).startswith(os.path.abspath(tmp)):
            raise SystemExit(f"REFUSING TO RUN: {p} is outside the temp folder")
    return app_module


# ---------------------------------------------------------------------
# SMALL HTTP HELPERS
# ---------------------------------------------------------------------
def csrf(client):
    """The current session's CSRF token. login() calls session.clear(),
    which throws the old token away, so this always makes one cheap
    request first (any request runs ensure_csrf_token()) and then reads
    whatever the session holds now."""
    client.get("/login")
    with client.session_transaction() as s:
        return s["csrf_token"]


def login(client, username, password, next_url=None):
    client.get("/login")
    url = "/login" + (f"?next={next_url}" if next_url else "")
    return client.post(url, data={"username": username, "password": password, "csrf_token": csrf(client)})


def form_token(client):
    """The one-shot token /asado/new embeds in its form (see
    issue_form_token() in app.py). Read out of the rendered HTML, exactly
    as a browser would submit it."""
    html = client.get("/asado/new").get_data(as_text=True)
    m = re.search(r'name="form_token"\s+value="([^"]+)"', html) or re.search(r'value="([^"]+)"\s+name="form_token"', html)
    return m.group(1) if m else None


def url_for_rule(flask_app, rule, samples):
    """Builds a real URL for a route, filling <int:...> arguments from
    `samples`. Returns None if the route needs an argument we have no
    sample for - reported as a NOTE so a brand-new route shape gets
    noticed instead of silently skipped."""
    from flask import url_for
    args = {}
    for arg in rule.arguments:
        if arg not in samples:
            return None
        args[arg] = samples[arg]
    with flask_app.test_request_context():
        return url_for(rule.endpoint, **args)


def is_login_redirect(resp):
    return resp.status_code == 302 and urlparse(resp.headers.get("Location", "")).path == "/login"


def group_db(tmp, slug):
    conn = sqlite3.connect(os.path.join(tmp, "groups", f"{slug}.db"))
    conn.row_factory = sqlite3.Row
    return conn


# ---------------------------------------------------------------------
# THE FUNCTIONAL CHECKS
# ---------------------------------------------------------------------
def run_functional(app_module, tmp, ids):
    import config
    flask_app = app_module.app
    rules = [r for r in flask_app.url_map.iter_rules()]

    # ---- 1. Every route except the known public ones needs a login ----
    section("1. every route is protected")
    anon = flask_app.test_client()
    token = csrf(anon)
    samples = {"asado_id": 1, "user_id": 1, "location_id": 1, "foto_id": 1, "member_id": 1}
    for rule in sorted(rules, key=lambda r: r.rule):
        if rule.endpoint in PUBLIC_ENDPOINTS:
            continue
        url = url_for_rule(flask_app, rule, samples)
        if url is None:
            note(f"{rule.rule}", f"unknown argument(s) {sorted(rule.arguments)} - add a sample to this script")
            continue
        if "GET" in rule.methods:
            resp = anon.get(url)
        else:
            # WITH a valid CSRF token, so this tests the login check,
            # not the CSRF check (that one has its own test below).
            resp = anon.post(url, data={"csrf_token": token})
        check(f"anonymous {sorted(rule.methods - {'HEAD', 'OPTIONS'})[0]} {rule.rule} -> login page",
              is_login_redirect(resp), f"got {resp.status_code} - missing @login_required/@admin_required?")
    resp = anon.get("/export/base-asados.csv")
    check("export CSV with no token -> 403", resp.status_code == 403, f"got {resp.status_code}")
    resp = anon.get("/export/base-asados.csv?token=wrong")
    check("export CSV with a wrong token -> 403", resp.status_code == 403, f"got {resp.status_code}")

    # ---- 2. Login ----
    section("2. login")
    c = flask_app.test_client()
    resp = login(c, "admin_a", "not-the-password")
    check("wrong password is refused", resp.status_code == 200 and "incorrectos" in resp.get_data(as_text=True))
    resp = login(c, "ADMIN_A", "pw-a")
    check("username is case-insensitive (COLLATE NOCASE)", resp.status_code == 302, f"got {resp.status_code}")
    for evil in ("https://evil.example/x", "//evil.example/x", "/\\evil.example/x"):
        c = flask_app.test_client()
        resp = login(c, "admin_a", "pw-a", next_url=evil)
        loc = resp.headers.get("Location", "")
        check(f"?next={evil} does NOT leave the site", resp.status_code == 302 and "evil" not in loc, f"redirected to {loc}")
    c = flask_app.test_client()
    resp = login(c, "admin_a", "pw-a", next_url="/resumen")
    check("?next=/resumen (a real page) IS followed", resp.headers.get("Location", "").endswith("/resumen"))

    # ---- 3. CSRF ----
    section("3. CSRF")
    admin = flask_app.test_client()
    login(admin, "admin_a", "pw-a")
    resp = admin.post("/config/profile", data={"name": "Hacked"})
    check("logged-in POST with no csrf_token -> 400", resp.status_code == 400, f"got {resp.status_code}")
    resp = admin.post("/config/profile", data={"name": "Hacked", "csrf_token": "wrong"})
    check("logged-in POST with a wrong csrf_token -> 400", resp.status_code == 400, f"got {resp.status_code}")

    # ---- 4. Points ----
    # Category values are taken FROM config.py rather than typed here,
    # so renaming a category can't make this test quietly pass on stale
    # names - it always tests whatever config.py says today.
    section("4. points match config.py")
    beef = config.CATEGORIAS_CON_DESPIECE[0]
    other_carne = next(k for k in config.TIPO_CARNE_WEIGHTS if k != beef and config.TIPO_CARNE_WEIGHTS[k] < config.TIPO_CARNE_WEIGHTS[beef]) \
        if any(v < config.TIPO_CARNE_WEIGHTS[beef] for v in config.TIPO_CARNE_WEIGHTS.values()) \
        else next(k for k in config.TIPO_CARNE_WEIGHTS if k != beef)
    coccion = list(config.COCCION_WEIGHTS)[-1]
    superficie = list(config.SUPERFICIE_WEIGHTS)[0]
    local = list(config.LOCAL_WEIGHTS)[0]
    roles = list(config.ROL_WEIGHTS)
    corte = sorted(config.CORTES_VACUNO)[0]
    tipo_list = [beef, other_carne]
    for rol in roles:
        resp = admin.get("/api/points", query_string={
            "tipo_carne": tipo_list, "coccion": coccion, "superficie": superficie, "local": local, "rol": rol})
        expected = config.calculate_points(tipo_list, coccion, superficie, local, rol)
        got = resp.get_json()["points"] if resp.is_json else None
        check(f"/api/points == calculate_points() for rol={rol}", got == expected, f"api={got} config={expected}")

    # ---- 5. Creating an asado ----
    section("5. create an asado")
    payload = {
        "date": "2026-01-15", "nombre": "Smoke Test Asado", "description": "creado por smoke_test.py",
        "tipo_carne": tipo_list, "corte": [corte],
        "coccion": coccion, "superficie": superficie, "local": local,
        "location": "Calle Falsa 123", "latitude": "-33,45", "longitude": "-70,66",  # comma decimals on purpose
        "people": "2", "total_weight": "2,5",
        "participant_user_id": [str(ids["admin_a"]), str(ids["normal_a"])],
        "participant_rol": [roles[0], roles[-1]],
    }
    ftoken = form_token(admin)
    check("/asado/new renders a one-shot form_token", ftoken is not None)
    resp = admin.post("/asado/new", data={**payload, "csrf_token": csrf(admin), "form_token": ftoken})
    check("POST /asado/new redirects (saved)", resp.status_code == 302, f"got {resp.status_code}")

    db = group_db(tmp, "grupo-a")
    asado = db.execute("SELECT * FROM asados").fetchone()
    check("exactly one asado was created", db.execute("SELECT COUNT(*) FROM asados").fetchone()[0] == 1)
    if asado is None:
        db.close()
        return
    asado_id = asado["id"]
    shared = config.get_shared_weights(tipo_list, coccion, superficie, local)
    check("comma decimals parsed (2,5 -> 2.5, -33,45 -> -33.45)",
          asado["total_weight"] == 2.5 and asado["latitude"] == -33.45, f"{asado['total_weight']}, {asado['latitude']}")
    check("frozen tipo_carne_weight is the MAX of the selected types",
          asado["tipo_carne_weight"] == shared["carne"], f"{asado['tipo_carne_weight']} vs {shared['carne']}")
    check("frozen coccion/superficie/local weights match config.py",
          (asado["coccion_weight"], asado["superficie_weight"], asado["local_weight"])
          == (shared["coccion"], shared["superficie"], shared["local"]))
    check("every selected Tipo de Carne stored with its OWN weight",
          sorted((r["tipo_carne"], r["tipo_carne_weight"]) for r in db.execute("SELECT * FROM asado_tipo_carne"))
          == sorted((t, config.TIPO_CARNE_WEIGHTS[t]) for t in tipo_list))
    check("the selected corte was stored", [r["corte"] for r in db.execute("SELECT corte FROM asado_cortes")] == [corte])
    for p in db.execute("SELECT * FROM participations"):
        expected = config.calculate_points(tipo_list, coccion, superficie, local, p["rol"])
        check(f"stored points for rol={p['rol']} == calculate_points()", p["points"] == expected, f"{p['points']} vs {expected}")
    check("activity log recorded the create",
          db.execute("SELECT COUNT(*) FROM activity_log WHERE action = 'create'").fetchone()[0] == 1)
    check("automatic backup landed in backups/grupo-a/ (inside the temp folder)",
          any(Path(tmp, "backups", "grupo-a").glob("*.db")))

    # ---- 6. Duplicates ----
    section("6. double-submit and duplicate participants")
    resp = admin.post("/asado/new", data={**payload, "csrf_token": csrf(admin), "form_token": ftoken})
    check("replaying the SAME form (spent form_token) creates nothing",
          db.execute("SELECT COUNT(*) FROM asados").fetchone()[0] == 1)
    dup = {**payload, "participant_user_id": [str(ids["admin_a"])] * 2}
    admin.post("/asado/new", data={**dup, "csrf_token": csrf(admin), "form_token": form_token(admin)})
    check("the same user twice among participants is refused",
          db.execute("SELECT COUNT(*) FROM asados").fetchone()[0] == 1)

    # ---- 7. Every page renders ----
    section("7. every page renders for a logged-in user")
    samples = {"asado_id": asado_id, "user_id": ids["admin_a"], "member_id": ids["normal_a"]}
    # Routes that only REDIRECT somewhere else (issue #34: the old profile
    # address now forwards to /perfil). Checked for the redirect instead.
    redirect_only = {"user_profile"}
    for rule in sorted(rules, key=lambda r: r.rule):
        if "GET" not in rule.methods or rule.endpoint in PUBLIC_ENDPOINTS:
            continue
        url = url_for_rule(flask_app, rule, samples)
        if url is None:
            note(f"{rule.rule}", f"no sample for {sorted(rule.arguments)} - add one to this script")
            continue
        resp = admin.get(url)
        if rule.endpoint in redirect_only:
            check(f"GET {url} -> redirects to the profile", resp.status_code == 302
                  and "/perfil" in resp.headers.get("Location", ""), f"got {resp.status_code}")
            continue
        check(f"GET {url} -> 200", resp.status_code == 200, f"got {resp.status_code}")
    csv_text = admin.get("/base-asados/csv").get_data(as_text=True)
    check("Base de Asados CSV contains the asado", "Smoke Test Asado" in csv_text)
    check("CSV starts with a UTF-8 BOM (Excel on Windows)", csv_text.startswith("﻿"))

    # ---- 8. Group isolation ----
    section("8. group isolation")
    other = flask_app.test_client()
    login(other, "admin_b", "pw-b")
    check("group B's home page doesn't show group A's asado",
          "Smoke Test Asado" not in other.get("/").get_data(as_text=True))
    check(f"group B gets 404 for group A's /asado/{asado_id}", other.get(f"/asado/{asado_id}").status_code == 404)
    check("group B's CSV doesn't contain group A's asado",
          "Smoke Test Asado" not in other.get("/base-asados/csv").get_data(as_text=True))
    resp = anon.get(f"/export/base-asados.csv?token={ids['tokens']['grupo-a']}")
    check("group A's export token -> group A's data", resp.status_code == 200 and "Smoke Test Asado" in resp.get_data(as_text=True))
    resp = anon.get(f"/export/base-asados.csv?token={ids['tokens']['grupo-b']}")
    check("group B's export token -> NOT group A's data", resp.status_code == 200 and "Smoke Test Asado" not in resp.get_data(as_text=True))
    # A logged-in user of A using B's token: the route must SWITCH groups
    # (use_group() closing A's connection), not keep serving A's file.
    resp = admin.get(f"/export/base-asados.csv?token={ids['tokens']['grupo-b']}")
    check("logged into A + B's token -> B's data (use_group switches)", "Smoke Test Asado" not in resp.get_data(as_text=True))

    # ---- 9. Permissions ----
    section("9. edit is open, delete is admin-only")
    normal = flask_app.test_client()
    login(normal, "normal_a", "pw-n")
    resp = normal.post(f"/asado/{asado_id}/delete", data={"csrf_token": csrf(normal)})
    check("normal user cannot delete an asado (403)", resp.status_code == 403, f"got {resp.status_code}")
    resp = normal.post("/config/users/create", data={"csrf_token": csrf(normal), "username": "x", "password": "x", "name": "x"})
    check("normal user cannot create accounts (403)", resp.status_code == 403, f"got {resp.status_code}")
    resp = normal.post(f"/asado/{asado_id}/edit", data={**payload, "nombre": "Smoke Test Editado", "csrf_token": csrf(normal)})
    db.commit()  # end our read snapshot so we see the app's write
    renamed = db.execute("SELECT nombre FROM asados WHERE id = ?", (asado_id,)).fetchone()
    check("normal user CAN edit any asado", resp.status_code == 302 and renamed and renamed["nombre"] == "Smoke Test Editado")
    check("activity log recorded the edit, with the changed field",
          db.execute("SELECT COUNT(*) FROM activity_log_changes").fetchone()[0] >= 1)

    resp = admin.post(f"/asado/{asado_id}/delete", data={"csrf_token": csrf(admin)})
    check("admin can delete it (and its child rows don't cause a 500)", resp.status_code == 302, f"got {resp.status_code}")
    import asado_record
    for table in ("asados",) + asado_record.CHILD_TABLES:
        n = db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        check(f"{table} is empty after the delete", n == 0, f"{n} row(s) left")
    db.close()


# ---------------------------------------------------------------------
# asado_record.py, tested DIRECTLY - no HTTP, no login, no HTML scraping
# ---------------------------------------------------------------------
def run_record_module(app_module, tmp, ids):
    """The asado record module (2.1.0) is the one place an asado is
    saved, so its rules are tested here at its own interface - the
    same calls the routes and the seed script make."""
    import sqlite3
    import config
    import asado_record as ar
    from accounts import connect_existing

    section("10. asado_record module (no HTTP)")

    # --- CHILD_TABLES must match schema.sql. A new child table of
    # asados that isn't listed would make delete() hit a foreign-key
    # error (a 500 for the admin) - this catches it at test time.
    ref = sqlite3.connect(":memory:")
    ref.executescript((REPO_ROOT / "schema.sql").read_text(encoding="utf-8"))
    children = set()
    for (t,) in ref.execute("SELECT name FROM sqlite_master WHERE type='table'"):
        for fk in ref.execute(f"PRAGMA foreign_key_list({t})"):
            # fk: (id, seq, table, from, to, on_update, on_delete, match)
            if fk[2] == "asados" and fk[6] not in ("SET NULL", "CASCADE"):
                children.add(t)
    ref.close()
    check("CHILD_TABLES lists exactly schema.sql's child tables of asados",
          children == set(ar.CHILD_TABLES), f"schema says {sorted(children)}, CHILD_TABLES says {sorted(ar.CHILD_TABLES)}")

    db = connect_existing(os.path.join(tmp, "groups", "grupo-a.db"))
    actor = ar.Actor(user_id=ids["admin_a"], name="Admin A")
    beef = config.CATEGORIAS_CON_DESPIECE[0]
    roles = list(config.ROL_WEIGHTS)

    def good(**kw):
        d = dict(date="2026-05-01", nombre="Directo", tipos_carne=[beef],
                 coccion=list(config.COCCION_WEIGHTS)[0], superficie=list(config.SUPERFICIE_WEIGHTS)[0],
                 local=list(config.LOCAL_WEIGHTS)[0], cortes=[sorted(config.CORTES_VACUNO)[0]],
                 participants=[(ids["admin_a"], roles[0]), ("", roles[1]), (str(ids["normal_a"]), roles[-1])])
        d.update(kw)
        return ar.AsadoInput(**d)

    def counts():
        return {t: db.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                for t in ("asados", "activity_log", "locations") + ar.CHILD_TABLES}

    asado_id = ar.create(db, good(), actor)
    p = {r["user_id"]: r["points"] for r in db.execute("SELECT * FROM participations WHERE asado_id = ?", (asado_id,))}
    check("create(): blank row skipped, both members saved", set(p) == {ids["admin_a"], ids["normal_a"]}, str(p))
    check("create(): points == config.calculate_points()",
          p.get(ids["admin_a"]) == config.calculate_points([beef], good().coccion, good().superficie, good().local, roles[0]))

    # Every rule refuses the asado AND writes nothing.
    refused = [
        ("no nombre", good(nombre="  ")),
        ("bad date", good(date="22/10/2026")),
        ("no Tipo de Carne", good(tipos_carne=[])),
        ("unknown Tipo de Carne", good(tipos_carne=["Dinosaurio"])),
        ("unknown Cocción", good(coccion="Microondas")),
        ("unknown corte (with beef)", good(cortes=["Corte Inventado"])),
        ("non-numeric participant", good(participants=[("abc", roles[0])])),
        ("unknown Rol", good(participants=[(ids["admin_a"], "Mirón")])),
        ("same member twice", good(participants=[(ids["admin_a"], roles[0]), (ids["admin_a"], roles[1])])),
    ]
    for label, data in refused:
        before = counts()
        try:
            ar.create(db, data, actor)
            ok, why = False, "was accepted"
        except ar.AsadoInvalid as e:
            ok, why = counts() == before, f"refused ({e}) but rows changed"
        check(f"create() refuses: {label} (nothing written)", ok, why)
    check("a cut on a non-beef asado is DROPPED, not refused",
          not db.execute("SELECT 1 FROM asado_cortes WHERE asado_id = ?",
                         (ar.create(db, good(tipos_carne=[next(t for t in config.TIPO_CARNE_WEIGHTS if t != beef)],
                                             cortes=["Corte Inventado"]), actor),)).fetchone())

    # update(): replaces wholesale, refuses cleanly, 404s.
    ar.update(db, asado_id, good(nombre="Directo editado", participants=[(ids["normal_a"], roles[0])]), actor)
    rows = db.execute("SELECT user_id, rol FROM participations WHERE asado_id = ?", (asado_id,)).fetchall()
    check("update(): participants replaced wholesale", [tuple(r) for r in rows] == [(ids["normal_a"], roles[0])], str([tuple(r) for r in rows]))
    before = counts()
    try:
        ar.update(db, asado_id, good(nombre=""), actor)
        check("update() refuses invalid data", False, "was accepted")
    except ar.AsadoInvalid:
        still = db.execute("SELECT nombre FROM asados WHERE id = ?", (asado_id,)).fetchone()["nombre"]
        check("update() refuses invalid data, asado left as it was", counts() == before and still == "Directo editado", still)
    for fn, label in ((lambda: ar.update(db, 99999, good(), actor), "update"), (lambda: ar.delete(db, 99999, actor), "delete")):
        try:
            fn()
            check(f"{label}() of a missing asado raises AsadoNotFound", False, "no error")
        except ar.AsadoNotFound:
            check(f"{label}() of a missing asado raises AsadoNotFound", True)

    ar.delete(db, asado_id, actor)
    left = {t: db.execute(f"SELECT COUNT(*) FROM {t} WHERE asado_id = ?", (asado_id,)).fetchone()[0] for t in ar.CHILD_TABLES}
    check("delete(): no child rows left behind", not any(left.values()), str(left))
    db.close()

    # The new rules reach the web form too: a friendly error, not a 400.
    flask_app = app_module.app
    c = flask_app.test_client()
    login(c, "admin_a", "pw-a")
    resp = c.post("/asado/new", data={"csrf_token": csrf(c), "form_token": form_token(c),
                                      "date": "2026-05-02", "tipo_carne": beef})
    check("form with no nombre -> friendly error redirect (was a bare 400)",
          resp.status_code == 302 and "error=" in resp.headers.get("Location", ""), f"got {resp.status_code}")

    # The seed script saves through the module: real child rows + log.
    import seed_random_asados
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        seed_random_asados.seed_random_asados("grupo-b", 5)
    gb = connect_existing(os.path.join(tmp, "groups", "grupo-b.db"))
    n_asados = gb.execute("SELECT COUNT(*) FROM asados").fetchone()[0]
    n_logs = gb.execute("SELECT COUNT(*) FROM activity_log WHERE action = 'create'").fetchone()[0]
    gb.close()
    check("seed_random_asados.py saves through asado_record (5 asados, 5 log entries)",
          n_asados == 5 and n_logs == 5, f"{n_asados} asados, {n_logs} log entries; output: {quiet.getvalue()[:200]}")


# ---------------------------------------------------------------------
# PLANNED vs CONFIRMED asados (issue #17, GLOSSARY.md,
# docs/adr/0001-planned-asados-score-on-confirmation.md)
# ---------------------------------------------------------------------
def run_planned(app_module, tmp, ids):
    """The rule: an asado last saved on or after its date is Confirmado,
    otherwise Planificado; only confirmed asados count anywhere points
    are added up. Tested at the module (the rule itself), then over HTTP
    (what every page shows, and confirming), then the migration."""
    import datetime as dt
    import config
    import asado_record as ar
    from accounts import connect_existing

    section("11. planned vs confirmed asados (issue #17)")
    today = ar.today()
    past, future = today - dt.timedelta(days=3), today + dt.timedelta(days=30)
    iso = lambda d: d.isoformat()

    # --- the rule itself, with a fixed "today" ---
    fixed = dt.date(2026, 6, 15)
    check("status_for(): a date before today -> confirmado", ar.status_for("2026-06-14", fixed) == ar.CONFIRMADO)
    check("status_for(): TODAY counts as arrived -> confirmado", ar.status_for("2026-06-15", fixed) == ar.CONFIRMADO)
    check("status_for(): a date after today -> planificado", ar.status_for("2026-06-16", fixed) == ar.PLANIFICADO)
    check("estado(): planned + date still ahead -> planificado",
          ar.estado(ar.PLANIFICADO, "2026-06-16", fixed) == ar.PLANIFICADO)
    check("estado(): planned + date arrived -> por_confirmar",
          ar.estado(ar.PLANIFICADO, "2026-06-15", fixed) == ar.POR_CONFIRMAR)
    check("estado(): confirmed stays confirmado whatever the date",
          ar.estado(ar.CONFIRMADO, "2026-06-20", fixed) == ar.CONFIRMADO)
    check("today() is a date in the group's time zone", isinstance(today, dt.date), str(ar.GROUP_TIMEZONE))

    # --- module: create / update transitions ---
    db = connect_existing(os.path.join(tmp, "groups", "grupo-a.db"))
    actor = ar.Actor(user_id=ids["admin_a"], name="Admin A")
    beef = config.CATEGORIAS_CON_DESPIECE[0]
    roles = list(config.ROL_WEIGHTS)

    def data(day, **kw):
        d = dict(date=iso(day), nombre="Plan directo", tipos_carne=[beef],
                 coccion=list(config.COCCION_WEIGHTS)[0], superficie=list(config.SUPERFICIE_WEIGHTS)[0],
                 local=list(config.LOCAL_WEIGHTS)[0], participants=[(ids["admin_a"], roles[0])])
        d.update(kw)
        return ar.AsadoInput(**d)

    def status(asado_id):
        return db.execute("SELECT status FROM asados WHERE id = ?", (asado_id,)).fetchone()["status"]

    a_past = ar.create(db, data(past), actor)
    a_today = ar.create(db, data(today), actor)
    a_future = ar.create(db, data(future), actor)
    check("create() dated in the past -> confirmado", status(a_past) == ar.CONFIRMADO)
    check("create() dated today -> confirmado", status(a_today) == ar.CONFIRMADO)
    check("create() dated in the future -> planificado", status(a_future) == ar.PLANIFICADO)
    check("update() of a planned asado, date still ahead -> stays planificado",
          ar.update(db, a_future, data(future, nombre="Plan movido"), actor) == (ar.PLANIFICADO, ar.PLANIFICADO)
          and status(a_future) == ar.PLANIFICADO)
    check("update() of a confirmed asado to a FUTURE date -> planificado again",
          ar.update(db, a_past, data(future), actor) == (ar.CONFIRMADO, ar.PLANIFICADO)
          and status(a_past) == ar.PLANIFICADO)
    # Time passes: the planned asado's date is now behind us. Simulated
    # by moving the stored date back (as if the calendar had moved on).
    db.execute("UPDATE asados SET date = ? WHERE id = ?", (iso(past), a_future))
    db.commit()
    check("update() of a planned asado whose date has come -> CONFIRMS it",
          ar.update(db, a_future, data(past), actor) == (ar.PLANIFICADO, ar.CONFIRMADO)
          and status(a_future) == ar.CONFIRMADO)
    est = db.execute("""SELECT c.old_value, c.new_value FROM activity_log_changes c
                        JOIN activity_log l ON l.id = c.log_id
                        WHERE l.asado_id = ? AND c.field_label = 'Estado' ORDER BY c.id DESC""", (a_future,)).fetchone()
    check("the confirmation is in the activity log as Estado: Planificado -> Confirmado",
          est is not None and (est["old_value"], est["new_value"]) == ("Planificado", "Confirmado"), str(est and tuple(est)))
    for a in (a_past, a_today, a_future):
        ar.delete(db, a, actor)
    db.close()

    # --- HTTP: a planned asado counts NOWHERE that adds things up ---
    flask_app = app_module.app
    c = flask_app.test_client()
    login(c, "admin_a", "pw-a")
    gdb = group_db(tmp, "grupo-a")
    # A confirmed asado first, so the totals being compared aren't zero.
    form = {
        "nombre": "Asado Real Smoke", "date": iso(past), "tipo_carne": beef,
        "coccion": list(config.COCCION_WEIGHTS)[0], "superficie": list(config.SUPERFICIE_WEIGHTS)[0],
        "local": list(config.LOCAL_WEIGHTS)[0],
        "participant_user_id": [str(ids["admin_a"]), str(ids["normal_a"])], "participant_rol": [roles[0], roles[-1]],
    }
    c.post("/asado/new", data={**form, "csrf_token": csrf(c), "form_token": form_token(c)})

    def snapshot():
        """Everything that adds up points or counts asados."""
        profile = c.get("/perfil").get_data(as_text=True)  # admin_a's own profile (issue #34)
        gdb.commit()  # end any read snapshot so we see the app's writes
        return {
            "summary": [tuple(r) for r in app_module.build_group_summary(gdb)["participants"]],
            "summary_counts": (app_module.build_group_summary(gdb)["total_asados"],
                               app_module.build_group_summary(gdb)["earliest_date"]),
            "chart": app_module.build_resumen_chart_data(gdb),
            "monthly": app_module.build_user_monthly_chart_data(gdb, ids["admin_a"]),
            # The profile's points band (#34): asados, points, a cargo del
            # fuego, position pill - all must ignore a planned asado.
            "profile_tiles": re.findall(r'(?:profile-points-num|profile-points-total|profile-pill-position)">\s*([^<]+?)\s*<', profile),
            "resumen": c.get("/resumen").get_data(as_text=True),
            "csv": c.get("/base-asados/csv").get_data(as_text=True),
        }

    gdb.row_factory = sqlite3.Row
    before = snapshot()
    check("the profile's points band was actually read (else the comparison below proves nothing)",
          len(before["profile_tiles"]) == 4, str(before["profile_tiles"]))
    resp = c.post("/asado/new", data={**form, "nombre": "Asado Futuro Smoke", "date": iso(future),
                                      "csrf_token": csrf(c), "form_token": form_token(c)})
    gdb.commit()
    planned = gdb.execute("SELECT * FROM asados WHERE nombre = 'Asado Futuro Smoke'").fetchone()
    check("POST /asado/new with a future date saves it as planificado",
          planned is not None and planned["status"] == ar.PLANIFICADO)
    check("...and the redirect says it was planned",
          "planificado" in unquote(resp.headers.get("Location", "")).lower(), resp.headers.get("Location", ""))
    after = snapshot()
    for key in before:
        check(f"a planned asado changes nothing in: {key}", before[key] == after[key])
    check("the CSV export leaves the planned asado out", "Asado Futuro Smoke" not in after["csv"])
    home = c.get("/").get_data(as_text=True)
    check("home list shows it, labelled Planificado", "Asado Futuro Smoke" in home and "estado-planificado" in home)
    check("home marks its points as an estimate", "puntos estimados" in home and "points-estimated" in home)
    base = c.get("/base-asados").get_data(as_text=True)
    check("Base de Asados lists it with Estado = Planificado", "Asado Futuro Smoke" in base and ">Planificado<" in base)
    page = c.get(f"/asado/{planned['id']}").get_data(as_text=True)
    check("its page explains it's planned and shows 'Puntos estimados'",
          "planificado" in page and "Puntos estimados" in page)
    check("its edit form's button reads 'Guardar Cambios' (date still ahead)",
          re.search(r'id="asado-submit"[^>]*>\s*Guardar Cambios', page) is not None)

    # A tampered form can't confirm early: status is never read from it.
    c.post(f"/asado/{planned['id']}/edit", data={**form, "nombre": "Asado Futuro Smoke", "date": iso(future),
                                                 "status": "confirmado", "csrf_token": csrf(c)})
    gdb.commit()
    check("a submitted status=confirmado field is ignored (still planificado)",
          gdb.execute("SELECT status FROM asados WHERE id = ?", (planned["id"],)).fetchone()["status"] == ar.PLANIFICADO)

    # --- time passes: it becomes "por confirmar" ---
    gdb.execute("UPDATE asados SET date = ? WHERE id = ?", (iso(past), planned["id"]))
    gdb.commit()
    home = c.get("/").get_data(as_text=True)
    check("home names it at the top: '1 asado espera confirmación'",
          "1 asado espera confirmación" in home and "estado-por-confirmar" in home)
    page = c.get(f"/asado/{planned['id']}").get_data(as_text=True)
    view_part = page.split('id="asado-edit"')[0]  # the read-only half, above the hidden form
    check("its page offers 'Confirmar asado' instead of 'Editar'",
          "Confirmar asado</button>" in view_part and "Editar</button>" not in view_part)
    check("its edit form's button reads 'Confirmar Asado'",
          re.search(r'id="asado-submit"[^>]*>\s*Confirmar Asado', page) is not None)
    # Every total, compared - including the profile's monthly chart, whose
    # range only runs up to the current month: only now, dated in the
    # past, would a leak into it actually show.
    waiting = snapshot()
    for key in before:
        check(f"still counts nowhere while por confirmar: {key}", waiting[key] == before[key])

    backups_before = len(list(Path(tmp, "backups", "grupo-a").glob("*.db")))
    resp = c.post(f"/asado/{planned['id']}/edit", data={**form, "nombre": "Asado Futuro Smoke", "date": iso(past),
                                                        "csrf_token": csrf(c)})
    gdb.commit()
    check("saving it now CONFIRMS it", gdb.execute("SELECT status FROM asados WHERE id = ?",
                                                    (planned["id"],)).fetchone()["status"] == ar.CONFIRMADO)
    check("...with the message 'Asado confirmado'", "confirmado" in unquote(resp.headers.get("Location", "")).lower())
    check("...and an automatic backup",
          len(list(Path(tmp, "backups", "grupo-a").glob("*.db"))) > backups_before)
    now = snapshot()
    check("once confirmed it COUNTS: the summary totals changed", now["summary"] != before["summary"])
    check("...and it's in the CSV export", "Asado Futuro Smoke" in now["csv"])
    check("/actividad shows 'confirmó el asado'", "confirmó el asado" in c.get("/actividad").get_data(as_text=True))
    check("home no longer lists anything waiting for confirmation",
          "espera confirmación" not in c.get("/").get_data(as_text=True))

    # --- and back: a confirmed asado moved to the future is planned again ---
    resp = c.post(f"/asado/{planned['id']}/edit", data={**form, "nombre": "Asado Futuro Smoke", "date": iso(future),
                                                        "csrf_token": csrf(c)})
    gdb.commit()
    check("editing a confirmed asado to a future date -> planificado again",
          gdb.execute("SELECT status FROM asados WHERE id = ?", (planned["id"],)).fetchone()["status"] == ar.PLANIFICADO)
    check("...and it stops counting", snapshot()["summary"] == before["summary"])
    gdb.close()

    # --- the migration, on a database shaped like before this feature ---
    section("12. migrate_add_asado_status.py")
    import migrate_add_asado_status as mig
    schema = (REPO_ROOT / "schema.sql").read_text(encoding="utf-8")
    old_schema = re.sub(r",\s*--[^\n]*\n(\s*--[^\n]*\n)*\s*status TEXT NOT NULL[^\n]*\n", "\n", schema, count=1)
    check("built an old-shaped schema (no status column) for the test", "status TEXT" not in old_schema)
    path = os.path.join(tmp, "old_shape.db")
    conn = sqlite3.connect(path)
    conn.executescript(old_schema)
    for i, day in enumerate((past, today, future)):
        conn.execute("""INSERT INTO asados (date, nombre, coccion, superficie, local)
                        VALUES (?, ?, 'x', 'x', 'x')""", (iso(day), f"Viejo {i}"))
    conn.commit()
    conn.close()
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        rc1 = mig.main(path)
    conn = sqlite3.connect(path)
    got = dict(conn.execute("SELECT nombre, status FROM asados").fetchall())
    conn.close()
    check("migration exits OK", rc1 == 0, quiet.getvalue()[-400:])
    check("past and today -> confirmado, future -> planificado",
          got == {"Viejo 0": "confirmado", "Viejo 1": "confirmado", "Viejo 2": "planificado"}, str(got))
    # A member confirmed nothing, but say the app had changed a status:
    # a re-run must never touch what the app owns now.
    conn = sqlite3.connect(path)
    conn.execute("UPDATE asados SET status = 'confirmado' WHERE nombre = 'Viejo 2'")
    conn.commit()
    conn.close()
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        rc2 = mig.main(path)
    conn = sqlite3.connect(path)
    v2 = conn.execute("SELECT status FROM asados WHERE nombre = 'Viejo 2'").fetchone()[0]
    conn.close()
    check("running it again is a no-op ('already present')", rc2 == 0 and "already present" in quiet.getvalue())
    check("...and never re-marks statuses the app has since set", v2 == "confirmado", v2)


# ---------------------------------------------------------------------
# THE HOME PAGE'S CALENDAR (issue #5)
# ---------------------------------------------------------------------
def run_calendar(app_module, tmp, ids):
    """Month grid (Monday first), ?mes= navigation that never errors,
    each asado on its day linking to its page, the "+" that starts a new
    asado on that day, and the month and the list's filters carrying
    each other along."""
    import datetime as dt
    import config
    import asado_record as ar
    from accounts import connect_existing

    section("13. calendar on the home page (issue #5)")
    today = ar.today()

    # --- parse_mes(): never raises, bad input -> this month ---
    check("parse_mes('2026-01') -> (2026, 1)", app_module.parse_mes("2026-01") == (2026, 1))
    for bad in ("", None, "2026-13", "2026-00", "2026-1", "abc", "99999-01", "0001-05", "2026-01x", "<script>"):
        check(f"parse_mes({bad!r}) -> the current month", app_module.parse_mes(bad) == (today.year, today.month))

    # --- the grid's shape ---
    db = connect_existing(os.path.join(tmp, "groups", "grupo-a.db"))
    actor = ar.Actor(user_id=ids["admin_a"], name="Admin A")
    beef = config.CATEGORIAS_CON_DESPIECE[0]
    roles = list(config.ROL_WEIGHTS)

    def mk(nombre, day):
        return ar.create(db, ar.AsadoInput(
            date=day, nombre=nombre, tipos_carne=[beef],
            coccion=list(config.COCCION_WEIGHTS)[0], superficie=list(config.SUPERFICIE_WEIGHTS)[0],
            local=list(config.LOCAL_WEIGHTS)[0], participants=[(ids["admin_a"], roles[0])]), actor)

    in_jan = mk("Cal Enero Quince", "2026-01-15")
    in_dec = mk("Cal Fin De Anio", "2025-12-31")   # shown in January's first row, dimmed
    future_day = (today + dt.timedelta(days=40))
    planned = mk("Cal Planificado", future_day.isoformat())
    db.row_factory = sqlite3.Row

    cal = app_module.build_calendar(db, (2026, 1))
    days = [d for week in cal["weeks"] for d in week]
    check("every week has 7 days", all(len(w) == 7 for w in cal["weeks"]))
    check("weeks start on MONDAY", all(dt.date.fromisoformat(w[0]["date"]).weekday() == 0 for w in cal["weeks"]))
    check("every day of January is in the grid, in order",
          [d["day"] for d in days if d["in_month"]] == list(range(1, 32)))
    check("prev/next across the year boundary: 2026-01 -> 2025-12 / 2026-02",
          (cal["prev_mes"], cal["next_mes"]) == ("2025-12", "2026-02"))
    dec = app_module.build_calendar(db, (2026, 12))
    check("prev/next across the year boundary: 2026-12 -> 2026-11 / 2027-01",
          (dec["prev_mes"], dec["next_mes"]) == ("2026-11", "2027-01"))
    check("the month's title is in Spanish", cal["title"] == "Enero 2026", cal["title"])
    on_15 = next(d for d in days if d["date"] == "2026-01-15")
    check("an asado appears on its own day", [a["id"] for a in on_15["asados"]] == [in_jan])
    check("each asado carries its participants (for the dots)",
          [p["user_id"] for p in on_15["asados"][0]["participants"]] == [ids["admin_a"]])
    check("year stepper links: same month, a year away",
          (cal["prev_year_mes"], cal["next_year_mes"]) == ("2025-01", "2027-01"))
    on_31 = next(d for d in days if d["date"] == "2025-12-31")
    check("an asado on a neighbouring month's day shows there too (dimmed day)",
          not on_31["in_month"] and [a["id"] for a in on_31["asados"]] == [in_dec])
    check("the phone list (agenda) has only THIS month's asados",
          [a["id"] for a in cal["agenda"]] == [in_jan], str(cal["agenda"]))
    check("agenda labels read like 'Jue 15'", cal["agenda"] and cal["agenda"][0]["label"] == "Jue 15", str(cal["agenda"][:1]))
    db.close()

    # --- over HTTP ---
    c = app_module.app.test_client()
    login(c, "admin_a", "pw-a")
    home = c.get("/?mes=2026-01").get_data(as_text=True)
    check("GET /?mes=2026-01 -> the January calendar", 'data-mes="2026-01"' in home
          and ">Enero</span>" in home and ">2026</span>" in home)
    check("the calendar starts OPEN and can be folded (<details open>)",
          re.search(r'<details class="calendar" id="calendario"[^>]*\bopen>', home) is not None)
    check("calendar sits after Resumen del Grupo and before Listado de Asados",
          home.find(">Resumen del Grupo</h2>") < home.find('id="calendario"') < home.find(">Listado de Asados</h2>"))
    cell = re.search(r'data-date="2026-01-15".*?</td>', home, re.S)
    check("the 15th's cell links its asado to the asado's page",
          cell is not None and f'href="/asado/{in_jan}"' in cell.group(0) and "Cal Enero Quince" in cell.group(0))
    check("the 15th's cell has a '+' to /asado/new?date=2026-01-15",
          cell is not None and 'href="/asado/new?date=2026-01-15"' in cell.group(0))
    color = app_module.get_user_color(ids["admin_a"])
    check("the asado shows a dot in its participant's colour",
          cell is not None and f'class="calendar-dot" style="background-color: {color}"' in cell.group(0))
    check("the dots come BEFORE the name, inside its two-line box",
          cell is not None and re.search(r'class="calendar-asado-name"><span class="calendar-dots">.*?</span>\s*</span>Cal Enero Quince', cell.group(0), re.S) is not None)
    check("...and the participant's NAME as text (a dot never stands alone)",
          cell is not None and "Participantes: Admin A" in cell.group(0))
    check("the first column header is 'Lun'", re.search(r"<thead>\s*<tr>\s*<th[^>]*>Lun<", home) is not None)
    # "xss-probe" can only reach the page by being echoed from the URL
    # (the page has <script> tags of its own, so "<script>" can't be the test).
    for bad in ("2026-13", "%3Cb%3Exss-probe%3C/b%3E", "abc"):
        resp = c.get(f"/?mes={bad}")
        body = resp.get_data(as_text=True)
        check(f"GET /?mes={bad} -> 200, this month, nothing echoed",
              resp.status_code == 200 and f'data-mes="{today.year:04d}-{today.month:02d}"' in body
              and "xss-probe" not in body)
    now = c.get("/").get_data(as_text=True)
    check("no ?mes -> the current month, with today marked aria-current",
          f'data-date="{today.isoformat()}" aria-current="date"' in now)
    check("no ?mes -> no 'Hoy' button (already on this month)", "calendar-today-link" not in now)
    check("another month -> a 'Hoy' button", "calendar-today-link" in home)

    # --- the month and the list's filters carry each other ---
    uid = ids["admin_a"]
    page = c.get(f"/?mes=2026-01&user_id={uid}&year=2026").get_data(as_text=True)
    prev_link = re.search(r'href="([^"]*mes=2025-12[^"]*)"', page)
    check("the month arrows keep the list's filters",
          prev_link is not None and f"user_id={uid}" in prev_link.group(1) and "year=2026" in prev_link.group(1),
          prev_link.group(1) if prev_link else "no prev link")
    check("the arrows land on the calendar (#calendario)", prev_link is not None and prev_link.group(1).endswith("#calendario"))
    # The separate YEAR stepper: the same month, a year away.
    check("the year arrows go to the same month a year back / ahead",
          re.search(r'href="[^"]*mes=2025-01[^"]*"', page) is not None
          and re.search(r'href="[^"]*mes=2027-01[^"]*"', page) is not None)
    check("the filter form keeps the month (hidden mes=2026-01)",
          '<input type="hidden" name="mes" value="2026-01">' in page)
    check("without ?mes the filter form adds nothing (URLs as before)",
          'name="mes"' not in c.get(f"/?user_id={uid}").get_data(as_text=True))

    # --- planned asados in the calendar (issue #17) ---
    pm = f"{future_day.year:04d}-{future_day.month:02d}"
    page = c.get(f"/?mes={pm}").get_data(as_text=True)
    cell = re.search(rf'data-date="{future_day.isoformat()}".*?</td>', page, re.S)
    check("a planned asado is dashed AND labelled 'Planificado' in its day",
          cell is not None and "calendar-asado-planned" in cell.group(0) and "Planificado" in cell.group(0))

    # --- the "+" prefill ---
    form = c.get("/asado/new?date=2026-01-15").get_data(as_text=True)
    check("/asado/new?date=2026-01-15 starts the form on that date",
          re.search(r'id="date" name="date" value="2026-01-15"', form) is not None)
    for bad in ("2026-02-30", "%3Cscript%3Ealert(1)%3C/script%3E", "manana"):
        form = c.get(f"/asado/new?date={bad}").get_data(as_text=True)
        check(f"/asado/new?date={bad} is ignored (empty date, nothing echoed)",
              re.search(r'id="date" name="date" value=""', form) is not None and "alert(1)" not in form)
    form = c.get(f"/asado/new?date={future_day.isoformat()}").get_data(as_text=True)
    check("a future date from the '+' starts with the 'Planificar Asado' button",
          re.search(r'id="asado-submit"[^>]*>\s*Planificar Asado', form) is not None)

    db = connect_existing(os.path.join(tmp, "groups", "grupo-a.db"))
    for a in (in_jan, in_dec, planned):
        ar.delete(db, a, actor)
    db.close()


# ---------------------------------------------------------------------
# 14. PHOTOS (issue #28) - against a FAKE Cloudinary: a throwaway
# cloudinary.txt, and fotos._http replaced so no request ever leaves
# this machine. What's tested is OUR side: signing, checking what the
# browser claims it uploaded, the database rows, who may delete, the
# activity log, and that an edit never touches photos.
# ---------------------------------------------------------------------
def run_fotos(app_module, tmp, ids):
    import config
    import fotos
    import asado_record as ar
    section("14. photos (issue #28)")
    flask_app = app_module.app

    secret = "smoke-test-secret"
    cfg_path = os.path.join(tmp, "cloudinary-smoke.txt")
    with open(cfg_path, "w", encoding="utf-8") as f:
        f.write("# throwaway, smoke test only\ncloud_name = smoke\napi_key = 123456\napi_secret = " + secret + "\n")
    original_config_file, original_http = fotos.CONFIG_FILE, fotos._http
    fotos.CONFIG_FILE = cfg_path
    calls = []

    def fake_http(request, timeout=15):
        calls.append(request.full_url)
        return {"result": "ok"}
    fotos._http = fake_http

    def fake_upload(slug, w=800, h=600):
        """What the browser sends after a real upload: Cloudinary's reply,
        signed with the account secret over public_id + version."""
        public_id = f"{fotos.folder_for(slug)}/{secrets.token_hex(12)}"
        version = "1764350000"
        signature = fotos.sign({"public_id": public_id, "version": version}, secret)
        return f"{public_id}|{version}|{signature}|{w}|{h}"

    gdb = group_db(tmp, "grupo-a")

    def count(sql, *args):
        gdb.commit()  # end any read snapshot so the app's writes are visible
        return gdb.execute(sql, args).fetchone()[0]

    try:
        admin = flask_app.test_client()
        login(admin, "admin_a", "pw-a")
        normal = flask_app.test_client()
        login(normal, "normal_a", "pw-n")

        # --- the signature endpoint ---
        check("POST /fotos/firma without a CSRF token is refused (400)",
              admin.post("/fotos/firma").status_code == 400)
        resp = admin.post("/fotos/firma", data={"csrf_token": csrf(admin)})
        params = resp.get_json() or {}
        signed = {k: params.get(k) for k in ("public_id", "timestamp", "transformation")}
        check("/fotos/firma returns a signature that matches its parameters",
              resp.status_code == 200 and params.get("signature") == fotos.sign(signed, secret))
        check("...for a photo name inside this group's folder",
              str(params.get("public_id", "")).startswith(fotos.folder_for("grupo-a") + "/"))
        check("...with the 2000px incoming transformation signed in",
              params.get("transformation") == fotos.INCOMING_TRANSFORMATION)
        check("...and never the secret itself", secret not in resp.get_data(as_text=True))

        # --- creating an asado with photos ---
        base_form = {
            "date": "2026-03-01", "tipo_carne": list(config.TIPO_CARNE_WEIGHTS)[0],
            "coccion": list(config.COCCION_WEIGHTS)[0], "superficie": list(config.SUPERFICIE_WEIGHTS)[0],
            "local": list(config.LOCAL_WEIGHTS)[0],
            "participant_user_id": [str(ids["admin_a"])], "participant_rol": [list(config.ROL_WEIGHTS)[0]],
        }
        new_form = admin.get("/asado/new").get_data(as_text=True)
        check("the new-asado form shows the photo picker when photos are configured",
              'id="foto-picker"' in new_form and "Tomar foto" in new_form and "Elegir fotos" in new_form)

        asados_before = count("SELECT COUNT(*) FROM asados")
        bad = fake_upload("grupo-a").rsplit("|", 3)
        tampered = bad[0][:-4] + "beef|" + "|".join(bad[1:])  # signature no longer matches
        admin.post("/asado/new", data={**base_form, "nombre": "Fotos Trucho", "foto": [tampered],
                                       "csrf_token": csrf(admin), "form_token": form_token(admin)})
        check("an asado whose photo signature doesn't verify is NOT created",
              count("SELECT COUNT(*) FROM asados") == asados_before)
        admin.post("/asado/new", data={**base_form, "nombre": "Fotos Ajenas", "foto": [fake_upload("grupo-b")],
                                       "csrf_token": csrf(admin), "form_token": form_token(admin)})
        check("a photo from ANOTHER group's folder is refused (and no asado created)",
              count("SELECT COUNT(*) FROM asados") == asados_before)

        two = [fake_upload("grupo-a"), fake_upload("grupo-a")]
        admin.post("/asado/new", data={**base_form, "nombre": "Asado Con Fotos", "foto": two,
                                       "csrf_token": csrf(admin), "form_token": form_token(admin)})
        asado_id = count("SELECT id FROM asados WHERE nombre = 'Asado Con Fotos'")
        check("an asado created with 2 verified photos stores exactly 2 photo rows",
              asado_id and count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id) == 2)
        first_public_id = two[0].split("|")[0]
        home = admin.get("/").get_data(as_text=True)
        check("the home card shows the Portada (first photo) and the count",
              "asado-card-photo" in home and first_public_id in home and 'loading="lazy"' in home)
        page = admin.get(f"/asado/{asado_id}").get_data(as_text=True)
        check("the asado page shows a Galería with both photos",
              page.count('class="galeria-tile"') == 2 and 'id="foto-viewer"' in page)

        # --- an edit never touches photos (the REPLACED_ON_EDIT split) ---
        admin.post(f"/asado/{asado_id}/edit", data={**base_form, "nombre": "Asado Con Fotos (editado)",
                                                    "csrf_token": csrf(admin)})
        check("editing the asado keeps its photos (not wholesale-replaced)",
              count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id) == 2)
        check("asado_fotos is a child table but NOT one the edit replaces",
              "asado_fotos" in ar.CHILD_TABLES and "asado_fotos" not in ar.REPLACED_ON_EDIT)

        # --- adding photos later, from the asado's page (any member) ---
        resp = normal.post(f"/asado/{asado_id}/fotos",
                           data={"foto": [fake_upload("grupo-a") for _ in range(3)], "csrf_token": csrf(normal)})
        check("a normal member can add 3 photos to an asado they didn't create",
              resp.status_code == 302 and count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id) == 5)
        log = count("SELECT COUNT(*) FROM activity_log_changes WHERE field_label = 'Fotos' AND old_value = '2' AND new_value = '5'")
        check("the activity log records it as 'Fotos: 2 -> 5'", log == 1)
        check("Actividad words it as 'añadió 3 fotos'", "añadió 3 fotos" in admin.get("/actividad").get_data(as_text=True))

        too_many = [fake_upload("grupo-a") for _ in range(fotos.MAX_FOTOS_POR_ASADO - 5 + 1)]
        normal.post(f"/asado/{asado_id}/fotos", data={"foto": too_many, "csrf_token": csrf(normal)})
        check(f"going over {fotos.MAX_FOTOS_POR_ASADO} photos is refused, writing nothing",
              count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id) == 5)

        # --- deleting a photo: the uploader or an admin, nobody else ---
        admins_photo = count("SELECT id FROM asado_fotos WHERE asado_id = ? AND added_by = ? ORDER BY id", asado_id, ids["admin_a"])
        normals_photo = count("SELECT id FROM asado_fotos WHERE asado_id = ? AND added_by = ? ORDER BY id", asado_id, ids["normal_a"])
        resp = normal.post(f"/asado/{asado_id}/fotos/{admins_photo}/delete", data={"csrf_token": csrf(normal)})
        check("a member can't delete a photo someone else added (403)",
              resp.status_code == 403 and count("SELECT COUNT(*) FROM asado_fotos WHERE id = ?", admins_photo) == 1)
        calls.clear()
        normal.post(f"/asado/{asado_id}/fotos/{normals_photo}/delete", data={"csrf_token": csrf(normal)})
        check("the uploader can delete their own photo",
              count("SELECT COUNT(*) FROM asado_fotos WHERE id = ?", normals_photo) == 0)
        check("...and its file is deleted on Cloudinary (fake) after the commit",
              any("/image/destroy" in url for url in calls))
        admin.post(f"/asado/{asado_id}/fotos/{admins_photo}/delete", data={"csrf_token": csrf(admin)})
        check("an admin can delete a photo", count("SELECT COUNT(*) FROM asado_fotos WHERE id = ?", admins_photo) == 0)
        check("Actividad words a removal as 'eliminó una foto'",
              "eliminó una foto" in admin.get("/actividad").get_data(as_text=True))
        check("a photo id from another asado is a 404, not someone else's photo",
              admin.post(f"/asado/{asado_id + 999}/fotos/{normals_photo}/delete",
                         data={"csrf_token": csrf(admin)}).status_code == 404)

        # --- deleting the asado: rows go, files are deleted, and a
        # Cloudinary outage can't block it ---
        remaining = count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id)

        def failing_http(request, timeout=15):
            calls.append(request.full_url)
            raise urllib.error.URLError("simulated outage")
        fotos._http = failing_http
        calls.clear()
        resp = admin.post(f"/asado/{asado_id}/delete", data={"csrf_token": csrf(admin)})
        check("deleting an asado works even while Cloudinary is unreachable",
              resp.status_code == 302 and count("SELECT COUNT(*) FROM asados WHERE id = ?", asado_id) == 0)
        check("...its photo rows are gone (asado_fotos is in CHILD_TABLES)",
              count("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", asado_id) == 0)
        check(f"...and a delete was attempted for each of its {remaining} photo files",
              sum("/image/destroy" in url for url in calls) == remaining)

        # --- the module's own checks ---
        cfg = fotos.load_config()
        good = fake_upload("grupo-a").split("|")
        check("verify_upload accepts a correctly signed photo in the group's folder",
              fotos.verify_upload(cfg, "grupo-a", good[0], good[1], good[2]))
        check("verify_upload refuses a name with characters outside the whitelist",
              not fotos.verify_upload(cfg, "grupo-a", good[0] + "\"><script>", good[1], good[2]))
        check("foto_url builds a Cloudinary URL with the size in it",
              fotos.foto_url(cfg, good[0], "thumb") == f"https://res.cloudinary.com/smoke/image/upload/{fotos.SIZES['thumb']}/{good[0]}")
    finally:
        fotos._http = original_http
        fotos.CONFIG_FILE = original_config_file
        gdb.close()

    # --- switched off: no cloudinary.txt -> no controls, nothing breaks ---
    fotos.CONFIG_FILE = os.path.join(tmp, "no-such-cloudinary.txt")
    try:
        c = flask_app.test_client()
        login(c, "admin_a", "pw-a")
        check("without cloudinary.txt the new-asado form has no photo picker",
              'id="foto-picker"' not in c.get("/asado/new").get_data(as_text=True))
        check("without cloudinary.txt /fotos/firma answers 503, not a crash",
              c.post("/fotos/firma", data={"csrf_token": csrf(c)}).status_code == 503)
        check("without cloudinary.txt the home page still renders", c.get("/").status_code == 200)
    finally:
        fotos.CONFIG_FILE = original_config_file


# ---------------------------------------------------------------------
# BRAND (Brasa, 3.0.0 - issue #23): the rules in docs/brand/BRAND.md
# that a script can actually check. No browser needed.
# ---------------------------------------------------------------------
def run_profile(app_module, tmp, ids):
    """The profile page (issue #34): levels, points, position with its
    tie-breaks, the 12 badges with their dates and rarity, the timeline,
    "Comparte parrilla con", and the routes (own / other / view-as-group /
    404 across groups). Built on its OWN throwaway group, "grupo-p", with
    a story whose every number is known in advance."""
    import datetime as dt
    import config
    import badges
    import profiles
    import asado_record as ar
    import manage_groups
    from accounts import connect_existing, create_member_account, find_group_by_slug
    from werkzeug.security import generate_password_hash

    section("15. profile (issue #34)")

    # --- levels and formatting, no database ---
    check("LEVELS starts at 0 points and goes up", config.LEVELS[0][2] == 0
          and all(a[2] < b[2] for a, b in zip(config.LEVELS, config.LEVELS[1:])))
    check("the 'a cargo del fuego' role is a real Rol", config.FIRE_ROLE in config.ROL_WEIGHTS)
    check("0 points -> level 1 (Aprendiz)", profiles.level_for(0)["number"] == 1)
    check("just under a threshold stays on the level below", profiles.level_for(9.99)["number"] == 1)
    check("exactly on a threshold reaches it", profiles.level_for(10)["number"] == 2)
    top = profiles.level_for(1000)
    check("past the last threshold: last level, full bar, nothing missing",
          top["number"] == config.LEVELS[-1][0] and top["progress"] == 1.0 and top["missing"] == 0)
    check("points are shown with one decimal and a comma (11,4)", profiles.format_points(11.4) == "11,4")
    check("29 February + 1 year -> 28 February", badges.add_years(dt.date(2024, 2, 29), 1) == dt.date(2025, 2, 28))
    # A timestamp is the CHILE date of that moment, not the server's
    # (UTC on PythonAnywhere): 02:00 UTC on 1 January is still 31
    # December in Chile.
    check("timestamps become Chile's date (02:00 UTC on 1 Jan -> 31 Dec)",
          badges.timestamp_date("2026-01-01T02:00:00+00:00") == dt.date(2025, 12, 31))
    # No arrival date at all: the tenure clock hasn't started, so there's
    # no honest "Le falta 1 día" - the sheet shows the rule instead.
    empty = {b["id"]: b for b in badges.compute({"participations": [], "cuts": [], "photos": []}, None, ar.today())}
    check("no arrival date -> tenure badges say nothing about days missing",
          empty["one_year"]["missing_text"] is None and not empty["one_year"]["earned"]
          and empty["one_year"]["progress"] == 0, str(empty["one_year"]))

    # --- the badge definitions themselves ---
    icons = (REPO_ROOT / "templates" / "_icons.html").read_text(encoding="utf-8")
    check("every badge has a unique id", len({b.id for b in badges.BADGES}) == len(badges.BADGES))
    check("every badge's tier is gold, silver or bronze", all(b.tier in badges.TIER_LABELS for b in badges.BADGES))
    missing = [b.icon for b in badges.BADGES if f'name == "{b.icon}"' not in icons]
    check("every badge's icon exists in _icons.html", not missing, f"missing: {missing}")

    # --- a group with a known story ---
    quiet = io.StringIO()
    with contextlib.redirect_stdout(quiet):
        manage_groups.create("grupo-p", "Grupo P", "ana_p", "pw-p", "Ana Asadora")
    accounts_db = connect_existing("accounts.db")
    group = find_group_by_slug(accounts_db, "grupo-p")
    db = connect_existing(os.path.join(tmp, "groups", "grupo-p.db"))
    ana = db.execute("SELECT id FROM users WHERE username = 'ana_p'").fetchone()["id"]
    _, beto = create_member_account(accounts_db, db, group["id"], "beto_p", generate_password_hash("pw"), "Beto", "normal")
    _, caro = create_member_account(accounts_db, db, group["id"], "caro_p", generate_password_hash("pw"), "Caro Díaz", "normal")

    today = ar.today()
    # Account dates: Ana 400 days ago (one anniversary passed, not two);
    # Caro's account older than Beto's (the tie-break); Beto's created
    # TODAY although he's been to asados for a year (his arrival must be
    # his first asado, not the account - the v2.0 migration problem).
    def set_created(username, day):
        accounts_db.execute("UPDATE accounts SET created_at = ? WHERE username = ?",
                            (day.isoformat() + " 12:00:00", username))
    ana_since = today - dt.timedelta(days=400)
    set_created("ana_p", ana_since)
    set_created("caro_p", today - dt.timedelta(days=300))
    set_created("beto_p", today)
    accounts_db.commit()

    # 12 asados on the 1st of each of the last 12 months (k=0 is this
    # month). Every weight 1, so Asador = 1.0 point, Comensal = 0.7.
    def month_start(k):
        y, m = today.year, today.month - k
        while m < 1:
            m += 12
            y -= 1
        return dt.date(y, m, 1)

    beef = config.CATEGORIAS_CON_DESPIECE[0]
    full = lambda d: max(d, key=d.get)
    coccion, superficie, local = full(config.COCCION_WEIGHTS), full(config.SUPERFICIE_WEIGHTS), full(config.LOCAL_WEIGHTS)
    asador, comensal = config.FIRE_ROLE, "Comensal"
    cuts = {6: ["Lomo Vetado"], 5: ["Lomo Vetado", "Entraña"], 4: ["Malaya"], 3: ["Plateada"], 2: ["Palanca"]}
    places = {11: "Casa Uno", 10: "  casa   uno ", 9: "Quincho Dos", 8: "Parque Tres", 7: "Playa Cuatro", 6: "Campo Cinco"}
    actor = ar.Actor(user_id=ana, name="Ana Asadora")
    asado_ids = {}
    for k in range(11, -1, -1):
        people = [(ana, asador if k <= 9 else comensal)]
        if k >= 10:
            people += [(beto, comensal), (caro, comensal)]
        asado_ids[k] = ar.create(db, ar.AsadoInput(
            date=month_start(k).isoformat(), nombre=f"Asado mes {k}", tipos_carne=[beef],
            coccion=coccion, superficie=superficie, local=local, participants=people,
            cortes=cuts.get(k, []), location=places.get(k, "")), actor)
    # A PLANNED asado with Ana in charge: must not count anywhere.
    ar.create(db, ar.AsadoInput(
        date=(today + dt.timedelta(days=20)).isoformat(), nombre="Asado planificado", tipos_carne=[beef],
        coccion=coccion, superficie=superficie, local=local, participants=[(ana, asador)],
        cortes=["Filete", "Abastero", "Asiento", "Ganso", "Posta Rosada"], location="Lugar Planificado"), actor)
    # Beto uploads 10 photos to a confirmed asado (straight into the
    # table: the upload itself is section 14's business).
    for n in range(10):
        db.execute("INSERT INTO asado_fotos (asado_id, public_id, width, height, added_by, added_at) VALUES (?, ?, 1, 1, ?, ?)",
                   (asado_ids[11], f"brasa/dev/grupo-p/foto{n}", beto, f"{month_start(11).isoformat()} 10:0{n}:00"))
    db.commit()

    p = profiles.build(db, accounts_db, group, ana, today)
    bt = profiles.build(db, accounts_db, group, beto, today)
    cr = profiles.build(db, accounts_db, group, caro, today)
    by_id = lambda prof: {b["id"]: b for b in prof["badges"]}
    ia, ib, ic = by_id(p), by_id(bt), by_id(cr)

    # Exact equality on purpose: the total is rounded once in
    # group_stats(), so a float sum like 11.399999999999999 can't put
    # someone a level too low with "Te faltan 0,0".
    check("points: confirmed asados only (10 x 1.0 + 2 x 0.7 = 11.4), rounded exactly", p["points"] == 11.4, repr(p["points"]))
    check("asados: 12 (the planned one doesn't count)", p["asados"] == 12, str(p["asados"]))
    check("a cargo del fuego: 10 (the planned one doesn't count)", p["fire"] == 10, str(p["fire"]))
    check("points this month: only this month's asado (1.0)", p["points_month"] == 1.0, repr(p["points_month"]))
    check("level from the points: 11.4 -> level 2", p["level"]["number"] == 2, str(p["level"]))
    # A float SUM can land a hair under a threshold (9.999999999999998
    # instead of 10: older SQLite versions sum naively, newer ones
    # compensate). group_stats() rounds the total to 2 decimals so the
    # level never depends on that. Proven with a total that is
    # deliberately a hair under 10, in a tiny in-memory database with
    # just the columns group_stats() reads.
    mem = sqlite3.connect(":memory:")
    mem.row_factory = sqlite3.Row
    mem.execute("CREATE TABLE asados (id INTEGER PRIMARY KEY, date TEXT, status TEXT)")
    mem.execute("CREATE TABLE participations (user_id INTEGER, asado_id INTEGER, points REAL, rol TEXT)")
    mem.execute("INSERT INTO asados VALUES (1, '2020-01-01', 'confirmado')")
    mem.execute("INSERT INTO participations VALUES (1, 1, 9.999999999999998, 'Comensal')")
    rounded = profiles.group_stats(mem, today)[1]["points"]
    mem.close()
    check("a total a hair under a threshold is rounded first (9.999999999999998 -> 10.0, level 2)",
          rounded == 10.0 and profiles.level_for(rounded)["number"] == 2
          and profiles.level_for(9.999999999999998)["number"] == 1, repr(rounded))
    check("position: Ana 1st", p["position"] == 1, str(p["position"]))
    check("tie on points AND asados -> the older account goes first (Caro 2nd, Beto 3rd)",
          cr["position"] == 2 and bt["position"] == 3, f"Caro {cr['position']}, Beto {bt['position']}")

    def earned_on(badge, k):
        return badge["earned"] and badge["date"] == month_start(k)
    check("Primer asado: dated on her first confirmed asado", earned_on(ia["first_asado"], 11))
    check("Diez asados: dated on the 10th", earned_on(ia["ten_asados"], 2))
    check("Bodas de plata not yet: 13 asados to go", not ia["silver_jubilee"]["earned"]
          and ia["silver_jubilee"]["missing_text"] == "13 asados", ia["silver_jubilee"]["missing_text"])
    check("Primer fuego / Mano firme: dated on the 1st and 10th time as Asador",
          earned_on(ia["first_fire"], 9) and earned_on(ia["steady_hand"], 0))
    check("Racha de brasas: completed in the 3rd month in a row", earned_on(ia["ember_streak"], 9))
    # Caro's only run (2 months in a row) ended 10 months ago: it can't
    # be extended, so it must not show as "Le falta 1 mes seguido".
    check("a streak that ended long ago counts as 0, not as the old run",
          not ic["ember_streak"]["earned"] and ic["ember_streak"]["progress"] == 0
          and ic["ember_streak"]["missing_text"] == "3 meses seguidos", str(ic["ember_streak"]["missing_text"]))
    check("Carnicero curioso: the 5th DISTINCT cut (a repeated cut doesn't count; the planned asado's cuts don't either)",
          earned_on(ia["curious_butcher"], 2), str(ia["curious_butcher"]["date"]))
    check("Trotamundos: 'Casa Uno' and '  casa   uno ' are ONE place",
          earned_on(ia["globetrotter"], 6), str(ia["globetrotter"]["date"]))
    check("Un año de brasas: dated on the anniversary; Dos años not yet",
          ia["one_year"]["date"] == badges.add_years(ana_since, 1) and not ia["two_years"]["earned"])
    check("Ojo de fotógrafo: Beto's 10th photo", ib["photographer"]["earned"] and not ia["photographer"]["earned"])
    check("arrival is the FIRST ASADO when the account is newer (v2.0 migration)",
          bt["arrival"] == month_start(11), str(bt["arrival"]))
    check("rarity: Primer asado 100% (all three), Diez asados 33% (only Ana)",
          ia["first_asado"]["rarity"] == 100 and ia["ten_asados"]["rarity"] == 33,
          f'{ia["first_asado"]["rarity"]} / {ia["ten_asados"]["rarity"]}')
    pending = [b for b in p["badges"] if not b["earned"]]
    check("the next badge is the unearned one with the most progress",
          p["next_badge"] is not None and p["next_badge"]["progress"] == max(b["progress"] for b in pending))
    check("the row shows at most the 4 most recent badges, newest first",
          len(p["recent_badges"]) == 4 and all(a["date"] >= b["date"] for a, b in zip(p["recent_badges"], p["recent_badges"][1:])))
    kinds = {m["kind"] for m in p["milestones"]}
    check("the timeline has arrival, first times, prizes and an anniversary, newest first",
          {"arrival", "first", "prize", "anniversary"} <= kinds
          and all(a["date"] >= b["date"] for a, b in zip(p["milestones"], p["milestones"][1:])), str(kinds))
    check("the first asado appears ONCE in the timeline (not as a milestone and again as a badge)",
          sum("primer asado" in m["text"].lower() for m in p["milestones"]) == 1)
    mates = [(m["name"], m["together"]) for m in p["grill_mates"]]
    check("Comparte parrilla con: Beto and Caro, 2 confirmed asados each", sorted(mates) == [("Beto", 2), ("Caro Díaz", 2)], str(mates))
    check("a member id that isn't in this group -> None (404)", profiles.build(db, accounts_db, group, 9999, today) is None)
    db.close()
    accounts_db.close()

    # --- over HTTP ---
    flask_app = app_module.app
    c = flask_app.test_client()
    login(c, "ana_p", "pw-p")
    own = c.get("/perfil")
    html = own.get_data(as_text=True)
    check("GET /perfil -> 200", own.status_code == 200, f"got {own.status_code}")
    check("own profile: name, points, position and 'Lo que viene'",
          "Ana Asadora" in html and "11,4" in html and "1.º del grupo" in html and "profile-next" in html)
    check("own profile: 'Editar perfil' and 'Ver como el grupo'", "Editar perfil" in html and "Ver como el grupo" in html)
    check("the login username never appears on a profile", "ana_p" not in html and "beto_p" not in html)
    check("one sheet per badge + El camino del fuego, each id once",
          html.count('<dialog class="sheet"') == len(badges.BADGES) + 1
          and len(set(re.findall(r'<dialog class="sheet" id="([^"]+)"', html))) == len(badges.BADGES) + 1)
    check("the navbar name links to your profile, marked current",
          re.search(r'href="/perfil"[^>]*class="nav-username nav-current', html) is not None)
    group_view = c.get("/perfil?vista=grupo").get_data(as_text=True)
    check("?vista=grupo: the banner, and NO 'Lo que viene' or own-only buttons",
          "Así te ve el grupo" in group_view and "profile-next" not in group_view
          and "Editar perfil" not in group_view)
    other = c.get(f"/perfil/{beto}").get_data(as_text=True)
    check("someone else's profile: 'Invitar a un asado', no 'Lo que viene'",
          "Invitar a un asado" in other and "profile-next" not in other and "Beto" in other)
    check("/perfil/<your own id> -> redirects to /perfil",
          c.get(f"/perfil/{ana}").headers.get("Location", "").endswith("/perfil"))
    check("the old /usuario/<id> -> redirects to /perfil/<id>",
          c.get(f"/usuario/{beto}").headers.get("Location", "").endswith(f"/perfil/{beto}"))
    check("an unknown member -> 404", c.get("/perfil/9999").status_code == 404)
    outsider = flask_app.test_client()
    login(outsider, "admin_b", "pw-b")
    resp = outsider.get(f"/perfil/{caro}")
    check("another group's member -> 404, and nothing of theirs on the page",
          resp.status_code == 404 and "Caro" not in resp.get_data(as_text=True), f"got {resp.status_code}")
    check("anonymous /perfil -> login page", is_login_redirect(flask_app.test_client().get("/perfil")))

    # The navbar's "you're on your profile" colour must beat :visited.
    # Both rules are (0,2,0), so source ORDER decides: the current rule
    # has to come after the ":visited" one (a browser can't be asked,
    # since :visited colours can't be read back - CLAUDE.md).
    css_text = (REPO_ROOT / "static" / "style.css").read_text(encoding="utf-8")
    visited_at = css_text.find(".nav-username:visited")
    current_at = css_text.find(".nav-username.nav-current")
    check("navbar: the current-profile colour comes AFTER .nav-username:visited and repeats :visited",
          0 <= visited_at < current_at and ".nav-username.nav-current:visited" in css_text,
          f"visited at {visited_at}, current at {current_at}")

    # Contrast of the new colour pairs (BRAND.md section 2).
    css = (REPO_ROOT / "static" / "style.css").read_text(encoding="utf-8")
    brand = dict(re.findall(r"--brasa-([a-z-]+):\s*(#[0-9A-Fa-f]{6})", css))
    for text, bg, floor in (("pergamino", "cobre-oscuro", 4.5), ("cobre-oscuro", "banda", 4.5),
                            ("cuero", "nogal", 4.5), ("pergamino", "cobre", 3.0), ("cobre", "pergamino", 3.0)):
        ratio = _contrast(brand[text], brand[bg])
        check(f"profile colours: {text} on {bg} >= {floor}:1", ratio >= floor, f"{ratio:.2f}:1")


def _contrast(hex_a, hex_b):
    """WCAG 2.1 contrast ratio between two "#rrggbb" colours."""
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    a, b = lum(hex_a), lum(hex_b)
    return (max(a, b) + 0.05) / (min(a, b) + 0.05)


def run_brand(app_module, tmp, ids):
    section("brand: Brasa (docs/brand/BRAND.md)")
    css = (REPO_ROOT / "static" / "style.css").read_text(encoding="utf-8")
    root = re.search(r":root\s*\{(.*?)\n\}", css, re.S).group(1)
    brand = dict(re.findall(r"--brasa-([a-z-]+):\s*(#[0-9A-Fa-f]{6})", root))

    # 1. The brand colours in style.css are BRAND.md's, value for value.
    doc = (REPO_ROOT / "docs" / "brand" / "BRAND.md").read_text(encoding="utf-8")
    doc_tokens = dict(re.findall(r"`--brasa-([a-z-]+)`\s*\|[^|]*\|\s*`(#[0-9A-Fa-f]{6})`", doc))
    check("every --brasa-* colour in BRAND.md is in style.css with the same value",
          doc_tokens and all(brand.get(k, "").lower() == v.lower() for k, v in doc_tokens.items()),
          f"differs: {[k for k, v in doc_tokens.items() if brand.get(k, '').lower() != v.lower()]}")

    # 2. No hex colour outside :root - every rule goes through a role
    #    variable, so the palette can't silently fork. (Comments are
    #    stripped first: they may quote a colour to explain it.)
    body = re.sub(r"/\*.*?\*/", "", css.replace(root, ""), flags=re.S)
    stray = sorted(set(re.findall(r"#[0-9A-Fa-f]{3,8}\b", body)) - set())
    stray = [h for h in stray if not re.search(r"url\([^)]*" + re.escape(h), body)]
    check("no hard-coded hex colours in style.css outside :root", not stray, f"found {stray}")
    check("no leftover gold or pre-3.0.0 fonts in style.css",
          "--color-gold" not in body and "EB Garamond" not in css and "'Inter'" not in css)

    # 3. Per-user colours: every slot readable on the cream page AND the
    #    cards (3:1 is the floor for a coloured mark), and none of them is
    #    the brand burgundy (which means "active" in this UI).
    for i, colour in enumerate(app_module.USER_COLOR_PALETTE, 1):
        on_page = _contrast(colour, brand["pergamino"])
        on_card = _contrast(colour, brand["papel"])
        check(f"per-user colour {i} ({colour}) is >= 3:1 on Pergamino and Papel",
              on_page >= 3 and on_card >= 3, f"{on_page:.2f}:1 / {on_card:.2f}:1")
    check("no per-user colour is the brand burgundy",
          brand["burdeo"].lower() not in [c.lower() for c in app_module.USER_COLOR_PALETTE])

    # 4. The logo files the app serves are the brand's masters, unchanged
    #    (BRAND.md: "never redraw the logo"). static/brand/ exists only
    #    because Flask doesn't serve docs/.
    served = sorted((REPO_ROOT / "static" / "brand").glob("*.svg"))
    check("static/brand/ holds at least one logo file", bool(served))
    for f in served:
        master = REPO_ROOT / "docs" / "brand" / "logo" / f.name
        check(f"static/brand/{f.name} is byte-identical to docs/brand/logo/{f.name}",
              master.exists() and master.read_bytes() == f.read_bytes(),
              "re-copy it from the master, never edit it by hand")

    # 5. The app calls itself Brasa, and every logo it references exists.
    c = app_module.app.test_client()
    page = c.get("/login").get_data(as_text=True)
    check("the login page's tab title is '... – Brasa'", re.search(r"<title>[^<]*– Brasa</title>", page) is not None)
    check("the login page shows the full Brasa logo", "brand/brasa-logo-burdeo.svg" in page)
    login(c, "admin_a", "pw-a")
    home = c.get("/").get_data(as_text=True)
    check("the header shows the B and the group's name (not a horizontal B + BRASA lockup)",
          "brand/brasa-isotipo-cuero.svg" in home and 'class="nav-group-name"' in home
          and "logotipo" not in home)
    for ref in sorted(set(re.findall(r"/static/(brand/[^\"']+\.svg|favicon\.svg)", page + home))):
        check(f"/static/{ref} is served", c.get(f"/static/{ref}").status_code == 200)


# ---------------------------------------------------------------------
# --real-copy: every page against a SNAPSHOT of the real data
# ---------------------------------------------------------------------
def run_real_copy(app_module, tmp):
    """Catches the bugs a two-row test site can't: a page that breaks on
    a NULL that only old imported rows have, a query that's fine with 1
    asado and slow with 300, a template choking on a long address.
    GET requests only, against copies - see the header."""
    section("real-copy: every page against a snapshot of your real data")
    src_accounts = REPO_ROOT / "accounts.db"
    if not src_accounts.exists():
        note("no accounts.db in the repo - nothing to copy (fresh checkout?)")
        return
    real = Path(tmp, "real")
    (real / "groups").mkdir(parents=True)

    def snapshot(src, dst):
        # Opened READ-ONLY (mode=ro) - the real file can't be written
        # through this connection even by mistake.
        s = sqlite3.connect(f"file:{src.as_posix()}?mode=ro", uri=True)
        d = sqlite3.connect(dst)
        s.backup(d)
        s.close()
        d.close()

    snapshot(src_accounts, real / "accounts.db")
    acc = sqlite3.connect(real / "accounts.db")
    acc.row_factory = sqlite3.Row
    groups = acc.execute("SELECT id, slug, name FROM asado_groups ORDER BY id").fetchall()
    for g_row in groups:
        snapshot(REPO_ROOT / "groups" / f"{g_row['slug']}.db", real / "groups" / f"{g_row['slug']}.db")

    # Run every deploy migration on the COPIES first, as a deploy does
    # (README, "Deploying an update", step 3 - read from there so this
    # list can't go stale). Without this, a branch that adds a column
    # would test new code against old-shaped copies and fail on "no such
    # column" even though the deploy would be fine. migrate_to_groups.py
    # is skipped: it converts a pre-v2.0 asados.db, not a group file.
    # The local REAL files are untouched either way (the fingerprint
    # check at the end proves it); migrate them yourself when ready.
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    deploy = readme.split("## Deploying an update", 1)[-1].split("### Why the order matters", 1)[0]
    import importlib
    for script in re.findall(r"python3? (migrate_\w+)\.py", deploy):
        if script == "migrate_to_groups":
            continue
        module = importlib.import_module(script)
        for g_row in groups:
            copy = str(real / "groups" / f"{g_row['slug']}.db")
            quiet = io.StringIO()
            with contextlib.redirect_stdout(quiet):
                rc = module.main(copy)
            check(f"[{g_row['slug']}] {script}.py on the copy -> OK", rc == 0, quiet.getvalue()[-300:])

    app_module.ACCOUNTS_DATABASE = str(real / "accounts.db")
    app_module.GROUPS_DIR = str(real / "groups")
    app_module.BACKUP_ROOT = str(real / "backups")
    flask_app = app_module.app

    for g_row in groups:
        gdb = group_db(str(real), g_row["slug"])
        counts = {t: gdb.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("asados", "participations", "users")}
        print(f"  -- group '{g_row['name']}' ({g_row['slug']}): {counts}")
        # Log in WITHOUT a password: we don't know real passwords (and
        # shouldn't), so set the session's account_id directly - exactly
        # what login() itself stores - for one of the group's admins.
        m = acc.execute("""
            SELECT memberships.account_id, memberships.member_id FROM memberships
            WHERE group_id = ? ORDER BY id""", (g_row["id"],)).fetchall()
        admin_row = next((r for r in m if gdb.execute(
            "SELECT role FROM users WHERE id = ?", (r["member_id"],)).fetchone()["role"] == "admin"), m[0] if m else None)
        if admin_row is None:
            note(f"group {g_row['slug']} has no members - skipped")
            continue
        client = flask_app.test_client()
        with client.session_transaction() as s:
            s["account_id"] = admin_row["account_id"]

        newest = gdb.execute("SELECT id FROM asados ORDER BY date DESC, id DESC LIMIT 1").fetchone()
        oldest = gdb.execute("SELECT id FROM asados ORDER BY date ASC, id ASC LIMIT 1").fetchone()
        urls = []
        for rule in flask_app.url_map.iter_rules():
            if "GET" not in rule.methods or rule.endpoint in PUBLIC_ENDPOINTS or rule.arguments:
                continue
            urls.append(url_for_rule(flask_app, rule, {}))
        urls += [f"/?page={p}" for p in (2, 999)]
        urls += [f"/base-asados?page={p}" for p in (2, 999)]
        # The calendar (#5) on the first month with data, a month with
        # none, and a malformed ?mes= (which must fall back, not error).
        first = gdb.execute("SELECT MIN(date) FROM asados").fetchone()[0]
        urls += [f"/?mes={m}" for m in ((first or "2020-01")[:7], "1999-01", "garbage")]
        urls += [f"/resumen?sort={s}&dir={d}" for s, d in (("points", "asc"), ("1; DROP TABLE users--", "desc"))]
        for a in (newest, oldest):
            if a:
                urls.append(f"/asado/{a['id']}")
        # Every member's profile (#34). The logged-in member's own id
        # redirects to /perfil, so these follow redirects (only these:
        # following them everywhere would hide a bounce to /login).
        urls += [f"/perfil/{r['id']}" for r in gdb.execute("SELECT id FROM users")] + ["/perfil?vista=grupo"]
        for url in sorted(set(urls)):
            try:
                resp = client.get(url, follow_redirects=url.startswith("/perfil/"))
                check(f"[{g_row['slug']}] GET {url} -> 200", resp.status_code == 200, f"got {resp.status_code}")
            except Exception as e:
                check(f"[{g_row['slug']}] GET {url} -> 200", False, f"raised {type(e).__name__}: {e}")
        after = {t: gdb.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0] for t in ("asados", "participations", "users")}
        check(f"[{g_row['slug']}] row counts unchanged by browsing (GET never writes)", after == counts, f"{counts} -> {after}")
        gdb.close()
    acc.close()


# ---------------------------------------------------------------------
# --browser: Playwright layout sweep
# ---------------------------------------------------------------------
def run_browser(app_module, tmp):
    """The checks CLAUDE.md keeps doing by hand: no page-level sideways
    scroll at any width, and the navbar breakpoint still sitting where
    the links actually stop fitting. Each width gets a FRESH page.goto()
    - resizing an already-loaded page doesn't re-run inline scripts like
    the Resumen chart's isNarrow, which once made a sweep "pass" a bug it
    never actually tested (see CLAUDE.md)."""
    section("browser: layout sweep (Playwright)")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        note("playwright not installed - `pip install playwright` then `playwright install chromium`")
        return
    from werkzeug.serving import make_server

    # Point the app back at the throwaway site and give it something to
    # show: a couple of asados so cards, tables and the chart all render.
    app_module.ACCOUNTS_DATABASE = os.path.join(tmp, "accounts.db")
    app_module.GROUPS_DIR = os.path.join(tmp, "groups")
    app_module.BACKUP_ROOT = os.path.join(tmp, "backups")
    seed_db = group_db(tmp, "grupo-a")
    has_asados = seed_db.execute("SELECT COUNT(*) FROM asados").fetchone()[0]
    seed_db.close()
    if not has_asados:
        import config
        c = app_module.app.test_client()
        login(c, "admin_a", "pw-a")
        for i, date in enumerate(("2025-11-02", "2026-02-14", "2026-06-20")):
            c.post("/asado/new", data={
                "date": date, "nombre": f"Asado de prueba con un nombre bastante largo {i}",
                "tipo_carne": [list(config.TIPO_CARNE_WEIGHTS)[i]], "coccion": list(config.COCCION_WEIGHTS)[0],
                "superficie": list(config.SUPERFICIE_WEIGHTS)[0], "local": list(config.LOCAL_WEIGHTS)[0],
                "location": "Avenida Libertador Bernardo O'Higgins 1234, Santiago, Región Metropolitana, Chile",
                "latitude": "-33.44", "longitude": "-70.65", "people": "4",
                "participant_user_id": ["1", "2"], "participant_rol": list(config.ROL_WEIGHTS)[:2],
                "csrf_token": csrf(c), "form_token": form_token(c)})

    # Worst-case display name for every page in the sweep (see LONG_DISPLAY_NAME).
    name_db = group_db(tmp, "grupo-a")
    name_db.execute("UPDATE users SET name = ? WHERE username = 'admin_a'", (LONG_DISPLAY_NAME,))
    name_db.commit()
    name_db.close()
    acc = sqlite3.connect(os.path.join(tmp, "accounts.db"))
    acc.execute("UPDATE asado_groups SET name = ? WHERE slug = 'grupo-a'", (LONG_GROUP_NAME,))
    acc.commit()
    acc.close()
    bp = navbar_breakpoint()
    widths = sorted(set(SWEEP_WIDTHS) | {bp, bp + 1})

    server = make_server("127.0.0.1", 0, app_module.app, threaded=True)
    port = server.server_port
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    # Screenshots go in their OWN temp folder, outside the throwaway site,
    # so they survive its cleanup - they're for looking at afterwards.
    shots = Path(tempfile.mkdtemp(prefix="asados-smoke-shots-"))
    other_db = group_db(tmp, "grupo-a")
    other_member = other_db.execute("SELECT id FROM users WHERE username = 'normal_a'").fetchone()[0]
    other_db.close()
    pages = ["/", "/asado/new", "/resumen", "/base-asados", "/ubicaciones", "/config", "/actividad", "/cortes",
             "/perfil", "/perfil?vista=grupo", f"/perfil/{other_member}"]

    try:
        with sync_playwright() as p:
            try:
                browser = p.chromium.launch()
            except Exception as e:
                note("chromium not installed for Playwright - run `playwright install chromium`", str(e).splitlines()[0])
                return
            ctx = browser.new_context()
            page = ctx.new_page()
            page.goto(base + "/login")
            page.fill('input[name="username"]', "admin_a")
            page.fill('input[name="password"]', "pw-a")
            page.click('button[type="submit"], input[type="submit"]')
            page.wait_for_load_state("networkidle")

            for width in widths:
                page.set_viewport_size({"width": width, "height": 900})
                for path in pages:
                    page.goto(base + path, wait_until="networkidle")
                    overflow = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                    check(f"{width}px {path}: no page-level sideways scroll", overflow <= 0, f"{overflow}px too wide")
                    if width in (375, 1600):
                        page.screenshot(path=str(shots / f"{width}{re.sub(r'[/?=]', '_', path) or '_home'}.png"), full_page=True)
                if width in (bp, bp + 1):
                    page.goto(base + "/", wait_until="networkidle")
                    toggle = page.is_visible(".nav-toggle")
                    height = page.evaluate("document.querySelector('.navbar').getBoundingClientRect().height")
                    # A row can stay "one row" while a label quietly breaks
                    # onto two lines INSIDE its own link (3.0.0: measured
                    # 77px, under the 80px limit, with "Añadir Asado"
                    # wrapped). So also require every link to be the same
                    # height - a wrapped label makes its link taller.
                    link_heights = page.evaluate(
                        "[...document.querySelectorAll('.navbar-right .nav-link')]"
                        ".map(e => e.getBoundingClientRect().height)")
                    spread = max(link_heights) - min(link_heights) if link_heights else 0
                    if width == bp + 1:
                        check(f"{width}px (just above the breakpoint), longest names: links in one row, no label wrapped",
                              not toggle and height < 80 and spread < 2,
                              f"toggle visible={toggle}, navbar {height:.0f}px, link heights differ by {spread:.0f}px"
                              " - re-measure the breakpoint (see style.css)")
                    else:
                        check(f"{width}px (the breakpoint): hamburger menu takes over", toggle,
                              f"the {bp}px media query isn't applying")

            # --- Stored XSS through a display name (fixed in 2.1.0) ---
            # Every member can set their own display name, so it's the
            # one piece of user text that reaches EVERY page. The asado
            # form's live points preview once glued it into innerHTML.
            # A real browser is the only way to test this: Jinja's
            # escaping is server-side, but the bug was in JavaScript.
            payload = '<img src=x onerror="window.__xss=1">'
            name_db = group_db(tmp, "grupo-a")
            name_db.execute("UPDATE users SET name = ? WHERE username = 'normal_a'", (payload,))
            normal_id = name_db.execute("SELECT id FROM users WHERE username = 'normal_a'").fetchone()[0]
            name_db.commit()
            name_db.close()
            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(base + "/asado/new", wait_until="networkidle")
            page.select_option("select[name='participant_user_id']", str(normal_id))
            page.wait_for_timeout(300)  # let the points preview rebuild
            preview = page.evaluate("document.getElementById('points-summary').textContent")
            check("display name with markup shows as TEXT in the points preview",
                  payload in preview, f"preview text was: {preview[:120]!r}")
            for path in ("/asado/new", "/", "/resumen", f"/perfil/{normal_id}", "/perfil", "/base-asados", "/config"):
                page.goto(base + path, wait_until="networkidle")
                if path == "/asado/new":
                    page.select_option("select[name='participant_user_id']", str(normal_id))
                    page.wait_for_timeout(300)
                fired = page.evaluate("window.__xss === 1")
                check(f"no script runs from a display name on {path}", not fired,
                      "a display name was inserted as HTML - stored XSS")
            # --- Photo upload, end to end in a real browser (issue #28) ---
            # The browser half is the riskiest part (shrinking, signing,
            # uploading, auto-saving) and only a browser can run it.
            # Playwright PLAYS Cloudinary: requests to api.cloudinary.com
            # are answered here, never sent. The test photo is 3000x2000
            # with a GPS location planted in its EXIF; what "arrives at
            # Cloudinary" must be <= 2000px and carry no GPS.
            import fotos
            from PIL import Image
            secret = "smoke-browser-secret"
            cfg_path = os.path.join(tmp, "cloudinary-browser.txt")
            with open(cfg_path, "w", encoding="utf-8") as f:
                f.write("cloud_name = smoke\napi_key = 1\napi_secret = " + secret + "\n")
            original_config_file = fotos.CONFIG_FILE
            fotos.CONFIG_FILE = cfg_path
            received = []

            def fake_cloudinary(route):
                body = route.request.post_data_buffer or b""
                pid = re.search(rb'name="public_id"\r\n\r\n([^\r]+)', body).group(1).decode()
                start = body.index(b"\xff\xd8")            # the JPEG inside the multipart body
                end = body.rindex(b"\xff\xd9") + 2
                received.append(body[start:end])
                route.fulfill(status=200, content_type="application/json", body=json.dumps({
                    "public_id": pid, "version": 1764350000, "width": 2000, "height": 1333,
                    "signature": fotos.sign({"public_id": pid, "version": "1764350000"}, secret)}))

            # A tiny PNG for every photo URL, so the gallery renders offline.
            tiny = io.BytesIO()
            Image.new("RGB", (4, 4), (150, 70, 40)).save(tiny, "PNG")
            page.route("https://api.cloudinary.com/**", fake_cloudinary)
            page.route("https://res.cloudinary.com/**", lambda route: route.fulfill(status=200, content_type="image/png", body=tiny.getvalue()))

            photo_path = os.path.join(tmp, "foto-con-gps.jpg")
            img = Image.new("RGB", (3000, 2000), (180, 90, 40))
            exif = Image.Exif()
            exif[0x8825] = {1: "S", 2: (33.0, 26.0, 0.0), 3: "W", 4: (70.0, 39.0, 0.0)}  # GPSInfo: Santiago
            img.save(photo_path, "JPEG", exif=exif)
            check("the test photo really carries a GPS location before upload",
                  0x8825 in Image.open(photo_path).getexif())

            target = group_db(tmp, "grupo-a").execute("SELECT id FROM asados ORDER BY id LIMIT 1").fetchone()[0]
            before = group_db(tmp, "grupo-a").execute("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", (target,)).fetchone()[0]
            page.set_viewport_size({"width": 1280, "height": 900})
            page.goto(base + f"/asado/{target}", wait_until="networkidle")
            with page.expect_navigation(timeout=20000):  # the picker submits by itself once uploaded
                page.set_input_files("#foto-choose-input", photo_path)
            after = group_db(tmp, "grupo-a").execute("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", (target,)).fetchone()[0]
            check("choosing a photo on an asado's page uploads it and saves it (1 new row)", after == before + 1,
                  f"{before} -> {after}")
            check("...and the page says so", "Foto añadida" in page.content())
            if received:
                arrived = Image.open(io.BytesIO(received[0]))
                check("what reached 'Cloudinary' was shrunk to at most 2000px", max(arrived.size) <= 2000, str(arrived.size))
                check("...and carries NO GPS location (EXIF dropped by the browser)",
                      0x8825 not in arrived.getexif())
            else:
                check("the browser sent the photo to 'Cloudinary'", False, "no upload was intercepted")
            check("the gallery now shows the photo", page.locator(".galeria-tile").count() >= 1)
            fotos.CONFIG_FILE = original_config_file
            page.unroute("https://api.cloudinary.com/**")
            page.unroute("https://res.cloudinary.com/**")

            # --- Profile bottom sheets (issue #34) ---
            # A <dialog> only opens, closes on Esc and closes on a tap
            # outside in a real browser; the test client can't see that.
            for width in (320, 375, 1280):
                page.set_viewport_size({"width": width, "height": 800})
                page.goto(base + "/perfil", wait_until="networkidle")
                page.click(".profile-rank")
                page.wait_for_timeout(400)  # the sheet slides up for 0.22s; measure where it LANDS
                is_open = page.evaluate("document.getElementById('sheet-path').open")
                box = page.evaluate("(() => { const r = document.querySelector('#sheet-path').getBoundingClientRect();"
                                    " return [r.left, r.right, r.bottom]; })()")
                check(f"{width}px: tapping the rank opens 'El camino del fuego' as a sheet at the bottom",
                      is_open and box[0] >= -1 and box[1] <= width + 1 and abs(box[2] - 800) <= 2, f"open={is_open}, box={box}")
                page.keyboard.press("Escape")
                check(f"{width}px: Esc closes the sheet",
                      not page.evaluate("document.getElementById('sheet-path').open"))
                page.click(".medal-row .medal-button")
                opened = page.evaluate("[...document.querySelectorAll('dialog.sheet')].filter(d => d.open).length")
                page.mouse.click(width // 2, 10)   # the dimmed page above the sheet
                still = page.evaluate("[...document.querySelectorAll('dialog.sheet')].filter(d => d.open).length")
                check(f"{width}px: a badge opens its sheet, and a tap outside closes it",
                      opened == 1 and still == 0, f"open before={opened}, after={still}")
            browser.close()
    finally:
        server.shutdown()
    print(f"  screenshots (375px and 1600px): {shots}")


# ---------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Smoke-test the asados app against throwaway data.")
    parser.add_argument("--real-copy", action="store_true", help="also browse every page against a COPY of the real data")
    parser.add_argument("--browser", action="store_true", help="also run the Playwright layout sweep")
    parser.add_argument("--all", action="store_true", help="everything")
    parser.add_argument("--keep", action="store_true", help="don't delete the temp folder afterwards")
    args = parser.parse_args()
    if args.all:
        args.real_copy = args.browser = True

    before = fingerprint(real_data_files())
    original_cwd = os.getcwd()
    tmp = tempfile.mkdtemp(prefix="asados-smoke-")
    print(f"Throwaway site: {tmp}")
    os.chdir(tmp)  # point 1 of the header - BEFORE any project import
    crashed = False
    try:
        sys.path.insert(0, str(REPO_ROOT))
        section("setup")
        ids = build_throwaway_site()
        app_module = import_app(tmp)
        run_functional(app_module, tmp, ids)
        run_record_module(app_module, tmp, ids)
        run_planned(app_module, tmp, ids)
        run_calendar(app_module, tmp, ids)
        run_brand(app_module, tmp, ids)
        run_fotos(app_module, tmp, ids)
        run_profile(app_module, tmp, ids)
        if args.browser:
            run_browser(app_module, tmp)
        if args.real_copy:
            run_real_copy(app_module, tmp)
    except Exception:
        crashed = True
        traceback.print_exc()
        check("the smoke test itself ran to completion", False, "crashed - see traceback above")
    finally:
        os.chdir(original_cwd)

    section("safety: real data untouched")
    after = fingerprint(real_data_files())
    check(f"{len(before)} real database file(s) byte-identical before and after", before == after,
          "A REAL DATABASE CHANGED DURING THE TEST - check backups/ before doing anything else")

    if args.keep or crashed:
        print(f"\nKept the throwaway folder: {tmp}")
    else:
        shutil.rmtree(tmp, ignore_errors=True)

    fails = [r for r in RESULTS if r[0] == "FAIL"]
    notes = [r for r in RESULTS if r[0] == "NOTE"]
    passes = sum(1 for r in RESULTS if r[0] == "PASS")
    print("\n" + "=" * 64)
    print(f"{passes} passed, {len(fails)} failed, {len(notes)} note(s)")
    for status, sec, name, detail in fails:
        print(f"  FAIL [{sec}] {name}" + (f"\n       -> {detail}" if detail else ""))
    print("SMOKE TEST " + ("FAILED" if fails else "PASSED"))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
