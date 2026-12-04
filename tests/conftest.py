import pytest


@pytest.fixture(autouse=True)
def offline_volatility(monkeypatch):
    """Tests stay fast and offline: EWMA instead of TimesFM (which downloads and runs a model)."""
    monkeypatch.setenv("GD_TIMESFM", "0")
