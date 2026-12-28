# SPDX-License-Identifier: AGPL-3.0-only
"""Alternative dasha systems, switched on one by one after verification.

install(S) puts _kj_alt_dashas on the server module; patch.py makes the tool body call it. A system is either computed here from a
stated rule, or taken from the library path that reproduces the textbook examples. Every result passes a structural check before it
is returned. Everything else answers with a plain reason.
"""
import contextlib
import importlib
import io
import json
from datetime import datetime, timedelta

import swisseph as swe

YEAR = 365.256364                     # sidereal year, the length used for the other dashas in this service
SPAN = 360.0 / 27.0
HORIZON_YEARS = 120

SUN, MOON, MARS, MERCURY, JUPITER, VENUS, SATURN, RAHU, KETU = range(9)
PLANETS = ("Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu")
SIGNS = ("Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces")
SIGN_LORD = (MARS, VENUS, MERCURY, MOON, SUN, MERCURY, VENUS, MARS, JUPITER, SATURN, SATURN, JUPITER)

# ── Nakshatra based systems (count from a fixed star to the birth star, divide by the number of lords) ──
# name: (first star counted from, count towards the birth star (+1) or from the birth star to the end star (-1), [(lord, years)])
COUNTED = {
    "shodasottari": (8, 1, [(SUN, 11), (MARS, 12), (JUPITER, 13), (SATURN, 14), (KETU, 15), (MOON, 16), (MERCURY, 17), (VENUS, 18)]),
    "dwadasottari": (27, -1, [(SUN, 7), (JUPITER, 9), (KETU, 11), (MERCURY, 13), (RAHU, 15), (MARS, 17), (SATURN, 19), (MOON, 21)]),
    "panchottari": (17, 1, [(SUN, 12), (MERCURY, 13), (SATURN, 14), (MARS, 15), (VENUS, 16), (MOON, 17), (JUPITER, 18)]),
    "sataatbika": (27, 1, [(SUN, 5), (MOON, 5), (VENUS, 10), (MERCURY, 10), (JUPITER, 20), (MARS, 20), (SATURN, 30)]),
    "chathuraaseethi_sama": (15, 1, [(p, 12) for p in (SUN, MOON, MARS, MERCURY, JUPITER, VENUS, SATURN)]),
    "dwisatpathi": (19, 1, [(p, 9) for p in (SUN, MOON, MARS, MERCURY, JUPITER, VENUS, SATURN, RAHU)]),
    "shattrimsa_sama": (22, 1, [(MOON, 1), (SUN, 2), (JUPITER, 3), (MARS, 4), (MERCURY, 5), (SATURN, 6), (VENUS, 7), (RAHU, 8)]),
}
# Ashtottari: (lord, years, first star of its group counted 0..26, stars in the group). Starts at Ardra; Abhijit is not counted separately.
ASHTOTTARI = [(SUN, 6, 5, 4), (MOON, 15, 9, 3), (MARS, 8, 12, 4), (MERCURY, 17, 16, 3), (SATURN, 10, 19, 3), (JUPITER, 19, 22, 3), (RAHU, 12, 25, 4), (VENUS, 21, 2, 3)]
NAISARGIKA = [(MOON, 1), (MARS, 2), (MERCURY, 9), (VENUS, 20), (JUPITER, 18), (SUN, 20), (SATURN, 50)]

# ── Kalachakra: nine sign periods for each pada. The apasavya groups are the savya groups read backwards. ──
KC_YEARS = (7, 16, 9, 21, 5, 9, 16, 7, 10, 4, 4, 10)
_KC_S1 = [[0, 1, 2, 3, 4, 5, 6, 7, 8], [9, 10, 11, 7, 6, 5, 3, 4, 2], [1, 0, 11, 10, 9, 8, 0, 1, 2], [3, 4, 5, 6, 7, 8, 9, 10, 11]]
_KC_S2 = [[7, 6, 5, 3, 4, 2, 1, 0, 11], [10, 9, 8, 0, 1, 2, 3, 4, 5], [6, 7, 8, 9, 10, 11, 7, 6, 5], [3, 4, 2, 1, 0, 11, 10, 9, 8]]
KC_TABLES = (_KC_S1, _KC_S2, [list(reversed(_KC_S2[3 - p])) for p in range(4)], [list(reversed(_KC_S1[3 - p])) for p in range(4)])
KC_STARS = ((0, 2, 6, 8, 12, 14, 18, 20, 24), (1, 7, 13, 19, 25, 26), (3, 9, 15, 21), (4, 5, 10, 11, 16, 17, 22, 23))

