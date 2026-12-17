# =====================================================================
# fotos.py  -  asado photos (issue #28)
#
# Every asado can hold a Galería of up to MAX_FOTOS_POR_ASADO photos.
# The photos THEMSELVES live on Cloudinary, not on PythonAnywhere's disk
# (whose free plan has 512 MB for everything) - the full reasoning is in
# docs/adr/0003-photos-live-on-cloudinary.md. Our database only keeps
# each photo's Cloudinary id (asado_fotos.public_id), its asado, who
# added it and when.
#
# HOW AN UPLOAD WORKS (the photo never passes through our server):
#   1. The browser shrinks the photo (about 2000px, which also strips
#      the GPS location phones hide inside photos) - see _fotos.html.
#   2. It asks OUR server for a signature (upload_params() below, via
#      the /fotos/firma route). Signing proves to Cloudinary that the
#      upload was allowed by whoever holds the account's secret - us -
#      without the secret ever reaching the browser.
#   3. It uploads straight to Cloudinary, which replies with the new
#      photo's public_id, its version and ITS OWN signature over them.
#   4. It tells our server "this photo belongs to this asado". The
#      server checks Cloudinary's signature (verify_upload()), so a
#      tampered form can't attach a photo that wasn't really uploaded to
#      our account, or one from another group's folder.
#
# NO CLOUDINARY LIBRARY. Signing is a SHA-1 of the sorted parameters
# plus the secret, and deleting is one HTTP POST - Python's standard
# library (hashlib, urllib) does both. requirements.txt stays just
# Flask, so nothing new needs installing on PythonAnywhere.
#
# CREDENTIALS live in cloudinary.txt next to app.py (gitignored, one per
# machine, like secret_key.txt). Without it the feature switches itself
# off: no upload buttons, and existing photos simply don't show - the
# rest of the app works exactly as before.
#
# This module does NOT import app.py (same rule as every helper module
# here), so scripts and tests can use it directly.
# =====================================================================

import base64
import hashlib
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from brasa.activity_log import log_edit, now_timestamp

# The most photos one asado can hold. Cloudinary's free plan has a
# monthly budget (storage and viewing share it), and a cap stops one big
# asado from eating it. Agreed with the user as 30 "for the time being";
# changing it is this one line (the page reads it from here too).
MAX_FOTOS_POR_ASADO = 30

# Where the credentials file is. Module-level on purpose, so the smoke
# test can point it at a throwaway file instead of a real one.
CONFIG_FILE = "cloudinary.txt"

# WHICH ENVIRONMENT this is, so photos uploaded while testing on a PC
# never land next to the group's real ones. PythonAnywhere sets
# PYTHONANYWHERE_DOMAIN in its web app's environment (the same signal
# app.py already uses to switch the Secure cookie on).
ENVIRONMENT = "live" if os.environ.get("PYTHONANYWHERE_DOMAIN") else "dev"

# What every uploaded photo is turned into ON ARRIVAL at Cloudinary
# (an "incoming transformation"): at most 2000px on its longest side.
# The browser already shrinks photos, so normally this changes nothing -
# it's the backstop for a browser that couldn't (e.g. an iPhone HEIC
# photo on a computer whose browser can't read HEIC): Cloudinary then
# shrinks it instead, and storing the processed version drops the
# original's hidden metadata, GPS location included. Part of the signed
# parameters, so a tampered request can't skip it.
INCOMING_TRANSFORMATION = "c_limit,h_2000,w_2000"

# The sizes the app shows, as Cloudinary URL transformations. Each one
# is generated once per photo the first time it's asked for, then
# cached by Cloudinary - a handful of sizes keeps the free plan's
# "transformations" budget small. f_auto picks the best format the
# viewer's browser supports (WebP/AVIF); q_auto picks the quality.
#   thumb - the square tiles in the gallery, and the card thumbnail on a computer
#   strip - the wide band on a phone's home-page card
#   full  - the photo viewer (tap a tile)
SIZES = {
    "thumb": "c_fill,g_auto,w_240,h_240,f_auto,q_auto",
    "strip": "c_fill,g_auto,w_800,h_240,f_auto,q_auto",
    "full": "c_limit,w_1600,h_1600,f_auto,q_auto",
}

