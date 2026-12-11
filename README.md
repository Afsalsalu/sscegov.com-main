# sscegov.com (Django)

## Banners

Head office manages banners at `/head-office/banners/`. Active banners appear as a carousel on
the franchise dashboard (`/franchise-dashboard/dashboard/`). Uploaded files are stored in
`MEDIA_ROOT/banners/`.

### Deploy checklist

1. **Back up the database before running the migration**, for example:
   `mysqldump -u <db_user> -p sscegov_db > backup-before-banner.sql`
2. Pull the code, then run `python manage.py migrate web`.
3. **`MEDIA_ROOT` (`media/`) must be writable** by the user that runs the app server.
4. **Do not overwrite or clean `media/` during a deploy.** Files uploaded on the server exist
   only there. Do not use `git clean` on it or replace the folder with a local copy.
5. **Check that `MEDIA_URL` (`/media/`) is served** by the web server (for example an nginx
   `location /media/` alias to `MEDIA_ROOT`). Django does not serve media when `DEBUG = False`.
6. The web server's upload limit must allow at least 6 MB (nginx: `client_max_body_size`).
7. Restart the app server.

Banner image URLs are public. Adding, editing, deleting and enabling/disabling need an
Administrator or HeadOffice login.
