# SPDX-License-Identifier: AGPL-3.0-only
"""Standard planet positions, and a clear statement of what each answer was calculated with.
1. Planet positions follow the standard apparent method used by almanacs. The library default was the geometric one, up to about an
   arcminute away, which could move a planet standing on a boundary into the next pada or navamsa.
2. Every dictionary answer that depends on a place or a chart gets "calculated_with": place, coordinates, time zone and settings.
   A missing or zero offset, an offset that does not fit the place, and clock times skipped or repeated by a clock change are said openly.
3. A place may also be written as "latitude, longitude", so matching can take coordinates without any change to the tool inputs.
Tool names and inputs stay as they are. Install after the other modules and before kj_ephe."""
import datetime as _dt, functools, inspect, json, re

_COORD = re.compile(r"^\s*([-+]?\d{1,3}(?:\.\d+)?)\s*°?\s*[,;]\s*([-+]?\d{1,3}(?:\.\d+)?)\s*°?\s*$")
_NO_CHART = {"lookup_timezone", "get_next_eclipses"}          # place matters, sidereal settings do not
_SKIP = {"log_turn_and_get_topic_guidance", "lookup_timezone"}  # guidance text; lookup_timezone already is the time zone answer


def install(S):
    g = S if isinstance(S, dict) else vars(S)
    if g.get("_kj_standard_installed"):
        return
    g["_kj_standard_installed"] = True
    import swisseph as swe
    from jhora import const
    from jhora.panchanga import drik
    drik.PLANET_FLAGS = swe.FLG_SWIEPH | swe.FLG_SIDEREAL | swe.FLG_SPEED
    geo = g["_kj_geo"]

    if "_parse_date_str" in g:                      # the library writes the last half second of a day as 24:00:00
        parse_date = g["_parse_date_str"]
        def _parse_date_str(date_str):
            m = re.match(r"\s*(\d{4}-\d{2}-\d{2})\s+24:00:00", str(date_str))
            return parse_date(m.group(1)) + _dt.timedelta(days=1) if m else parse_date(date_str)
        g["_parse_date_str"] = _parse_date_str

    def zone_name(lat, lng):
        try:
            from kj_tzone import zone_at
            return zone_at(lat, lng)
        except Exception:
            return None

    if geo is not None and not hasattr(geo, "_kj_names_only"):
        geo._kj_names_only = names_only = geo.resolve_place
        def resolve_place(place):
            m = _COORD.match(str(place or ""))
            if not m:
                return names_only(place)
            lat, lng = float(m.group(1)), float(m.group(2))
            if not (-90 <= lat <= 90 and -180 <= lng <= 180) or (lat == 0 and lng == 0):
                return None
            tz = zone_name(lat, lng)
            off = g["_kj_tz_from_latlng"](lat, lng, None, tz)
            return {"name": "%s, %s" % (m.group(1), m.group(2)), "state": "", "country": "", "lat": lat, "lng": lng, "tz": tz,
                    "off": off if off is not None else round(lng / 15.0, 4), "matched": "coordinates", "ambiguous": False,
                    "alternatives": [], "source": "coordinates"}
        geo.resolve_place = resolve_place

    def clock(zone, when):
        """offsets of a local clock time before and after a clock change, and whether the time exists"""
        from zoneinfo import ZoneInfo
        z = ZoneInfo(zone)
        t = _dt.datetime(*when, tzinfo=z)
        a, b = t.utcoffset(), t.replace(fold=1).utcoffset()
        real = t.astimezone(_dt.timezone.utc).astimezone(z).replace(tzinfo=None) == t.replace(tzinfo=None)
        return a.total_seconds() / 3600, b.total_seconds() / 3600, real

    def where(place, latitude, longitude, timezone_offset, when):
        """place, coordinates and offset exactly as the tools resolve them; None when they cannot be resolved"""
        year, month, day, hour, minute = when                     # read by the resolver from this frame
        rc = g["_kj_resolve_coords"](place, latitude, longitude, timezone_offset)
        if isinstance(rc, str):
            return None
        lat, lng, off = rc
        lat_in, lng_in, off_in = float(latitude or 0), float(longitude or 0), float(timezone_offset or 0)
        given = lat_in != 0 or lng_in != 0
        found = None if given else geo.resolve_place(str(place))
        typed = bool(found) and found.get("source") == "coordinates"
        name = "coordinates sent in the request" if given or typed else \
            ", ".join(x for x in (found["name"], (found.get("state") or "").title(), found["country"]) if x)
        zone = (found or {}).get("tz") or zone_name(lat, lng)
        out = {"place": name, "latitude": round(lat, 4), "longitude": round(lng, 4), "timezone_offset": round(off, 4), "timezone": zone,
               "timezone_from": "sent in the request" if given and off_in else "worked out from the place and date"}
        notes = []
        if found and found.get("ambiguous"):
            notes.append("Several places share this name. Add the state or country, or send coordinates, if this is not the right one.")
        if off_in and not given:
            if abs(off_in - off) > 0.01:
                notes.append("timezone_offset %g was not used, because a place name sets its own offset." % off_in)
        elif given and not off_in and abs(off) > 0.01:
            notes.append("timezone_offset was 0 or missing, so the clock of this place on this date was used. Send the local clock time, not UTC.")
        try:
            a, b, real = clock(zone, when)
            true_off = g["_kj_tz_from_latlng"](lat, lng, when, zone)
            if given and off_in and true_off is not None and abs(off_in - true_off) > 0.01 and not (a != b and abs(off_in - b) < 0.01):
                notes.append("The offset sent (%g) was used, but clocks at this place on this date were at %g. Please check it." % (off_in, true_off))
            if a != b and not real:
                notes.append("Clocks were moved forward at this place, so this clock time did not exist on this date. Please check the time.")
            elif a != b:
                notes.append("Clocks were moved back at this place, so this clock time happened twice. Offset %g was used; the other one is %g."
                             % (off, b if abs(off - a) < 0.01 else a))
        except Exception:
            pass
        if notes:
            out["notes"] = notes
        return out

    def settings(a):
        return {"zodiac": "sidereal", "ayanamsa": a.get("ayanamsa") or "LAHIRI",
                "nodes": "true node" if const._use_true_nodes_for_rahu_ketu else "mean node", "positions": "apparent, geocentric"}

    def basis(name, a):
        if name == "get_kundali_matching":
            out = {}
            for i in (1, 2):
                p = {k: a.get("partner%d_%s" % (i, k)) for k in ("year", "month", "day", "hour", "minute", "place")}
                w = where(p["place"], 0.0, 0.0, 0.0, tuple(int(p[k] or 0) for k in ("year", "month", "day", "hour", "minute"))) if p["year"] and p["place"] else None
                out["partner%d" % i] = w or {"moon": "nakshatra and pada sent in the request"}
            return dict(out, **settings(a)) if any("place" in v for v in out.values()) else out
        if "place" not in a and "latitude" not in a:
            return None
        y = a.get("year", a.get("start_year"))
        if y is None:
            return None
        daily = "hour" not in a
        when = (int(y), int(a.get("month", a.get("start_month", 1)) or 1), int(a.get("day", a.get("start_day", 1)) or 1),
                12 if daily else int(a["hour"]), 0 if daily else int(a.get("minute") or 0))
        w = where(a.get("place") or a.get("place_name") or "", a.get("latitude"), a.get("longitude"), a.get("timezone_offset"), when)
        if w and ("start_year" in a or name == "find_festival_dates") and w["timezone_from"].startswith("worked"):
            w["timezone_from"] = "worked out for each date; the first date is shown"
        return w and (w if name in _NO_CHART else dict(w, **settings(a)))

    def _text(res, name, sig, args, kw):
        """the two plain text answers get the same facts as one block"""
        try:
            if not isinstance(res, str) or "BIRTH CHART" not in res[:400] or "CALCULATED WITH" in res:
                return res
            b = sig.bind(*args, **kw); b.apply_defaults()
            c = basis(name, dict(b.arguments))
            if not c:
                return res
            body, mark, pack = res.partition("QUESTION PACK (JSON)")      # the pack is JSON to the end of the text, so the block goes before it
            return (body.rstrip() + "\n\nCALCULATED WITH: %s (%g, %g), %s, offset %g, %s. Sidereal zodiac, %s ayanamsa, %s, %s positions.%s"
                    % (c["place"], c["latitude"], c["longitude"], c["timezone"] or "zone unknown", c["timezone_offset"], c["timezone_from"],
                       c["ayanamsa"], c["nodes"], c["positions"].replace(",", ""), "".join(" " + n for n in c.get("notes", [])))) + ("\n\n" + mark + pack if mark else "")
        except Exception:
            g["log"].error("calculated_with failed for %s", name, exc_info=True)
            return res

    def wrap(name, fn):
        sig = inspect.signature(fn)
        @functools.wraps(fn)
        def run(*args, **kw):
            res = fn(*args, **kw)
            try:
                obj = json.loads(res)
                if not isinstance(obj, dict) or "error" in obj or "calculated_with" in obj:
                    return res
                b = sig.bind(*args, **kw); b.apply_defaults()
                c = basis(name, dict(b.arguments))
                if not c:
                    return res
                obj["calculated_with"] = c
                return json.dumps(obj, indent=2, default=str)
            except ValueError:
                return _text(res, name, sig, args, kw)
            except Exception:
                g["log"].error("calculated_with failed for %s", name, exc_info=True)
                return res
        return run

    for name, tool in g["mcp"]._tool_manager._tools.items():
        if name not in _SKIP:
            tool.fn = wrap(name, tool.fn)
