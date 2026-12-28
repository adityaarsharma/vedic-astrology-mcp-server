# SPDX-License-Identifier: AGPL-3.0-only
"""One shared time zone finder. Building it takes about 0.4 seconds, so it is built once and kept.
The lock is there because tools run on several threads and the finder reads its files through one handle."""
import threading

_lock = threading.Lock()
_finder = None


def zone_at(lat, lng):
    """Time zone name for a coordinate, or None in no zone. Raises on impossible coordinates, as the library does."""
    global _finder
    with _lock:
        if _finder is None:
            from timezonefinder import TimezoneFinder
            _finder = TimezoneFinder()
        return _finder.timezone_at(lat=lat, lng=lng)