ODD_FOOTED = (0, 1, 2, 6, 7, 8)

# Sign based systems taken from the library: name -> (module, function)
FROM_LIBRARY = {
    "narayana": ("narayana", "narayana_dhasa_for_rasi_chart"),
    "shoola": ("shoola", "shoola_dhasa_bhukthi"),
    "sudasa": ("sudasa", "sudasa_dhasa_bhukthi"),
    "drig": ("drig", "drig_dhasa_bhukthi"),
    "kendradhi_rasi": ("kendradhi_rasi", "kendradhi_rasi_dhasa"),
}

_ONE_EXAMPLE = "Not offered: only a single computed sample exists for this system and no textbook example or independently stated rule has been checked against it."
OFF = {
    "yoga_vimsottari": "Not offered: no textbook example or confirmed classical statement of this yoga based rule has been checked against the calculation.",
    "tara": "Not offered: the order of periods depends on planet strength rules that have not been checked, and some charts return no periods.",
    "tithi_yogini": "Not offered: no textbook example or confirmed classical statement of this lunar day based rule has been checked.",
    "tithi_ashtottari": "Not offered: no textbook example or confirmed classical statement of this lunar day based rule has been checked.",
    "karana_chathuraaseethi_sama": "Not offered: no textbook example or confirmed classical statement of this half lunar day based rule has been checked.",
    "aayu": "Not offered: this is a longevity calculation. The service gives no lifespan guidance.",
    "buddhi_gathi": _ONE_EXAMPLE,
    "karaka": _ONE_EXAMPLE,
    "shastihayani": "Not offered: traditions differ on how the 28th star (Abhijit) is counted and how the birth balance is taken, and the calculation misplaces some birth stars.",
    "saptharishi_nakshathra": _ONE_EXAMPLE,
    "sthira": _ONE_EXAMPLE, "brahma": "Not offered: the choice of the Brahma planet has not been checked, and period dates have come out of order.",
    "mandooka": _ONE_EXAMPLE, "varnada": _ONE_EXAMPLE, "trikona": _ONE_EXAMPLE, "moola": _ONE_EXAMPLE, "lagnamsaka": _ONE_EXAMPLE,
    "navamsa_dasha": _ONE_EXAMPLE, "paryaaya": _ONE_EXAMPLE, "sandhya": _ONE_EXAMPLE, "tara_lagna": _ONE_EXAMPLE, "yogardha": _ONE_EXAMPLE,
    "padhanadhamsa": "Not offered: the calculation does not reproduce its own reference sample.",
    "nirayana": "Not offered: one of the two textbook examples starts from a different sign than the calculation, and this is not yet resolved.",
}
ON = tuple(COUNTED) + ("ashtottari", "naisargika", "kaala", "mudda", "chakra", "chara", "kalachakra") + tuple(FROM_LIBRARY)
ORDER = ("ashtottari yoga_vimsottari shodasottari dwadasottari dwisatpathi naisargika tara tithi_yogini tithi_ashtottari aayu buddhi_gathi kaala karaka "
         "chathuraaseethi_sama karana_chathuraaseethi_sama panchottari sataatbika shastihayani shattrimsa_sama chara narayana shoola sthira brahma mandooka "
         "varnada trikona moola kalachakra chakra kendradhi_rasi lagnamsaka navamsa_dasha padhanadhamsa paryaaya sandhya sudasa tara_lagna yogardha "
         "saptharishi_nakshathra drig nirayana mudda").split()

_NO_SUB = "Sub periods are not shown: their order for this system has not been checked against a textbook example."
_CONDITIONAL = " Classical texts apply this system only when a particular chart condition holds. That condition is not checked here."


class Unavailable(Exception):
    """A plain reason shown to the user in place of periods."""


