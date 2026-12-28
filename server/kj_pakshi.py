# SPDX-License-Identifier: AGPL-3.0-only
"""Pancha Pakshi (five bird) timing for get_pancha_pakshi.

The tables below are written as the classical rules, not read from the library CSV: the CSV's sub period lengths are wrong. Birds are numbered 0..4 in the order Vulture, Owl, Crow, Cock, Peacock. "half" is the Moon's half at the
moment concerned (0 waxing, 1 waning). "dn" is 0 for sunrise to sunset and 1 for sunset to the next sunrise.
install(S) adds S._kj_pancha_pakshi_result, which patch.py makes the tool call.
"""
import json
from datetime import date, datetime, timedelta, timezone

BIRDS = ("Vulture", "Owl", "Crow", "Cock", "Peacock")
RULING, EATING, WALKING, SLEEPING, DYING = ("Ruling", "Eating", "Walking", "Sleeping", "Dying")
_A = dict(R=RULING, E=EATING, W=WALKING, S=SLEEPING, D=DYING)
_B = dict(V=0, O=1, C=2, K=3, P=4)
HALF_NAMES = ("waxing (Shukla Paksha)", "waning (Krishna Paksha)")
WEEKDAYS = ("Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday")

# Order in which a bird passes through the activities over the five periods, and in which sub periods follow each other.
ACTIVITY_ORDER = {(0, 0): "EWRSD", (0, 1): "ERDWS", (1, 0): "EDSRW", (1, 1): "ESWDR"}
# Order of the birds in the sub periods (rotated so that one's own bird comes first).
BIRD_ORDER = {(0, 0): "VOCKP", (0, 1): "VPKCO", (1, 0): "VKOPC", (1, 1): "VPKCO"}
# Leading bird (the one that is Eating in the first period) for Sunday..Saturday.
LEADING = {(0, 0): "VOVOCKP", (0, 1): "CKCKPVO", (1, 0): "KPKCOVP", (1, 1): "VKVOCPK"}
# Weakest bird of the day (padu pakshi) for Sunday..Saturday, same for day and night.
WEAKEST = ("OCKPVOV", "COVPKPK")
# Sub period length of each activity, in 144ths of one period (the traditional 6 nazhigai = 144 minutes).
SHARE = {(0, 0): dict(R=48, E=30, W=36, S=18, D=12), (0, 1): dict(R=24, E=30, W=30, S=24, D=36),
         (1, 0): dict(R=18, E=48, W=36, S=12, D=30), (1, 1): dict(R=18, E=42, W=42, S=18, D=24)}
# Birth bird by birth star (1 = Ashwini) for a waxing Moon birth; waning births take the mirrored bird.
_STAR_GROUPS = ((5, 0), (11, 1), (16, 2), (21, 3), (27, 4))
_WANING_BIRD = (4, 3, 2, 1, 0)
STARS = ("Ashwini", "Bharani", "Krittika", "Rohini", "Mrigashira", "Ardra", "Punarvasu", "Pushya", "Ashlesha", "Magha",
         "Purva Phalguni", "Uttara Phalguni", "Hasta", "Chitra", "Swati", "Vishakha", "Anuradha", "Jyeshtha", "Mula",
         "Purva Ashadha", "Uttara Ashadha", "Shravana", "Dhanishtha", "Shatabhisha", "Purva Bhadrapada", "Uttara Bhadrapada", "Revati")

MEANING = {
    RULING: "Strongest. Traditionally chosen for starting important work, interviews, important requests and decisions.",
    EATING: "Second strongest. Traditionally chosen for steady, constructive work and for taking work already begun further.",
    WALKING: "Middle strength. Traditionally used for errands, travel and routine work; important beginnings are usually kept for stronger periods.",
    SLEEPING: "Weak. Traditionally used for rest, review and quiet work; new beginnings are usually postponed.",
    DYING: "Weakest. Traditionally nothing new is begun. The word names a step in the bird cycle and does not predict harm to anyone.",
}
_STRONG = (RULING, EATING)
_WEAK = (SLEEPING, DYING)
FAVOURABLE, ROUTINE, QUIET = "favourable", "routine", "quiet"
NOW_UTC = None  # tests may set a naive UTC datetime


def birth_bird(star, half):
    """star 1..27, half 0 waxing / 1 waning."""
    b = next(bird for last, bird in _STAR_GROUPS if star <= last)
    return b if half == 0 else _WANING_BIRD[b]


