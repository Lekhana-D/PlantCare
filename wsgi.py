"""Gunicorn entry point. One web worker owns the in-process reminder scheduler."""
from app import app, start_push_scheduler

# Keep exactly one Gunicorn worker when using this in-process scheduler.
scheduler = start_push_scheduler()