class Chart:
    def __init__(self, S, jd, place, birth, now):
        self.S, self.jd, self.place, self.birth, self.now = S, jd, place, birth, now
        self.drik, self.utils = S["_imports"]()[0], S["_imports"]()[13]
        self._cache = {}

    @property
    def longs(self):
        if "l" not in self._cache:
            self._cache["l"] = self.S["_pp_to_long"](self.drik.dhasavarga(self.jd, self.place, divisional_chart_factor=1))
        return self._cache["l"]

    @property
    def moon(self):
        return self.longs[MOON] % 360.0

    @property
    def lagna(self):
        if "a" not in self._cache:
            self._cache["a"] = int(self.drik.ascendant(self.jd, self.place)[0])
        return self._cache["a"]

    def when(self, jd):
        y, m, d, fh = self.utils.jd_to_gregorian(jd)
        return datetime(int(y), int(m), int(d)) + timedelta(seconds=round(float(fh) * 3600))


def _chain(start, items, year=YEAR):
    """[(lord, years)] laid end to end from the datetime `start` -> [(lord, start, end, years)]."""
    out, t = [], start
    for lord, years in items:
        end = t + timedelta(days=years * year)
        out.append((lord, t, end, years))
        t = end
    return out


def _cycled(start, cycle, birth):
    """Repeat a cycle until HORIZON_YEARS after birth are covered."""
    items, last = list(cycle), birth + timedelta(days=HORIZON_YEARS * YEAR)
    while start + timedelta(days=sum(y for _, y in items) * YEAR) < last:
        items += cycle
    return _chain(start, items)


