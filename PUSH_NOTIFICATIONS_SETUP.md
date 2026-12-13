# PlantCare background push notification setup

This feature uses Web Push + a service worker. It can notify a subscribed browser when the PlantCare tab is closed, provided the Flask server and scheduler are still running and the browser/device permits background notifications.

## 1. Install dependencies

```powershell
py -m pip install -r requirements.txt
```

## 2. Generate VAPID keys (one time)

Run this in the PlantCare folder:

```powershell
py generate_vapid_keys.py
```

It prints the public key and creates `vapid_private.pem`. Keep the private PEM file secret; do not upload it to GitHub or share it publicly.

## 3. Set environment variables (PowerShell)

Paste the printed public key and the full path to the generated private PEM file:

```powershell
$env:VAPID_PUBLIC_KEY="YOUR_PUBLIC_KEY"
$env:VAPID_PRIVATE_KEY="C:\path\to\PlantCare\vapid_private.pem"
$env:VAPID_CLAIMS_EMAIL="mailto:you@example.com"
py app.py
```

Keep this terminal/server process running. The scheduler checks every minute and sends due reminders from 9:00 AM in the server's local timezone. The app currently has day intervals, not a custom reminder-time field.

## 4. Subscribe the browser

1. Open `http://127.0.0.1:5000` on the same computer (localhost is allowed for development).
2. Log in, open **Settings**, and click **Enable background notifications**.
3. Allow notifications when the browser asks.
4. Keep the Flask server running. You may close the PlantCare tab after subscription.

For a hosted website, HTTPS is required. Configure the same three environment variables in the hosting dashboard, use a persistent always-on server/worker, and set its timezone to the intended local timezone. A sleeping/free web service cannot guarantee exact-time delivery. Push delivery also depends on browser/OS notification settings and network connectivity.

## Important limitations

- Reminders are date-based and delivered at/after 9:00 AM server-local time on the due date (or when the server comes back online after that date). There is no user-selected clock time yet.
- The browser must have subscribed once, and its notification permission must remain enabled.
- Closing the browser completely, battery-saving restrictions, offline devices, or push-provider delays can postpone delivery.
- For a real production deployment, use a dedicated persistent scheduler/worker and managed database; do not run multiple scheduler copies against the same SQLite database.


## Render deployment note
For this code's single-instance SQLite setup, deploy one always-on Render web service with a persistent disk mounted at `/var/data`. Set `DATABASE_PATH=/var/data/plantcare.db` and `UPLOAD_FOLDER=/var/data/uploads`. Use the start command `gunicorn --bind 0.0.0.0:$PORT --workers 1 --threads 4 --timeout 120 wsgi:app`; `wsgi.py` starts the scheduler. Add the VAPID private key as a Render Secret File named `vapid_private.pem`, then set `VAPID_PRIVATE_KEY=/etc/secrets/vapid_private.pem`. Set `VAPID_PUBLIC_KEY` to the matching public key and `VAPID_CLAIMS_EMAIL=mailto:your-email@example.com`. Keep exactly one instance/worker. Free services that sleep cannot reliably send scheduled reminders.
