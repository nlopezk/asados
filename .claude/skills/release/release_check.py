# =====================================================================
# release_check.py  (part of the `release` Claude skill)
# The mechanical half of cutting a release: everything that can be
# checked by reading files and asking git, with no judgement involved.
#
#   python .claude/skills/release/release_check.py           # before bumping
#   python .claude/skills/release/release_check.py 2.1.0     # after bumping: is 2.1.0 everywhere?
#
# Exit code 0 = all clear, 1 = something to fix (each one printed).
# Read-only: it never edits a file, stages, commits or tags anything.
#
# Every check here is a mistake this project has made, or nearly made:
#   * the version number lives in FOUR hand-maintained places (VERSION
#     in app.py, CHANGELOG.md, the "Currently at vX" line in CLAUDE.md,
#     and the git tag), and nothing keeps them in sync. The footer has
#     shown a stale number before.
#   * real data (*.db, Base Histórica*.csv) and secrets (secret_key.txt,
#     export_token.txt) sitting one `git add .` away from a PUBLIC repo
#     - it happened twice with the historical CSV.
#   * a broken migrations/ folder (a duplicated or skipped number), or a
#     deploy guide that no longer says `manage.py migrate`, so a new
#     migration would never be run on the live server.
# =====================================================================

import re
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

# Never committable, whatever .gitignore says. Patterns are matched
# against repo-relative paths (fnmatch-style via Path.match).
FORBIDDEN = ["*.db", "Base Hist*rica*.csv", "secret_key.txt", "export_token.txt", "backups/*", "config beta.py"]

problems = []
warnings = []