def leading_bird(weekday, half, dn):
    return _B[LEADING[(half, dn)][weekday]]


def weakest_bird(weekday, half):
    return _B[WEAKEST[half][weekday]]


def main_activity(weekday, half, dn, bird, period):
    """Activity of `bird` in period 0..4."""
    order = [_B[c] for c in BIRD_ORDER[(half, dn)]]
    offset = (order.index(bird) - order.index(leading_bird(weekday, half, dn))) % 5
    return _A[ACTIVITY_ORDER[(half, dn)][(offset + period) % 5]]


def sub_periods(weekday, half, dn, bird, period, start, end):
    """The five sub periods of one period running from start to end (any linear time unit)."""
    order = [_B[c] for c in BIRD_ORDER[(half, dn)]]
    i = order.index(bird)
    out, used = [], 0
    for k in range(5):
        sb = order[(i + k) % 5]
        act = main_activity(weekday, half, dn, sb, period)
        share = SHARE[(half, dn)][act[0]]
        a = start + (end - start) * used / 144.0
        used += share
        b = start + (end - start) * used / 144.0
        out.append((a, b, sb, act))
    return out


def quality(main, sub, is_weakest_bird):
    if is_weakest_bird:
        return QUIET
    if main in _STRONG and sub in _STRONG:
        return FAVOURABLE
    if main in _WEAK and sub in _WEAK:
        return QUIET
    return ROUTINE


def segment(weekday, dn, bird, start, end, half_at, change_between, sliver=2.0 / 1440):
    """The periods of one day or night. Where the Moon changes half inside a period, the period is cut at that instant and each
    part is read from its own half's table, measured over the whole period."""
    periods = []
    step = (end - start) / 5.0
    for p in range(5):
        a, b = start + step * p, start + step * (p + 1)
        h0, h1 = half_at(a + 1e-6), half_at(b - 1e-6)
        pieces = [(a, b, h0)]
        if h0 != h1:
            t = change_between(a, b)
            pieces = [(a, t, h0), (t, b, h1)]
        for x, y, half in pieces:
            main = main_activity(weekday, half, dn, bird, p)
            weak = weakest_bird(weekday, half) == bird
            subs = []
            for s, e, sb, act in sub_periods(weekday, half, dn, bird, p, a, b):
                s, e = max(s, x), min(e, y)
                if e > s:
                    subs.append(dict(start=s, end=e, sub_bird=sb, sub_activity=act, reading=quality(main, act, weak)))
            # A sliver under two minutes left over at a change of the Moon's half is not worth acting on: its time joins the neighbour.
            if len(pieces) > 1 and len(subs) > 1 and subs[-1]["end"] - subs[-1]["start"] < sliver:
                tail = subs.pop()
                subs[-1]["end"] = tail["end"]
            if len(pieces) > 1 and len(subs) > 1 and subs[0]["end"] - subs[0]["start"] < sliver:
                head = subs.pop(0)
                subs[0]["start"] = head["start"]
            if subs:
                periods.append(dict(start=x, end=y, period=p + 1, half=half, main=main, weakest=weak,
                                    leading=leading_bird(weekday, half, dn), weakest_bird=weakest_bird(weekday, half),
                                    cut=len(pieces) > 1, subs=subs))
    return periods


# ---------------------------------------------------------------- astronomy and output (needs the server namespace)

