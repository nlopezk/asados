# Asado photos live on Cloudinary, uploaded straight from the phone

Every asado can hold a gallery of up to 30 photos (issue #28). The photos themselves are stored on **Cloudinary**, on an account made for the app rather than anyone's personal one, and our database only keeps each photo's Cloudinary id, its asado, who added it and when. The browser shrinks each photo to about 2000px (which also strips the GPS location phones embed) and uploads it **directly to Cloudinary** with a signature our server computes. The image bytes never pass through PythonAnywhere. Thumbnails and phone-sized versions are made by Cloudinary from the URL, so no image processing runs on our server.

## Considered Options

- **PythonAnywhere's own disk.** Simplest, with no outside account. Rejected because the free plan's 512 MB is shared with the code, the group databases and their rolling backups. Even with photos shrunk on the phone it would fill after roughly a thousand photos, and a full disk would then also break backups and saving asados.
- **Plain file storage (Cloudflare R2, Backblaze B2, Amazon S3).** About 10 GB free and cheaper at large volume, but we would have to make thumbnails ourselves, and R2 asks for a credit card. More code for a group that will store thousands of photos, not millions.
- **Google Drive or Google Photos.** Free space many people already have, but the API is awkward for an app gallery and access would hang off one person's Google account.
- **Upgrading PythonAnywhere.** The cheap paid plans add little disk, and it turns a free hobby app into a monthly bill.

Cloudinary's free plan (Nov 2026: no credit card, 25 credits a month, one credit being 1 GB stored, 1 GB served or 1,000 new image sizes) covers this group comfortably. Its API host is on PythonAnywhere's free-account allowlist, which matters only for the server's own calls (deleting photos); uploads go from the browser.

## Consequences

- **Photos are outside our backups.** `backup_db.py` copies the databases, which hold the photo ids, not the photos. Losing the Cloudinary account loses the photos. Acceptable for holiday snaps; revisit with the offsite-backup work (#2).
- **Photo URLs are unguessable but public.** Anyone who has an exact photo link can open it without logging in, like a shared-link album. Private delivery would need signed URLs on every view, which isn't worth it for this group.
- **The free plan's terms can change.** If they do, the photos table already stores only ids, so moving to another service means copying files and changing how URLs are built, not a schema change.
- **Deleting an asado deletes its photos on Cloudinary,** but the asado delete never waits on Cloudinary: if the service is unreachable, the asado is deleted anyway and a cleanup command lists the leftover photos.
- **No Cloudinary SDK.** Signing and the delete call use Python's standard library, so `requirements.txt` stays just Flask and nothing new is installed on PythonAnywhere.
