# PlantCare — Plant Care Reminder Application

A complete local web application for the Community Based Project (CBP). PlantCare uses a premium botanical visual style with a warm ivory background, forest-green actions, sage details, Playfair Display headings and DM Sans body text.

## Technology
- Frontend: HTML5, CSS3, JavaScript, Jinja templates
- Backend: Python 3.10+ and Flask
- Database: SQLite (created automatically on first run)
- Authentication: Flask-Login with Werkzeug password hashing
- Uploads: local image storage in `static/uploads/`
- JSON API: authenticated plant and due-reminder endpoints

## Run on Windows (recommended)
1. Extract the ZIP.
2. Open the extracted `PlantCare` folder in VS Code.
3. Double-click `run_windows.bat`, or open the VS Code terminal in this folder.
4. The first run installs packages from `requirements.txt`.
5. When the terminal says the server is running, open **http://127.0.0.1:5000**.
6. Create an account from the Register page.

### Run manually
```powershell
py -m pip install -r requirements.txt
py app.py
```
If `py` is unavailable, use `python` instead:
```powershell
python -m pip install -r requirements.txt
python app.py
```

**Important:** Do not use VS Code Live Server / the `Go Live` button. This is a Flask application. Live Server (usually port 5500) only serves static files. Run `app.py` and use port 5000.

## Included features
- Responsive botanical landing page and top navigation
- User registration, login, logout and password hashing
- Personal plant collection: add, view, edit and delete plants
- Plant categories, descriptions, image uploads, search and category filtering
- Per-plant watering and fertilizer intervals
- Automatic next reminders, due-date list and mark-as-complete workflow
- Care history
- Ten built-in plant care guides: Money Plant, Snake Plant, Aloe Vera, Peace Lily, Monstera, Spider Plant, Rubber Plant, Jade Plant, Areca Palm and ZZ Plant
- Plant Help with photo upload and rule-based suggestions from the written symptom description
- Plant journal with dated notes and progress photos
- Dark-mode preference and reminder preference
- Background Web Push reminders through a service worker (requires one-time VAPID setup and browser subscription)
- JSON endpoints described below

## API endpoints
These endpoints require the user to be logged in (use the app's browser session):
- `GET /api/plants` — returns the signed-in user's plants and care intervals as JSON.
- `GET /api/reminders` — returns due, incomplete reminders as JSON (empty when reminders are disabled).

## API keys
No third-party API key is required for the included functionality. No fake, shared, or extra API keys are bundled. Plant Help is deliberately rule-based and does **not** claim to perform AI image diagnosis. If an AI diagnosis or external plant-identification service is added later, it will require a real key obtained by the project owner and stored privately as an environment variable—not committed into the ZIP or source code.

## Data and uploads
- SQLite database: `plantcare.db` (created automatically beside `app.py`)
- Uploaded photos: `static/uploads/`
- Keep these files when moving the project if you want to retain local user data and photos.

## Background push notifications
See `PUSH_NOTIFICATIONS_SETUP.md` for one-time VAPID key setup. After configuring the server keys, sign in, open Settings, and select **Enable background notifications**. Due reminders are sent from 9:00 AM in the server's local timezone. The Flask server and scheduler must remain running; hosted deployments require HTTPS and an always-on service/worker. Push delivery is subject to browser, operating-system, and network settings.

## Notes before public deployment
This package is intended for local demonstration and CBP evaluation. Before public hosting, set a strong `SECRET_KEY` environment variable, use HTTPS, add CSRF protection, configure production hosting, and use a managed database and persistent upload storage. Do not use Flask's development server as a public production server.


## Deploy on Render (single-instance setup)
This project uses SQLite and an in-process APScheduler for push reminders. For the simple Render deployment, use one always-on web service and attach a persistent disk. Do not scale to multiple instances/workers; that would create multiple schedulers and SQLite is not suitable for multi-instance writes.

- Build command: `pip install -r requirements.txt`
- Start command: `gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120 wsgi:app`
- Persistent disk mount path: `/var/data`
- Environment variables: `SECRET_KEY` (long random secret), `DATABASE_PATH=/var/data/plantcare.db`, `UPLOAD_FOLDER=/var/data/uploads`, `TZ=Asia/Kolkata`, `VAPID_PUBLIC_KEY` (generated public key), `VAPID_PRIVATE_KEY=/etc/secrets/vapid_private.pem` (Render secret file path), and `VAPID_CLAIMS_EMAIL=mailto:your-email@example.com`.
- Add a Render Secret File named `vapid_private.pem` containing the private key generated by `generate_vapid_keys.py`. Keep it private and never commit it.
- Use an always-on paid instance for reliable scheduled reminders. Free instances can sleep, so the in-process scheduler cannot guarantee delivery while asleep.
- Keep one instance and one Gunicorn worker. Uploaded images and SQLite data persist on `/var/data`.

For local use, continue to run `py app.py`; for Render, use the `wsgi:app` command above so the scheduler starts under Gunicorn.
