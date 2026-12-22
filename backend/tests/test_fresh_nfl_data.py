"""Every sync must download current NFL data (no network, no database)."""
import polars as pl
from nflreadpy.cache import get_cache_manager

from app.services import nfl_stats  # noqa: F401  (importing it configures nflreadpy)


def test_downloads_are_not_cached_between_syncs():
    cache = get_cache_manager()
    cache.set("https://example.com/games", pl.DataFrame({"week": [15]}))
    assert cache.get("https://example.com/games") is None
