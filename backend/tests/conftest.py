import pytest

from insightagent import config


@pytest.fixture(autouse=True)
def isolated_data_dir(tmp_path, monkeypatch):
    """Every test gets its own empty data folder."""
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    config.get_settings.cache_clear()
    yield tmp_path / "data"
    config.get_settings.cache_clear()


@pytest.fixture
def sales_csv(tmp_path):
    p = tmp_path / "Shop Sales.csv"
    p.write_text(
        "Order ID,Order Date,Region,Revenue,Units\n"
        "1,2026-01-05,North,100.5,2\n"
        "2,2026-01-06,South,200,4\n"
        "3,2026-02-01,North,50,1\n"
        "4,2026-02-03,,75.25,3\n",
        encoding="utf-8",
    )
    return p


@pytest.fixture(autouse=True)
def _fresh_quota_registry():
    """The 'daily quota used up' registry is process-wide; start every test with it empty."""
    from insightagent.llm import gemini

    gemini._EXHAUSTED.clear()
    yield
    gemini._EXHAUSTED.clear()