# A public_id is what Cloudinary names a photo, e.g.
# "brasa/live/parrilla-y-alma/k2j3h4...". Only these characters ever
# appear in the ones we create, and anything else is refused - it ends
# up inside URLs and HTML attributes, so a narrow whitelist is safest.
PUBLIC_ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9/_-]{0,200}$")


# ---------------------------------------------------------------------
# CONFIGURATION
# ---------------------------------------------------------------------
def load_config():
    """Reads cloudinary.txt: three 'key = value' lines (cloud_name,
    api_key, api_secret; '#' starts a comment). Returns a dict, or None
    when the file is missing or incomplete - which means "photos are
    switched off on this machine", never an error page."""
    if not os.path.exists(CONFIG_FILE):
        return None
    config = {}
    with open(CONFIG_FILE, encoding="utf-8") as f:
        for line in f:
            line = line.split("#", 1)[0].strip()
            if "=" in line:
                key, value = line.split("=", 1)
                config[key.strip()] = value.strip()
    if all(config.get(k) for k in ("cloud_name", "api_key", "api_secret")):
        return config
    return None


def folder_for(group_slug):
    """The Cloudinary folder for one group's photos in this environment:
    brasa/live/<group> on PythonAnywhere, brasa/dev/<group> anywhere
    else. Photos are filed per GROUP, not per asado: photos picked on the
    new-asado form upload before the asado exists, so there's no asado
    id yet. Which asado a photo belongs to is the database's job."""
    return f"brasa/{ENVIRONMENT}/{group_slug}"


# ---------------------------------------------------------------------
# SIGNING (Cloudinary's documented scheme)
# ---------------------------------------------------------------------
def sign(params, api_secret):
    """Cloudinary's signature: the parameters sorted by name, joined as
    'a=1&b=2', with the secret glued on the end, SHA-1, in hex. Used in
    both directions - to sign what we send, and to check what
    Cloudinary sends back."""
    to_sign = "&".join(f"{k}={params[k]}" for k in sorted(params))
    return hashlib.sha1((to_sign + api_secret).encode("utf-8")).hexdigest()


def upload_params(config, group_slug):
    """Everything the browser needs for ONE upload straight to
    Cloudinary. The secret is NOT in here - only a signature made with
    it, which covers exactly these parameters and expires (Cloudinary
    refuses a timestamp more than an hour old).

    WE choose the photo's full name (public_id = folder + a random
    part), rather than sending Cloudinary a "folder" and letting it
    pick: newer Cloudinary accounts ("dynamic folders") no longer put
    the folder into the name, which would break the folder check in
    verify_upload(). An explicit public_id comes out the same in every
    account mode, and since it's part of what's signed, one signature
    is good for exactly one photo."""
    signed = {
        "public_id": f"{folder_for(group_slug)}/{secrets.token_hex(12)}",
        "timestamp": str(int(time.time())),
        "transformation": INCOMING_TRANSFORMATION,
    }
    return {
        **signed,
        "api_key": config["api_key"],
        "signature": sign(signed, config["api_secret"]),
        "upload_url": f"https://api.cloudinary.com/v1_1/{config['cloud_name']}/image/upload",
    }


def verify_upload(config, group_slug, public_id, version, signature):
    """True only if Cloudinary really created this photo for THIS group.
    Cloudinary signs every upload reply over public_id + version with
    our secret; recomputing it here proves the browser didn't make the
    photo up. The folder check stops a photo from one group's folder
    being attached to another group's asado.
    compare_digest() for the same reason as the export token check in
    app.py: it takes the same time however much of the value matches."""
    if not (public_id and version and signature):
        return False
    if not PUBLIC_ID_PATTERN.match(public_id) or not public_id.startswith(folder_for(group_slug) + "/"):
        return False
    if not str(version).isdigit():
        return False
    expected = sign({"public_id": public_id, "version": version}, config["api_secret"])
    return secrets.compare_digest(expected, signature)


