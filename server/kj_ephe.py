# SPDX-License-Identifier: AGPL-3.0-only
"""Keeps every calculation on the high precision ephemeris files.
On the server the Swiss Ephemeris file path is held per thread, and tools run on worker threads. The library sets the path only in the
thread that first imports it, so another thread silently falls back to a less precise built in method and results differ.
install(S) sets the path in the calling thread before every tool. Install last."""
import functools, os


def install(S):
    g = S if isinstance(S, dict) else vars(S)
    import swisseph as swe
    from jhora import const
    path = const._ephe_path
    if not os.path.isfile(os.path.join(path, "sepl_18.se1")):
        raise RuntimeError("ephemeris files missing in %s" % path)

    def wrap(fn):
        @functools.wraps(fn)
        def run(*a, **k):
            swe.set_ephe_path(path)
            return fn(*a, **k)
        return run

    for name, tool in g["mcp"]._tool_manager._tools.items():
        assert not tool.is_async, name
        tool.fn = wrap(tool.fn)
        if callable(g.get(name)):
            g[name] = wrap(g[name])
    swe.set_ephe_path(path)