def counted_start(name, moon):
    """(index of the first lord, fraction of its period gone at birth)."""
    anchor, direction, lords = COUNTED[name]
    star = int(moon // SPAN) + 1
    count = ((star - anchor) if direction == 1 else (anchor - star)) % 27 + 1
    return (count - 1) % len(lords), (moon % SPAN) / SPAN


def _sys_counted(name, c):
    lords = COUNTED[name][2]
    first, gone = counted_start(name, c.moon)
    cycle = lords[first:] + lords[:first]
    start = c.birth - timedelta(days=gone * cycle[0][1] * YEAR)
    total = sum(y for _, y in lords)
    return {"periods": _cycled(start, cycle, c.birth), "cycle_years": total,
            "basis": f"Moon's birth star counted from the system's fixed star. Cycle of {total} years. The part of the birth star already crossed is the part of the first period already gone.",
            "note": _NO_SUB + _CONDITIONAL}


def _sys_ashtottari(c):
    for i, (lord, years, first, n) in enumerate(ASHTOTTARI):
        into = (c.moon - first * SPAN) % 360.0
        if into < n * SPAN:
            break
    cycle = [(p, y) for p, y, _, _ in ASHTOTTARI[i:] + ASHTOTTARI[:i]]
    start = c.birth - timedelta(days=into / (n * SPAN) * years * YEAR)

    def sub(p):
        lord, st, _, yrs = p
        k = [x[0] for x in ASHTOTTARI].index(lord)
        return _chain(st, [(q, yrs * y / 108.0) for q, y, _, _ in ASHTOTTARI[k:] + ASHTOTTARI[:k]])
    return {"periods": _cycled(start, cycle, c.birth), "cycle_years": 108, "sub": sub,
            "basis": "108 year cycle counted from the star group holding the birth Moon, starting at Ardra, in 27 stars. Sub periods begin with the main period lord and are proportional.",
            "note": "Traditions differ on counting the 28th star (Abhijit) and on when this system applies. This follows the 27 star count and does not test the applicability condition."}


def _sys_naisargika(c):
    return {"periods": _chain(c.birth, NAISARGIKA), "cycle_years": 120,
            "basis": "Natural periods in fixed order by age: Moon, Mars, Mercury, Venus, Jupiter, Sun, Saturn. The same ages apply to every chart.",
            "note": _NO_SUB}


def _rise(c, civil_jd, kind):
    """Sunrise or sunset (centre of the disc on the true horizon) for one civil day, as a local time Julian day."""
    tz = c.place.timezone / 24.0
    rc, t = swe.rise_trans(civil_jd - tz, swe.SUN, kind | swe.BIT_DISC_CENTER | swe.BIT_NO_REFRACTION,
                           (c.place.longitude, c.place.latitude, 0.0))
    if rc != 0 or t[0] - (civil_jd - tz) >= 1.0:
        raise Unavailable("This system divides the day by sunrise and sunset, and the Sun does not rise and set normally at this place on this date.")
    return t[0] + tz


def day_part(c):
    """Which of the four parts of the day holds the birth, and the fraction of it already gone. Dawn and dusk are each the last sixth of
    one half (night or day) joined to the first sixth of the next."""
    base = int(c.jd + 0.5) - 0.5
    rise = {k: _rise(c, base + k, swe.CALC_RISE) for k in range(-2, 3)}
    sett = {k: _rise(c, base + k, swe.CALC_SET) for k in range(-2, 2)}
    for k in range(-1, 2):
        day, night, before = sett[k] - rise[k], rise[k + 1] - sett[k], rise[k] - sett[k - 1]
        for part, a, b in (("dawn", rise[k] - before / 6, rise[k] + day / 6), ("day", rise[k] + day / 6, sett[k] - day / 6),
                           ("dusk", sett[k] - day / 6, sett[k] + night / 6), ("night", sett[k] + night / 6, rise[k + 1] - night / 6)):
            if a <= c.jd < b:
                return part, (c.jd - a) / (b - a)
    raise Unavailable("The part of the day could not be determined for this date and place.")


def _sys_kaala(c):
    part, gone = day_part(c)
    if part not in ("dawn", "dusk"):
        raise Unavailable("Not offered for this birth time: for births in the day or night part, the published worked examples do not agree with their own stated rule. "
                          "Births near sunrise or sunset (the dawn and dusk parts) are offered.")
    first = 120.0 * gone
    items = [(p, (p + 1) * span / 45.0) for span in (first, 120.0 - first) for p in range(9)]
    return {"periods": _chain(c.birth, items), "cycle_years": 120,
            "basis": f"Birth fell in the {part} part of the day, {gone:.3f} of it gone. Two rounds of nine planet periods totalling 120 years.",
            "note": _NO_SUB + " A few minutes of birth time change these periods noticeably."}


def _sys_chakra(c):
    part, _ = day_part(c)
    lord = SIGN_LORD[c.lagna]
    if part == "day":
        seed, why = int(c.longs[lord] // 30), "day birth, so periods start from the sign holding the lagna lord"
        if c.lagna in (7, 10):
            why += " (Mars is used for Scorpio and Saturn for Aquarius)"
    elif part == "night":
        seed, why = c.lagna, "night birth, so periods start from the lagna sign"
    else:
        seed, why = (c.lagna + 1) % 12, f"{part} birth, so periods start from the second sign"
    return {"periods": _chain(c.birth, [((seed + i) % 12, 10) for i in range(12)]), "cycle_years": 120, "signs": True,
            "basis": f"Ten years for each sign in zodiac order; {why}.", "note": _NO_SUB + " A birth near sunrise or sunset is sensitive to the exact time."}


def chara_years(sign, house):
    """K. N. Rao rule. `house` maps planet 0..8 to its sign. Returns (years, True when a tie break between two lords decided it)."""
    step = 1 if sign in ODD_FOOTED else -1

    def years_to(p):
        return ((house[p] - sign) * step) % 12 or 12
    if sign not in (7, 10):
        return years_to(SIGN_LORD[sign]), False
    a, b = (MARS, KETU) if sign == 7 else (SATURN, RAHU)
    if house[a] == sign and house[b] == sign:
        return 12, False
    if house[a] == sign:
        return years_to(b), False
    if house[b] == sign:
        return years_to(a), False

    def company(p):
        return sum(1 for q in range(9) if q != p and house[q] == house[p])
    if company(a) != company(b):
        return years_to(a if company(a) > company(b) else b), False

    def nature(p):
        return house[p] % 3                      # 0 movable, 1 fixed, 2 dual
    if nature(a) != nature(b):
        return years_to(a if nature(a) > nature(b) else b), years_to(a) != years_to(b)
    return max(years_to(a), years_to(b)), years_to(a) != years_to(b)


def _sys_chara(c):
    house = {p: int(c.longs[p] // 30) for p in range(9)}
    step = 1 if (c.lagna + 8) % 12 in ODD_FOOTED else -1
    seq = [(c.lagna + step * i) % 12 for i in range(12)]
    info = [(s,) + chara_years(s, house) for s in seq]
    tied = [SIGNS[s] for s, _, t in info if t]

    def sub(p):
        sign, st, _, yrs = p
        return _chain(st, [((sign + step * i) % 12, yrs / 12.0) for i in range(1, 13)])
    note = ("Traditions differ. This is the K. N. Rao method, with no extra year for exaltation or debilitation. Other schools start from a different sign or count differently. "
            "Only the first round of twelve periods is shown.")
    if tied:
        note += " For " + " and ".join(tied) + " the two lords were level on the first rule, so a tie break decided the length; some astrologers may choose differently."
    return {"periods": _chain(c.birth, [(s, y) for s, y, _ in info]), "cycle_years": sum(y for _, y, _ in info), "signs": True, "sub": sub,
            "basis": "Starts at the lagna sign. Order follows the ninth sign from it. Years are counted from each sign to its lord, less one (12 when the lord is in the sign). Twelve equal sub periods, the main sign last.",
            "note": note}


def kalachakra_periods(moon):
    """[(sign, years)] from birth, the first being the balance. True when the birth was in the last quarter of its star."""
    pada_len = SPAN / 4
    n = int(moon // pada_len)
    star, pada = divmod(n, 4)
    group = next(g for g, stars in enumerate(KC_STARS) if star in stars)
    seq = KC_TABLES[group][pada]
    gone = (moon / pada_len - n) * sum(KC_YEARS[s] for s in seq)
    total = 0.0
    for i, s in enumerate(seq):
        total += KC_YEARS[s]
        if total > gone:
            break
    items = [(seq[i], total - gone)] + [(s, KC_YEARS[s]) for s in seq[i + 1:]]
    # After the nine signs of the birth quarter the next quarter's signs follow. After a fourth quarter the paired group's first quarter follows.
    following = KC_TABLES[group][pada + 1] if pada < 3 else KC_TABLES[group ^ 1][0]
    for s in following:
        if sum(y for _, y in items) >= HORIZON_YEARS:
            break
        items.append((s, KC_YEARS[s]))
    return items, pada == 3


def _sys_kalachakra(c):
    items, last_quarter = kalachakra_periods(c.moon)
    note = "Only main periods are shown: the sub period order has not been checked well enough. Traditions differ on parts of this system."
    if last_quarter:
        note += " The birth Moon is in the last quarter of its star, where schools differ most on which signs follow the first nine."
    return {"periods": _chain(c.birth, items), "cycle_years": None, "signs": True, "balance": True,
            "basis": "Sign periods fixed by the quarter of the birth star holding the Moon, with the birth balance taken from how far the Moon had moved through that quarter.",
            "note": note}


def _quiet(fn, *a, **k):
    with contextlib.redirect_stdout(io.StringIO()):
        return fn(*a, **k)


def _from_rows(c, rows):
    """Library rows [lord, start text, years] -> periods, refusing anything that is not ordered and joined end to end."""
    parsed = [(r[0], c.S["_parse_date_str"](r[1]), float(r[2])) for r in rows]
    if not parsed or any(s is None or y < 0 for _, s, y in parsed):
        raise Unavailable("The calculated periods did not pass the consistency check for this chart.")
    for (_, s, y), (_, s2, _) in zip(parsed, parsed[1:]):
        if abs((s + timedelta(days=y * YEAR) - s2).total_seconds()) > 180:
            raise Unavailable("The calculated periods did not pass the consistency check for this chart.")
    if abs((parsed[0][1] - c.birth).total_seconds()) > 180:
        raise Unavailable("The calculated periods did not pass the consistency check for this chart.")
    return [(l, s, s + timedelta(days=y * YEAR), y) for l, s, y in parsed if y > 0]


_LIB_BASIS = {
    "narayana": "Narayana dasha of the birth chart.", "shoola": "Shoola dasha: nine years for each sign.",
    "sudasa": "Sudasa, counted from the Sree Lagna; the first period is the balance at birth.", "drig": "Drig dasha, based on the ninth, tenth and eleventh signs and the signs they aspect.",
    "kendradhi_rasi": "Lagna Kendradi sign dasha.",
}


def _sys_library(name, c):
    mod, fname = FROM_LIBRARY[name]
    fn = getattr(importlib.import_module("jhora.horoscope.dhasa.raasi." + mod), fname)
    y, m, d = c.birth.year, c.birth.month, c.birth.day
    kw = {"dhasa_level_index": 1, "round_duration": False}
    rows = _quiet(fn, c.drik.Date(y, m, d), (c.birth.hour, c.birth.minute, 0), c.place, **kw)
    out = {"periods": _from_rows(c, rows), "cycle_years": None, "signs": True, "basis": _LIB_BASIS[name],
           "note": "Main periods only. " + _NO_SUB + " Traditions differ on sign strength rules."}
    out["balance"] = name == "sudasa"
    if name == "shoola":
        out["note"] += " This is a classical system tied to difficult periods; it is shown as dates only and says nothing about health or lifespan."
    return out


MUDDA_DAYS = [(SUN, 18), (MOON, 30), (MARS, 21), (RAHU, 54), (JUPITER, 48), (SATURN, 57), (MERCURY, 51), (KETU, 21), (VENUS, 60)]
TROPICAL_YEAR = 365.242190


def mudda_cycle(c, years):
    """Annual cycle after `years` completed years: the first lord is (birth star + years - 2) counted in nines from the Sun."""
    star = int(c.moon // SPAN) + 1
    i = (star + years - 3) % 9
    order = MUDDA_DAYS[i:] + MUDDA_DAYS[:i]
    gone = (c.moon % SPAN) / SPAN * order[0][1]
    start = c.birth + timedelta(days=years * TROPICAL_YEAR - gone)
    return _chain(start, [(p, d * TROPICAL_YEAR / 360.0) for p, d in order], year=1.0)


def _sys_mudda(c):
    if c.birth > c.now:
        raise Unavailable("The birth date is in the future, so there is no current annual cycle.")
    age = c.now.year - c.birth.year - (1 if (c.now.month, c.now.day) < (c.birth.month, c.birth.day) else 0)
    for years in (age + 1, age, age - 1):              # the latest cycle that has already begun
        if years >= 0:
            periods = mudda_cycle(c, years)
            if periods[0][1] <= c.now:
                break
    else:
        raise Unavailable("The current annual cycle could not be placed for this chart.")
    note = "One year only. The first period may begin some days before the birthday."
    if c.now >= periods[-1][2]:
        note += " Today falls in the short gap this method leaves between two annual cycles, so no period is marked as running."

    def sub(p):
        i = [q for q, _ in MUDDA_DAYS].index(p[0])
        return _chain(p[1], [(q, p[3] * d / 360.0) for q, d in MUDDA_DAYS[i:] + MUDDA_DAYS[:i]], year=1.0)
    return {"periods": periods, "sub": sub, "unit": "days", "cycle_years": 1,
            "basis": f"Mudda (annual Vimshottari) dasha for the year of life now running, after {years} completed years. Durations are in days.",
            "note": note}


_BUILDERS = {"ashtottari": _sys_ashtottari, "naisargika": _sys_naisargika, "kaala": _sys_kaala, "chakra": _sys_chakra, "chara": _sys_chara,
             "kalachakra": _sys_kalachakra, "mudda": _sys_mudda}


def check_periods(periods, unit="years"):
    length = 1.0 if unit == "days" else YEAR
    for i, (_, s, e, y) in enumerate(periods):
        if not (e > s) or abs((e - s).total_seconds() - y * length * 86400) > 180:
            raise Unavailable("The calculated periods did not pass the consistency check for this chart.")
        if i and abs((s - periods[i - 1][2]).total_seconds()) > 180:
            raise Unavailable("The calculated periods did not pass the consistency check for this chart.")


def compute(name, chart):
    """Raw result for one verified system: periods as (lord index, start, end, length)."""
    if name in COUNTED:
        r = _sys_counted(name, chart)
    elif name in FROM_LIBRARY:
        r = _sys_library(name, chart)
    else:
        r = _BUILDERS[name](chart)
    check_periods(r["periods"], r.get("unit", "years"))
    return r


def present(r, chart):
    names = SIGNS if r.get("signs") else PLANETS
    unit, now, birth = r.get("unit", "years"), chart.now, chart.birth

    def one(p, running=False):
        d = {"lord": names[p[0]], "start": p[1].strftime("%Y-%m-%d"), "end": p[2].strftime("%Y-%m-%d"), unit: round(p[3], 3)}
        if running and p[1] <= now < p[2]:
            d["running_now"] = True
        return d
    periods = r["periods"]
    cur = next((p for p in periods if p[1] <= now < p[2]), None)
    out = {"current": one(cur) if cur else None, "sequence": [one(p, True) for p in periods], "basis": r["basis"], "note": r["note"]}
    if r.get("cycle_years") and unit == "years":
        out["cycle_years"] = r["cycle_years"]
    first = periods[0]
    if unit == "years" and first[1] <= birth < first[2] and (r.get("balance") or birth - first[1] > timedelta(hours=1)):
        out["balance_of_first_period_at_birth_years"] = round((first[2] - birth).total_seconds() / 86400 / YEAR, 3)
    if cur is None:
        out["current_note"] = "No period listed here covers today." if now >= birth else "The birth date is in the future, so no period is running."
    elif r.get("sub"):
        subs = r["sub"](cur)
        check_periods(subs, unit)
        if abs((subs[0][1] - cur[1]).total_seconds()) > 180 or abs((subs[-1][2] - cur[2]).total_seconds()) > 600:
            raise Unavailable("The sub periods did not pass the consistency check for this chart.")
        out["sub_periods_of_current"] = [one(p, True) for p in subs]
        running = next((p for p in subs if p[1] <= now < p[2]), None)
        if running:
            out["current_sub_period"] = one(running)
    return out


def alt_dashas(S, year, month, day, hour, minute, place="", latitude=0.0, longitude=0.0, timezone_offset=0.0,
               systems="ashtottari,chara,narayana", ayanamsa="LAHIRI"):
    log = S["log"]
    try:
        imp = S["_imports"]()
        drik, utils = imp[0], imp[13]
        drik.set_ayanamsa_mode(ayanamsa)
        _rc = S["_kj_resolve_coords"](place, latitude, longitude, timezone_offset)   # reads year..minute from this frame
        if isinstance(_rc, str):
            return _rc
        latitude, longitude, timezone_offset = _rc
        pl = drik.Place("birth", latitude, longitude, timezone_offset)
        birth = datetime(year, month, day, hour, minute)
        jd = utils.julian_day_number(S["_dob_obj"](year, month, day), (hour, minute, 0))
        wanted = []
        for s in str(systems or "").split(","):
            s = s.strip().lower()
            if s and s not in wanted:
                wanted.append(s)
        wanted = wanted or ["ashtottari", "chara", "narayana"]
        if len(wanted) > 60:
            return json.dumps({"error": "Too many system names. Choose from: " + ", ".join(ORDER) + "."})
        now = datetime.now()
        chart = Chart(S, jd, pl, birth, now)
        results = {}
        for name in wanted:
            if name in OFF:
                results[name] = {"error": OFF[name]}
            elif name not in ON:
                results[name] = {"error": "Unknown system. Available names: " + ", ".join(ORDER) + "."}
            else:
                try:
                    drik.set_ayanamsa_mode(ayanamsa)
                    results[name] = present(compute(name, chart), chart)
                except Unavailable as e:
                    results[name] = {"error": str(e)}
                except Exception:
                    log.error("dasha system %s failed", name, exc_info=True)
                    results[name] = {"error": "This system could not be calculated for these birth details."}
        return json.dumps({"dasha_systems": results, "today": str(now.date()),
                           "offered_now": [n for n in ORDER if n in ON],
                           "reading_note": "Dates are in the birth time zone. Vimshottari remains the default timing system; these are second opinions. A wrong birth time moves the dates."},
                          indent=2)
    except Exception:
        log.error("alternative dashas error", exc_info=True)
        return json.dumps({"error": S["_KJ_GENERIC_ERR"]})


def install(S):
    g = S if isinstance(S, dict) else vars(S)
    g["_kj_alt_dashas"] = lambda *a, **k: alt_dashas(g, *a, **k)