def git(*args):
    out = subprocess.run(["git", *args], cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8")
    return out.stdout


def forbidden(path):
    p = Path(path)
    return any(p.match(pattern) or path.startswith("backups/") for pattern in FORBIDDEN)


def versions_in_files():
    found = {}
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', (REPO_ROOT / "app.py").read_text(encoding="utf-8"), re.M)
    found["app.py VERSION"] = m.group(1) if m else None
    m = re.search(r"^## \[(\d+\.\d+\.\d+)\]", (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    found["CHANGELOG.md newest entry"] = m.group(1) if m else None
    m = re.search(r"Currently at v(\d+\.\d+\.\d+)", (REPO_ROOT / "CLAUDE.md").read_text(encoding="utf-8"))
    found["CLAUDE.md 'Currently at'"] = m.group(1) if m else None
    tags = [t for t in git("tag", "--sort=-v:refname").split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
    found["newest git tag"] = tags[0][1:] if tags else None
    return found


def main():
    target = sys.argv[1].lstrip("v") if len(sys.argv) > 1 else None

    # --- 1. data and secrets ------------------------------------------
    print("1. Data files and secrets")
    tracked = [f for f in git("ls-files").splitlines() if forbidden(f)]
    for f in tracked:
        problems.append(f"TRACKED BY GIT (must not be): {f}  -> `git rm --cached \"{f}\"`")
    status = git("status", "--porcelain", "--untracked-files=all").splitlines()
    for line in status:
        path = line[3:].strip('"')
        if forbidden(path):
            problems.append(f"about to be committable: {line.strip()}  -> add a .gitignore PATTERN for it")
    for f in ("accounts.db", "groups/parrilla-y-alma.db", "secret_key.txt", "export_token.txt", "asados.db"):
        if (REPO_ROOT / f).exists() and not git("check-ignore", f).strip():
            problems.append(f"NOT IGNORED: {f} (check .gitignore for leading spaces: `git check-ignore -v \"{f}\"`)")
    print("   ok" if not any("TRACKED" in p or "committable" in p or "IGNORED" in p for p in problems) else "   PROBLEMS - see below")

    # --- 2. working tree ------------------------------------------------
    print("2. Working tree")
    branch = git("rev-parse", "--abbrev-ref", "HEAD").strip()
    if branch != "main":
        warnings.append(f"on branch '{branch}', not main - PythonAnywhere pulls main")
    # Pull requests are merged ON GITHUB now (a partner contributes), so the
    # local main can be behind without anyone noticing. Releasing from a
    # stale main would leave merged work out of the release - or the push
    # would be refused. Fetch first, then compare.
    subprocess.run(["git", "fetch", "--quiet", "origin"], cwd=REPO_ROOT, capture_output=True)
    behind = git("rev-list", "--count", "HEAD..origin/main").strip()
    if branch == "main" and behind not in ("", "0"):
        problems.append(f"local main is {behind} commit(s) behind GitHub (merged pull requests?) - run `git pull` first")
    changed = [l for l in status if not forbidden(l[3:].strip('"'))]
    print(f"   branch {branch}; {len(changed)} changed/untracked file(s) that would go into the release:")
    for l in changed:
        print(f"     {l}")

    # --- 3. version numbers ---------------------------------------------
    print("3. Version numbers")
    found = versions_in_files()
    for where, v in found.items():
        print(f"   {where:<28} {v}")
    if target:
        for where, v in found.items():
            if where == "newest git tag":
                if v == target:
                    problems.append(f"tag v{target} already exists - pick the next number")
            elif v != target:
                problems.append(f"{where} says {v}, release is {target}")
        prev = found["newest git tag"]
        if prev and tuple(map(int, target.split("."))) <= tuple(map(int, prev.split("."))):
            problems.append(f"{target} is not newer than the last tag v{prev}")
    else:
        file_versions = {v for k, v in found.items() if k != "newest git tag"}
        if len(file_versions) > 1:
            warnings.append(f"the files disagree with each other already: {found}")

    # --- 4. migrations: numbered files, one deploy command -------------
    # Since the Dec 2026 reorganisation there is no list of migrations to
    # keep in sync: `python3 manage.py migrate` runs every
    # migrations/mNNN_*.py, oldest first. What can still go wrong is the
    # NUMBERING (two branches both adding "m008", or a gap) and a deploy
    # guide that forgot the command.
    print("4. Migrations (migrations/mNNN_*.py, run by `manage.py migrate`)")
    numbered = sorted(p.name for p in (REPO_ROOT / "migrations").glob("m[0-9][0-9][0-9]_*.py"))
    numbers = [int(n[1:4]) for n in numbered]
    print(f"   in repo: {', '.join(numbered)}")
    if len(set(numbers)) != len(numbers):
        problems.append(f"two migrations share a number: {numbered} - renumber the newer one")
    if sorted(set(numbers)) != list(range(1, len(set(numbers)) + 1)):
        problems.append(f"migration numbers aren't 1..N without gaps: {numbers}")
    leftovers = sorted(p.name for p in REPO_ROOT.glob("migrate_*.py"))
    if leftovers:
        problems.append(f"old-style migration script(s) in the repo root: {leftovers} - "
                        "move into migrations/ as the next mNNN_ file")
    readme = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    deploy = readme.split("## Deploying an update", 1)[-1].split("### Why the order matters", 1)[0]
    if "manage.py migrate" not in deploy:
        problems.append("README's 'Deploying an update' doesn't say `python3 manage.py migrate`")
    workflow = REPO_ROOT / "WORKFLOW.md"
    if workflow.exists():
        section = workflow.read_text(encoding="utf-8").split("### 7.2", 1)[-1].split("### 7.3", 1)[0]
        if "manage.py migrate" not in section:
            problems.append("WORKFLOW.md section 7.2 doesn't say `python3 manage.py migrate`")
    since = found["newest git tag"]
    if since:
        pattern = r"migrations/(m\d{3}_\w+|engine|__init__)\.py$"
        new = [l for l in git("diff", "--name-status", f"v{since}", "--").splitlines() if re.search(pattern, l)]
        new += [f"?? {l[3:]}" for l in status if re.search(pattern, l)]
        if new:
            print(f"   NEW/CHANGED since v{since}: {new}  <- the deploy MUST run `manage.py migrate` before Reload")

    # --- summary --------------------------------------------------------
    print()
    for w in warnings:
        print(f"WARNING: {w}")
    for p in problems:
        print(f"PROBLEM: {p}")
    print("RELEASE CHECK " + ("FAILED" if problems else "PASSED"))
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