def foto_url(config, public_id, size):
    """The address of one photo at one of the SIZES above. The size is
    part of the URL - that's how Cloudinary knows what to make."""
    return f"https://res.cloudinary.com/{config['cloud_name']}/image/upload/{SIZES[size]}/{public_id}"


# ---------------------------------------------------------------------
# TALKING TO CLOUDINARY (only deleting and the cleanup listing; uploads
# never pass through here)
# ---------------------------------------------------------------------
def _http(request, timeout=15):
    """The one place a network call happens, so the smoke test can
    replace it and never touch the real Cloudinary."""
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def destroy(config, public_id):
    """Deletes one photo on Cloudinary. Returns True if it's gone (or was
    already gone), False if Cloudinary couldn't be reached or refused.
    NEVER raises: deleting a photo or an asado must not fail because a
    third-party service is down. A False is what manage.py cleanup-fotos finds
    later as a leftover."""
    signed = {"public_id": public_id, "timestamp": str(int(time.time()))}
    body = urllib.parse.urlencode({
        **signed,
        "api_key": config["api_key"],
        "signature": sign(signed, config["api_secret"]),
    }).encode("ascii")
    request = urllib.request.Request(
        f"https://api.cloudinary.com/v1_1/{config['cloud_name']}/image/destroy", data=body, method="POST")
    try:
        result = _http(request)
    except (urllib.error.URLError, OSError, ValueError):
        return False
    return result.get("result") in ("ok", "not found")


def list_folder(config, prefix):
    """Every photo stored under `prefix` on Cloudinary, as
    {public_id: created_at}. Uses the Admin API (HTTP Basic auth with
    the key and secret) - only manage.py cleanup-fotos calls this, never a web
    request. Follows Cloudinary's paging (500 per page)."""
    found = {}
    cursor = None
    token = base64.b64encode(f"{config['api_key']}:{config['api_secret']}".encode()).decode()
    while True:
        query = {"prefix": prefix, "max_results": "500", "type": "upload"}
        if cursor:
            query["next_cursor"] = cursor
        request = urllib.request.Request(
            f"https://api.cloudinary.com/v1_1/{config['cloud_name']}/resources/image/upload?"
            + urllib.parse.urlencode(query),
            headers={"Authorization": f"Basic {token}"})
        page = _http(request, timeout=30)
        for resource in page.get("resources", []):
            found[resource["public_id"]] = resource.get("created_at", "")
        cursor = page.get("next_cursor")
        if not cursor:
            return found


# ---------------------------------------------------------------------
# READING THE FORM
# ---------------------------------------------------------------------
class FotosInvalid(Exception):
    """A photo in the submission couldn't be accepted. The message is
    Spanish and meant for the user (shown via ?error=)."""


def read_uploads(form, config, group_slug):
    """The photos a form says it uploaded, CHECKED. Each arrives as one
    hidden input named "foto" holding "public_id|version|signature|
    width|height" (built by _fotos.html from Cloudinary's reply).
    Returns a list of dicts ready for add_fotos(), or raises
    FotosInvalid. Duplicates in one submission are dropped quietly."""
    raw_values = form.getlist("foto")
    if not raw_values:
        return []
    if config is None:
        raise FotosInvalid("Las fotos no están configuradas en este servidor.")
    uploads, seen = [], set()
    for raw in raw_values:
        parts = raw.split("|")
        if len(parts) != 5:
            raise FotosInvalid("Una de las fotos no llegó bien. Probá subirla de nuevo.")
        public_id, version, signature, width, height = parts
        if not verify_upload(config, group_slug, public_id, version, signature):
            raise FotosInvalid("Una de las fotos no se pudo verificar. Probá subirla de nuevo.")
        if public_id in seen:
            continue
        seen.add(public_id)
        uploads.append({
            "public_id": public_id,
            # Width/height come from the browser and are only used to
            # reserve space for the image, so a bad value is harmless -
            # still, only small positive integers get stored.
            "width": int(width) if width.isdigit() and 0 < int(width) < 20000 else None,
            "height": int(height) if height.isdigit() and 0 < int(height) < 20000 else None,
        })
    return uploads


