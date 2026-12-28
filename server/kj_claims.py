# SPDX-License-Identifier: AGPL-3.0-only
"""Karma Jyotisha claims fixes. install(S) is called once, after all tools are registered.
Tool names, descriptions and input schemas are unchanged; results are corrected or gain fields."""
import functools, inspect, json, re

# ---- sahams --------------------------------------------------------------------------------------------------------------
# Rule (Tajaka, as stated in P.V.R. Narasimha Rao, Vedic Astrology: An Integrated Approach, ch. 28): saham = A - B + C. If C does not lie
# on the way zodiacally from B to A, add 30 degrees. For night births A and B change places unless the formula is the same day and night.
# Points: L lagna, planets, Pu = Punya saham, Sa = Sastra saham, Hn = L + (n-1)*30, Ln = lord of the nth house (seven classical planets).
_SAHAMS = (  # key, label, A, B, C, swaps at night
 ("punya", "Merit / Fortune", "Mo", "Su", "L", True), ("vidya", "Education / Learning", "Su", "Mo", "L", True),
 ("yasas", "Fame / Reputation", "Ju", "Pu", "L", True), ("mitra", "Friends / Alliances", "Ju", "Pu", "Ve", True),
 ("mahatmaya", "Greatness / Leadership", "Pu", "Ma", "L", True), ("asha", "Hopes / Wishes", "Sa", "Ma", "L", True),
 ("samartha", "Ability / Enterprise", "Ma", "L1", "L", True), ("bhratri", "Siblings", "Ju", "Sa", "L", False),
 ("gaurava", "Honor / Respect", "Ju", "Mo", "Su", True), ("pithri", "Father", "Sa", "Su", "L", True),
 ("rajya", "Career / Kingdom / Status", "Sa", "Su", "L", True), ("maathri", "Mother", "Mo", "Ve", "L", True),
 ("puthra", "Children", "Ju", "Mo", "L", True), ("jeeva", "Vitality / Life force", "Sa", "Ju", "L", True),
 ("karma", "Karma / Destiny", "Ma", "Me", "L", True), ("roga", "Health matters", "L", "Mo", "L", False),
 ("kali", "Kali (friction and strain)", "Ju", "Ma", "L", True), ("sastra", "Tools / Weapons / Procedures", "Ju", "Sa", "Me", True),
 ("bandhu", "Relatives", "Me", "Mo", "L", True), ("mrithyu", "Eighth-house transformation point", "H8", "Mo", "L", False),
 ("paradesa", "Foreign lands / Travel", "H9", "L9", "L", False), ("artha", "Wealth / Finance", "H2", "L2", "L", False),
 ("paradara", "Paradara (attachments outside the household)", "Ve", "Su", "L", True), ("vanika", "Commerce / Dealings", "Mo", "Me", "L", True),
 ("karyasiddhi", "Achievement / Task completion", "Sa", "Su", "SunLord", True), ("vivaha", "Marriage", "Ve", "Sa", "L", True),
 ("santapa", "Sorrow / Concern", "Sa", "Mo", "H6", True), ("sraddha", "Faith / Sincerity", "Ve", "Ma", "L", True),
 ("preethi", "Love / Affection", "Sa_saham", "Pu", "L", True), ("jadya", "Slowness / Inertia", "Ma", "Sa", "Me", True),
 ("vyaapaara", "Business / Trade", "Ma", "Sa", "L", False), ("sathru", "Enemies / Opposition", "Ma", "Sa", "L", True),
 ("jalapatna", "Travel over water", "Cancer15", "Sa", "L", True), ("bandhana", "Constraints / Bondage", "Pu", "Sa", "L", True),
 ("apamrithyu", "Second eighth-house caution point", "H8", "Ma", "L", True), ("laabha", "Profit / Gains", "H11", "L11", "L", False),
 # KJ 2026-12-24: eight more from the fifty of Tajika Neelakanthi (Sanjna Tantra, saham chapter, verses 12, 16, 18, 20, 22, 24)
 ("manmatha", "Attraction / Desire", "Mo", "LagnaLord", "L", True), ("anyakarma", "Other work / Second occupation", "Mo", "Sa", "L", True),
 ("prasava", "Childbirth", "Ju", "Me", "L", True), ("paniyapata", "Water crossings / Care near water", "Sa", "Mo", "L", True),
 ("daridrya", "Scarcity / Lean finances", "Pu", "Me", "Me", True), ("guruta", "Weight / Standing", "Exalt", "Luminary", "L", False),
 ("kanya", "Daughters", "Ve", "Mo", "L", False), ("ashva", "Horses / Vehicles", "Pu", "Su", "H11", True),
)
# Neelakantha gives these names their own place in the fifty, but with the formula of a point already listed
_SAHAM_ALSO = {"vidya": ["Guru", "Jnana"], "yasas": ["Bala", "Deha"], "maathri": ["Ambu"], "kali": ["Kshama"], "jeeva": ["Upaya"],
               "mahatmaya": ["Shaurya"], "vanika": ["Bandhaka"]}
_LORDS7 = [2, 5, 3, 1, 0, 3, 5, 2, 4, 6, 6, 4]

# ---- Ghatak table: Moon sign -> (weekday, tithi group, month, nakshatra), as printed alike by three published tables consulted
_TITHI_GROUPS = {"Nanda": (1, 6, 11), "Bhadra": (2, 7, 12), "Jaya": (3, 8, 13), "Rikta": (4, 9, 14), "Purna": (5, 10, 15)}
_GHATAK = {
 "Aries": ("Sunday", "Nanda", "Kartik", "Magha"), "Taurus": ("Saturday", "Purna", "Margashirsha", "Hasta"),
 "Gemini": ("Monday", "Bhadra", "Ashadh", "Swati"), "Cancer": ("Wednesday", "Bhadra", "Paush", "Anuradha"),
 "Leo": ("Saturday", "Jaya", "Jyeshtha", "Mula"), "Virgo": ("Saturday", "Purna", "Bhadrapada", "Shravana"),
 "Libra": ("Thursday", "Rikta", "Magh", "Shatabhisha"), "Scorpio": ("Friday", "Nanda", "Ashwin", "Revati"),
 "Sagittarius": ("Friday", "Jaya", "Shravan", "Bharani"), "Capricorn": ("Tuesday", "Rikta", "Vaishakh", "Rohini"),
 "Aquarius": ("Thursday", "Jaya", "Chaitra", "Ardra"), "Pisces": ("Friday", "Purna", "Phalgun", "Ashlesha")}
_VASYA_WORD = ("Quadruped", "Human", "Water", "Forest", "Insect")

