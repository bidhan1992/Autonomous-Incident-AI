"""Shared FastAPI dependencies."""
from app.storage.incident_store import get_store


def get_incident_store():
    return get_store()