# ---------------------------------------------------------------------
# THE DATABASE SIDE
# ---------------------------------------------------------------------
def fotos_for(db, asado_id):
    """One asado's photos, oldest first (the first one is its Portada),
    with the display name of whoever added each (NULL once that member
    is deleted - added_by is ON DELETE SET NULL)."""
    return db.execute(
        """
        SELECT asado_fotos.*, users.name AS added_by_name
        FROM asado_fotos LEFT JOIN users ON asado_fotos.added_by = users.id
        WHERE asado_fotos.asado_id = ?
        ORDER BY asado_fotos.id
        """,
        (asado_id,),
    ).fetchall()


def count_fotos(db, asado_id):
    return db.execute("SELECT COUNT(*) FROM asado_fotos WHERE asado_id = ?", (asado_id,)).fetchone()[0]


def insert_fotos(db, asado_id, uploads, actor):
    """INSERTs the rows WITHOUT committing - for asado_record.create(),
    which writes a new asado and its photos in one transaction. Refuses
    to go over the limit."""
    if count_fotos(db, asado_id) + len(uploads) > MAX_FOTOS_POR_ASADO:
        raise FotosInvalid(f"Un asado puede tener como máximo {MAX_FOTOS_POR_ASADO} fotos.")
    for upload in uploads:
        db.execute(
            "INSERT INTO asado_fotos (asado_id, public_id, width, height, added_by, added_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (asado_id, upload["public_id"], upload["width"], upload["height"], actor.user_id, now_timestamp()),
        )


def add_fotos(db, asado_id, uploads, actor):
    """Adds photos to an EXISTING asado, logs it ("Fotos: 5 -> 8") and
    commits - or raises FotosInvalid having written nothing. Logged as
    an edit with a "Fotos" change line, the same way a confirmation is:
    activity_log.action only allows create/edit/delete."""
    asado = db.execute("SELECT nombre, date FROM asados WHERE id = ?", (asado_id,)).fetchone()
    if asado is None:
        raise LookupError(asado_id)
    before = count_fotos(db, asado_id)
    insert_fotos(db, asado_id, uploads, actor)
    log_edit(db, actor.user_id, actor.name, asado_id, asado["nombre"], asado["date"],
             [("Fotos", str(before), str(before + len(uploads)))])
    db.commit()


def delete_foto(db, asado_id, foto_id, actor, is_admin):
    """Deletes one photo's row (the uploader or an admin only), logs it
    and commits. Returns its public_id so the caller can delete the file
    on Cloudinary AFTER the commit - the database is the source of
    truth, and a Cloudinary hiccup must not undo or block the delete.
    Raises LookupError (no such photo in this asado) or PermissionError."""
    foto = db.execute("SELECT * FROM asado_fotos WHERE id = ? AND asado_id = ?", (foto_id, asado_id)).fetchone()
    if foto is None:
        raise LookupError(foto_id)
    if not is_admin and foto["added_by"] != actor.user_id:
        raise PermissionError(foto_id)
    asado = db.execute("SELECT nombre, date FROM asados WHERE id = ?", (asado_id,)).fetchone()
    before = count_fotos(db, asado_id)
    db.execute("DELETE FROM asado_fotos WHERE id = ?", (foto_id,))
    log_edit(db, actor.user_id, actor.name, asado_id, asado["nombre"], asado["date"],
             [("Fotos", str(before), str(before - 1))])
    db.commit()
    return foto["public_id"]