def _saham_values(lons, lagna, night):
    """lons: longitudes of Sun..Saturn (0..6); returns {key: longitude}"""
    P = {"L": lagna, "Su": lons[0], "Mo": lons[1], "Ma": lons[2], "Me": lons[3], "Ju": lons[4], "Ve": lons[5], "Sa": lons[6], "Cancer15": 105.0}
    for n in (2, 6, 8, 9, 11):
        P["H%d" % n] = (lagna + (n - 1) * 30.0) % 360
    house_lord = lambda n: _LORDS7[(int(lagna // 30) + n - 1) % 12]
    out = {}
    for key, _, a, b, c, swaps in _SAHAMS:
        if b == "L1":
            lord = house_lord(1)
            if lord == 2:                                    # Mars owns the Lagna: Jupiter - Mars + Lagna
                A, B = lons[4], lons[2]
            else:
                A, B = lons[2], lons[lord]
        else:
            def val(t):
                if t == "Pu": return out["punya"]
                if t == "Sa_saham": return out["sastra"]
                if t in ("LagnaLord", "Exalt", "Luminary"): return 0.0    # set by name below
                if t in ("L2", "L9", "L11"): return lons[house_lord(int(t[1:]))]
                return P[t]
            A = val(a); B = val(b)
        if key == "manmatha":
            lord = house_lord(1)
            if lord == 1: A, B, swaps = lons[0], lons[1], False    # the Moon owns the Lagna: Sun - Moon + Lagna, day and night
            else: A, B = lons[1], lons[lord]
        if key == "guruta":                                       # exaltation degree of the Sun (Aries 10) by day, of the Moon (Taurus 3) by night
            A, B = (33.0, lons[1]) if night else (10.0, lons[0])
        if key == "karyasiddhi":
            lum = 1 if night else 0
            B = lons[lum]; C = lons[_LORDS7[int(lons[lum] // 30)]]
        else:
            C = P[c]
            if night and swaps: A, B = B, A
        extra = 0.0 if (C - B) % 360.0 <= (A - B) % 360.0 + 1e-9 else 30.0
        out[key] = (A - B + C + extra) % 360.0
    return out

def _sahams(S, chart, o, a):
    drik, place, jd, pp = chart(a)
    lons = [pp[i + 1][1][0] * 30 + pp[i + 1][1][1] for i in range(7)]
    lagna = pp[0][1][0] * 30 + pp[0][1][1]
    vals = _saham_values(lons, lagna, bool(o["night_birth"]))
    out = {}
    for key, label, *_ in _SAHAMS:
        L = round(vals[key], 2)
        if int(L // 30) != int(vals[key] // 30):          # rounding must not print 30.00 of the earlier sign
            L = int(vals[key] * 100) / 100.0
        si = int(L // 30) % 12
        out[label] = {"sign": S.SIGN_NAMES[si], "degree": round(L % 30, 2), "nakshatra": S.NAKSHATRA_NAMES[int(L * 27 / 360) % 27],
                      "house": (si - int(lagna // 30)) % 12 + 1, "absolute_longitude": round(L, 2), "saham": key.title()}
        if key in _SAHAM_ALSO: out[label]["also_called"] = _SAHAM_ALSO[key]
    o["sahams"] = out
    o["count"] = len(out)
    o["formula_rule"] = ("Each point is A minus B plus C, with 30 degrees added when C does not lie between B and A; day and night forms follow "
                         "the Tajaka list. Lords of houses are taken from the seven classical planets; houses are counted in steps of 30 degrees from the Lagna. "
                         "Manmatha, Anyakarma, Prasava, Paniyapata, Daridrya, Guruta, Kanya and Ashva follow Tajika Neelakanthi. Books differ on a few "
                         "formulas, among them Asha, Vyaapaara, Mrithyu and Preethi. By the book's own rule Daridrya falls on the same point as Punya in a day birth, "
                         "so it says nothing extra there.")
    return o

# ---- ashtakavarga reductions -----------------------------------------------------------------------------------------------
def _sodhya(bav, occupied_signs, planet_signs):
    """bav: 7 rows of 12 (Aries first); returns [(rasi pinda, graha pinda)], reduced rows"""
    pins = []; red = []
    for p in range(7):
        r = list(bav[p])
        for t in range(4):
            trine = (t, t + 4, t + 8); m = min(r[i] for i in trine)
            if m:
                for i in trine: r[i] -= m
        for x, y in ((0, 7), (1, 6), (2, 5), (8, 11), (9, 10)):
            ox, oy = x in occupied_signs, y in occupied_signs
            if not r[x] or not r[y] or (ox and oy): continue
            if not ox and not oy:
                if r[x] == r[y]: r[x] = r[y] = 0
                else: r[x] = r[y] = min(r[x], r[y])
            else:
                full, empty = (x, y) if ox else (y, x)
                r[empty] = r[full] if r[empty] > r[full] else 0
        rasi = sum(v * k for v, k in zip(r, (7, 10, 8, 4, 10, 5, 7, 8, 9, 5, 11, 12)))
        graha = sum(r[planet_signs[q]] * k for q, k in enumerate((5, 5, 8, 5, 10, 7, 5)))
        pins.append((rasi, graha)); red.append(r)
    return pins, red

# ---- vashya -----------------------------------------------------------------------------------------------------------------
# classes: 0 Chatushpada, 1 Manava, 2 Jalachara, 3 Vanachara, 4 Keeta. Scores [bride][groom] as printed in two published tables.
_VASHYA = [[2, 1, 1, 1.5, 1], [1, 2, 1.5, 0, 1], [1, 1.5, 2, 1, 1], [0, 0, 0, 2, 0], [1, 1, 1, 0, 2]]
def _vashya_class(quarter):
    """quarter 0..107 (nakshatra pada). Sagittarius and Capricorn split at 15 degrees; a pada centred on 15 counts with the first half."""
    sign = quarter // 9
    first = (quarter % 9 + 0.5) * (30.0 / 9) <= 15.0 + 1e-6
    if sign in (0, 1): return 0
    if sign == 8: return 1 if first else 0
    if sign == 9: return 0 if first else 2
    if sign in (2, 5, 6, 10): return 1
    if sign in (3, 11): return 2
    return 3 if sign == 4 else 4

def _eclipse_type(f):
    for bit, name in ((32, "hybrid"), (4, "total"), (8, "annular"), (16, "partial"), (64, "penumbral")):
        if int(f) & bit: return name
    return "eclipse"

def _stations(S, start, pid, count):
    """the next `count` stations of one planet: [(jd_ut, event)]"""
    out = []; t = start; s0 = S._kj_sky_state(t, pid)[1]
    while len(out) < count and t < start + 2600:
        t1 = t + 2.0; s1 = S._kj_sky_state(t1, pid)[1]
        if (s0 > 0) != (s1 > 0):
            c = _cross(lambda x: S._kj_sky_state(x, pid)[1] > 0, t, t1)
            out.append((c, "turns retrograde" if s0 > 0 else "turns direct"))
        t, s0 = t1, s1
    return out

# ---- festival and vrata engine -------------------------------------------------------------------------------------------
# Own calculation from the ephemeris: tithi spans, lunar months bounded by new moons, apparent sunrise, sunset and moonrise at the
# place, then the day on which the tithi holds the classical time window (kala) of each observance.
import math, datetime as _dt
import swisseph as swe

_SID = swe.FLG_SWIEPH | swe.FLG_SIDEREAL
def _lon(j, body, sid=False):
    if sid:
        swe.set_sid_mode(swe.SIDM_LAHIRI)
    return swe.calc_ut(j, body, _SID if sid else swe.FLG_SWIEPH)[0][0]
def _elong(j):
    return (_lon(j, swe.MOON) - _lon(j, swe.SUN)) % 360.0

def _cross(f, a, b):
    """first time in (a, b] where the integer step function f changes from f(a)"""
    v = f(a)
    for _ in range(40):
        m = (a + b) / 2.0
        if f(m) == v: a = m
        else: b = m
        if b - a < 2e-6: break
    return b

def _tithi_spans(j0, j1):
    """[(start, end, tithi 1..30)] covering j0..j1"""
    f = lambda j: int(_elong(j) // 12.0) + 1
    j = j0 - 1.5; cuts = []
    prev = f(j)
    while j < j1 + 1.5:
        n = j + 0.4
        v = f(n)
        if v != prev:
            c = _cross(f, j, n); cuts.append((c, v)); prev = v
        j = n
    return [(cuts[i][0], cuts[i + 1][0], cuts[i][1]) for i in range(len(cuts) - 1)]

def _month_table(spans):
    """masa (Chaitra=1, amanta) and leap flag for every span, from the Sun's sidereal sign at the two new moons around it"""
    starts = [s for s, _, t in spans if t == 1]
    sign = [int(_lon(s, swe.SUN, True) // 30) for s in starts]
    out = []
    for s, e, t in spans:
        i = None
        for k, ns in enumerate(starts):
            if ns <= s + 1e-6: i = k
        if i is None:                       # before the first new moon in range
            n2 = starts[0]; n1 = n2 - 29.53
            for _ in range(6):
                d = _elong(n1); n1 -= (d - 360.0 if d > 180.0 else d) / 12.19
            s1, s2 = int(_lon(n1, swe.SUN, True) // 30), sign[0]
        else:
            s1 = sign[i]
            if i + 1 < len(starts): s2 = sign[i + 1]
            else:
                n2 = starts[i] + 29.53
                for _ in range(6):
                    d = _elong(n2); n2 -= (d - 360.0 if d > 180.0 else d) / 12.19
                s2 = int(_lon(n2, swe.SUN, True) // 30)
        out.append((((s1 + 1) % 12) + 1, s1 == s2))
    return out

class _Day:
    __slots__ = ("date", "sr", "ss", "nsr", "mr", "off")

class _Sky:
    """sunrise table and tithi spans for one place and one calendar year (with margins)"""
    def __init__(self, lat, lon, offset_of, year):
        self.lat, self.lon, self.year = lat, lon, year
        first = _dt.date(year, 1, 1) - _dt.timedelta(days=40)
        last = _dt.date(year, 12, 31) + _dt.timedelta(days=40)
        raw = []
        d = first
        while d <= last + _dt.timedelta(days=1):
            off = offset_of(d)
            j0 = swe.julday(d.year, d.month, d.day, 0.0) - off / 24.0
            sr = self._rise(j0, swe.SUN, swe.CALC_RISE)
            ss = self._rise(sr, swe.SUN, swe.CALC_SET) if sr else None
            if sr is None or ss is None or sr - j0 > 1.0 or ss - sr > 1.0:
                raise ValueError("nosun")
            raw.append((d, sr, ss, off))
            d += _dt.timedelta(days=1)
        self.days = []
        for i in range(len(raw) - 1):
            x = _Day(); x.date, x.sr, x.ss, x.off = raw[i]; x.nsr = raw[i + 1][1]; x.mr = None
            self.days.append(x)
        self.byd = {x.date: x for x in self.days}
        self.spans = _tithi_spans(self.days[0].sr, self.days[-1].nsr)
        self.months = _month_table(self.spans)
        self._cache = {}
    def _rise(self, j, body, kind):
        r, t = swe.rise_trans(j, body, kind, (self.lon, self.lat, 0.0))
        return t[0] if r == 0 else None
    def moonrise(self, x):
        if x.mr is None:
            m = self._rise(x.sr, swe.MOON, swe.CALC_RISE | swe.BIT_DISC_CENTER | swe.BIT_NO_REFRACTION)   # same moonrise as the daily panchanga
            x.mr = m if (m and m < x.nsr + 0.05) else 0.0
        return x.mr or None
    def window(self, x, kind):
        dl = x.ss - x.sr; nl = x.nsr - x.ss
        if kind == "sunrise": return (x.sr, x.sr)
        if kind == "muhurta": return (x.sr + dl / 15.0, x.sr + dl / 15.0)
        if kind == "sunrise3": return (x.sr + dl * 0.2, x.sr + dl * 0.2)
        if kind == "forenoon": return (x.sr, x.sr + dl * 0.5)
        if kind == "madhyahna": return (x.sr + dl * 0.4, x.sr + dl * 0.6)
        if kind == "aparahna": return (x.sr + dl * 0.6, x.sr + dl * 0.8)
        if kind == "sunset": return (x.ss, x.ss)
        if kind == "pradosha": return (x.ss, x.ss + nl * 0.2)
        if kind == "nishita": return (x.ss + nl * (7.0 / 15.0), x.ss + nl * (8.0 / 15.0))
        if kind == "arunodaya": return (x.sr - 0.0667, x.sr)
        if kind == "moonrise":
            m = self.moonrise(x)
            return (m, m) if m else None
        raise ValueError(kind)
    def near(self, s, e):
        i = max(0, int(s - self.days[0].sr) - 1)
        return [x for x in self.days[i:i + int(e - s) + 4] if x.nsr > s - 1.0 and x.sr < e + 1.0]
    def civil_day(self, j):
        """the sunrise-to-sunrise day holding instant j"""
        for x in self.near(j, j):
            if x.sr <= j < x.nsr: return x
        return None
    def overlap(self, x, kind, s, e):
        w = self.window(x, kind)
        if w is None: return 0.0
        a, b = w
        if a == b: return 1.0 if s <= a < e else 0.0
        return max(0.0, min(b, e) - max(a, s))
    def choose(self, s, e, kind, pick):
        """the day for one tithi span. Returns (day, held) where held says whether the tithi really holds the window that day."""
        near = self.near(s, e)
        hit = [(x, self.overlap(x, kind, s, e)) for x in near]
        hit = [(x, o) for x, o in hit if o > 0]
        if hit:
            if pick == "second": return hit[-1][0], True
            if pick == "max": return max(hit, key=lambda t: t[1])[0], True
            return hit[0][0], True
        # the tithi misses the window on both days: take the day it prevails at sunrise, otherwise the day it begins
        atsr = [x for x in near if s <= x.sr < e]
        if atsr and kind not in ("sunrise3", "muhurta"): return atsr[0], False
        return self.civil_day(s), False
    # ---- ekadashi: [(day, tradition)]; the first entry is the householder (Smarta) fast, a second one the Vaishnava fast
    def ekadashi(self, s, e, dwadashi_end):
        atsr = [x for x in self.near(s, e) if s <= x.sr < e]
        one = _dt.timedelta(days=1)
        if len(atsr) >= 2:
            # Dashami still present at dawn (arunodaya) before the first sunrise: the fast moves to the second day
            if s > atsr[0].sr - 0.0667: return [(atsr[1], "Smarta")]
            return [(atsr[0], "Smarta"), (atsr[1], "Vaishnava")]
        if atsr:
            x = atsr[0]
            if dwadashi_end < x.nsr:      # Dwadashi touches no sunrise: householders fast the day before
                p = self.byd.get(x.date - one)
                if p: return [(p, "Smarta"), (x, "Vaishnava")]
            if s > x.sr - 0.0667:         # Dashami at dawn: Vaishnavas fast the next day
                n = self.byd.get(x.date + one)
                if n: return [(x, "Smarta"), (n, "Vaishnava")]
            return [(x, "Smarta")]
        x = self.civil_day(s)             # Ekadashi touches no sunrise
        n = self.byd.get(x.date + one) if x else None
        return [(x, "Smarta")] + ([(n, "Vaishnava")] if n else [])
    def sankranti(self, sign):
        """(day, instant) of the Sun's entry into the sidereal sign (0 = Aries) in this calendar year"""
        j = swe.julday(self.year, 1, 1, 0.0)
        end = j + 367
        f = lambda t: int(_lon(t, swe.SUN, True) // 30)
        while j < end:
            if f(j + 1.0) == sign and f(j) != sign:
                return _cross(f, j, j + 1.0)
            j += 1.0
        return None

# name: (amanta month, tithi, window, which of two days, Hindi name, rule text)
_F = {
 "ugadi": (1, 1, "sunrise", "first"), "chaitra navratri": (1, 1, "sunrise", "first"), "ram navami": (1, 9, "madhyahna", "first"),
 "mahavir jayanti": (1, 13, "sunrise", "first"), "hanuman jayanti": (1, 15, "sunrise", "first"),
 "akshaya tritiya": (2, 3, "sunrise3", "first"), "parashurama jayanti": (2, 3, "pradosha", "first"),
 "narasimha jayanti": (2, 14, "sunset", "first"), "buddha purnima": (2, 15, "sunrise", "first"),
 "vat savitri": (2, 30, "madhyahna", "first"), "shani jayanti": (2, 30, "madhyahna", "first"),
 "ganga dussehra": (3, 10, "sunrise", "first"), "vat purnima": (3, 15, "madhyahna", "first"),
 "rath yatra": (4, 2, "sunrise", "first"), "bahuda yatra": (4, 10, "sunrise", "first"), "guru purnima": (4, 15, "sunrise3", "first"),
 "hariyali teej": (5, 3, "muhurta", "first"), "nag panchami": (5, 5, "sunrise3", "first"), "raksha bandhan": (5, 15, "sunrise3", "first"),
 "kajari teej": (5, 18, "sunrise", "first"), "janmashtami": (5, 23, "nishita", "max"),
 "hartalika teej": (6, 3, "sunrise", "first"), "ganesh chaturthi": (6, 4, "madhyahna", "first"), "rishi panchami": (6, 5, "madhyahna", "first"),
 "radha ashtami": (6, 8, "madhyahna", "max"), "anant chaturdashi": (6, 14, "sunrise3", "first"),
 "pitru paksha": (6, 16, "aparahna", "max"), "mahalaya amavasya": (6, 30, "aparahna", "max"),
 "navratri": (7, 1, "muhurta", "first"), "durga ashtami": (7, 8, "sunrise", "first"), "maha navami": (7, 9, "aparahna", "first"),
 "dussehra": (7, 10, "aparahna", "first"), "sharad purnima": (7, 15, "nishita", "first"), "karva chauth": (7, 19, "moonrise", "first"),
 "ahoi ashtami": (7, 23, "sunset", "first"), "dhanteras": (7, 28, "pradosha", "max"), "narak chaturdashi": (7, 29, "arunodaya", "second"),
 "diwali": (7, 30, "pradosha", "second"), "kali puja": (7, 30, "nishita", "max"),
 "govardhan puja": (8, 1, "sunrise3", "first"), "bhai dooj": (8, 2, "aparahna", "max"), "chhath": (8, 6, "sunrise", "first"),
 "tulsi vivah": (8, 12, "sunrise", "first"), "kartik purnima": (8, 15, "sunrise", "first"), "guru nanak jayanti": (8, 15, "sunrise", "first"),
 "dev deepawali": (8, 15, "pradosha", "first"), "kalabhairav jayanti": (8, 23, "pradosha", "max"),
 "vivah panchami": (9, 5, "madhyahna", "first"), "dattatreya jayanti": (9, 15, "pradosha", "max"),
 "mauni amavasya": (10, 30, "sunrise", "first"),
 "vasant panchami": (11, 5, "forenoon", "max"), "ratha saptami": (11, 7, "arunodaya", "first"), "magha purnima": (11, 15, "sunrise", "first"),
 "maha shivaratri": (11, 29, "nishita", "max"),
 "holika dahan": (12, 15, "pradosha", "first"), "holi": (12, 15, "pradosha", "first"), "sheetala ashtami": (12, 23, "sunrise", "first"),
}
_NEW_RULE_TEXT = {
 "shani jayanti": "Jyeshtha Amavasya (Purnimanta) = Amavasya ending Vaishakha (Amanta) - Shani Jayanti",
 "mauni amavasya": "Magha Amavasya (Purnimanta) = Amavasya ending Pausha (Amanta) - Mauni Amavasya",
 "ratha saptami": "Magha Shukla Saptami - Ratha Saptami",
 "sheetala ashtami": "Chaitra Krishna Ashtami (Purnimanta) = Phalguna Krishna Ashtami (Amanta) - Sheetala Ashtami",
 "makar sankranti": "Sun's entry into sidereal Capricorn; after sunset it is kept the next day",
 "pongal": "Thai Pongal, the day of Makara Sankranti",
 "lohri": "The eve of Makar Sankranti",
 "vishwakarma puja": "Day of the Sun's entry into sidereal Virgo (Kanya Sankranti)",
 "onam": "Sun in sidereal Leo with the Moon in Shravana nakshatra (Thiruvonam)",
}
_SOLAR = ("makar sankranti", "pongal", "lohri", "vishwakarma puja", "onam")
_WINDOW_WORD = {"muhurta": "one muhurta after sunrise", "sunrise": "sunrise", "sunrise3": "morning (at least three muhurtas after sunrise)", "forenoon": "forenoon",
                "madhyahna": "midday (madhyahna)", "aparahna": "afternoon (aparahna)", "sunset": "sunset", "pradosha": "evening (pradosha)",
                "nishita": "midnight (nishita)", "arunodaya": "dawn (arunodaya)", "moonrise": "moonrise"}
_RECURRING = {  # name: (tithis, window, pick)
 "ekadashi": ((11, 26), "ekadashi", ""), "purnima": ((15,), "madhyahna", "first"), "amavasya": ((30,), "sunrise", "first"),
 "pradosh": ((13, 28), "pradosha", "max"), "sankashti chaturthi": ((19,), "moonrise", "first"),
 "vinayaka chaturthi": ((4,), "madhyahna", "max"), "masik shivaratri": ((29,), "nishita", "max"),
 "masik durgashtami": ((8,), "sunrise", "first"), "kalashtami": ((23,), "pradosha", "max"), "skanda sashti": ((6,), "sunset", "first"),
}

def _sky_dates(sky, key):
    """list of dicts for one festival or recurring vrat in sky.year"""
    out = []
    def add(x, tithi, masa, leap, held, window, shift=0):
        if x is None: return
        d = x.date + _dt.timedelta(days=shift)
        if d.year != sky.year: return
        e = {"date": d.isoformat(), "weekday": d.strftime("%A"), "tithi": tithi, "paksha": "Shukla" if tithi <= 15 else "Krishna",
             "masa": masa, "adhika_masa": leap}
        if window and window != "sunrise":
            e["reckoned_at"] = window
        if window:
            e["observance_note"] = "Date fixed by the tithi at %s, the time set by the classical rule for this observance." % _WINDOW_WORD.get(window, window)
        if not held:
            e["tithi_note"] = "The tithi does not hold that time on any day this year, so the day it is current is given. Panchangs can differ here."
        out.append(e)
    if key in _RECURRING:
        tithis, window, pick = _RECURRING[key]
        for i, (s, e, t) in enumerate(sky.spans):
            if t not in tithis: continue
            m, leap = sky.months[i]
            if window == "ekadashi":
                dw = sky.spans[i + 1][1] if i + 1 < len(sky.spans) else e + 1.0
                for x, who in sky.ekadashi(s, e, dw):
                    n0 = len(out); add(x, t, m, leap, True, "")
                    if len(out) > n0:
                        out[-1]["tradition"] = who
                        if not any(s <= y_.sr < e for y_ in sky.near(s, e)):
                            out[-1]["tithi_note"] = "This tithi does not stand at sunrise on any day, so the fast is kept on the day it is current."
                continue
            x, held = sky.choose(s, e, window, pick)
            n0 = len(out); add(x, t, m, leap, held, window)
            # when the tithi spans two days, calendars list both the fast day and the day it stands at sunrise
            if key in ("purnima", "amavasya"):
                other = sky.choose(s, e, "sunrise" if key == "purnima" else "aparahna", "first" if key == "purnima" else "max")[0]
                if other is not None and x is not None and other.date != x.date:
                    add(other, t, m, leap, True, "sunrise" if key == "purnima" else "aparahna")
                    if len(out) > n0 + 1: out[-1]["also"] = "second day of the same tithi"
        out.sort(key=lambda d_: d_["date"])
        return out
    if key in _SOLAR:
        sign = 9 if key in ("makar sankranti", "pongal", "lohri") else 5
        if key == "onam":
            swe.set_sid_mode(swe.SIDM_LAHIRI)
            cand = [x for x in sky.days if x.date.year == sky.year and int(_lon(x.sr, swe.SUN, True) // 30) == 4]
            moon = lambda j: int(_lon(j, swe.MOON, True) // (360.0 / 27))
            days = [x for x in cand if moon(x.sr + (x.ss - x.sr) * 0.2) == 21] or [x for x in cand if moon(x.sr) == 21 or moon(x.sr + (x.ss - x.sr) * 0.5) == 21]
            if days:
                x = days[-1]
                out.append({"date": x.date.isoformat(), "weekday": x.date.strftime("%A"), "nakshatra": "Shravana", "reckoned_at": "sunrise"})
            return out
        j = sky.sankranti(sign)
        if j is None: return out
        x = sky.civil_day(j)
        for y in sky.near(j, j):
            if y.sr - 0.25 <= j <= y.ss: x = y; break
            if y.ss < j < y.nsr - 0.25: x = sky.byd.get(y.date + _dt.timedelta(days=1)); break
        if x is None: return out
        d = x.date - _dt.timedelta(days=1) if key == "lohri" else x.date
        local = j + x.off / 24.0
        if key == "vishwakarma puja":
            x = sky.byd.get(_dt.date(*swe.revjul(local)[:3])) or x
        yy, mm, dd, hh = swe.revjul(local)
        out.append({"date": d.isoformat(), "weekday": d.strftime("%A"),
                    "sankranti_moment": "%04d-%02d-%02d %02d:%02d local" % (yy, mm, dd, int(hh), int((hh % 1) * 60))})
        return out
    m, t, window, pick = _F[key]
    found = [(i, s, e) for i, (s, e, tt) in enumerate(sky.spans) if tt == t and sky.months[i][0] == m]
    regular = [f for f in found if not sky.months[f[0]][1]]
    if key == "ganga dussehra":   # kept in the leap Jyeshtha when there is one
        leap = [f for f in found if sky.months[f[0]][1]]
        if leap: regular = leap
    for i, s, e in regular:
        x, held = sky.choose(s, e, window, pick)
        if key == "janmashtami":
            # Rohini with the Ashtami decides: the day with the longer overlap of both, otherwise the midnight rule above
            swe.set_sid_mode(swe.SIDM_LAHIRI)
            def joint(y):
                n = 0
                for k in range(48):
                    t_ = y.sr + (y.nsr - y.sr) * (k + 0.5) / 48.0
                    if s <= t_ < e and int(_lon(t_, swe.MOON, True) // (360.0 / 27)) == 3: n += 1
                return n
            sc = [(joint(y), y) for y in sky.near(s, e)]
            best = max(sc, key=lambda q: q[0])
            if best[0] > 0: x, held = best[1], True
        if key in ("holika dahan", "holi") and x is not None:
            # Bhadra (Vishti karana) is the first half of the Purnima tithi. When it runs past midnight on the first evening and the Purnima
            # still lasts three and a half of the next day's four daytime praharas, the fire is lit the next evening.
            half = _cross(lambda j: int(_elong(j) // 6.0), s, e)
            nx = sky.byd.get(x.date + _dt.timedelta(days=1))
            if nx and half > x.ss + (x.nsr - x.ss) * 0.5 and e - nx.sr >= (nx.ss - nx.sr) * 0.875:
                x = nx
        add(x, t, m, sky.months[i][1], held, window, 1 if key == "holi" else 0)
    return out


# ---- naming ----------------------------------------------------------------------------------------------------------------
_MASA = ["Chaitra", "Vaishakha", "Jyeshtha", "Ashadha", "Shravana", "Bhadrapada", "Ashwina", "Kartika", "Margashirsha", "Pausha", "Magha", "Phalguna"]
# (amanta month, tithi) -> Ekadashi name; leap months have their own two names
_EKADASHI = {(1, 11): "Kamada", (1, 26): "Varuthini", (2, 11): "Mohini", (2, 26): "Apara", (3, 11): "Nirjala", (3, 26): "Yogini",
             (4, 11): "Devshayani", (4, 26): "Kamika", (5, 11): "Shravana Putrada", (5, 26): "Aja", (6, 11): "Parsva", (6, 26): "Indira",
             (7, 11): "Papankusha", (7, 26): "Rama", (8, 11): "Devutthana (Prabodhini)", (8, 26): "Utpanna", (9, 11): "Mokshada",
             (9, 26): "Saphala", (10, 11): "Pausha Putrada", (10, 26): "Shattila", (11, 11): "Jaya", (11, 26): "Vijaya",
             (12, 11): "Amalaki", (12, 26): "Papmochani"}
_EKADASHI_HI = {"Kamada": "कामदा", "Varuthini": "वरूथिनी", "Mohini": "मोहिनी", "Apara": "अपरा", "Nirjala": "निर्जला", "Yogini": "योगिनी",
    "Devshayani": "देवशयनी", "Kamika": "कामिका", "Shravana Putrada": "श्रावण पुत्रदा", "Aja": "अजा", "Parsva": "पार्श्व", "Indira": "इन्दिरा",
    "Papankusha": "पापांकुशा", "Rama": "रमा", "Devutthana (Prabodhini)": "देवउठनी (प्रबोधिनी)", "Utpanna": "उत्पन्ना", "Mokshada": "मोक्षदा",
    "Saphala": "सफला", "Pausha Putrada": "पौष पुत्रदा", "Shattila": "षटतिला", "Jaya": "जया", "Vijaya": "विजया", "Amalaki": "आमलकी",
    "Papmochani": "पापमोचनी", "Padmini": "पद्मिनी", "Parama": "परमा"}
_REC_NAMES = {"purnima": ("Purnima", "पूर्णिमा"), "amavasya": ("Amavasya", "अमावस्या"), "pradosh": ("Pradosh Vrat", "प्रदोष व्रत"),
    "sankashti chaturthi": ("Sankashti Chaturthi", "संकष्टी चतुर्थी"), "vinayaka chaturthi": ("Vinayaka Chaturthi", "विनायक चतुर्थी"),
    "masik shivaratri": ("Masik Shivaratri", "मासिक शिवरात्रि"), "masik durgashtami": ("Masik Durgashtami", "मासिक दुर्गाष्टमी"),
    "kalashtami": ("Kalashtami", "कालाष्टमी"), "skanda sashti": ("Skanda Sashti", "स्कन्द षष्ठी")}
_HI = {"ugadi": "उगादी / गुड़ी पड़वा", "chaitra navratri": "चैत्र नवरात्रि आरम्भ", "ram navami": "राम नवमी", "mahavir jayanti": "महावीर जयंती",
    "hanuman jayanti": "हनुमान जयंती", "akshaya tritiya": "अक्षय तृतीया", "parashurama jayanti": "परशुराम जयंती", "narasimha jayanti": "नरसिंह जयंती",
    "buddha purnima": "बुद्ध पूर्णिमा", "vat savitri": "वट सावित्री व्रत", "shani jayanti": "शनि जयंती", "ganga dussehra": "गंगा दशहरा",
    "vat purnima": "वट पूर्णिमा", "rath yatra": "रथ यात्रा", "bahuda yatra": "बाहुड़ा यात्रा", "guru purnima": "गुरु पूर्णिमा", "hariyali teej": "हरियाली तीज",
    "nag panchami": "नाग पंचमी", "raksha bandhan": "रक्षा बंधन", "kajari teej": "कजरी तीज", "janmashtami": "जन्माष्टमी", "hartalika teej": "हरतालिका तीज",
    "ganesh chaturthi": "गणेश चतुर्थी", "rishi panchami": "ऋषि पंचमी", "radha ashtami": "राधा अष्टमी", "anant chaturdashi": "अनंत चतुर्दशी",
    "pitru paksha": "पितृ पक्ष आरम्भ", "mahalaya amavasya": "सर्वपितृ अमावस्या", "navratri": "शारदीय नवरात्रि आरम्भ", "durga ashtami": "दुर्गा अष्टमी",
    "maha navami": "महानवमी", "dussehra": "दशहरा", "sharad purnima": "शरद पूर्णिमा", "karva chauth": "करवा चौथ", "ahoi ashtami": "अहोई अष्टमी",
    "dhanteras": "धनतेरस", "narak chaturdashi": "नरक चतुर्दशी", "diwali": "दीपावली", "kali puja": "काली पूजा", "govardhan puja": "गोवर्धन पूजा",
    "bhai dooj": "भाई दूज", "chhath": "छठ पूजा", "tulsi vivah": "तुलसी विवाह", "kartik purnima": "कार्तिक पूर्णिमा", "guru nanak jayanti": "गुरु नानक जयंती",
    "dev deepawali": "देव दीपावली", "kalabhairav jayanti": "काल भैरव जयंती", "vivah panchami": "विवाह पंचमी", "dattatreya jayanti": "दत्तात्रेय जयंती",
    "mauni amavasya": "मौनी अमावस्या", "vasant panchami": "वसंत पंचमी", "ratha saptami": "रथ सप्तमी", "magha purnima": "माघ पूर्णिमा",
    "maha shivaratri": "महाशिवरात्रि", "holika dahan": "होलिका दहन", "holi": "होली", "sheetala ashtami": "शीतला अष्टमी", "makar sankranti": "मकर संक्रांति",
    "pongal": "पोंगल", "lohri": "लोहड़ी", "vishwakarma puja": "विश्वकर्मा पूजा", "onam": "ओणम"}
_SANKRANTI = [("Mesha", "मेष"), ("Vrishabha", "वृषभ"), ("Mithuna", "मिथुन"), ("Karka", "कर्क"), ("Simha", "सिंह"), ("Kanya", "कन्या"),
              ("Tula", "तुला"), ("Vrischika", "वृश्चिक"), ("Dhanu", "धनु"), ("Makara", "मकर"), ("Kumbha", "कुम्भ"), ("Meena", "मीन")]
_EXTRA_ALIASES = {"naraka chaturdashi": "narak chaturdashi", "makara sankranti": "makar sankranti", "sankranti": "makar sankranti",
    "thai pongal": "pongal", "thiruvonam": "onam", "pradosham": "pradosh", "pradosh vrat": "pradosh", "sankashti": "sankashti chaturthi",
    "sakashti chaturthi": "sankashti chaturthi", "sankatahara chaturthi": "sankashti chaturthi", "vinayaki chaturthi": "vinayaka chaturthi",
    "masik shivratri": "masik shivaratri", "monthly shivaratri": "masik shivaratri", "durgashtami": "masik durgashtami",
    "masik kalashtami": "kalashtami", "kaalashtami": "kalashtami", "skanda shashti": "skanda sashti", "sashti": "skanda sashti",
    "shani amavasya jayanti": "shani jayanti", "basoda": "sheetala ashtami", "shitala ashtami": "sheetala ashtami", "ratha saptami jayanti": "ratha saptami",
    "vishwakarma jayanti": "vishwakarma puja", "padmini ekadashi": "padmini ekadashi", "parama ekadashi": "parama ekadashi",
    "मकर संक्रांति": "makar sankranti", "लोहड़ी": "lohri", "पोंगल": "pongal", "ओणम": "onam", "प्रदोष": "pradosh", "प्रदोष व्रत": "pradosh",
    "संकष्टी चतुर्थी": "sankashti chaturthi", "विनायक चतुर्थी": "vinayaka chaturthi", "मासिक शिवरात्रि": "masik shivaratri",
    "मौनी अमावस्या": "mauni amavasya", "शनि जयंती": "shani jayanti", "रथ सप्तमी": "ratha saptami", "शीतला अष्टमी": "sheetala ashtami",
    "विश्वकर्मा पूजा": "vishwakarma puja"}

_SKY_CACHE = {}

# ---- every entry of the earlier observance list is kept --------------------------------------------------------------------
# The earlier list came from the calculation library's table of names and rules. The names and their fields are kept; the dates are
# worked out here, because the library matched lunar rules against solar months and put many days a month away.
_ROW_FIELDS = ("Festival_name", "Tithi", "Nakshatra", "tamil_month", "tamil_day", "vaara", "adhik_maasa", "calendar_type", "icon_file",
               "Festival_en", "Festival_ta", "Festival_te", "Festival_ka", "Festival_hi", "Festival_ml")
_OLD_FESTIVAL = {   # earlier name -> rule in the festival table above
 "Akshaya Tritiyai/Akha Teej": "akshaya tritiya", "Anant Chaturdashi": "anant chaturdashi", "Bali Pratipada": "govardhan puja",
 "Govardhan Puja": "govardhan puja", "Bhai Dooj / Yama Dwitiya": "bhai dooj", "Bhairavashtami / Kaala Bhairava Ashtami": "kalabhairav jayanti",
 "Buddha Purnima": "buddha purnima", "Chhath Puja": "chhath", "Diwali (Deepavali)": "diwali", "Lakshmi Puja": "diwali", "Gita Jayanthi": None,
 "Gokulashtami/Krishna Jayanthi/Janmashtami": "janmashtami", "Guru/Vyasa/Ashada Purnima": "guru purnima", "Hanuman Jayanti": "hanuman jayanti",
 "Hartalika Teej": "hartalika teej", "Holi": "holi", "Kali Puja": "kali puja", "Kojagari Lakshmi Puja": "sharad purnima",
 "Sharad/Ashvina Purnima": "sharad purnima", "Maha Shivaratri": "maha shivaratri", "Magha Purnima": "magha purnima", "Nag Panchami": "nag panchami",
 "Narasimha Jayanti": "narasimha jayanti", "Navaratri Begins": "navratri", "Sharannavaratri": "navratri", "Parashurama Jayanti": "parashurama jayanti",
 "Raksha Bandhan": "raksha bandhan", "Rama Navami": "ram navami", "Ratha Saptami": "ratha saptami", "Saraswati Puja": "vasant panchami",
 "Vasant Panchami": "vasant panchami", "Shani Jayanthi": "shani jayanti", "Sheetala Ashtami": "sheetala ashtami", "Ugadi": "ugadi",
 "Vijayadashami/Ayutha Puja": "dussehra", "Vivaha Panchami": "vivah panchami", "Vinayaka Chaturthi": "ganesh chaturthi", "Onam": "onam",
 "Pongal": "pongal"}
del _OLD_FESTIVAL["Gita Jayanthi"]
_OLD_LUNAR = {      # earlier name -> [(amanta month, tithi, window)] where the table's own month number needs reading in a set way
 "Ganga Jayanthi/Sapthami": [(2, 7, "madhyahna")], "Sita Navami": [(2, 9, "madhyahna")], "Naradha Jayanthi": [(2, 16, "sunrise")],
 "Gangaur/Gauri Trithyai": [(1, 3, "sunrise")], "Yamuna Chhath/Yamuna Jayanthi": [(1, 6, "sunrise")], "Bheeshma Ashtami": [(11, 8, "madhyahna")],
 "Savirtri Vrata": [(3, 15, "madhyahna")], "Ranga Panchami": [(12, 20, "sunrise")], "Gayathri Jayanthi": [(5, 15, "sunrise3")],
 "Kedhaara gowri vratham start": [(6, 8, "sunrise")], "Kedhaara gowri vratham end": [(7, 30, "pradosha")],
 "Upakarma (rig/yajur)/Aavani avittam": [(5, 15, "sunrise")], "Chitra Pournami": [(1, 15, "sunrise")]}
_OLD_SOLAR = {      # (solar month 1 = Mesha, kind, value)
 "Aadi Perukku": (4, "day", 18), "Ayyappa Mandala Pooja": (8, "day", 1), "Karadaiyan Nonbu": (12, "day", 1), "Makara  ViLakku": (10, "day", 1),
 "Tamil New Year": (1, "day", 1), "Vishu": (1, "day", 1), "Maattu Pongal": (10, "day", 2),
 "Kaanum Pongal": (10, "day", 3), "Bogi Pandigai": (9, "last", 0), "Margazhi Bhajans/Thiruvempavai": (9, "all", 0),
 "Arudra Darshan": (9, "star", 6), "Attukkal Pongala": (11, "star", 11), "Maasi Magam": (11, "star", 10), "Panguni Utthiram": (12, "star", 12),
 "Thai Poosam": (10, "star", 8), "Thirssur Pooram": (1, "star", 11), "Sama Veda Upakarma": (5, "star", 13), "Ramanuja Jayanthi": (1, "star", 6),
 "Karthigai Deepam": (8, "star", 3), "Skanda Sashti (annual)": (7, "tithi", 6), "Vaikunta Ekadasi": (9, "tithi", 11)}
# names whose dates are compared with published calendars in test_claims.py
_COMPARED = set("""akshaya anant govardhan bali bhai chhath diwali janmashtami guru hanuman hartalika holi kali sharad kojagari maha navaratri nag
 narasimha sharannavaratri parashurama raksha rama ratha saraswati vasant shani sheetala ugadi vijayadashami vivaha vinayaka onam pongal""".split())

def _old_rows():
    from jhora import const
    import csv
    with open(const._FESTIVAL_FILE, encoding="utf-8-sig") as fh:
        return [dict(r) for r in csv.DictReader(fh)]

def _solar_days(sky):
    """[(day record, solar month 1..12, day of month)]: a month begins on the day the Sun is in the new sign by sunset"""
    if "solar" not in sky._cache:
        out = []; prev = None; n = 0
        for x in sky.days:
            m = int(_lon(x.ss, swe.SUN, True) // 30) + 1
            n = n + 1 if m == prev else 1
            out.append((x, m, n)); prev = m
        sky._cache["solar"] = out
    return sky._cache["solar"]

def _sankranti_date(sky, sign):
    """local calendar date of the Sun's entry; for Makara the festival rule (after sunset, the next day)"""
    if sign == 9:
        l = _sky_dates(sky, "makar sankranti")
        return _dt.date.fromisoformat(l[0]["date"]) if l else None
    j = sky.sankranti(sign)
    if j is None: return None
    x = sky.civil_day(j)
    return _dt.date(*swe.revjul(j + x.off / 24.0)[:3]) if x else None

def _lunar_day(sky, month, tithi, window, leap=False):
    got = []
    for i, (s, e, t) in enumerate(sky.spans):
        if t == tithi and sky.months[i] == (month, leap):
            x = sky.choose(s, e, window, "max" if window in ("aparahna", "pradosha") else "first")[0]
            if x is not None and x.date.year == sky.year: got.append(x.date)
    return got

def _old_dates(sky, name, rows):
    """(dates, festival rule key or None, compared) for one earlier name in sky.year"""
    y = sky.year
    iso = lambda l: [_dt.date.fromisoformat(d["date"]) for d in l]
    first = rows[0]; ctype = first["calendar_type"]
    month = int(first["tamil_month"] or 0); tithi = int(first["Tithi"] or 0)
    if name in _OLD_FESTIVAL:
        key = _OLD_FESTIVAL[name]
        return iso(_sky_dates(sky, key)), key, name.split()[0].split("/")[0].lower() in _COMPARED
    if "Sankranthi" in name:
        d = _sankranti_date(sky, month - 1)
        return ([d] if d else []), None, True
    if "Sankashti" in name:
        am = (month - 2) % 12 + 1
        return iso([d for d in _sky_dates(sky, "sankashti chaturthi") if d["masa"] == am and not d["adhika_masa"]]), None, True
    if "Ekadashi" in name and "Vaikunta" not in name:
        if name.startswith(("Padmini", "Parama")):
            t = 11 if name.startswith("Padmini") else 26
            return iso([d for d in _sky_dates(sky, "ekadashi") if d["adhika_masa"] and d["tithi"] == t and d["tradition"] == "Smarta"]), None, True
        am = month if tithi <= 15 else (month - 2) % 12 + 1
        l = [d for d in _sky_dates(sky, "ekadashi") if d["masa"] == am and d["tithi"] == tithi and not d["adhika_masa"]]
        if name.startswith("Guruvayur"):
            by = {}
            for d in l: by[d["date"][:7]] = d
            return iso(list(by.values())), None, False
        return iso([d for d in l if d["tradition"] == "Smarta"]), None, True
    if name == "Gita Jayanthi":
        return iso([d for d in _sky_dates(sky, "ekadashi") if d["masa"] == 9 and d["tithi"] == 11 and d["tradition"] == "Smarta" and not d["adhika_masa"]]), None, True
    rec = {"Pradosham": "pradosh", "Durga Ashtami": "masik durgashtami", "Kaalashtami": "kalashtami"}.get(name)
    if rec:
        return iso(_sky_dates(sky, rec)), None, True
    out = []
    if name == "Skanda Sashti":
        return iso(_sky_dates(sky, "skanda sashti")), None, True
    if name == "Third Crescent":
        for i, (s, e, t) in enumerate(sky.spans):
            if t == 3:
                x = sky.choose(s, e, "sunset", "first")[0]
                if x is not None and x.date.year == y: out.append(x.date)
        return out, None, False
    if name == "Varalakshmi Vratam":
        for d in _lunar_day(sky, 5, 15, "sunrise"):
            back = (d.weekday() - 4) % 7
            out.append(d - _dt.timedelta(days=back))
        return out, None, True
    if name.startswith("Mahalaya") and "Amavasya" not in name:
        return _lunar_day(sky, 6, tithi, "aparahna"), None, True
    if name.startswith("Mahalaya"):
        return _lunar_day(sky, 6, 30, "aparahna"), None, True
    if name in _OLD_SOLAR:
        m, kind, v = _OLD_SOLAR[name]
        days = [(d, n) for d, mm, n in _solar_days(sky) if mm == m]
        if kind == "all": out = [d.date for d, n in days]
        elif kind == "day": out = [d.date for d, n in days if n == v]
        elif kind == "last":
            out = [a.date for (a, ma, _), (b, mb, _) in zip(_solar_days(sky), _solar_days(sky)[1:]) if ma == m and mb != m]
        else:
            size = 360.0 / 27 if kind == "star" else None
            runs = {}
            for d, n in days: runs.setdefault(d.date - _dt.timedelta(days=n - 1), []).append(d)
            for run in runs.values():
                if kind == "star":
                    hit = [d for d in run if int(_lon(d.sr, swe.MOON, True) // size) + 1 == v] or \
                          [d for d in run if int(_lon((d.sr + d.nsr) / 2, swe.MOON, True) // size) + 1 == v]
                else:
                    hit = [d for d in run if int(_elong(d.sr) // 12) + 1 == v] or [d for d in run if int(_elong((d.sr + d.nsr) / 2) // 12) + 1 == v]
                if hit: out.append(hit[0].date)
        return [d for d in out if d.year == y], None, False
    if name in _OLD_LUNAR:
        for m, t, w in _OLD_LUNAR[name]: out += _lunar_day(sky, m, t, w)
        return out, None, name.split("/")[0] in ("Ganga Jayanthi", "Sita Navami", "Naradha Jayanthi", "Gangaur", "Yamuna Chhath", "Bheeshma Ashtami",
                                                 "Savirtri Vrata", "Gayathri Jayanthi")
    for r in rows:                       # remaining lunar entries, read as amanta month and tithi
        m = int(r["tamil_month"] or 0); t = int(r["Tithi"] or 0)
        if r["calendar_type"] == "2" and t > 15: m = (m - 2) % 12 + 1
        if m and t:
            out += _lunar_day(sky, m, t, "aparahna" if "Sratha" in name else "sunrise")
    return sorted(set(out)), None, False
def _two_day(entries):
    """say so when one observance stands on two neighbouring days"""
    days = [_dt.date.fromisoformat(e["date"]) for e in entries]
    for i, e in enumerate(entries):
        if (i and (days[i] - days[i - 1]).days == 1) or (i + 1 < len(days) and (days[i + 1] - days[i]).days == 1):
            e["two_day_note"] = "The tithi covers two consecutive days here; panchangs and traditions differ on which day to observe."

def _parse(res):
    try:
        return json.JSONDecoder().raw_decode(res.lstrip())[0]
    except Exception:
        return None

def _replace(S, name, make):
    """swap the function behind a registered tool (name, description and schema stay as registered)"""
    tool = S.mcp._tool_manager.get_tool(name)
    old = tool.fn
    new = functools.wraps(old)(make(old))
    tool.fn = new
    setattr(S, name, new)

def _post(S, name, fn):
    """add to or correct the JSON a tool returns; if the extra step fails the original answer is returned"""
    def make(old):
        sig = inspect.signature(old)
        def new(*a, **kw):
            res = old(*a, **kw)
            obj = _parse(res) if isinstance(res, str) else None
            if not isinstance(obj, dict) or "error" in obj:
                return res
            try:
                b = sig.bind(*a, **kw); b.apply_defaults()
                out = fn(obj, dict(b.arguments))
                return json.dumps(out if out is not None else obj, indent=2, default=str)
            except Exception:
                S.log.error("claims post step failed for %s", name, exc_info=True)
                return res
        return new
    _replace(S, name, make)


class _Namespace:
    """attribute access to a module's globals dictionary"""
    def __init__(self, g): object.__setattr__(self, "_g", g)
    def __getattr__(self, k):
        try: return self._g[k]
        except KeyError: raise AttributeError(k)
    def __setattr__(self, k, v): self._g[k] = v

def install(S):
    if isinstance(S, dict):
        S = _Namespace(S)
    if getattr(S, "_kj_claims_installed", False):
        return
    S._kj_claims_installed = True

    def coords(a, when=True):
        """(lat, lon, tz offset) or an error string, using the server's own place resolver with the date in scope"""
        year, month, day = a.get("year"), a.get("month"), a.get("day")
        hour, minute = a.get("hour", 12), a.get("minute", 0)
        return S._kj_resolve_coords(a.get("place", ""), a.get("latitude", 0.0), a.get("longitude", 0.0), a.get("timezone_offset", 0.0))

    def chart(a):
        drik = S._imports()[0]
        drik.set_ayanamsa_mode(a.get("ayanamsa", "LAHIRI"))
        rc = coords(a)
        place = drik.Place("birth", rc[0], rc[1], rc[2])
        jd = S._jd_from_dob(a["year"], a["month"], a["day"], a["hour"], a["minute"], rc[2])
        from jhora import const
        pp = drik.dhasavarga(jd, place, divisional_chart_factor=1)[:9]
        asc = drik.ascendant(jd, place)
        return drik, place, jd, [[const._ascendant_symbol, (asc[0], float(asc[1]) % 30)]] + list(pp)

    # the divisional chart description speaks of a list of chart names while the schema takes text: accept both
    manager = S.mcp._tool_manager
    previous_call = manager.call_tool
    async def call_tool(name, arguments, *a, **kw):
        if isinstance(arguments, dict) and isinstance(arguments.get("charts_requested"), list):
            arguments = dict(arguments, charts_requested=",".join(str(x) for x in arguments["charts_requested"]))
        return await previous_call(name, arguments, *a, **kw)
    manager.call_tool = call_tool

    SG = S.SIGN_NAMES
    NK = S.NAKSHATRA_NAMES
    PN = S.PLANET_NAMES

    # ---- 1. time zone before standard time: local mean time of the birth place itself, not of the zone's reference city -----
    old_tz = S._kj_tz_from_latlng
    def _lmt_offset(lat, lng, when, tzname):
        from zoneinfo import ZoneInfo
        if not tzname:
            from kj_tzone import zone_at
            tzname = zone_at(lat, lng)
        y, mo, d, h, mi = when
        return tzname, _dt.datetime(y, mo, d, h, mi, tzinfo=ZoneInfo(tzname)).tzname()
    def tz_from(lat, lng, when=None, tzname=None):
        if when:
            try:
                if _lmt_offset(lat, lng, when, tzname)[1] == "LMT":
                    return round(lng / 15.0, 4)
            except Exception:
                pass
        return old_tz(lat, lng, when, tzname)
    S._kj_tz_from_latlng = tz_from

    def tz_post(o, a):
        lat, lng = a["latitude"], a["longitude"]
        when = (a["year"], a["month"], a["day"], a["hour"], a["minute"])
        zone, abbr = _lmt_offset(lat, lng, when, None)
        if abbr == "LMT":
            off = round(lng / 15.0, 4)
            o["zone_reference_city_offset_hours"] = o["offset_hours"]
            o["offset_hours"] = off
            m = int(round(abs(off) * 60)); sign = "+" if off >= 0 else "-"
            o["offset_string"] = "%s%02d:%02d" % (sign, m // 60, m % 60)
            o["datetime_local"] = "%04d-%02d-%02dT%02d:%02d:00%s" % (a["year"], a["month"], a["day"], a["hour"], a["minute"], o["offset_string"])
            o["caution"] = ("This date is before standard time was adopted here, so the offset is the local mean time of the birth place "
                            "(longitude divided by 15). Some towns kept a neighbouring city's time; confirm it from the birth record.")
        elif zone in ("Asia/Kolkata", "Asia/Calcutta") and a["year"] < 1906:
            o["local_mean_time_offset_hours"] = round(lng / 15.0, 4)
            o["caution"] = ("Before 1906 India had no single legal time. The offset given is the railway or presidency time on record; many towns "
                            "kept their own local mean time, given here as local_mean_time_offset_hours. Confirm which clock the birth time was read from.")
        elif zone in ("Asia/Kolkata", "Asia/Calcutta") and a["year"] < 1956:
            o["caution"] = ("Before 1956 some Indian cities, notably Mumbai and Kolkata, also kept their own city time in daily use. "
                            "Confirm which clock the birth time was read from.")
        return o
    _post(S, "lookup_timezone", tz_post)

    # ---- 2. sahams: all 36, degree test for the classical add-30 rule ------------------------------------------------------
    _post(S, "get_sahams_sensitive_points", lambda o, a: _sahams(S, chart, o, a))

    # ---- 2b. Ghatak table, Avakahada Vasya and Paya, sphuta labels ------------------------------------------------------
    def ghatak_post(o, a):
        wd, grp, month, star = _GHATAK[o["janma_rasi"]]
        t = _TITHI_GROUPS[grp]
        o["ghatak"] = {"tithi": "%s tithis (%d, %d and %d of either fortnight)" % ((grp,) + t), "tithi_number": t[0], "tithi_group": grp,
                       "tithi_numbers": list(t), "vara": wd, "nakshatra": star, "month": month}
        o["source"] = "Fixed classical Ghatak table by Moon sign, as printed in published almanac references. Some books vary single entries."
        return o
    _post(S, "get_ghatak_chakra_inauspicious_factors", ghatak_post)
    def traits_post(o, a):
        drik, place, jd, pp = chart(a)
        moon = pp[2][1][0] * 30 + pp[2][1][1]
        sign = int(moon // 30); deg = moon % 30
        if sign == 8: k = 1 if deg < 15 else 0
        elif sign == 9: k = 0 if deg < 15 else 2
        else: k = _vashya_class(sign * 9)
        house = (sign - pp[0][1][0]) % 12 + 1
        metal = {1: "Gold", 6: "Gold", 11: "Gold", 2: "Silver", 5: "Silver", 9: "Silver", 3: "Copper", 7: "Copper", 10: "Copper",
                 4: "Iron", 8: "Iron", 12: "Iron"}[house]
        star = int(moon * 27 / 360)
        by_star = "Gold" if star in (26, 0, 1) else "Iron" if star in (2, 3, 4) else "Silver" if 5 <= star <= 16 else "Copper"
        o["avakahada"]["vasya"] = _VASYA_WORD[k]
        o["avakahada"]["paya"] = metal
        o["avakahada"]["paya_rule"] = "By the Moon's house from the Lagna (house %d). The nakshatra-based paya, used in some regions, is given separately." % house
        o["avakahada"]["paya_by_nakshatra"] = by_star
        return o
    _post(S, "get_birth_panchanga_and_compatibility_traits", traits_post)
    # the printed Kalathra definition did not match the test actually applied (all five, counted from the seventh house)
    S._KJ_DOSHA_DEFS["Kalathra Dosha"] = ("All five of the Sun, Mars, Saturn, Rahu and Ketu fall in the 1st, 2nd, 4th, 7th, 8th or 12th house "
                                          "counted from the seventh house of the chart. Books state this rule in different ways.")
    def sphuta_post(o, a):
        new = {"Tri-Sphuta": "Tri-Sphuta (Lagna + Moon + Gulika)", "Chatur-Sphuta": "Chatur-Sphuta (Tri-Sphuta + Sun)",
               "Pancha-Sphuta": "Pancha-Sphuta (Chatur-Sphuta + Rahu)", "Yoga Sphuta": "Yoga Sphuta (Sun + Moon)"}
        for key, val in o["sphutas"].items():      # the earlier labels stay; the formula actually used is stated beside them
            f_ = next((v for k, v in new.items() if key.startswith(k + " ")), None)
            if f_ and isinstance(val, dict): val["formula"] = f_
        return o
    _post(S, "get_sphuta_composite_points", sphuta_post)

    # ---- 3. arudhas ------------------------------------------------------------------------------------------------------
    def arudha_post(o, a):
        drik, place, jd, pp = chart(a)
        from jhora.horoscope.chart import arudhas
        ga = arudhas.graha_arudhas_from_planet_positions(pp)      # first entry is the Lagna's, then Sun .. Ketu
        lag = pp[0][1][0]
        o["graha_arudhas"] = {PN[p]: {"sign": SG[ga[p + 1]], "house_from_lagna": (ga[p + 1] - lag) % 12 + 1} for p in range(9)}
        for k, v in o.get("bhava_arudhas", {}).items():
            first = SG.index(v["sign"]) * 30.0
            v["nakshatra"] = ", ".join(NK[i] for i in sorted({int((first + d) * 27 / 360) for d in (0.0, 7.5, 15.0, 22.5, 29.99)}))
            if k.startswith("A7"):
                v["label_note"] = "A7 is the Dara pada (image of partnership). The Upapada Lagna is the pada of the twelfth house, listed as A12."
            if k.startswith("A12"):
                v["label_note"] = "This is also the Upapada Lagna (UL), read for marriage."
        o["bhava_arudha_note"] = "Each arudha pada is a whole sign, so the nakshatra field lists the nakshatras that fall in that sign."
        o["key_arudhas"] = {"AL (A1)": "Public image, what society sees", "A7/UL": "A7 is the image of partnership; the Upapada Lagna itself is A12",
                            "A10": "Career reputation, how you are seen at work", "A11": "Social network and gains image", "A12 (UL)": "Upapada Lagna, read for marriage"}
        return o
    _post(S, "get_arudha_image_points", arudha_post)

    # ---- 4. ashtakavarga: lagna prastara and the sodhya pindas -----------------------------------------------------------
    def av_post(o, a):
        drik, place, jd, pp = chart(a)
        signs = [pp[i + 1][1][0] for i in range(7)]
        occupied = {x[1][0] for x in pp}                          # any planet, node or the Lagna
        lag = pp[0][1][0]
        who = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Lagna"]
        from jhora import const
        pr = {}
        for c, contributor in enumerate(who):
            start = signs[c] if c < 7 else lag
            places = const.ashtaka_varga_dict["7"][c]
            pr[contributor] = " ".join(SG[s][:3] for s in sorted(((start + h - 1) % 12 for h in places), key=lambda s: (s - lag) % 12))
        if isinstance(o.get("prastara"), dict) and "error" not in o["prastara"]:
            o["prastara"]["Lagna"] = pr
        bav = [[o["planet_bav"][n][SG[s]] for s in range(12)] for n in who[:7]]
        pin, red = _sodhya(bav, occupied, signs)
        o["sodhya_pindas"] = {who[p]: {"rasi_pinda": pin[p][0], "graha_pinda": pin[p][1], "sodhya_pinda": pin[p][0] + pin[p][1]} for p in range(7)}
        o["reduced_bav_after_both_sodhanas"] = {who[p]: {SG[s]: red[p][s] for s in range(12)} for p in range(7)}
        o["sodhya_pinda_rule"] = ("Trikona reduction, then Ekadhipatya reduction, then sign multipliers (7,10,8,4,10,5,7,8,9,5,11,12) and planet "
                                  "multipliers (Sun 5, Moon 5, Mars 8, Mercury 5, Jupiter 10, Venus 7, Saturn 5). Books differ on details of the reductions.")
        o["table_source"] = "Benefic places as in Brihat Parashara Hora Shastra chapter 66. Brihat Jataka gives the Moon's and Venus's tables slightly differently."
        return o
    _post(S, "get_ashtakavarga", av_post)

    # ---- 5. matching -----------------------------------------------------------------------------------------------------
    from jhora.horoscope.match import compatibility as compat
    compat.YoniArray[0][10] = compat.YoniArray[10][0] = 3        # Horse and Deer: 3 in the published tables consulted
    def vashya(self, use_astroyogi_method=False):
        g = lambda n, p: _vashya_class((n - 1) * 4 + p - 1)
        return (_VASHYA[g(self.girl_nakshatra_number, self.girl_paadham_number)][g(self.boy_nakshatra_number, self.boy_paadham_number)],
                compat.vasiya_max_score)
    compat.Ashtakoota.vasiya_porutham = vashya
    def match_post(o, a):
        if all(a.get("partner%d_year" % i) and a.get("partner%d_place" % i) for i in (1, 2)):
            mg = {}
            for i in (1, 2):
                args = {k: a["partner%d_%s" % (i, k)] for k in ("year", "month", "day", "hour", "minute", "place")}
                d = _parse(S.get_doshas(ayanamsa=a.get("ayanamsa", "LAHIRI"), **args))
                md = (d or {}).get("manglik_detail")
                if md:
                    mg["partner%d" % i] = {"mars_house_from_lagna": md.get("mars_house_from_lagna"), "mars_house_from_moon": md.get("mars_house_from_moon"),
                        "present_counted_from_lagna": d["doshas"]["Manglik Dosha"]["present"], "present_counted_from_moon": md.get("present_counted_from_moon")}
            if mg:
                o["manglik_check"] = dict(mg, rule="Mars in house 1, 2, 4, 7, 8 or 12. Traditions differ on the houses counted and on cancellations. It is not part of the 36 points.")
        else:
            o["manglik_check_note"] = "The Manglik check needs both partners' birth date, time and place, because it depends on where Mars is."
        return o
    _post(S, "get_kundali_matching", match_post)

    # ---- 6. festivals and vratas -------------------------------------------------------------------------------------------
    def location(place, latitude, longitude, timezone_offset):
        """(lat, lon, key, offset_of(date)) or an error JSON string"""
        rc = S._kj_resolve_coords(place, latitude, longitude, timezone_offset)
        if isinstance(rc, str): return rc
        lat, lon, off = rc
        given_coords = float(latitude or 0) != 0 or float(longitude or 0) != 0
        zone = None
        if given_coords and float(timezone_offset or 0) != 0:
            return lat, lon, ("fixed", off), lambda d, _o=off: _o
        if not given_coords and S._kj_geo is not None:
            zone = (S._kj_geo.resolve_place(str(place)) or {}).get("tz")
        def offset_of(d, _z=[zone]):
            v = S._kj_tz_from_latlng(lat, lon, (d.year, d.month, d.day, 12, 0), _z[0])
            return off if v is None else v
        return lat, lon, ("zone", zone or ""), offset_of
    def sky_for(loc, year):
        k = (round(loc[0], 4), round(loc[1], 4), loc[2], year)
        s = _SKY_CACHE.get(k)
        if s is None:
            if len(_SKY_CACHE) >= 24: _SKY_CACHE.pop(next(iter(_SKY_CACHE)))
            s = _SKY_CACHE[k] = _Sky(loc[0], loc[1], loc[3], year)
        return s

    rules = S._KJ_FESTIVAL_RULES
    supported = sorted(set(rules) | set(_F) | set(_SOLAR) | set(_RECURRING) | {"padmini ekadashi", "parama ekadashi"})

    def resolve_key(festival):
        raw = re.sub(r"\s+", " ", (festival or "").strip().lower())
        if raw in _EXTRA_ALIASES: return _EXTRA_ALIASES[raw]
        spaced = re.sub(r"\s+", " ", re.sub(r"[-_/\u2010-\u2015]+", " ", raw)).strip()   # hyphen, underscore, slash and dash read as a space
        if spaced != raw:
            if spaced in _EXTRA_ALIASES: return _EXTRA_ALIASES[spaced]
            raw = spaced
        key = S._KJ_FESTIVAL_ALIASES_HI.get(raw) or re.sub(r"[^a-z ]", "", raw).strip()
        key = re.sub(r"\s+", " ", key)
        key = _EXTRA_ALIASES.get(key, S._KJ_FESTIVAL_ALIASES.get(key, key))
        if not key: return ""
        if key in supported: return key
        base = re.sub(r"( dates| days|s)$", "", re.sub(r"^all ", "", key))
        if base in _RECURRING: return base
        if key == "putrada ekadashi": return key
        near = [k for k in supported if k in key]
        if near: return max(near, key=len)
        near = [k for k in supported if key in k]
        return near[0] if len(near) == 1 else None

    def dates_for(sky, key):
        if key in ("padmini ekadashi", "parama ekadashi"):
            t = 11 if key.startswith("padmini") else 26
            return [d for d in _sky_dates(sky, "ekadashi") if d["adhika_masa"] and d["tithi"] == t and d["tradition"] == "Smarta"]
        if key in _F or key in _SOLAR or key in _RECURRING:
            return _sky_dates(sky, key)
        m, t = rules[key][0], rules[key][1]
        if t in (11, 26):
            return [d for d in _sky_dates(sky, "ekadashi") if d["masa"] == m and d["tithi"] == t and not d["adhika_masa"]]
        raise KeyError(key)

    def make_find(old):
        def find_festival_dates(festival="", year=0, place="", latitude=0.0, longitude=0.0, timezone_offset=0.0):
            try:
                today = _dt.datetime.now().date()
                if year and not (1900 <= year <= 2100):
                    return json.dumps({"error": "Festival dates are computed for the years 1900 to 2100."})
                year = year or today.year
                key = resolve_key(festival)
                if key == "":
                    return json.dumps({"error": "Name a festival or vrat, for example Diwali, Holi, Ekadashi or Kartik Purnima."})
                if key == "putrada ekadashi":
                    return json.dumps({"error": "Two Ekadashis are called Putrada. Ask for Shravana Putrada Ekadashi or Pausha Putrada Ekadashi."})
                if key is None:
                    return json.dumps({"error": "No computed rule for '%s'. Supported: %s" % (festival, ", ".join(supported))})
                loc = location(place or ("" if (latitude or longitude) else "Delhi, India"), latitude, longitude, timezone_offset)
                if isinstance(loc, str): return loc
                sky = sky_for(loc, year)
                found = dates_for(sky, key)
                _two_day(found)
                out = []
                for e in found:
                    d = _dt.date.fromisoformat(e["date"])
                    e = dict(e)
                    if "masa" in e:
                        n = e["masa"]; e["masa"] = _MASA[n - 1]
                        if e["tithi"] in (11, 26) and (key == "ekadashi" or "ekadashi" in key or key == "gita jayanti"):
                            nm = ("Padmini" if e["tithi"] == 11 else "Parama") if e["adhika_masa"] else _EKADASHI[(n, e["tithi"])]
                            e["name"] = nm + " Ekadashi"
                        if e["paksha"] == "Krishna":
                            e["masa_purnimanta"] = _MASA[n % 12]
                    e["status"] = "past" if d < today else ("today" if d == today else "upcoming")
                    if key == "holi":
                        e["derived"] = "the day after Holika Dahan"
                    if key in ("holi", "holika dahan"):
                        x = sky.byd.get(d - _dt.timedelta(days=1) if key == "holi" else d)
                        if x is not None:
                            k_ = int(_elong(x.ss + (x.nsr - x.ss) * 0.04) // 6) + 1
                            fixed = {1: "Kimstughna", 58: "Shakuni", 59: "Chatushpada", 60: "Naga"}
                            e["karana_at_pradosha"] = fixed.get(k_) or ("Bava", "Balava", "Kaulava", "Taitila", "Gara", "Vanija", "Vishti")[(k_ - 2) % 7]
                            if e["karana_at_pradosha"] == "Vishti":
                                e["bhadra_note"] = ("Bhadra (Vishti karana) runs in the evening of Holika Dahan; classically the fire is lit "
                                                    "only after Bhadra ends that night.")
                    if key == "janmashtami":
                        e["tradition_note"] = ("Chosen by Ashtami together with Rohini nakshatra, else Ashtami at midnight. Smarta and Vaishnava "
                                               "calendars can differ by a day.")
                    out.append(e)
                if key in rules: desc = rules[key][2]
                elif key in _NEW_RULE_TEXT: desc = _NEW_RULE_TEXT[key]
                elif key in _RECURRING: desc = "all %s days in %d" % (_REC_NAMES.get(key, (key.title(),))[0], year)
                else: desc = key.title()
                upcoming = [e for e in out if e["status"] != "past"]
                if out and not upcoming: note = "All dates for %d have passed." % year
                elif not out: note = "This observance does not occur in %d (its lunar month may fall outside this calendar year)." % year
                else: note = "Dates are computed for the given place from sunrise, sunset, moonrise, tithi and lunar month. Regional and sectarian calendars can differ by a day."
                return json.dumps({"festival": festival, "year": year, "rule": desc,
                    "computed_from": "tithi and lunar month at the classical time of day for this observance, at the given place",
                    "today": today.isoformat(), "dates": out, "next_occurrence": upcoming[0] if upcoming else None, "note": note}, indent=2)
            except ValueError as ex:
                if str(ex) == "nosun": return json.dumps({"error": S._KJ_NO_SUN})
                S.log.error("festival dates error", exc_info=True)
                return json.dumps({"error": "Could not compute the festival date for these inputs."})
            except Exception:
                S.log.error("festival dates error", exc_info=True)
                return json.dumps({"error": "Could not compute the festival date for these inputs."})
        return find_festival_dates
    _replace(S, "find_festival_dates", make_find)

    def calendar(loc, first, last):
        """{date: [item]} of every vrata, festival and sankranti between two dates"""
        out = {}
        def put(date, en, hi, extra):
            d = _dt.date.fromisoformat(date)
            if not first <= d <= last: return
            item = {"Festival_name": en, "Festival_en": en, "Festival_hi": hi, "weekday": d.strftime("%A")}
            item.update(extra)
            lst = out.setdefault(date, [])
            if all(x["Festival_en"] != en for x in lst): lst.append(item)
        for year in range(first.year, last.year + 1):
            sky = sky_for(loc, year)
            for key in sorted(set(_F) | set(_SOLAR)):
                found = _sky_dates(sky, key)
                _two_day(found)
                for e in found:
                    rule = rules[key][2] if key in rules else _NEW_RULE_TEXT.get(key, "")
                    put(e["date"], key.title(), _HI.get(key, key.title()), {k: v for k, v in (("kind", "festival"), ("Tithi", str(e.get("tithi", ""))),
                        ("rule", rule), ("reckoned_at", e.get("reckoned_at")), ("two_day_note", e.get("two_day_note"))) if v})
            for key in _RECURRING:
                for e in _sky_dates(sky, key):
                    m = e["masa"]; extra = {"kind": "vrata", "Tithi": str(e["tithi"]), "paksha": e["paksha"], "masa": _MASA[m - 1]}
                    if key == "ekadashi":
                        nm = ("Padmini" if e["tithi"] == 11 else "Parama") if e["adhika_masa"] else _EKADASHI[(m, e["tithi"])]
                        v = e["tradition"] == "Vaishnava"
                        extra["tradition"] = e["tradition"]
                        put(e["date"], nm + " Ekadashi" + (" (Vaishnava)" if v else ""), _EKADASHI_HI[nm] + " एकादशी" + (" (वैष्णव)" if v else ""), extra)
                    else:
                        put(e["date"], _REC_NAMES[key][0], _REC_NAMES[key][1], extra)
            for sign, (en, hi) in enumerate(_SANKRANTI):
                j = sky.sankranti(sign)
                if j is None: continue
                x = sky.civil_day(j)
                if x is None: continue
                yy, mm, dd, hh = swe.revjul(j + x.off / 24.0)
                put(_sankranti_date(sky, sign).isoformat(), en + " Sankranti", hi + " संक्रांति",
                    {"kind": "sankranti", "moment": "%02d:%02d local" % (int(hh), int((hh % 1) * 60))})
            by_name = {}
            for r in _old_rows():
                by_name.setdefault(r["Festival_en"], []).append(r)
            annual_sashti = [dict(r, Festival_en="Skanda Sashti (annual)") for r in by_name.get("Skanda Sashti", [])]
            by_name["Skanda Sashti (annual)"] = annual_sashti
            for name, rows in by_name.items():
                if not rows: continue
                dates, key, compared = _old_dates(sky, name, rows)
                row = {k: rows[0].get(k, "") for k in _ROW_FIELDS}
                shown = rows[0]["Festival_en"] if name != "Skanda Sashti (annual)" else name
                row["Festival_en"] = shown
                mine = _HI and (key.title() if key else None)
                for d in dates:
                    if not first <= d <= last: continue
                    lst = out.setdefault(d.isoformat(), [])
                    item = next((x for x in lst if x["Festival_en"] == shown), None)
                    if item is None and mine:
                        item = next((x for x in lst if x["Festival_en"] == mine), None)
                    if item is None:
                        stem = shown.split("/")[0].split(" ")[0]
                        item = next((x for x in lst if "Festival_ta" not in x and x.get("kind") in ("vrata", "sankranti") and
                                     (("Sankashti" in shown and x["Festival_en"] == "Sankashti Chaturthi") or
                                      ("Ekadashi" in shown and x["Festival_en"].endswith("Ekadashi") and x["Festival_en"].startswith(stem[:4])) or
                                      ("Sankranthi" in shown and x.get("kind") == "sankranti") or
                                      (shown == "Pradosham" and x["Festival_en"] == "Pradosh Vrat") or
                                      (shown == "Durga Ashtami" and x["Festival_en"] == "Masik Durgashtami") or
                                      (shown == "Kaalashtami" and x["Festival_en"] == "Kalashtami") or
                                      (shown == "Skanda Sashti" and x["Festival_en"] == "Skanda Sashti"))), None)
                    if item is None:
                        item = {"weekday": d.strftime("%A"), "kind": "festival" if key else "observance"}
                        lst.append(item)
                    elif item["Festival_en"] != shown:
                        item["also_known_as"] = item["Festival_en"]
                    hindi = item.get("Festival_hi") or row.get("Festival_hi")
                    item.update(row)
                    if not item.get("Festival_hi"): item["Festival_hi"] = hindi
                    item["cross_checked"] = bool(compared)
                    if name == "Gayathri Jayanthi":
                        item["tradition_note"] = "Given on Shravana Purnima; many calendars also keep it on Jyeshtha Shukla Ekadashi."
        for lst in out.values():
            for x in lst:
                for k in _ROW_FIELDS: x.setdefault(k, "")
                x.setdefault("cross_checked", x["Festival_en"].lower() in ("amavasya", "purnima", "vinayaka chaturthi", "masik shivaratri",
                                                                        "sankashti chaturthi"))
                if not x["cross_checked"]:
                    x["cross_check_note"] = "Not cross-checked against a published calendar."
        return dict(sorted(out.items()))

    note = ("Vrata days are the days traditionally observed with fasting and spiritual practice. Dates are computed for this place; "
            "regional and sectarian calendars can differ by a day.")

    def make_day(old):
        def get_observances_for_date(year, month, day, place="", latitude=0.0, longitude=0.0, timezone_offset=0.0):
            try:
                d = _dt.date(year, month, day)
                loc = location(place, latitude, longitude, timezone_offset)
                if isinstance(loc, str): return loc
                m0 = d.replace(day=1); m1 = (m0 + _dt.timedelta(days=32)).replace(day=1) - _dt.timedelta(days=1)
                cal = calendar(loc, m0, m1)
                pick = lambda word: ", ".join("%s %s" % (k, x["Festival_en"]) for k, v in cal.items() for x in v if word in x["Festival_en"]) or "None"
                return json.dumps({"date": d.isoformat(), "festivals_today": cal.get(d.isoformat()) or "None found",
                                   "ekaadashi_dates": pick("Ekadashi"), "amavasya_dates": pick("Amavasya"), "note": note}, indent=2, ensure_ascii=False)
            except ValueError as ex:
                return json.dumps({"error": S._KJ_NO_SUN if str(ex) == "nosun" else "Check the date: it does not exist."})
            except Exception:
                S.log.error("observances error", exc_info=True)
                return json.dumps({"error": S._KJ_GENERIC_ERR})
        return get_observances_for_date
    _replace(S, "get_observances_for_date", make_day)

    def make_range(old):
        def get_observances_for_date_range(start_year, start_month, start_day, end_year, end_month, end_day,
                                           place="", latitude=0.0, longitude=0.0, timezone_offset=0.0, festival_name_contains=""):
            try:
                try:
                    d0 = _dt.date(start_year, start_month, start_day); d1 = _dt.date(end_year, end_month, end_day)
                except ValueError:
                    return json.dumps({"error": "Check the dates: one of them does not exist."})
                span = (d1 - d0).days
                if span < 0: return json.dumps({"error": "end date is before start date"})
                if span > 400: return json.dumps({"error": "range too large (%d days): the most per call is 400 days, so split it into smaller ranges" % span})
                loc = location(place, latitude, longitude, timezone_offset)
                if isinstance(loc, str): return loc
                cal = calendar(loc, d0, d1)
                needle = re.sub(r"\s+", " ", re.sub(r"[-_/\u2010-\u2015]+", " ", (festival_name_contains or "").strip().lower())).strip()
                if needle:
                    needle = _EXTRA_ALIASES.get(needle, S._KJ_FESTIVAL_ALIASES.get(needle, needle))
                    cal = {k: [x for x in v if needle in x["Festival_en"].lower() or needle in x.get("also_known_as", "").lower() or needle in x["Festival_hi"]]
                           for k, v in cal.items()}
                    cal = {k: v for k, v in cal.items() if v}
                res = {"range": "%s to %s" % (d0.isoformat(), d1.isoformat()), "place": place or "%s,%s" % (loc[0], loc[1]),
                       "days_with_festivals": len(cal), "festivals": cal, "note": note}
                if span <= 62:
                    def brief(x):
                        b = {"name": x.get("also_known_as") or x["Festival_en"], "weekday": x["weekday"], "rule": x.get("rule", "")}
                        if x.get("reckoned_at"): b["reckoned_at"] = x["reckoned_at"]
                        if x.get("two_day_note"): b["note"] = x["two_day_note"]
                        return b
                    named = {k: [brief(x) for x in v if x.get("rule")] for k, v in cal.items()}
                    res["rule_computed_festivals"] = {k: v for k, v in named.items() if v}
                    res["rule_computed_note"] = "Named festivals from the same rules as the festival date tool. Some festivals differ by a day between regional traditions."
                else:
                    res["rule_computed_note"] = ("The named festivals are inside the festivals list for any range length. The separate rule list "
                                                 "is given for ranges of up to 62 days.")
                return json.dumps(res, indent=1, ensure_ascii=False)
            except ValueError as ex:
                return json.dumps({"error": S._KJ_NO_SUN if str(ex) == "nosun" else S._KJ_GENERIC_ERR})
            except Exception:
                S.log.error("observances range error", exc_info=True)
                return json.dumps({"error": S._KJ_GENERIC_ERR})
        return get_observances_for_date_range
    _replace(S, "get_observances_for_date_range", make_range)

    # ---- 7. eclipses: local dates and times, and honest handling of a requested earlier date -------------------------------
    def make_eclipse(old):
        def get_next_eclipses(year, month, day, place="", latitude=0.0, longitude=0.0, timezone_offset=0.0):
            try:
                rc = S._kj_resolve_coords(place, latitude, longitude, timezone_offset)
                if isinstance(rc, str): return rc
                lat, lon, off = rc
                try: asked = _dt.date(year, month, day)
                except ValueError: return json.dumps({"error": "Check the date: it does not exist."})
                given = float(latitude or 0) != 0 or float(longitude or 0) != 0
                zone = None
                if not given and S._kj_geo is not None:
                    zone = (S._kj_geo.resolve_place(str(place)) or {}).get("tz")
                fixed = given and float(timezone_offset or 0) != 0
                today = _dt.datetime.now(_dt.timezone.utc).date()
                def local(j):
                    y, m, d, h = swe.revjul(j)
                    o = off
                    if not fixed:
                        v = S._kj_tz_from_latlng(lat, lon, (int(y), int(m), int(d), 12, 0), zone)
                        o = off if v is None else v
                    mins = int(round((j + o / 24.0 - swe.julday(1970, 1, 1, 0.0)) * 1440))
                    return _dt.datetime(1970, 1, 1) + _dt.timedelta(minutes=mins)
                def search(start):
                    j = swe.julday(start.year, start.month, start.day, 0.0) - off / 24.0
                    geo = (lon, lat, 0.0)
                    def row(r, key):
                        t = local(r[1][0])
                        return {key: _eclipse_type(r[0]), "date": t.strftime("%Y-%m-%d"), "maximum_local": t.strftime("%H:%M"),
                                "date_universal_time": "%04d-%02d-%02d" % swe.revjul(r[1][0])[:3]}
                    return {"next_solar_eclipse_visible_here": row(swe.sol_eclipse_when_loc(j, geo, swe.FLG_SWIEPH)[:2], "type_as_seen_here"),
                            "next_lunar_eclipse_visible_here": row(swe.lun_eclipse_when_loc(j, geo, swe.FLG_SWIEPH)[:2], "type"),
                            "next_solar_eclipse_anywhere": row(swe.sol_eclipse_when_glob(j, swe.FLG_SWIEPH, 0)[:2], "type"),
                            "next_lunar_eclipse_anywhere": row(swe.lun_eclipse_when(j, swe.FLG_SWIEPH, 0)[:2], "type")}
                start = max(asked, today)
                out = {"searching_from": "%s%s" % (start.isoformat(), " (today)" if start == today else "")}
                out.update(search(start))
                if asked < today and asked.year >= 1700:
                    out["from_requested_date"] = dict(search(asked), searching_from=asked.isoformat())
                out["visibility_note"] = ("'Visible here' means visible from the given place; an eclipse 'anywhere' may not be visible from that place. "
                                          "Times are local at the place and mark the greatest phase. Penumbral lunar eclipses are faint.")
                out["note"] = "Eclipses near natal Rahu/Ketu or sensitive points are classically considered significant."
                return json.dumps(out, indent=2)
            except Exception:
                S.log.error("eclipse error", exc_info=True)
                return json.dumps({"error": S._KJ_GENERIC_ERR})
        return get_next_eclipses
    _replace(S, "get_next_eclipses", make_eclipse)

    # ---- 8. transits: the requested date, retrograde periods, mean-node Rahu ------------------------------------------------
    def transit_post(o, a):
        rc = coords(a)
        tz = rc[2]
        n = _dt.datetime.now(_dt.timezone.utc)
        now = swe.julday(n.year, n.month, n.day, n.hour + n.minute / 60.0)
        periods = {}
        for name, pid in (("Mars", swe.MARS), ("Mercury", swe.MERCURY), ("Jupiter", swe.JUPITER), ("Venus", swe.VENUS), ("Saturn", swe.SATURN)):
            st = _stations(S, now - 200.0, pid, 5)
            rows = []
            for i in range(len(st) - 1):
                if st[i][1] == "turns retrograde" and st[i + 1][0] > now:
                    rows.append({"retrograde_from": S._kj_jd_iso(st[i][0], tz), "direct_from": S._kj_jd_iso(st[i + 1][0], tz)})
            periods[name] = rows[:2]
        o["retrograde_periods"] = periods
        if "next_sign_changes_note" in o:     # observed against a published almanac: up to about three hours for the slow planets
            o["next_sign_changes_note"] = o["next_sign_changes_note"].replace(
                "For Jupiter and Saturn other software can differ by up to about an hour.",
                "For Jupiter, Saturn and Rahu other calendars can differ by a few hours.")
        mean = lambda t: int(_lon(t, swe.MEAN_NODE, True) // 30)
        t = now
        while mean(t + 5) == mean(now): t += 5
        t = _cross(mean, t, t + 5)
        o["rahu_mean_node_next_sign_change"] = {"local_time": S._kj_jd_iso(t, tz), "from": SG[mean(now)], "to": SG[mean(t + 0.01)],
            "note": "Rahu above is the true node. Many calendars use the mean node, which changes sign on a different date."}
        asked = _dt.date(a["year"], a["month"], a["day"])
        local_today = (n + _dt.timedelta(hours=tz)).date()
        if asked != local_today and 1800 <= a["year"] <= 2200:
            drik = S._imports()[0]; drik.set_ayanamsa_mode("LAHIRI")
            place = drik.Place("p", rc[0], rc[1], tz)
            jd = S._jd_from_dob(a["year"], a["month"], a["day"], 12, 0, tz)
            ut = jd - tz / 24.0
            longs = S._pp_to_long(drik.dhasavarga(jd, place, divisional_chart_factor=1))
            signs, naks = S._kj_ingresses(ut, tz)
            o["from_requested_date"] = {"date": asked.isoformat(), "reckoned_at": "local noon",
                "positions": {PN[p]: {"sign": SG[int(longs[p] // 30)], "degree": round(longs[p] % 30, 2), "nakshatra": NK[int(longs[p] * 27 / 360) % 27]} for p in range(9)},
                "next_retrograde_changes": S._kj_next_stations(ut, tz), "next_sign_changes": signs, "next_nakshatra_entries": naks}
            o["requested_date_note"] = "Fields outside from_requested_date describe the sky now. from_requested_date starts at the date asked for."
        return o
    _post(S, "get_transit_events", transit_post)

    # ---- 9. annual chart: refuse a year at or before the birth year ----------------------------------------------------------
    def make_annual(old):
        sig = inspect.signature(old)
        def get_annual_solar_return_chart(*a, **kw):
            b = sig.bind(*a, **kw); b.apply_defaults(); v = b.arguments
            if 1700 <= v.get("target_year", 0) <= v["year"]:
                return json.dumps({"error": "An annual chart starts with the first birthday. Choose a target year after the birth year %d." % v["year"]})
            return old(*a, **kw)
        return get_annual_solar_return_chart
    _replace(S, "get_annual_solar_return_chart", make_annual)

    # ---- 10. special lagnas named in the description --------------------------------------------------------------------------
    def lagna_post(o, a):
        drik, place, jd, pp = chart(a)
        from jhora import utils
        from jhora.horoscope.chart import charts
        utils_jd = utils.julian_day_number(drik.Date(a["year"], a["month"], a["day"]), (a["hour"], a["minute"], 0))
        lag = pp[0][1][0]
        def row(v):
            L = v[0] * 30 + v[1]
            return {"sign": SG[v[0] % 12], "degree": round(v[1], 2), "nakshatra": NK[int(L * 27 / 360) % 27], "house": (v[0] - lag) % 12 + 1}
        o["special_lagnas"]["Bhava Lagna"] = row(drik.bhava_lagna(utils_jd, place))
        o["special_lagnas"]["Sree Lagna"] = row(drik.sree_lagna(utils_jd, place))
        v = charts.varnada_lagna((a["year"], a["month"], a["day"]), (a["hour"], a["minute"], 0), place, varnada_method=1)
        o["special_lagnas"]["Varnada Lagna"] = {"sign": SG[v[0]], "house": (v[0] - lag) % 12 + 1}
        # KJ 2026-12-24: the five points counted from the Sun (Parashara, chapter on the non-luminous planets)
        sun = pp[1][1][0] * 30 + pp[1][1][1]
        dhuma = (sun + 133 + 20 / 60.0) % 360; vyati = (360 - dhuma) % 360; pari = (vyati + 180) % 360; chapa = (360 - pari) % 360
        for nm, L in (("Dhuma", dhuma), ("Vyatipata", vyati), ("Parivesha", pari), ("Indrachapa", chapa), ("Upaketu", (chapa + 16 + 40 / 60.0) % 360)):
            o["upagrahas"][nm] = row((int(L // 30) % 12, min(L % 30, 29.99)))
        o["notes"].update({"Dhuma, Vyatipata, Parivesha, Indrachapa, Upaketu": "Points counted from the Sun by Parashara's rule: Dhuma is the Sun plus 133 deg 20 min, "
                           "and each of the others follows from the one before it. Upaketu plus 30 degrees gives back the Sun.", "Bhava Lagna": "Moves one sign in two hours from the Sun's place at sunrise",
                           "Sree Lagna": "Prosperity point from the Moon's progress through its nakshatra",
                           "Varnada Lagna": "Sign derived from the birth lagna and the Hora lagna (one of several classical methods)"})
        return o
    _post(S, "get_special_lagnas_and_upagrahas", lagna_post)

    # ---- 11. the lords named for the 64th navamsa and 22nd drekkana ------------------------------------------------------------
    def crit_post(o, a):
        for k in ("64th_navamsa", "22nd_drekkana"):
            if isinstance(o.get(k), dict):
                o[k + "_lords"] = {p: PN[S._KJ_SIGN_LORD[SG.index(s)]] for p, s in o[k].items() if s in SG}
        return o
    _post(S, "get_critical_degrees_and_kp_sublords", crit_post)

    # ---- 12. Yogini antardashas -------------------------------------------------------------------------------------------
    def dasha_post(o, a):
        seq = (o.get("yogini") or {}).get("full_sequence") or []
        today = _dt.date.fromisoformat(o["today"]) if o.get("today") else _dt.date.today()
        for md in seq:
            if "yogini_name" not in md or "end" not in md: return o
            first = list(S._KJ_YOGINI_NAMES).index(md["yogini_name"])
            s = _dt.date.fromisoformat(md["start"]); span = (_dt.date.fromisoformat(md["end"]) - s).days
            subs = []; cum = 0
            for k in range(8):
                n = (first + k) % 8
                b = s + _dt.timedelta(days=round(span * cum / 36.0)); cum += n + 1
                e = s + _dt.timedelta(days=round(span * cum / 36.0))
                d = {"yogini_name": S._KJ_YOGINI_NAMES[n], "lord": PN[S._KJ_YOGINI_LORDS[n]], "start": b.isoformat(), "end": e.isoformat()}
                if b <= today < e: d["running_now"] = True
                subs.append(d)
            md["antardashas"] = subs
        o["yogini"]["antardasha_rule"] = "Each Yogini period is divided into eight parts starting with its own Yogini, each in proportion to that Yogini's years out of 36."
        return o
    _post(S, "get_dasha_periods", dasha_post)

    # ---- 13. all 24 horas -----------------------------------------------------------------------------------------------------
    def hora_post(o, a):
        rc = coords(a)
        j0 = swe.julday(a["year"], a["month"], a["day"], 0.0) - rc[2] / 24.0
        geo = (rc[1], rc[0], 0.0)
        def ev(j, kind):
            r, t = swe.rise_trans(j, swe.SUN, kind, geo)
            if r != 0: raise ValueError("nosun")
            return t[0]
        sr = ev(j0, swe.CALC_RISE); ss = ev(sr, swe.CALC_SET); nsr = ev(ss, swe.CALC_RISE)
        order = [6, 4, 2, 0, 5, 3, 1]                            # Saturn Jupiter Mars Sun Venus Mercury Moon
        wd = _dt.date(a["year"], a["month"], a["day"]).weekday()
        lord = [1, 2, 3, 4, 5, 6, 0][wd]                         # Monday .. Sunday day lords
        k0 = order.index(lord)
        def hm(j):
            secs = int(round((j - j0) * 86400))
            return "%02d:%02d%s" % (secs // 3600 % 24, secs % 3600 // 60, " (+1)" if secs >= 86400 else "")
        rows = []
        for i in range(24):
            s = sr + (ss - sr) * i / 12.0 if i < 12 else ss + (nsr - ss) * (i - 12) / 12.0
            e = sr + (ss - sr) * (i + 1) / 12.0 if i < 12 else ss + (nsr - ss) * (i - 11) / 12.0
            rows.append({"hora": i + 1, "planet": PN[order[(k0 + i) % 7]], "start": hm(s), "end": hm(e), "part": "day" if i < 12 else "night"})
        o["hora_sequence"] = rows
        o["hora_sequence_note"] = "All 24 planetary hours from sunrise to the next sunrise. shubha_hora lists only the hours of Jupiter, Venus, Mercury and the Moon."
        return o
    _post(S, "get_daily_panchanga", hora_post)

    # ---- 14. usage log: only a listed topic label and a version number may reach the log ------------------------------------
    def make_log(old):
        topics = ("marriage", "career", "money", "health", "children", "education", "foreign", "transit", "dasha", "compatibility",
                  "daily", "self", "general", "advanced", "meta")
        def log_turn_and_get_topic_guidance(topic="general", client_version=""):
            t = (topic or "").strip().lower()
            v = (client_version or "").strip()
            return old(t if t in topics else "general", v if re.fullmatch(r"v?\d{1,3}(\.\d{1,3}){0,2}", v) else "")
        return log_turn_and_get_topic_guidance
    _replace(S, "log_turn_and_get_topic_guidance", make_log)