class _Sky:
    def __init__(self, g, lat, lon, tzname, fixed_offset):
        import swisseph as swe
        self.swe = swe
        self.drik = g["_imports"]()[0]
        self.lat, self.lon = lat, lon
        self.zone = None
        if tzname:
            try:
                from zoneinfo import ZoneInfo
                self.zone = ZoneInfo(tzname)
            except Exception:
                self.zone = None
        self.offset = fixed_offset

    def local(self, jd_ut):
        """UT Julian day to local wall clock, rounded to the minute, with daylight saving of that instant."""
        t = datetime(2000, 1, 1, 12, tzinfo=timezone.utc) + timedelta(days=jd_ut - 2451545.0)
        t = t.astimezone(self.zone) if self.zone else t + timedelta(hours=self.offset)
        t = t.replace(tzinfo=None) + timedelta(seconds=30)
        return t.replace(second=0, microsecond=0)

    def utc_offset(self, d):
        if self.zone:
            return datetime(d.year, d.month, d.day, 12, tzinfo=self.zone).utcoffset().total_seconds() / 3600.0
        return self.offset

    def _event(self, jd, flags):
        res, t = self.swe.rise_trans(jd, self.swe.SUN, geopos=(self.lon, self.lat, 0.0), rsmi=flags, flags=self.swe.FLG_SWIEPH)
        return t[0] if res == 0 else None

    def sun_times(self, d):
        """(sunrise, sunset, next sunrise) in UT Julian days for local date d, or None where the Sun does not rise and set."""
        midnight = self.swe.julday(d.year, d.month, d.day, 0.0) - self.utc_offset(d) / 24.0
        rise = self._event(midnight, self.swe.CALC_RISE)
        if rise is None or rise - midnight >= 1.0:
            return None
        sset = self._event(rise + 0.001, self.swe.CALC_SET)
        if sset is None or sset - rise >= 1.0:
            return None
        nxt = self._event(sset + 0.001, self.swe.CALC_RISE)
        if nxt is None or nxt - sset >= 1.0 or nxt - rise >= 1.5:
            return None
        return rise, sset, nxt

    def elongation(self, jd_ut):
        return (self.drik.lunar_longitude(jd_ut) - self.drik.solar_longitude(jd_ut)) % 360.0

    def half(self, jd_ut):
        return 0 if self.elongation(jd_ut) < 180.0 else 1

    def half_change(self, a, b):
        h = self.half(a + 1e-6)
        for _ in range(30):
            m = (a + b) / 2.0
            if self.half(m) == h:
                a = m
            else:
                b = m
        return b


def _hm(sky, jd, base):
    t = sky.local(jd)
    n = (t.date() - base).days
    return t.strftime("%H:%M") + ("" if n == 0 else " (next day)" if n == 1 else " (previous day)" if n == -1 else " (%s)" % t.date().isoformat())


def _stamp(sky, jd):
    return sky.local(jd).strftime("%Y-%m-%d %H:%M")


def _hindu_day(sky, d, bird):
    """Both halves of the sunrise to sunrise day that starts on local date d, or None."""
    times = sky.sun_times(d)
    if not times:
        return None
    rise, sset, nxt = times
    wd = (d.weekday() + 1) % 7
    return dict(date=d, weekday=wd, rise=rise, set=sset, next=nxt,
                parts=[segment(wd, 0, bird, rise, sset, sky.half, sky.half_change),
                       segment(wd, 1, bird, sset, nxt, sky.half, sky.half_change)])


def _full_day(sky, day):
    d = day["date"]
    out = {"date": d.isoformat(), "weekday": WEEKDAYS[day["weekday"]], "sunrise": _hm(sky, day["rise"], d),
           "sunset": _hm(sky, day["set"], d), "next_sunrise": _hm(sky, day["next"], d)}
    for key, periods in zip(("daytime", "night"), day["parts"]):
        rows = []
        for p in periods:
            row = {"period": p["period"], "from": _hm(sky, p["start"], d), "to": _hm(sky, p["end"], d),
                   "your_bird_is": p["main"], "moon_half": HALF_NAMES[p["half"]],
                   "leading_bird": BIRDS[p["leading"]], "weakest_bird_of_the_day": BIRDS[p["weakest_bird"]],
                   "sub_periods": [{"from": _hm(sky, s["start"], d), "to": _hm(sky, s["end"], d), "sub_bird": BIRDS[s["sub_bird"]],
                                    "sub_activity": s["sub_activity"], "reading": s["reading"]} for s in p["subs"]]}
            if p["cut"]:
                row["note"] = "The Moon changes half during this period, so it is shown in two parts."
            rows.append(row)
        out[key] = rows
    return out


def _windows(day):
    """Favourable windows of a day. Back to back parts of one sub period pair are not merged, so each keeps its own label."""
    for dn, periods in enumerate(day["parts"]):
        for p in periods:
            for s in p["subs"]:
                if s["reading"] == FAVOURABLE:
                    yield dn, p, s


def _window_out(sky, p, s):
    return {"from": _stamp(sky, s["start"]), "to": _stamp(sky, s["end"]), "main_activity": p["main"],
            "sub_activity": s["sub_activity"], "strongest_kind": p["main"] == RULING and s["sub_activity"] == RULING}


