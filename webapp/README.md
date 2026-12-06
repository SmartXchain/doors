# Requirements review web app

Demo Django app. See the "Web app (demo)" section of ../README.md.

    uv run python manage.py migrate
    uv run python manage.py createsuperuser      # once, for /admin/ (people who sign)
    uv run python manage.py runserver 127.0.0.1:8000

Profiles and definitions are kept in the database, loaded from ../profiles/*.yaml and
../standards/definitions.yaml on first use. After pulling changes to the models, delete
../db.sqlite3 and run migrate again (development data is not migrated), then upload again.

Upload file accepts .csv, .pdf, .docx and .pptx; the original file is stored in the
database with the upload (View PDF / Download original), so the database grows with them.
