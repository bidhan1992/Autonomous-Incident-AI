"""Shared test fixtures — set DATA_PATH so tools find the simulated data."""
import os

import pytest


@pytest.fixture(autouse=True)
def set_data_path(monkeypatch, tmp_path_factory):
    """Point DATA_PATH at the real data directory relative to the project root."""
    # Walk up from this file (tests/) to find data/
    project_root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    data_dir = os.path.join(project_root, "data")
    monkeypatch.setenv("DATA_PATH", data_dir)
    # Clear DATABASE_URL so tests always use the in-memory store
    monkeypatch.setenv("DATABASE_URL", "")
    from app.config.settings import get_settings
    from app.storage.incident_store import reset_store
    from app.tools.log_sources import reset_log_source
    from app.tools.deployment_sources import reset_deployment_source
    get_settings.cache_clear()
    reset_store()
    reset_log_source()
    reset_deployment_source()
    yield
    get_settings.cache_clear()
    reset_store()
    reset_log_source()
    reset_deployment_source()

