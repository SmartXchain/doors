# Requirements review web app

Demo Django app. See the "Web app (demo)" section of ../README.md.

    python manage.py migrate
    python manage.py runserver 127.0.0.1:8000

After pulling changes to the models, delete ../db.sqlite3 and run migrate again
(development data is not migrated). Upload asks for the document type:
Specification or Technical data package.