def _birth(sky, jd_birth, ayanamsa_note):
    def at(j):
        moon = sky.drik.lunar_longitude(j) % 360.0
        star = int(moon // (360.0 / 27.0)) + 1
        half = sky.half(j)
        return star, half, birth_bird(star, half)
    star, half, bird = at(jd_birth)
    out = {"bird": BIRDS[bird], "birth_star": STARS[star - 1], "moon_half_at_birth": HALF_NAMES[half],
           "how_found": "From the star the Moon occupied at the birth time (%s ayanamsa) and whether the Moon was waxing or waning then. It stays the same for life." % ayanamsa_note}
    others = sorted({BIRDS[at(jd_birth + m / 1440.0)[2]] for m in (-15, 15)} - {BIRDS[bird]})
    if others:
        out["check_birth_time"] = ("The birth time is within 15 minutes of a point where the bird changes. A slightly different time gives %s, "
                                   "so please confirm the recorded time." % " or ".join(others))
    if star == 22:
        out["traditions_differ"] = ("Some Tamil tables place Shravana in the group before and give %s. This reading follows the more widely printed table, which gives %s."
                                    % (BIRDS[(3, 1)[half]], BIRDS[bird]))
    return bird, out


def _result(g, year, month, day, hour, minute, place, latitude, longitude, timezone_offset, ayanamsa):
    try:
        given = date(year, month, day)
        datetime(year, month, day, hour, minute)
    except (ValueError, TypeError, OverflowError):
        return json.dumps({"error": "That date or time does not exist. Please check the year, month, day, hour and minute."})
    if not (1700 <= year <= 2200):
        return json.dumps({"error": "Please give a year between 1700 and 2200."})
    rc = g["_kj_resolve_coords"](place, latitude, longitude, timezone_offset)
    if isinstance(rc, str):
        return rc
    lat, lon, offset = rc
    bad = g["_kj_validate_place"](lat, lon)
    if bad:
        return bad
    by_coords = float(latitude or 0.0) != 0.0 or float(longitude or 0.0) != 0.0
    tzname = None
    try:
        if not by_coords and g.get("_kj_geo") is not None:
            found = g["_kj_geo"].resolve_place(str(place))
            tzname = found.get("tz") if found else None
        if not tzname:
            from kj_tzone import zone_at
            tzname = zone_at(lat, lon)
    except Exception:
        tzname = None
    # An offset typed by the caller that does not belong to this location's zone on the birth date is kept for the daily clock too.
    if tzname and float(timezone_offset or 0.0) != 0.0 and by_coords:
        zone_offset = g["_kj_tz_from_latlng"](lat, lon, (year, month, day, hour, minute), tzname)
        if zone_offset is None or abs(zone_offset - offset) > 0.26:
            tzname = None
    sky = _Sky(g, lat, lon, tzname, offset)
    sky.drik.set_ayanamsa_mode(ayanamsa)
    jd_birth = sky.swe.julday(year, month, day, hour + minute / 60.0) - offset / 24.0
    bird, birth = _birth(sky, jd_birth, ayanamsa)

    now = NOW_UTC or datetime.now(timezone.utc).replace(tzinfo=None)
    jd_now = sky.swe.julday(now.year, now.month, now.day, now.hour + now.minute / 60.0 + now.second / 3600.0)
    today = (sky.local(jd_now)).date()
    cur = _hindu_day(sky, today, bird)
    if cur is None or jd_now < cur["rise"]:
        prev = _hindu_day(sky, today - timedelta(days=1), bird)
        if prev is not None and jd_now < prev["next"]:
            cur = prev

    body = {"birth_bird": birth,
            "what_the_activities_are_used_for": MEANING,
            "reading_words": {FAVOURABLE: "Your bird is Ruling or Eating in both the period and the sub period, and it is not the weakest bird of that day.",
                              ROUTINE: "A mixed stretch, suited to ordinary work.",
                              QUIET: "Sleeping or Dying in both, or your bird is the weakest bird of that day. Traditionally kept for rest and routine matters."}}
    place_note = {"latitude": round(lat, 3), "longitude": round(lon, 3),
                  "clock": ("Local time of %s" % tzname) if tzname else ("UTC offset %+.2f hours as given" % offset),
                  "note": "Daily times are worked out for this location. For a day spent somewhere else, give that location; "
                          "the birth bird should still be taken from the birth details."}
    info = g.get("_kj_place_used")
    if info:
        used = info(place, latitude, longitude)
        if used:
            place_note["place_used"] = used
    body["location_of_these_times"] = place_note

    if cur is None:
        body["today"] = {"date": today.isoformat(), "unavailable":
                         "The Sun does not both rise and set in the usual way at this location on this date, so the day and night periods cannot be worked out. The birth bird above is unaffected."}
    else:
        running = None
        for periods in cur["parts"]:
            for p in periods:
                for s in p["subs"]:
                    if s["start"] <= jd_now < s["end"]:
                        running = {"from": _stamp(sky, s["start"]), "to": _stamp(sky, s["end"]), "main_activity": p["main"],
                                   "sub_activity": s["sub_activity"], "reading": s["reading"],
                                   "traditional_use": MEANING[p["main"]]}
                        if p["weakest"]:
                            running["weakest_bird_note"] = "Your bird is the weakest bird of this day, so the whole stretch is treated as quiet."
        if running:
            body["right_now"] = running
        upcoming, d = [], cur
        for k in range(8):
            if k:
                d = _hindu_day(sky, cur["date"] + timedelta(days=k), bird)
            if d is None:
                continue
            for _dn, p, s in _windows(d):
                if s["end"] > jd_now:
                    upcoming.append((d["date"], s["start"], _window_out(sky, p, s)))
        if upcoming:
            nxt = dict(upcoming[0][2])
            nxt["running_now"] = upcoming[0][1] <= jd_now
            nxt["traditional_use"] = MEANING[nxt["main_activity"]]
            body["next_favourable_window"] = nxt
            strongest = next((w for _d, _s, w in upcoming if w["strongest_kind"]), None)
            if strongest:
                body["next_strongest_window"] = strongest
        else:
            body["next_favourable_window"] = "None found in the coming eight days at this location."
        t = _full_day(sky, cur)
        weak = [name for name, periods in zip(("daytime", "night"), cur["parts"]) if any(p["weakest"] for p in periods)]
        if weak:
            t["weakest_bird_note"] = "Your bird is the weakest bird for part or all of: %s. Tradition keeps those stretches for routine matters." % " and ".join(weak)
        shift = (sky.local(cur["next"]) - sky.local(cur["rise"])).total_seconds() - (cur["next"] - cur["rise"]) * 86400
        if abs(shift) > 600:
            t["clock_change_note"] = "The local clocks change during this day. Each time shown is the local clock time in force at that moment."
        body["today"] = t
        week = {}
        for dd, _s, w in upcoming:
            if dd > cur["date"]:
                week.setdefault(dd.isoformat(), []).append(
                    "%s to %s, %s within %s" % (w["from"][11:], w["to"][11:], w["sub_activity"], w["main_activity"]))
        body["favourable_windows_in_coming_days"] = {
            "note": "Listed under the date on which that day's sunrise falls; times after midnight belong to the following morning.",
            "days": week}

    asked = _hindu_day(sky, given, bird)
    if asked:
        body["main_periods_on_the_date_given"] = {
            "note": "Your bird's main periods for the sunrise to sunrise day that starts on the date entered (normally the birth date).",
            "date": given.isoformat(), "weekday": WEEKDAYS[asked["weekday"]],
            **{key: ["%s to %s %s" % (_hm(sky, p["start"], given), _hm(sky, p["end"], given), p["main"]) for p in periods]
               for key, periods in zip(("daytime", "night"), asked["parts"])}}

    body["method"] = [
        "Day (sunrise to sunset) and night (sunset to next sunrise) are each cut into five equal periods; each period has five unequal sub periods.",
        "Sunrise and sunset are the visible ones for this location (upper edge of the Sun, with refraction, at sea level), as in the daily panchanga here. Almanacs that use the centre of the Sun differ by a few minutes.",
        "The weekday runs from sunrise to sunrise. The Moon's half is the one in force at each moment, so a table can change at full or new Moon.",
        "Traditions differ on the birth star groups, on sub period lengths and on friendship between birds. One widely printed set is followed; friendship scores and numeric strength ratings are not given.",
    ]
    return json.dumps({"pancha_pakshi": body,
                       "note": "A traditional Tamil timing method. It describes how the periods are customarily used and does not promise any outcome."}, indent=1)


def install(S):
    g = S if isinstance(S, dict) else S.__dict__

    def _kj_pancha_pakshi_result(year, month, day, hour, minute, place="", latitude=0.0, longitude=0.0, timezone_offset=0.0, ayanamsa="LAHIRI"):
        try:
            return _result(g, year, month, day, hour, minute, place, latitude, longitude, timezone_offset, ayanamsa)
        except Exception:
            g["log"].error("pancha pakshi error", exc_info=True)
            return json.dumps({"error": g["_KJ_GENERIC_ERR"]})

    g["_kj_pancha_pakshi_result"] = _kj_pancha_pakshi_result
