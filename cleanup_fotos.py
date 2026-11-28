# =====================================================================
# cleanup_fotos.py  -  find (and optionally delete) orphaned photos
# on Cloudinary (issue #28)
#
# An ORPHAN is a photo file on Cloudinary that no asado points at. Two
# ordinary things leave them behind, both on purpose:
#   * an asado or photo was deleted while Cloudinary couldn't be
#     reached - the app never lets a third-party outage block a delete
#     (see delete_photo_files() in app.py), so the file stays;
#   * photos were picked on the new-asado form but the asado was never
#     saved (the browser uploads them as soon as they're chosen), or
#     "Quitar" was used on one before saving.
#
# USAGE (from the folder with app.py, on PythonAnywhere or locally):
#   python cleanup_fotos.py            # LIST orphans - changes nothing
#   python cleanup_fotos.py --delete   # list, then ask, then delete them
#
# SAFE BY DESIGN:
#   * Listing is the default; deleting needs --delete AND typing "si".
#   * It only looks inside THIS environment's folders (brasa/live/... on
#     PythonAnywhere, brasa/dev/... on a PC), so a cleanup on your PC
#     can never touch the group's real photos, and vice versa.
#   * Photos uploaded in the last GRACE_HOURS are never called orphans:
#     someone may be filling in the new-asado form right now, with their
#     photos uploaded but not yet saved.
#   * It reads the databases only (connect_existing, never writes).
# Like every script here it never imports app.py (CLAUDE.md).
# =====================================================================

import sys
from datetime import datetime, timedelta, timezone

import fotos
from accounts import connect_existing, group_db_path, ACCOUNTS_DATABASE

GRACE_HOURS = 24


def main(delete):
    config = fotos.load_config()
    if config is None:
        print("cloudinary.txt is missing or incomplete - nothing to check.")
        return 1

    accounts_db = connect_existing(ACCOUNTS_DATABASE)
    groups = accounts_db.execute("SELECT slug, name FROM asado_groups ORDER BY id").fetchall()
    accounts_db.close()

    cutoff = datetime.now(timezone.utc) - timedelta(hours=GRACE_HOURS)
    orphans = []
    for group in groups:
        db = connect_existing(group_db_path(group["slug"]))
        try:
            known = {row[0] for row in db.execute("SELECT public_id FROM asado_fotos")}
        finally:
            db.close()
        on_cloudinary = fotos.list_folder(config, fotos.folder_for(group["slug"]) + "/")
        recent = 0
        for public_id, created_at in sorted(on_cloudinary.items()):
            if public_id in known:
                continue
            # created_at looks like "2026-11-28T17:53:47Z".
            try:
                created = datetime.strptime(created_at, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
            except ValueError:
                created = None
            if created and created > cutoff:
                recent += 1
                continue
            orphans.append(public_id)
        print(f"{group['name']} ({fotos.folder_for(group['slug'])}): "
              f"{len(on_cloudinary)} on Cloudinary, {len(known)} in the database, "
              f"{len([p for p in orphans if p.startswith(fotos.folder_for(group['slug']) + '/')])} orphaned"
              + (f", {recent} recent ones skipped (under {GRACE_HOURS}h old)" if recent else ""))

    if not orphans:
        print("\nNo orphaned photos.")
        return 0
    print("\nOrphaned photos:")
    for public_id in orphans:
        print(f"  {public_id}")
    if not delete:
        print("\nNothing was deleted. Run with --delete to remove them.")
        return 0

    answer = input(f"\nDelete these {len(orphans)} photos from Cloudinary? This can't be undone. Type 'si': ")
    if answer.strip().lower() not in ("si", "sí"):
        print("Cancelled - nothing was deleted.")
        return 0
    failed = [p for p in orphans if not fotos.destroy(config, p)]
    print(f"Deleted {len(orphans) - len(failed)} of {len(orphans)}.")
    for public_id in failed:
        print(f"  could NOT delete: {public_id}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(delete="--delete" in sys.argv[1:]))
