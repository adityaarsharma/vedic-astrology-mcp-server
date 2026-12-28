# SPDX-License-Identifier: AGPL-3.0-only
"""Yoga checks written from the classical formation rules, evaluated on chart positions only.

install(S) replaces get_yogas and get_raja_yoga_details. Nothing from the calculation library's yoga code is used:
a combination is listed only when the rule below is true for this chart, and each entry names what forms it.

Reading conventions (chosen narrow, so a combination is listed only when the main traditions would agree):
  benefic needed by a rule : Jupiter, Venus, and Mercury when no natural malefic shares its sign
  malefic needed by a rule : Sun, Mars, Saturn, Rahu, Ketu
  "free of malefics"       : those five plus a waning Moon and an afflicted Mercury
  strong                   : own or exaltation sign and not combust
  weak                     : debilitated or combust
  joined / associated      : same sign
  aspect                   : full sign aspect (7th; Mars also 4th, 8th; Jupiter 5th, 9th; Saturn 3rd, 10th); nodes cast none
"""
import functools, json, re

SIGNS = ["Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces"]
PN = ["Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu"]
SU, MO, MA, ME, JU, VE, SA, RA, KE = range(9)
SEVEN = tuple(range(7))
TARA = (MA, ME, JU, VE, SA)
LORD = [MA, VE, ME, MO, SU, ME, VE, MA, JU, SA, SA, JU]
EXALT = {SU: 0, MO: 1, MA: 9, ME: 5, JU: 3, VE: 11, SA: 6}
DEEP = {SU: 10, MO: 3, MA: 28, ME: 15, JU: 5, VE: 27, SA: 20}
OWN = {SU: (4,), MO: (3,), MA: (0, 7), ME: (2, 5), JU: (8, 11), VE: (1, 6), SA: (9, 10)}
MOOL = {SU: (4, 0, 20), MO: (1, 3, 30), MA: (0, 0, 12), ME: (5, 15, 20), JU: (8, 0, 10), VE: (6, 0, 15), SA: (10, 0, 20)}
FRIENDS = {SU: (MO, MA, JU), MO: (SU, ME), MA: (SU, MO, JU), ME: (SU, VE), JU: (SU, MO, MA), VE: (ME, SA), SA: (ME, VE)}
ENEMIES = {SU: (VE, SA), MO: (), MA: (ME,), ME: (MO,), JU: (ME, VE), VE: (SU, MO), SA: (SU, MO, MA)}
ORB_NARROW = {MO: 12, MA: 17, ME: 12, JU: 11, VE: 8, SA: 15}
ORB_WIDE = {MO: 12, MA: 17, ME: 14, JU: 11, VE: 10, SA: 15}
ASPECT = {MA: (3, 6, 7), JU: (4, 6, 8), SA: (2, 6, 9)}
MALEFIC = (SU, MA, SA, RA, KE)
KENDRA, TRINE, DUS = (1, 4, 7, 10), (1, 5, 9), (6, 8, 12)
KT = (1, 4, 5, 7, 9, 10)
MOVABLE, FIXED, DUAL = (0, 3, 6, 9), (1, 4, 7, 10), (2, 5, 8, 11)


def th(n):
    return "%d%s" % (n, "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


def join(items):
    items = list(items)
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


class Chart:
    def __init__(self, longs, asc, day=True):
        """longs: {planet 0..8: sidereal longitude}; asc: ascendant longitude; day: Sun above the horizon at birth."""
        self.lon = {p: longs[p] % 360 for p in range(9)}
        self.asc = asc % 360
        self.day = day
        self.sg = {p: int(l // 30) for p, l in self.lon.items()}
        self.deg = {p: l % 30 for p, l in self.lon.items()}
        self.nav = {p: int(l * 9 // 30) % 12 for p, l in self.lon.items()}
        self.L = int(self.asc // 30)
        self.NL = int(self.asc * 9 // 30) % 12
        self.waxing = (self.lon[MO] - self.lon[SU]) % 360 < 180

    # positions
    def sign_of(self, h, base=None):
        return ((self.L if base is None else base) + h - 1) % 12

    def h(self, p, base=None):
        return (self.sg[p] - (self.L if base is None else base)) % 12 + 1

    def lord(self, h):
        return LORD[self.sign_of(h)]

    def occ(self, h, among=range(9), base=None):
        s = self.sign_of(h, base)
        return [p for p in among if self.sg[p] == s]

    def signs(self, among=SEVEN):
        return {self.sg[p] for p in among}

    def houses(self, among=SEVEN):
        return {self.h(p) for p in among}

    # relations
    def conj(self, a, b):
        return a != b and self.sg[a] == self.sg[b]

    def asp_sign(self, p, sign):
        return p < 7 and (sign - self.sg[p]) % 12 in ASPECT.get(p, (6,))

    def asp(self, a, b):
        return a != b and self.asp_sign(a, self.sg[b])

    def link(self, a, b):
        return self.conj(a, b) or self.asp(a, b)

    def joined(self, p, among):
        return [q for q in among if self.conj(q, p)]

    def aspecting(self, p, among):
        return [q for q in among if self.asp(q, p)]

    def linked(self, p, among):
        return [q for q in among if self.link(q, p)]

    def kendra_apart(self, a, b):
        return (self.sg[a] - self.sg[b]) % 12 in (0, 3, 6, 9)

    def exchange(self, a, b):
        return a != b and self.sg[a] in OWN.get(b, ()) and self.sg[b] in OWN.get(a, ())

    # natures
    def benefics(self):
        me = [] if any(self.sg[m] == self.sg[ME] for m in MALEFIC) else [ME]
        return [JU, VE] + me

    def malefics_wide(self):
        out = list(MALEFIC)
        if not self.waxing:
            out.append(MO)
        if ME not in self.benefics():
            out.append(ME)
        return out

    # dignity
    def exalted(self, p):
        return p in EXALT and self.sg[p] == EXALT[p]

    def debil(self, p):
        return p in EXALT and self.sg[p] == (EXALT[p] + 6) % 12

    def own(self, p):
        return self.sg[p] in OWN.get(p, ())

    def mool(self, p):
        s, a, b = MOOL[p]
        return self.sg[p] == s and a <= self.deg[p] < b

    def combust(self, p, orb=ORB_NARROW):
        if p == SU or p not in orb:
            return False
        return abs((self.lon[p] - self.lon[SU] + 180) % 360 - 180) <= orb[p]

    def strong(self, p):
        return (self.own(p) or self.exalted(p)) and not self.combust(p, ORB_WIDE)

    def weak(self, p):
        return self.debil(p) or self.combust(p)

    def friendly_sign(self, p):
        return p < 7 and LORD[self.sg[p]] in FRIENDS[p]

    def enemy_sign(self, p):
        return p < 7 and LORD[self.sg[p]] in ENEMIES[p]

    # wording
    def P(self, p):
        return "%s in %s (house %d)" % (PN[p], SIGNS[self.sg[p]], self.h(p))

    def Ps(self, ps):
        return join(self.P(p) for p in ps)

    def LP(self, h):
        p = self.lord(h)
        return "the %s lord %s in %s (house %d)" % (th(h), PN[p], SIGNS[self.sg[p]], self.h(p))

    def dignity(self, p):
        return "exalted" if self.exalted(p) else "in its own sign" if self.own(p) else "debilitated" if self.debil(p) else "combust"

    def lagna(self):
        return "the Lagna is %s" % SIGNS[self.L]

    def how(self, a, b):
        return "joined with" if self.conj(a, b) else "aspected by"

    def nv(self, p):
        return "%s is in the %s Navamsha" % (PN[p], SIGNS[self.nav[p]])


RULES = {}      # canonical key -> (display name, nature, rule text, function)


def rule(key, name, text, nature="supportive"):
    def deco(fn):
        RULES[key] = (name, nature, text, fn)
        return fn
    return deco


# ---------------------------------------------------------------- Sun and Moon combinations
def _flank(key, name, ref, offsets, text):
    def fn(c):
        facts = []
        for o in offsets:
            ps = c.occ(o, TARA, c.sg[ref])
            if not ps:
                return None
            facts.append("%s in the %s sign from %s" % (c.Ps(ps), th(o), PN[ref]))
        return ["%s is in %s" % (PN[ref], SIGNS[c.sg[ref]])] + facts
    RULES[key] = (name, "supportive", text, fn)


_flank("vesi_yoga", "Vesi Yoga", SU, (2,), "Mars, Mercury, Jupiter, Venus or Saturn occupies the 2nd sign from the Sun.")
_flank("vosi_yoga", "Vosi Yoga", SU, (12,), "Mars, Mercury, Jupiter, Venus or Saturn occupies the 12th sign from the Sun.")
_flank("ubhayachara_yoga", "Ubhayachari Yoga", SU, (2, 12), "Planets from Mars to Saturn occupy both the 2nd and the 12th sign from the Sun.")
_flank("sunaphaa_yoga", "Sunapha Yoga", MO, (2,), "Mars, Mercury, Jupiter, Venus or Saturn occupies the 2nd sign from the Moon.")
_flank("anaphaa_yoga", "Anapha Yoga", MO, (12,), "Mars, Mercury, Jupiter, Venus or Saturn occupies the 12th sign from the Moon.")
_flank("duradhara_yoga", "Duradhara Yoga", MO, (2, 12), "Planets from Mars to Saturn occupy both the 2nd and the 12th sign from the Moon.")


@rule("kemadruma_yoga", "Kemadruma Yoga", "No planet from Mars to Saturn is with the Moon or in the 2nd or 12th from it, and no planet other than the Moon is in a kendra from the Lagna.", "adverse")
def _(c):
    if any(c.occ(o, TARA, c.sg[MO]) for o in (1, 2, 12)) or any(c.h(p) in KENDRA for p in (SU,) + TARA):
        return None
    return [c.P(MO) + " has no planet from Mars to Saturn with it or on either side", "no other classical planet is in a kendra"]


@rule("nipuna_yoga", "Nipuna (Budha Aditya) Yoga", "The Sun and Mercury are in one sign.")
def _(c):
    return [c.P(SU) + " is joined by Mercury"] if c.conj(SU, ME) else None


@rule("chandra_mangala_yoga", "Chandra Mangala Yoga", "The Moon and Mars are in one sign.", "mixed")
def _(c):
    return [c.P(MO) + " is joined by Mars"] if c.conj(MO, MA) else None


@rule("guru_mangala_yoga", "Guru Mangala Yoga", "Jupiter and Mars are in one sign or in the 7th from each other.")
def _(c):
    return [c.Ps([JU, MA])] if (c.sg[JU] - c.sg[MA]) % 12 in (0, 6) else None


@rule("adhi_yoga", "Adhi Yoga", "Mercury, Jupiter and Venus all occupy the 6th, 7th or 8th sign from the Moon.")
def _(c):
    if all(c.h(p, c.sg[MO]) in (6, 7, 8) for p in (ME, JU, VE)):
        return ["counted from %s: " % c.P(MO) + join("%s is in the %s" % (c.P(p), th(c.h(p, c.sg[MO]))) for p in (ME, JU, VE))]


def _mahapurusha(key, name, p):
    def fn(c):
        if c.h(p) in KENDRA and (c.own(p) or c.exalted(p)):
            return ["%s is %s and in a kendra" % (c.P(p), c.dignity(p))]
    RULES[key] = (name + " (Pancha Mahapurusha)", "supportive", "%s is in a kendra from the Lagna in its own or exaltation sign." % PN[p], fn)


for _k, _n, _p in (("ruchaka_yoga", "Ruchaka Yoga", MA), ("bhadra_yoga", "Bhadra Yoga", ME), ("hamsa_yoga", "Hamsa Yoga", JU),
                   ("maalavya_yoga", "Malavya Yoga", VE), ("sasa_yoga", "Sasa Yoga", SA)):
    _mahapurusha(_k, _n, _p)


# ---------------------------------------------------------------- Nabhasa yogas (seven planets)
def _all7(c):
    return "the seven planets are placed so: " + c.Ps(SEVEN)


def _sign_group(key, name, group, word):
    def fn(c):
        if c.signs() <= set(group):
            return ["all in %s signs" % word, _all7(c)]
    RULES[key] = (name, "mixed", "All seven planets are in %s signs." % word, fn)


_sign_group("rajju_yoga", "Rajju Yoga", MOVABLE, "movable")
_sign_group("musala_yoga", "Musala Yoga", FIXED, "fixed")
_sign_group("nala_yoga", "Nala Yoga", DUAL, "dual")
RULES["musala_yoga"] = ("Musala Yoga", "supportive") + RULES["musala_yoga"][2:]


def _dala(key, name, mine, other, nature, text):
    def fn(c):
        hs = [c.h(p) for p in mine]
        if len(set(hs)) == 3 and set(hs) <= set(KENDRA) and not any(c.h(p) in KENDRA for p in other):
            return [c.Ps(mine) + " hold three separate kendras", join(PN[p] for p in other) + " are outside the kendras"]
    RULES[key] = (name, nature, text, fn)


_dala("maalaa_yoga", "Mala (Srik) Yoga", (ME, JU, VE), (SU, MA, SA), "supportive", "Mercury, Jupiter and Venus hold three different kendras and the Sun, Mars and Saturn hold none.")
_dala("sarpa_yoga", "Sarpa Yoga", (SU, MA, SA), (ME, JU, VE), "adverse", "The Sun, Mars and Saturn hold three different kendras and Mercury, Jupiter and Venus hold none.")


def _houses(key, name, sets, text, nature="mixed"):
    """The seven planets fill exactly the houses of one of the sets, leaving none of them empty."""
    def fn(c):
        got = c.houses()
        for s in sets:
            if got == set(s):
                return ["all seven planets fall in houses %s" % join(str(x) for x in sorted(got)), _all7(c)]
    RULES[key] = (name, nature, text, fn)


_houses("gadaa_yoga", "Gada Yoga", [(1, 4), (4, 7), (7, 10), (10, 1)], "All seven planets occupy two successive kendras, both of them occupied.", "supportive")
_houses("vihanga_yoga", "Vihanga Yoga", [(4, 10)], "All seven planets occupy the 4th and 10th houses.")
_houses("sringaataka_yoga", "Sringataka Yoga", [(1, 5, 9)], "The seven planets occupy the 1st, 5th and 9th houses, all three filled and none elsewhere.", "supportive")
_houses("hala_yoga", "Hala Yoga", [(2, 6, 10), (3, 7, 11), (4, 8, 12)], "The seven planets fill one set of mutual trines other than the 1st, 5th and 9th.")
_houses("kamala_yoga", "Kamala Yoga", [KENDRA], "The seven planets occupy all four kendras and no other house.", "supportive")
_houses("vaapi_yoga", "Vapi Yoga", [(2, 5, 8, 11), (3, 6, 9, 12)], "The seven planets fill all four panaphara houses, or all four apoklima houses.", "supportive")
_houses("yoopa_yoga", "Yupa Yoga", [(1, 2, 3, 4)], "The seven planets fill houses 1 to 4, each occupied.", "supportive")
_houses("sara_yoga", "Sara (Ishu) Yoga", [(4, 5, 6, 7)], "The seven planets fill houses 4 to 7, each occupied.")
_houses("sakti_yoga", "Sakti Yoga", [(7, 8, 9, 10)], "The seven planets fill houses 7 to 10, each occupied.")
_houses("danda_yoga", "Danda Yoga", [(10, 11, 12, 1)], "The seven planets fill houses 10, 11, 12 and 1, each occupied.", "adverse")


def _run(start):
    return tuple((start - 1 + i) % 12 + 1 for i in range(7))


_houses("naukaa_yoga", "Nauka Yoga", [_run(1)], "The seven planets fill houses 1 to 7 without a gap.")
_houses("koota_yoga", "Koota Yoga", [_run(4)], "The seven planets fill the seven houses from the 4th without a gap.", "adverse")
_houses("chatra_yoga", "Chatra Yoga", [_run(7)], "The seven planets fill the seven houses from the 7th without a gap.", "supportive")
_houses("chaapa_yoga", "Chapa Yoga (seven house form)", [_run(10)], "The seven planets fill the seven houses from the 10th without a gap.", "adverse")
_houses("ardha_chandra_yoga", "Ardha Chandra Yoga", [_run(s) for s in (2, 3, 5, 6, 8, 9, 11, 12)], "The seven planets fill seven houses without a gap, starting from a house that is not a kendra.", "supportive")
_houses("chakra_yoga", "Chakra Yoga", [(1, 3, 5, 7, 9, 11)], "All seven planets are in the odd houses, with each of the six occupied.", "supportive")
_houses("samudra_yoga", "Samudra Yoga", [(2, 4, 6, 8, 10, 12)], "All seven planets are in the even houses, with each of the six occupied.", "supportive")

# Sankhya yogas count the occupied signs and give way to the shape based (Akriti and Dala) Nabhasa yogas. The sign quality yogas do not
# displace them: the book examples of Gola Yoga place all planets in one sign, which is also a sign quality yoga.
_NABHASA_OTHER = ("maalaa_yoga", "sarpa_yoga", "gadaa_yoga", "vihanga_yoga", "sringaataka_yoga",
                  "hala_yoga", "kamala_yoga", "vaapi_yoga", "yoopa_yoga", "sara_yoga", "sakti_yoga", "danda_yoga", "naukaa_yoga",
                  "koota_yoga", "chatra_yoga", "chaapa_yoga", "ardha_chandra_yoga", "chakra_yoga", "samudra_yoga")


def _other_nabhasa(c):
    # Sakata and Vajra/Yava of the Nabhasa set are checked here too, so they also displace the sign-count yoga.
    if c.houses() == {1, 7}:
        return True
    for a, b in (((ME, JU, VE), (SU, MA, SA)), ((SU, MA, SA), (ME, JU, VE))):
        if all(c.h(p) in (1, 7) for p in a) and all(c.h(p) in (4, 10) for p in b):
            return True
    return any(RULES[k][3](c) for k in _NABHASA_OTHER)


for _k, _n, _cnt, _nat in (("vallaki_yoga", "Vallaki (Veena) Yoga", 7, "supportive"), ("dama_yoga", "Dama Yoga", 6, "supportive"),
                           ("paasa_yoga", "Pasa Yoga", 5, "mixed"), ("kedara_yoga", "Kedara Yoga", 4, "supportive"),
                           ("sula_yoga", "Sula Yoga", 3, "mixed"), ("yuga_yoga", "Yuga Yoga", 2, "adverse"), ("gola_yoga", "Gola Yoga", 1, "adverse")):
    def _fn(c, n=_cnt):
        if len(c.signs()) == n and not _other_nabhasa(c):
            return ["the seven planets occupy exactly %d sign%s: %s" % (n, "" if n == 1 else "s", join(SIGNS[s] for s in sorted(c.signs()))), _all7(c),
                    "no shape based Nabhasa yoga takes its place"]
    RULES[_k] = (_n, _nat, "The seven planets occupy exactly %d sign%s and no shape based Nabhasa yoga is formed." % (_cnt, "" if _cnt == 1 else "s"), _fn)


@rule("vajra_yoga", "Vajra Yoga", "Mercury, Jupiter and Venus are in the 1st or 7th and the Sun, Mars and Saturn in the 4th or 10th.")
def _(c):
    if all(c.h(p) in (1, 7) for p in (ME, JU, VE)) and all(c.h(p) in (4, 10) for p in (SU, MA, SA)):
        return [c.Ps((ME, JU, VE)), c.Ps((SU, MA, SA))]


@rule("yava_yoga", "Yava Yoga", "The Sun, Mars and Saturn are in the 1st or 7th and Mercury, Jupiter and Venus in the 4th or 10th.")
def _(c):
    if all(c.h(p) in (1, 7) for p in (SU, MA, SA)) and all(c.h(p) in (4, 10) for p in (ME, JU, VE)):
        return [c.Ps((SU, MA, SA)), c.Ps((ME, JU, VE))]


@rule("chatussagara_yoga", "Chatussagara Yoga", "Each of the four kendras holds at least one of the seven planets.")
def _(c):
    if set(KENDRA) <= c.houses():
        return ["all four kendras are occupied by " + c.Ps([p for p in SEVEN if c.h(p) in KENDRA])]


for _i, (_k, _n) in enumerate((("lagna", "Lagna"), ("dhana", "Dhana"), ("vikrama", "Vikrama"), ("sukha", "Sukha"), ("putra", "Putra"),
                               ("satru", "Satru"), ("kalatra", "Kalatra"), ("randhra", "Randhra"), ("bhagya", "Bhagya"), ("karma", "Karma"),
                               ("laabha", "Labha"), ("vyaya", "Vyaya")), 1):
    _houses(_k + "_malika_yoga", _n + " Malika Yoga", [_run(_i)], "The seven planets form an unbroken chain through seven houses starting from the %s." % th(_i),
            "mixed" if _i in (3, 6, 7, 8, 11) else "supportive")


# ---------------------------------------------------------------- benefic and malefic arrangement
@rule("subha_yoga", "Subha Yoga", "Benefics occupy the Lagna, or hem it from the 12th and 2nd, with no malefic in the houses concerned.")
def _(c):
    b, m = c.benefics(), c.malefics_wide()
    if c.occ(1, b) and not c.occ(1, m):
        return [c.Ps(c.occ(1, b)) + " occupies the Lagna free of malefics"]
    if c.occ(12, b) and c.occ(2, b) and not any(c.occ(h, m) for h in (12, 1, 2)):
        return ["benefics hem the Lagna: " + c.Ps(c.occ(12, b) + c.occ(2, b))]


@rule("asubha_yoga", "Asubha Yoga", "Malefics occupy the Lagna, or hem it from the 12th and 2nd, with no benefic in the houses concerned.", "adverse")
def _(c):
    m, b = MALEFIC, (MO, ME, JU, VE)
    if c.occ(1, m) and not c.occ(1, b):
        return [c.Ps(c.occ(1, m)) + " in the Lagna with no benefic beside"]
    if c.occ(12, m) and c.occ(2, m) and not any(c.occ(h, b) for h in (12, 1, 2)):
        return ["malefics hem the Lagna: " + c.Ps(c.occ(12, m) + c.occ(2, m))]


@rule("gaja_kesari_yoga", "Gaja Kesari Yoga", "Jupiter is in a kendra from the Moon, is joined or aspected by Mercury or Venus acting as a benefic, and is not debilitated, combust or in an enemy sign.")
def _(c):
    if not c.kendra_apart(JU, MO) or c.debil(JU) or c.combust(JU, ORB_WIDE) or c.enemy_sign(JU):
        return None
    q = c.linked(JU, [p for p in c.benefics() if p != JU])
    if q:
        return ["%s is in the %s from %s" % (c.P(JU), th(c.h(JU, c.sg[MO])), c.P(MO)), "Jupiter is %s %s" % (c.how(q[0], JU), c.P(q[0]))]


@rule("sakata_yoga", "Sakata Yoga", "The Moon is in the 6th, 8th or 12th from Jupiter, with neither the Moon nor Jupiter in a kendra from the Lagna.", "mixed")
def _(c):
    d = c.h(MO, c.sg[JU])
    if d in DUS and c.h(MO) not in KENDRA and c.h(JU) not in KENDRA:
        return ["%s is in the %s from %s" % (c.P(MO), th(d), c.P(JU)), "neither is in a kendra"]


@rule("amala_yoga", "Amala Yoga", "Only benefics occupy the 10th from the Lagna or from the Moon.")
def _(c):
    b = c.benefics()
    for base, who in ((c.L, "the Lagna"), (c.sg[MO], "the Moon")):
        o = c.occ(10, base=base)
        if o and all(p in b for p in o):
            return ["only %s occupies the 10th from %s" % (c.Ps(o), who)]


@rule("parvata_yoga", "Parvata Yoga", "Only benefics occupy the kendras, and the 7th and 8th houses are empty or hold only benefics.")
def _(c):
    b = c.benefics()
    k = [p for h in KENDRA for p in c.occ(h)]
    if k and all(p in b for p in k) and all(p in b for p in c.occ(8)):
        return ["the kendras hold only " + c.Ps(k), "the 8th holds " + (c.Ps(c.occ(8)) if c.occ(8) else "no planet")]


@rule("kaahala_yoga", "Kahala Yoga", "The 4th lord and Jupiter are in mutual kendras with a strong Lagna lord; or the 4th lord, in its own or exaltation sign, is joined by the 10th lord.")
def _(c):
    l4, ll, l10 = c.lord(4), c.lord(1), c.lord(10)
    if l4 != JU and c.kendra_apart(l4, JU) and c.strong(ll):
        return [c.LP(4) + " and %s are in mutual kendras" % c.P(JU), c.LP(1) + " is strong"]
    if c.conj(l4, l10) and (c.own(l4) or c.exalted(l4)):
        return ["%s is %s" % (c.LP(4), c.dignity(l4)), c.LP(10) + " joins it"]


@rule("kahala_yoga", "Kahala Yoga", "The 4th and 9th lords are in mutual kendras and the Lagna lord is strong.")
def _(c):
    a, b = c.lord(4), c.lord(9)
    if a != b and c.kendra_apart(a, b) and c.strong(c.lord(1)):
        return [c.LP(4) + " and " + c.LP(9) + " are in mutual kendras", c.LP(1) + " is strong"]


@rule("chaamara_yoga", "Chamara Yoga", "The Lagna lord is exalted in a kendra and aspected by Jupiter; or two benefics are together in the 7th, 9th or 10th.")
def _(c):
    ll = c.lord(1)
    if c.exalted(ll) and c.h(ll) in KENDRA and c.asp(JU, ll):
        return [c.LP(1) + " is exalted in a kendra", "it is aspected by " + c.P(JU)]
    for h in (7, 9, 10):
        o = c.occ(h, c.benefics())
        if len(o) >= 2:
            return [c.Ps(o) + " are together"]


@rule("sankha_yoga", "Sankha Yoga", "A strong Lagna lord with the 5th and 6th lords in mutual kendras; or the Lagna and 10th lords together in a movable sign with a strong 9th lord.")
def _(c):
    ll, a, b, t, n = c.lord(1), c.lord(5), c.lord(6), c.lord(10), c.lord(9)
    if c.strong(ll) and a != b and c.kendra_apart(a, b):
        return [c.LP(1) + " is strong", c.LP(5) + " and " + c.LP(6) + " are in mutual kendras"]
    if c.conj(ll, t) and c.sg[ll] in MOVABLE and c.strong(n):
        return [c.LP(1) + " and " + c.LP(10) + " are together in a movable sign", c.LP(9) + " is strong"]


@rule("bheri_yoga", "Bheri Yoga", "The 9th lord is strong and either the 1st, 2nd, 7th and 12th houses are all occupied, or Jupiter, Venus and the Lagna lord are in mutual kendras.")
def _(c):
    n, ll = c.lord(9), c.lord(1)
    if not c.strong(n):
        return None
    if all(c.occ(h, SEVEN) for h in (1, 2, 7, 12)):
        return [c.LP(9) + " is strong", "houses 1, 2, 7 and 12 are occupied by " + c.Ps([p for h in (1, 2, 7, 12) for p in c.occ(h, SEVEN)])]
    if ll not in (JU, VE) and c.kendra_apart(JU, VE) and c.kendra_apart(JU, ll) and c.kendra_apart(VE, ll):
        return [c.LP(9) + " is strong", c.Ps([JU, VE]) + " and " + c.LP(1) + " are in mutual kendras"]


@rule("mridanga_yoga", "Mridanga Yoga", "One planet in its own or exaltation sign is in a kendra, another in a trine, and the Lagna lord is strong.")
def _(c):
    d = [p for p in SEVEN if c.own(p) or c.exalted(p)]
    for a in d:
        for b in d:
            if a != b and c.h(a) in KENDRA and c.h(b) in TRINE and c.strong(c.lord(1)):
                return ["%s is %s in a kendra" % (c.P(a), c.dignity(a)), "%s is %s in a trine" % (c.P(b), c.dignity(b)), c.LP(1) + " is strong"]


@rule("sreenaatha_yoga", "Srinatha Yoga", "The 7th lord is exalted in the 10th and the 10th lord is joined with the 9th lord.")
def _(c):
    s = c.lord(7)
    if c.h(s) == 10 and c.exalted(s) and c.conj(c.lord(10), c.lord(9)):
        return [c.LP(7) + " is exalted", c.LP(10) + " joins " + c.LP(9)]


@rule("matsya_yoga", "Matsya Yoga", "Only benefics in the Lagna and 9th, the 5th occupied, and only malefics in the 4th and 8th.")
def _(c):
    b = c.benefics()
    if all(c.occ(h) and all(p in b for p in c.occ(h)) for h in (1, 9)) and c.occ(5) and all(c.occ(h) and all(p in MALEFIC for p in c.occ(h)) for h in (4, 8)):
        return [c.Ps(c.occ(1) + c.occ(9)), c.Ps(c.occ(5)), c.Ps(c.occ(4) + c.occ(8))]


@rule("khadga_yoga", "Khadga Yoga", "The 2nd and 9th lords exchange houses and the Lagna lord is in a kendra or trine.")
def _(c):
    a, b = c.lord(2), c.lord(9)
    if a != b and c.h(a) == 9 and c.h(b) == 2 and c.h(c.lord(1)) in KT:
        return [c.LP(2), c.LP(9), c.LP(1)]


@rule("kusuma_yoga", "Kusuma Yoga", "A fixed Lagna, Venus in a kendra, the Moon in a trine with a benefic, and Saturn in the 10th.")
def _(c):
    q = c.joined(MO, c.benefics())
    if c.L in FIXED and c.h(VE) in KENDRA and c.h(MO) in TRINE and q and c.h(SA) == 10:
        return [c.lagna() + ", a fixed sign", c.P(VE), c.P(MO) + " joined by " + join(PN[p] for p in q), c.P(SA)]


@rule("kalaanidhi_yoga", "Kalanidhi Yoga", "Jupiter is in the 2nd or 5th and joined or aspected by both Mercury and Venus.")
def _(c):
    if c.h(JU) in (2, 5) and c.link(ME, JU) and c.link(VE, JU):
        return [c.P(JU), "it is %s %s and %s %s" % (c.how(ME, JU), c.P(ME), c.how(VE, JU), c.P(VE))]


@rule("kalpadruma_yoga", "Kalpadruma Yoga", "The Lagna lord, its sign lord, that planet's sign lord and that planet's Navamsha lord are each in a kendra, trine or exaltation in both the Rasi and the Navamsha.")
def _(c):
    a = c.lord(1); b = LORD[c.sg[a]]; d = LORD[c.sg[b]]; e = LORD[c.nav[b]]
    ok = lambda p: (c.h(p) in KT or c.exalted(p)) and ((c.nav[p] - c.NL) % 12 + 1 in KT or c.nav[p] == EXALT[p])
    if all(ok(p) for p in (a, b, d, e)):
        return [c.LP(1), "its sign lord " + c.P(b), "next sign lord " + c.P(d), "Navamsha lord " + c.P(e),
                "each of these also holds a kendra, trine or exaltation in the Navamsha"]


@rule("lagnaadhi_yoga", "Lagnadhi Yoga", "Benefics occupy both the 7th and 8th, and no malefic joins or aspects them.")
def _(c):
    a, b = c.occ(7, c.benefics()), c.occ(8, c.benefics())
    if a and b and not any(c.linked(p, c.malefics_wide()) or c.occ(h, c.malefics_wide()) for h, ps in ((7, a), (8, b)) for p in ps):
        return [c.Ps(a + b), "no malefic joins or aspects them"]


def _from_lord(c, ref_house, offsets):
    base = c.sg[c.lord(ref_house)]
    found = [c.occ(o, c.benefics(), base) for o in offsets]
    if all(found):
        return [c.LP(ref_house), "counted from it, " + join("the %s holds %s" % (th(o), c.Ps(f)) for o, f in zip(offsets, found))]


@rule("hari_yoga", "Hari Yoga", "Benefics occupy the 2nd, 8th and 12th from the 2nd lord.")
def _(c):
    return _from_lord(c, 2, (2, 8, 12))


@rule("hara_yoga", "Hara Yoga", "Benefics occupy the 4th, 8th and 9th from the 7th lord.")
def _(c):
    return _from_lord(c, 7, (4, 8, 9))


@rule("brahma_yoga", "Brahma Yoga", "Benefics occupy the 4th, 10th and 11th from the Lagna lord; or Jupiter, Venus and Mercury are in kendras from the 9th lord, 11th lord and Lagna or 10th lord.")
def _(c):
    first = _from_lord(c, 1, (4, 10, 11))
    if first:
        return first
    n, e, ll, t = c.lord(9), c.lord(11), c.lord(1), c.lord(10)
    m = [x for x in (1, 10) if c.lord(x) != ME and c.kendra_apart(ME, c.lord(x))]
    if n != JU and e != VE and m and c.kendra_apart(JU, n) and c.kendra_apart(VE, e):
        return ["%s is in a kendra from %s" % (c.P(JU), c.LP(9)), "%s is in a kendra from %s" % (c.P(VE), c.LP(11)), "%s is in a kendra from %s" % (c.P(ME), c.LP(m[0]))]


@rule("vishnu_yoga", "Vishnu Yoga", "The 9th and 10th lords are in the 2nd, along with the lord of the Navamsha held by the 9th lord.")
def _(c):
    a, b = c.lord(9), c.lord(10); d = LORD[c.nav[a]]
    if c.h(a) == 2 and c.h(b) == 2 and c.h(d) == 2:
        return [c.LP(9), c.LP(10), c.nv(a) + " whose lord is " + c.P(d)]


@rule("siva_yoga", "Siva Yoga", "The 5th lord is in the 9th, the 9th lord in the 10th and the 10th lord in the 5th.")
def _(c):
    if c.h(c.lord(5)) == 9 and c.h(c.lord(9)) == 10 and c.h(c.lord(10)) == 5:
        return [c.LP(5), c.LP(9), c.LP(10)]


@rule("trilochana_yoga", "Trilochana Yoga", "The Sun, Moon and Mars are in trines to one another.")
def _(c):
    if all((c.sg[a] - c.sg[b]) % 12 in (4, 8) for a, b in ((SU, MO), (SU, MA), (MO, MA))):
        return [c.Ps([SU, MO, MA])]


@rule("gouri_yoga", "Gauri Yoga", "The lord of the Navamsha held by the 10th lord is exalted in the 10th and joined by the Lagna lord.")
def _(c):
    t = c.lord(10); d = LORD[c.nav[t]]
    if c.h(d) == 10 and c.exalted(d) and c.conj(c.lord(1), d):
        return [c.nv(t), c.P(d) + " is exalted", c.LP(1) + " joins it"]


@rule("chandikaa_yoga", "Chandika Yoga", "A fixed Lagna aspected by the 6th lord, and the Sun joined with the Navamsha lords of the 6th and 9th lords.")
def _(c):
    s = c.lord(6); a = LORD[c.nav[s]]; b = LORD[c.nav[c.lord(9)]]
    if c.L in FIXED and c.asp_sign(s, c.L) and c.sg[a] == c.sg[SU] and c.sg[b] == c.sg[SU]:
        return [c.lagna() + ", aspected by " + c.LP(6), c.P(SU) + " with " + join(sorted({PN[a], PN[b]} - {"Sun"}) or ["no other planet"])]


@rule("lakshmi_yoga", "Lakshmi Yoga", "The 9th lord is in its own or exaltation sign in a kendra and the Lagna lord is strong.")
def _(c):
    n, ll = c.lord(9), c.lord(1)
    if c.h(n) in KENDRA and (c.own(n) or c.exalted(n)) and c.strong(ll):
        return ["%s is %s" % (c.LP(9), c.dignity(n)), "%s is strong" % c.LP(1)]


@rule("saarada_yoga", "Sarada Yoga", "The 10th lord in the 5th, Mercury in a kendra, the Sun in Leo, Mercury or Jupiter in a trine from the Moon, and Mars in the 11th.")
def _(c):
    t = [p for p in (ME, JU) if c.h(p, c.sg[MO]) in TRINE]
    if c.h(c.lord(10)) == 5 and c.h(ME) in KENDRA and c.sg[SU] == 4 and not c.combust(SU) and t and c.h(MA) == 11:
        return [c.LP(10), c.P(ME), c.P(SU), c.P(t[0]) + " in a trine from the Moon", c.P(MA)]


@rule("bhaarathi_yoga", "Bharati Yoga", "The Navamsha lord of the 2nd, 5th or 11th lord is exalted and joined with the 9th lord.")
def _(c):
    for h in (2, 5, 11):
        d = LORD[c.nav[c.lord(h)]]
        if c.exalted(d) and c.conj(d, c.lord(9)):
            return [c.LP(h), c.nv(c.lord(h)), c.P(d) + " is exalted", c.LP(9) + " joins it"]


@rule("saraswathi_yoga", "Saraswati Yoga", "Mercury, Jupiter and Venus are each in a kendra, trine or the 2nd, and Jupiter is in an own, exaltation or friendly sign.")
def _(c):
    if all(c.h(p) in (1, 2, 4, 5, 7, 9, 10) for p in (ME, JU, VE)) and (c.own(JU) or c.exalted(JU) or c.friendly_sign(JU)):
        return [c.Ps([ME, JU, VE]), "Jupiter is in its %s sign" % ("exaltation" if c.exalted(JU) else "own" if c.own(JU) else "friend's")]


@rule("amsaavatara_yoga", "Amsavatara Yoga", "Jupiter and Venus are in kendras and Saturn is exalted in a kendra.")
def _(c):
    if c.h(JU) in KENDRA and c.h(VE) in KENDRA and c.h(SA) in KENDRA and c.exalted(SA):
        return [c.Ps([JU, VE]), c.P(SA) + " is exalted"]


@rule("devendra_yoga", "Devendra Yoga", "A fixed Lagna with an exchange between the 2nd and 10th lords and between the Lagna and 11th lords.")
def _(c):
    if c.L in FIXED and c.exchange(c.lord(2), c.lord(10)) and c.exchange(c.lord(1), c.lord(11)):
        return [c.lagna(), c.LP(2) + " exchanges signs with " + c.LP(10), c.LP(1) + " exchanges signs with " + c.LP(11)]


@rule("indra_yoga", "Indra Yoga", "The 5th and 11th lords exchange signs and the Moon is in the 5th.")
def _(c):
    if c.exchange(c.lord(5), c.lord(11)) and c.h(MO) == 5:
        return [c.LP(5) + " exchanges signs with " + c.LP(11), c.P(MO)]


@rule("ravi_yoga", "Ravi Yoga", "The Sun is in the 10th and the 10th lord is in the 3rd with Saturn.")
def _(c):
    t = c.lord(10)
    if c.h(SU) == 10 and c.h(t) == 3 and c.conj(t, SA):
        return [c.P(SU), c.LP(10) + " joined by Saturn"]


@rule("bhaaskara_yoga", "Bhaskara Yoga", "The Moon is in the 12th from the Sun, Mercury in the 2nd from the Sun, and Jupiter in the 5th or 9th from the Moon.")
def _(c):
    if c.h(MO, c.sg[SU]) == 12 and c.h(ME, c.sg[SU]) == 2 and c.h(JU, c.sg[MO]) in (5, 9):
        return [c.Ps([SU, MO, ME, JU])]


@rule("vasumathi_yoga", "Vasumati Yoga", "Mercury, Jupiter and Venus all occupy upachaya houses (3, 6, 10, 11) counted from the Lagna, or all from the Moon.")
def _(c):
    b = (ME, JU, VE)
    for base, who in ((c.L, "the Lagna"), (c.sg[MO], "the Moon")):
        if all(c.h(p, base) in (3, 6, 10, 11) for p in b):
            return ["counted from %s in %s: " % (who, SIGNS[base]) + join("%s is in the %s" % (c.P(p), th(c.h(p, base))) for p in b)]


@rule("gandharva_yoga", "Gandharva Yoga", "The 10th lord in a trine from the 7th, the Lagna lord joined or aspected by Jupiter, the Sun exalted and the Moon in the 9th.")
def _(c):
    if c.h(c.lord(10)) in (3, 7, 11) and c.link(JU, c.lord(1)) and c.exalted(SU) and c.h(MO) == 9:
        return [c.LP(10), c.LP(1) + " is %s %s" % (c.how(JU, c.lord(1)), c.P(JU)), c.P(SU) + " is exalted", c.P(MO)]


@rule("go_yoga", "Go Yoga", "Jupiter is in its moolatrikona, joined by the 2nd lord, and the Lagna lord is exalted.")
def _(c):
    if c.mool(JU) and c.conj(c.lord(2), JU) and c.exalted(c.lord(1)):
        return [c.P(JU) + " in moolatrikona", c.LP(2) + " joins it", c.LP(1) + " is exalted"]


@rule("vidyut_yoga", "Vidyut Yoga", "The 11th lord, within one degree of its deepest exaltation, joins Venus and both are in a kendra from the Lagna lord.")
def _(c):
    e, ll = c.lord(11), c.lord(1)
    if c.exalted(e) and abs(c.deg[e] - DEEP[e]) <= 1 and c.conj(e, VE) and c.kendra_apart(e, ll):
        return [c.LP(11) + " at deep exaltation", "Venus joins it", "both are in a kendra from " + c.LP(1)]


@rule("chapa_yoga", "Chapa Yoga (exchange form)", "The 4th and 10th lords exchange signs and the Lagna lord is exalted.")
def _(c):
    if c.exchange(c.lord(4), c.lord(10)) and c.exalted(c.lord(1)):
        return [c.LP(4) + " exchanges signs with " + c.LP(10), c.LP(1) + " is exalted"]


@rule("pushkala_yoga", "Pushkala Yoga", "The Lagna lord is with the Moon; the Moon's sign lord is in a kendra and aspects the Lagna; a planet occupies the Lagna.")
def _(c):
    ll, d = c.lord(1), LORD[c.sg[MO]]
    if c.conj(ll, MO) and c.h(d) in KENDRA and c.asp_sign(d, c.L) and c.occ(1):
        return [c.LP(1) + " is with the Moon", "the Moon's sign lord %s aspects the Lagna from a kendra" % c.P(d), "the Lagna holds " + c.Ps(c.occ(1))]


@rule("makuta_yoga", "Makuta Yoga", "Jupiter is in the 9th from the 9th lord, a benefic is in the 9th from Jupiter, and Saturn is in the 10th.")
def _(c):
    n = c.lord(9); q = c.occ(9, [p for p in c.benefics() if p != JU], c.sg[JU])
    if n != JU and c.h(JU, c.sg[n]) == 9 and q and c.h(SA) == 10:
        return [c.P(JU) + " is 9th from " + c.LP(9), c.Ps(q) + " is 9th from Jupiter", c.P(SA)]


@rule("jaya_yoga", "Jaya Yoga", "The 10th lord is within one degree of its deepest exaltation and the 6th lord is debilitated.")
def _(c):
    t, s = c.lord(10), c.lord(6)
    if c.exalted(t) and abs(c.deg[t] - DEEP[t]) <= 1 and c.debil(s):
        return [c.LP(10) + " at deep exaltation", c.LP(6) + " is debilitated"]


def _own_dus(key, name, h):
    def fn(c):
        if c.h(c.lord(h)) == h:
            return [c.LP(h) + " stays in its own house"]
    RULES[key] = (name, "supportive", "The %s lord is in the %s." % (th(h), th(h)), fn)


_own_dus("harsha_yoga", "Harsha Yoga", 6)
_own_dus("sarala_yoga", "Sarala Yoga", 8)
_own_dus("vimala_yoga", "Vimala Yoga", 12)


@rule("rajalakshana_yoga", "Rajalakshana Yoga", "Jupiter, Venus, Mercury and the Moon are in kendras.")
def _(c):
    if all(c.h(p) in KENDRA for p in (JU, VE, ME, MO)):
        return [c.Ps([JU, VE, ME, MO])]


@rule("parijatha_yoga", "Parijata Yoga", "The sign lord of the Lagna lord, and the sign lord of that planet, are both in kendras or trines.")
def _(c):
    a = LORD[c.sg[c.lord(1)]]; b = LORD[c.sg[a]]
    if c.h(a) in KT and c.h(b) in KT:
        return [c.LP(1), "its sign lord " + c.P(a), "that planet's sign lord " + c.P(b)]


@rule("garuda_yoga", "Garuda Yoga", "The lord of the Moon's Navamsha is exalted, the birth is by day and the Moon is waxing.", "mixed")
def _(c):
    d = LORD[c.nav[MO]]
    if c.exalted(d) and c.day and c.waxing:
        return [c.nv(MO), c.P(d) + " is exalted", "the birth is by day with a waxing Moon"]


# ---------------------------------------------------------------- wealth combinations
def _dus_lord(key, name, h):
    def fn(c):
        if c.h(c.lord(h)) in DUS:
            return [c.LP(h) + ", one of the 6th, 8th or 12th"]
    RULES[key] = (name, "adverse", "The %s lord is in the 6th, 8th or 12th." % th(h), fn)


_dus_lord("dhur_yoga", "Dur Yoga", 10)
_dus_lord("dharidhra_yoga", "Daridra Yoga", 11)


def _daridra(key, text):
    def deco(fn):
        RULES[key] = ("Daridra Yoga", "adverse", text, fn)
        return fn
    return deco


def _maraka(c, p):
    return [q for q in dict.fromkeys((c.lord(2), c.lord(7))) if c.link(q, p)]


@_daridra("dharidhra_yoga_144", "The 12th and Lagna lords exchange signs and the 7th lord joins or aspects one of them.")
def _(c):
    a, ll, s = c.lord(12), c.lord(1), c.lord(7)
    if c.exchange(a, ll) and any(s != p and c.link(s, p) for p in (a, ll)):
        return [c.LP(12) + " exchanges signs with " + c.LP(1), c.LP(7) + " joins or aspects the pair"]


@_daridra("dharidhra_yoga_145", "The 6th and Lagna lords exchange signs and the Moon is aspected by the 2nd or 7th lord.")
def _(c):
    q = [p for p in dict.fromkeys((c.lord(2), c.lord(7))) if c.asp(p, MO)]
    if c.exchange(c.lord(6), c.lord(1)) and q:
        return [c.LP(6) + " exchanges signs with " + c.LP(1), c.P(MO) + " is aspected by " + c.Ps(q)]


@_daridra("dharidhra_yoga_146", "Ketu and the Moon are in the Lagna.")
def _(c):
    if c.h(KE) == 1 and c.h(MO) == 1:
        return [c.Ps([MO, KE])]


@_daridra("dharidhra_yoga_147", "The Lagna lord is in the 8th, joined or aspected by the 2nd or 7th lord.")
def _(c):
    ll = c.lord(1); q = _maraka(c, ll)
    if c.h(ll) == 8 and q:
        return [c.LP(1), "it is %s %s" % (c.how(q[0], ll), c.P(q[0]))]


@_daridra("dharidhra_yoga_148", "The Lagna lord is in the 6th, 8th or 12th with a malefic, and joined or aspected by the 2nd or 7th lord.")
def _(c):
    ll = c.lord(1); q = _maraka(c, ll); m = c.joined(ll, MALEFIC)
    if c.h(ll) in DUS and m and q:
        return [c.LP(1) + " with " + join(PN[p] for p in m), "it is %s %s" % (c.how(q[0], ll), c.P(q[0]))]


@_daridra("dharidhra_yoga_149", "The Lagna lord is joined with the 6th, 8th or 12th lord and aspected by a malefic.")
def _(c):
    ll = c.lord(1); j = [h for h in DUS if c.conj(c.lord(h), ll)]; m = c.aspecting(ll, MALEFIC)
    if j and m:
        return [c.LP(1) + " is joined by " + c.LP(j[0]), "it is aspected by " + c.Ps(m)]


@_daridra("dharidhra_yoga_150", "The 5th lord joins the 6th, 8th or 12th lord with no benefic joining or aspecting it.")
def _(c):
    f = c.lord(5); j = [h for h in DUS if c.conj(c.lord(h), f)]
    if j and not c.linked(f, (MO, ME, JU, VE)):
        return [c.LP(5) + " is joined by " + c.LP(j[0]), "no benefic joins or aspects it"]


@_daridra("dharidhra_yoga_151", "The 5th lord is in the 6th or 10th and aspected by the 2nd, 6th, 7th, 8th or 12th lord.")
def _(c):
    f = c.lord(5); j = [h for h in (2, 6, 7, 8, 12) if c.asp(c.lord(h), f)]
    if c.h(f) in (6, 10) and j:
        return [c.LP(5), "it is aspected by " + c.LP(j[0])]


@_daridra("dharidhra_yoga_152", "A natural malefic that owns neither the 9th nor the 10th is in the Lagna, joined or aspected by the 2nd or 7th lord.")
def _(c):
    for p in c.occ(1, MALEFIC):
        if p not in (c.lord(9), c.lord(10)):
            q = _maraka(c, p)
            if q:
                return [c.P(p), "it is %s %s, a 2nd or 7th lord" % (c.how(q[0], p), c.P(q[0]))]


@_daridra("dharidhra_yoga_153", "The Lagna lord and the Navamsha Lagna lord are in the 6th, 8th or 12th, each joined or aspected by the 2nd or 7th lord.")
def _(c):
    a, b = c.lord(1), LORD[c.NL]
    if all(c.h(p) in DUS and _maraka(c, p) for p in (a, b)):
        return [c.LP(1), "the Navamsha Lagna lord " + c.P(b), "each is joined or aspected by a 2nd or 7th lord"]


def _dhana(key, text, fn):
    RULES[key] = ("Dhana Yoga", "supportive", text, fn)


def _lag_dhana(key, p, signs, others, aspect_only=False):
    def fn(c):
        if c.L in signs and c.h(p) == 1 and all((c.asp(q, p) if aspect_only else c.link(q, p)) for q in others):
            return [c.P(p) + " in its own sign in the Lagna", join("%s %s" % (c.how(q, p), c.P(q)) for q in others)]
    _dhana(key, "%s in the Lagna in its own sign, %s %s." % (PN[p], "aspected by" if aspect_only else "joined or aspected by", join(PN[q] for q in others)), fn)


_lag_dhana("dhana_yoga_128", VE, (1, 6), (SA, ME))
_lag_dhana("dhana_yoga_127", JU, (8, 11), (ME, MA))
_lag_dhana("dhana_yoga_126", ME, (2, 5), (SA, VE))
_lag_dhana("dhana_yoga_125", MA, (0, 7), (MO, VE, SA))
_lag_dhana("dhana_yoga_124", MO, (3,), (JU, MA), True)
_lag_dhana("dhana_yoga_123", SU, (4,), (MA, JU))


def _fifth_dhana(key, p, five, eleven):
    def fn(c):
        if c.sign_of(5) in OWN[p] and c.h(five) == 5 and all(c.h(q) == 11 for q in eleven):
            return ["the 5th house is a sign of %s and holds it: %s" % (PN[p], c.P(p)), c.Ps(eleven)]
    _dhana(key, "The 5th is a sign of %s with %s in it, and %s %s in the 11th." % (PN[p], PN[five], join(PN[q] for q in eleven), "is" if len(eleven) == 1 else "are"), fn)


_fifth_dhana("dhana_yoga_122", JU, JU, (MA, MO))
_fifth_dhana("dhana_yoga_121", SU, SU, (JU, MO))
_fifth_dhana("dhana_yoga_120", SA, SA, (ME, MA))
_fifth_dhana("dhana_yoga_119", ME, ME, (MO, MA))
_fifth_dhana("dhana_yoga_118", VE, VE, (SA,))


@rule("bahudravyarjana_yoga", "Bahudravyarjana Yoga", "The Lagna lord is in the 2nd, the 2nd lord in the 11th and the 11th lord in the Lagna.")
def _(c):
    if c.h(c.lord(1)) == 2 and c.h(c.lord(2)) == 11 and c.h(c.lord(11)) == 1:
        return [c.LP(1), c.LP(2), c.LP(11)]


@rule("balya_dhana_yoga", "Balya Dhana Yoga", "The 2nd and 10th lords are together in a kendra, aspected by the lord of the Lagna lord's Navamsha.")
def _(c):
    a, b = c.lord(2), c.lord(10); d = LORD[c.nav[c.lord(1)]]
    if c.conj(a, b) and c.h(a) in KENDRA and c.asp(d, a):
        return [c.LP(2) + " joins " + c.LP(10) + " in a kendra", c.nv(c.lord(1)), "its lord " + c.P(d) + " aspects them"]


@rule("matrumooladdhana_yoga", "Matrumooladdhana Yoga", "The 2nd lord is joined with the 4th lord.")
def _(c):
    if c.conj(c.lord(2), c.lord(4)):
        return [c.LP(2) + " is joined with " + c.LP(4)]


@rule("ayatnadhanalabha_yoga", "Ayatnadhanalabha Yoga", "The Lagna lord and the 2nd lord exchange houses.")
def _(c):
    if c.exchange(c.lord(1), c.lord(2)):
        return [c.LP(1) + " exchanges signs with " + c.LP(2)]


@rule("yukthi_samanwithavagmi_yoga_154", "Yukthi Samanwithavagmi Yoga", "The 2nd lord joins a benefic in a kendra or trine, or is exalted and joined with Jupiter.")
def _(c):
    s = c.lord(2); q = c.joined(s, c.benefics())
    if q and c.h(s) in KT:
        return [c.LP(2) + " joined by " + join(PN[p] for p in q)]
    if c.exalted(s) and c.conj(s, JU):
        return [c.LP(2) + " is exalted and joined by Jupiter"]


@rule("sumukha_yoga", "Sumukha Yoga", "Jupiter or Venus occupies the 2nd and no malefic is there.")
def _(c):
    o = c.occ(2, (JU, VE))
    if o and not c.occ(2, MALEFIC):
        return [c.Ps(o) + " with no malefic beside"]


@rule("durmukha_yoga", "Durmukha Yoga", "Saturn, Rahu or Ketu occupies the 2nd, and the 2nd lord is debilitated or joined by a malefic.", "adverse")
def _(c):
    o = c.occ(2, (SA, RA, KE)); s = c.lord(2); m = c.joined(s, MALEFIC)
    if o and (c.debil(s) or m):
        return [c.Ps(o), c.LP(2) + (" is debilitated" if c.debil(s) else " is joined by " + join(PN[p] for p in m))]


@rule("bhratruvriddhi_yoga", "Bhratruvriddhi Yoga", "The 3rd lord or Mars is joined with a benefic.")
def _(c):
    for p, w in ((c.lord(3), c.LP(3)), (MA, c.P(MA))):
        q = c.joined(p, c.benefics())
        if q:
            return [w + " is joined by " + join(PN[x] for x in q)]


@rule("yuddhatpoorvadridhachitta_yoga", "Yuddhatpoorvadridhachitta Yoga", "The exalted 3rd lord is joined with a malefic in a movable sign or Navamsha.")
def _(c):
    t = c.lord(3); m = c.joined(t, MALEFIC)
    if c.exalted(t) and m and (c.sg[t] in MOVABLE or c.nav[t] in MOVABLE):
        return [c.LP(3) + " is exalted and joined by " + join(PN[p] for p in m), "its sign or Navamsha is movable"]


@rule("parakrama_yoga", "Parakrama Yoga", "The 3rd lord is in a benefic Navamsha and joined or aspected by a benefic, and Mars is in a benefic's sign.")
def _(c):
    t = c.lord(3); q = c.linked(t, [p for p in c.benefics() if p != t])
    if LORD[c.nav[t]] in (ME, JU, VE) and q and LORD[c.sg[MA]] in (ME, JU, VE):
        return [c.LP(3), c.nv(t), "it is %s %s" % (c.how(q[0], t), c.P(q[0])), c.P(MA) + ", a benefic's sign"]


@rule("satkathadisravana_yoga", "Satkathadisravana Yoga", "The 3rd is a benefic's sign aspected by a benefic; the 3rd lord is in a benefic Navamsha and joined or aspected by a benefic.")
def _(c):
    t = c.lord(3); a = [p for p in c.benefics() if c.asp_sign(p, c.sign_of(3))]; q = c.linked(t, [p for p in c.benefics() if p != t])
    if LORD[c.sign_of(3)] in (ME, JU, VE) and a and LORD[c.nav[t]] in (ME, JU, VE) and q:
        return ["the 3rd house is %s, aspected by %s" % (SIGNS[c.sign_of(3)], c.Ps(a)), c.LP(3), c.nv(t), "it is %s %s" % (c.how(q[0], t), c.P(q[0]))]


# ---------------------------------------------------------------- home, relatives, mind, status
@rule("utthama_graha_yoga", "Uttama Griha Yoga", "The 4th lord is in a kendra or trine, joined by a benefic and aspected by a benefic.")
def _(c):
    f = c.lord(4); b = [p for p in c.benefics() if p != f]; j, a = c.joined(f, b), c.aspecting(f, b)
    if c.h(f) in KT and j and a:
        return [c.LP(4), "joined by " + join(PN[p] for p in j), "aspected by " + c.Ps(a)]


@rule("vichitra_saudha_prakara_yoga", "Vichitra Saudha Prakara Yoga", "The 4th and 10th lords are together with Saturn and Mars.")
def _(c):
    s = {c.sg[p] for p in (c.lord(4), c.lord(10), SA, MA)}
    if len(s) == 1:
        return [c.LP(4) + ", " + c.LP(10) + ", Saturn and Mars share one sign"]


def _ayatna(key, name, text):
    def deco(fn):
        RULES[key] = (name, "supportive", text, fn)
        return fn
    return deco


@_ayatna("ayatna_griha_prapta_yoga_189", "Ayatna Griha Prapta Yoga", "The Lagna and 7th lords are each in the Lagna or 4th and each aspected by a benefic.")
def _(c):
    a, b = c.lord(1), c.lord(7)
    q = {p: c.aspecting(p, [x for x in c.benefics() if x != p]) for p in (a, b)}
    if all(c.h(p) in (1, 4) and q[p] for p in (a, b)):
        return [c.LP(1), c.LP(7), "aspected by " + c.Ps(sorted(set(q[a] + q[b])))]


@_ayatna("ayatna_griha_prapta_yoga_190", "Ayatna Griha Prapta Yoga", "The 9th lord is in a kendra and the 4th lord is exalted, in moolatrikona or in its own sign.")
def _(c):
    f = c.lord(4)
    if c.h(c.lord(9)) in KENDRA and (c.exalted(f) or c.own(f) or c.mool(f)):
        return [c.LP(9), "%s is %s" % (c.LP(4), c.dignity(f) if (c.exalted(f) or c.own(f)) else "in moolatrikona")]


@rule("grihanasa_yoga_191", "Grihanasa Yoga", "The 4th lord is in the 12th and aspected by a malefic.", "adverse")
def _(c):
    f = c.lord(4); a = c.aspecting(f, MALEFIC)
    if c.h(f) == 12 and a:
        return [c.LP(4), "aspected by " + c.Ps(a)]


@rule("grihanasa_yoga_192", "Grihanasa Yoga", "The lord of the Navamsha held by the 4th lord is in the 12th.", "adverse")
def _(c):
    d = LORD[c.nav[c.lord(4)]]
    if c.h(d) == 12:
        return [c.LP(4), c.nv(c.lord(4)) + " whose lord is " + c.P(d)]


@rule("bandhu_pujya_yoga_193", "Bandhu Pujya Yoga", "A benefic 4th lord is aspected by another benefic and Mercury is in the Lagna.")
def _(c):
    f = c.lord(4); a = c.aspecting(f, c.benefics())
    if f in c.benefics() and a and c.h(ME) == 1:
        return [c.LP(4), "aspected by " + c.Ps(a), c.P(ME)]


@rule("bandhu_pujya_yoga_194", "Bandhu Pujya Yoga", "Jupiter occupies or aspects the 4th house, or joins or aspects the 4th lord.")
def _(c):
    if c.h(JU) == 4 or c.asp_sign(JU, c.sign_of(4)):
        return [c.P(JU) + (" occupies" if c.h(JU) == 4 else " aspects") + " the 4th house"]
    if c.link(JU, c.lord(4)):
        return [c.LP(4) + " is %s %s" % (c.how(JU, c.lord(4)), c.P(JU))]


@rule("bandhubhisthyaktha_yoga", "Bandhubhisthyaktha Yoga", "The 4th lord is joined with a malefic, debilitated or in an enemy sign.", "adverse")
def _(c):
    f = c.lord(4); why = []
    m = c.joined(f, MALEFIC)
    if m:
        why.append("joined by " + join(PN[p] for p in m))
    if c.debil(f):
        why.append("debilitated")
    elif c.enemy_sign(f) and not c.exalted(f):
        why.append("in an enemy sign")
    if why:
        return [c.LP(4) + " is " + join(why)]


@rule("kapata_yoga_202", "Kapata Yoga", "A malefic is in the 4th, and the 4th lord is joined or aspected by a malefic or hemmed between malefics.", "adverse")
def _(c):
    o = c.occ(4, MALEFIC); f = c.lord(4); q = c.linked(f, MALEFIC)
    hem = c.occ(2, MALEFIC, c.sg[f]) and c.occ(12, MALEFIC, c.sg[f])
    if o and (q or hem):
        return [c.Ps(o) + " in the 4th", c.LP(4) + (" is %s %s" % (c.how(q[0], f), PN[q[0]]) if q else " is hemmed between malefics")]


@rule("kapata_yoga_203", "Kapata Yoga", "Saturn, Mars, Rahu and a malefic 10th lord are in the 4th, and the 10th lord is aspected by a malefic.", "adverse")
def _(c):
    t = c.lord(10); a = c.aspecting(t, MALEFIC)
    if t in (SU, MA, SA) and all(c.h(p) == 4 for p in (SA, MA, RA, t)) and a:
        return [c.Ps(sorted({SA, MA, RA, t})), "the 10th lord is aspected by " + c.Ps(a)]


@rule("nishkapata_yoga_205", "Nishkapata Yoga", "The 4th holds a benefic or a planet in its exaltation, own or friendly sign, or the 4th is a benefic's sign.")
def _(c):
    o = [p for p in c.occ(4, SEVEN) if p in c.benefics() or c.exalted(p) or c.own(p) or c.friendly_sign(p)]
    if o:
        return [c.Ps(o) + " occupies the 4th house with the standing the rule asks for"]
    s = c.sign_of(4)
    if LORD[s] in (JU, VE, ME):
        return ["the 4th house is %s, a sign of %s" % (SIGNS[s], PN[LORD[s]])]


@rule("nishkapata_yoga_206", "Nishkapata Yoga", "The Lagna lord is in the 4th, joined or aspected by a benefic.")
def _(c):
    ll = c.lord(1); q = c.linked(ll, [p for p in c.benefics() if p != ll])
    if c.h(ll) == 4 and q:
        return [c.LP(1), "it is %s %s" % (c.how(q[0], ll), c.P(q[0]))]


@rule("matru_satrutwa_yoga", "Matru Satrutwa Yoga", "Mercury rules both the Lagna and the 4th and is joined or aspected by a malefic.", "adverse")
def _(c):
    q = c.linked(ME, MALEFIC)
    if c.lord(1) == ME and c.lord(4) == ME and q:
        return ["Mercury rules the Lagna and the 4th", "%s is %s %s" % (c.P(ME), c.how(q[0], ME), c.P(q[0]))]


@rule("matru_sneha_yoga", "Matru Sneha Yoga", "The Lagna and 4th share a lord, or their lords are natural friends of each other, or both lords are aspected by benefics.")
def _(c):
    a, b = c.lord(1), c.lord(4)
    if a == b:
        return ["%s rules both the Lagna and the 4th" % PN[a], c.P(a)]
    if b in FRIENDS[a] and a in FRIENDS[b]:
        return [c.LP(1) + " and " + c.LP(4) + " are natural friends"]
    q = [c.aspecting(p, [x for x in c.benefics() if x != p]) for p in (a, b)]
    if all(q):
        return [c.LP(1) + " and " + c.LP(4) + " are aspected by " + c.Ps(sorted(set(q[0] + q[1])))]


@rule("vahana_yoga_209", "Vahana Yoga", "The Lagna lord is in the 4th, 9th or 11th.")
def _(c):
    if c.h(c.lord(1)) in (4, 9, 11):
        return [c.LP(1)]


@rule("vahana_yoga_210", "Vahana Yoga", "The 4th lord is exalted and the lord of that sign is in a kendra or trine.")
def _(c):
    f = c.lord(4)
    if c.exalted(f) and c.h(LORD[c.sg[f]]) in KT:
        return [c.LP(4) + " is exalted", "the sign lord " + c.P(LORD[c.sg[f]])]


@rule("buddhimaturya_yoga", "Buddhimaturya Yoga", "A benefic 5th lord is aspected by another benefic or placed in a benefic's sign.")
def _(c):
    f = c.lord(5); a = c.aspecting(f, c.benefics())
    if f in c.benefics():
        if a:
            return [c.LP(5), "aspected by " + c.Ps(a)]
        if LORD[c.sg[f]] in (JU, VE, ME):
            return [c.LP(5) + " is in a benefic's sign"]


@rule("theevrabuddhi_yoga", "Theevrabuddhi Yoga", "A benefic 5th lord falls in the Navamsha Lagna sign, and the Navamsha Lagna lord is a benefic or aspected by one.")
def _(c):
    f = c.lord(5); d = LORD[c.NL]
    if f in c.benefics() and c.nav[f] == c.NL and (d in c.benefics() or c.aspecting(d, c.benefics())):
        return [c.LP(5), c.nv(f) + ", the Navamsha Lagna", "its lord is %s" % c.P(d)]


@rule("satkalatra_yoga", "Satkalatra Yoga", "The 7th lord or Venus is joined or aspected by Jupiter or Mercury.")
def _(c):
    for p, w in ((c.lord(7), c.LP(7)), (VE, c.P(VE))):
        q = c.linked(p, (JU, ME))
        if q:
            return [w + " is %s %s" % (c.how(q[0], p), c.P(q[0]))]


@rule("bhaagya_yoga", "Bhagya Yoga", "A strong benefic in the Lagna, 3rd or 5th aspects the 9th.")
def _(c):
    for p in c.benefics():
        if c.h(p) in (1, 3, 5) and c.strong(p) and c.asp_sign(p, c.sign_of(9)):
            return ["%s is strong and aspects the 9th house" % c.P(p)]


@rule("dhatrutwa_yoga", "Dhatrutwa Yoga", "The 9th lord is exalted and aspected by a benefic, and a benefic occupies the 9th.")
def _(c):
    n = c.lord(9); a = c.aspecting(n, [p for p in c.benefics() if p != n]); o = c.occ(9, c.benefics())
    if c.exalted(n) and a and o:
        return [c.LP(9) + " is exalted", "aspected by " + c.Ps(a), c.Ps(o) + " in the 9th"]


@rule("apakeerthi_yoga", "Apakeerthi Yoga", "The Sun and Saturn are in the 10th, each in a malefic's Navamsha or aspected by a malefic.", "adverse")
def _(c):
    if c.h(SU) == 10 and c.h(SA) == 10 and all(LORD[c.nav[p]] in (SU, MA, SA) or c.aspecting(p, (MA,)) for p in (SU, SA)):
        return [c.Ps([SU, SA]), "each is in a malefic's Navamsha or under a malefic aspect"]


@rule("nishturabhashi_yoga", "Nishturabhashi Yoga", "The Moon is with Saturn without Jupiter joining or aspecting it.", "adverse")
def _(c):
    if c.conj(MO, SA) and not c.link(JU, MO):
        return [c.P(MO) + " joined by Saturn without Jupiter's support"]


def _arudha_sign(c, house):
    s = c.sign_of(house)
    if s in (7, 10):
        return None
    ls = c.sg[LORD[s]]
    a = (ls + (ls - s)) % 12
    if (a - s) % 12 in (0, 6):
        a = (a + 9) % 12
    return a


@rule("rajabhrashta_yoga", "Rajabhrashta Yoga", "The lords of the Arudha Lagna and of the Arudha of the 12th are together.", "adverse")
def _(c):
    a, b = _arudha_sign(c, 1), _arudha_sign(c, 12)
    if a is None or b is None or a in (7, 10) or b in (7, 10):
        return None   # Scorpio and Aquarius have two lords in this method; left out
    if c.conj(LORD[a], LORD[b]):
        return ["the Arudha Lagna is %s and the Arudha of the 12th is %s" % (SIGNS[a], SIGNS[b]), "their lords %s are together" % c.Ps([LORD[a], LORD[b]])]


@rule("raja_bhanga_yoga_298", "Raja Bhanga Yoga", "With a Leo Lagna, exalted Saturn is in the Aries Navamsha or aspected by a benefic.", "adverse")
def _(c):
    a = c.aspecting(SA, c.benefics())
    if c.L == 4 and c.exalted(SA) and (c.nav[SA] == 0 or a):
        return [c.lagna(), c.P(SA) + " is exalted", c.nv(SA) if c.nav[SA] == 0 else "aspected by " + c.Ps(a)]


@rule("raja_bhanga_yoga_299", "Raja Bhanga Yoga", "The Sun is in the 10th degree of Libra.", "adverse")
def _(c):
    if c.sg[SU] == 6 and 9 <= c.deg[SU] < 10:
        return [c.P(SU) + " at %d degrees %02d minutes" % (int(c.deg[SU]), int(c.deg[SU] % 1 * 60))]


# ---------------------------------------------------------------- forms quoted from B.V. Raman where the short printed summary differs or is silent
@rule("marud_yoga", "Marud Yoga", "Jupiter is in the 5th or 9th from Venus, the Moon in the 5th from Jupiter, and the Sun in a kendra from the Moon.")
def _(c):
    if c.h(JU, c.sg[VE]) in (5, 9) and c.h(MO, c.sg[JU]) == 5 and c.kendra_apart(SU, MO):
        return [c.P(JU) + " is in a trine from " + c.P(VE), c.P(MO) + " is 5th from Jupiter", c.P(SU) + " is in a kendra from the Moon"]


@rule("budha_yoga", "Budha Yoga", "Jupiter is in the Lagna, the Moon in a kendra, Rahu in the 2nd from the Moon, and the Sun and Mars in the 3rd from Rahu.")
def _(c):
    if c.h(JU) == 1 and c.h(MO) in KENDRA and c.h(RA, c.sg[MO]) == 2 and c.h(SU, c.sg[RA]) == 3 and c.h(MA, c.sg[RA]) == 3:
        return [c.Ps([JU, MO]), c.P(RA) + " is 2nd from the Moon", c.Ps([SU, MA]) + " are 3rd from Rahu"]


@rule("vakchalana_yoga", "Vakchalana Yoga", "The 2nd lord is the Sun, Mars or Saturn, falls in a Navamsha ruled by one of them, and no benefic occupies or aspects the 2nd.", "adverse")
def _(c):
    s = c.lord(2)
    if s in (SU, MA, SA) and LORD[c.nav[s]] in (SU, MA, SA) and not c.occ(2, c.benefics()) and not any(c.asp_sign(p, c.sign_of(2)) for p in c.benefics()):
        return [c.LP(2), c.nv(s), "no benefic occupies or aspects the 2nd house"]


@rule("parannabhojana_yoga", "Parannabhojana Yoga", "The 2nd lord is debilitated or in an enemy's Navamsha, and is aspected by a debilitated planet.", "adverse")
def _(c):
    s = c.lord(2); q = [p for p in SEVEN if c.debil(p) and c.asp(p, s)]
    enemy_nav = LORD[c.nav[s]] in ENEMIES[s]
    if (c.debil(s) or enemy_nav) and q:
        return [c.LP(2) + (" is debilitated" if c.debil(s) else " is in an enemy's Navamsha (%s)" % SIGNS[c.nav[s]]), "it is aspected by the debilitated " + c.Ps(q)]


@rule("sraddhannabhuktha_yoga", "Sraddhannabhuktha Yoga", "The 2nd lord is joined with both Saturn and the 8th lord.", "adverse")
def _(c):
    s, e = c.lord(2), c.lord(8)
    if e != SA and c.conj(s, SA) and c.conj(s, e):
        return [c.LP(2) + " is joined by Saturn and " + c.LP(8)]


@rule("asatyavadi_yoga", "Asatyavadi Yoga", "The 2nd lord is in a sign of Mars or Saturn, with malefics both in a kendra and in the 5th or 9th.", "adverse")
def _(c):
    s = c.lord(2)
    k = [p for p in MALEFIC if c.h(p) in KENDRA]; t = [p for p in MALEFIC if c.h(p) in (5, 9)]
    if LORD[c.sg[s]] in (MA, SA) and k and t:
        return [c.LP(2) + ", a sign of " + PN[LORD[c.sg[s]]], c.Ps(k) + " in a kendra", c.Ps(t) + " in a trine"]


@rule("koorma_yoga", "Kurma Yoga", "Benefics in own, exaltation or friendly signs fill the 5th, 6th and 7th, or fill the 1st, 3rd and 11th.")
def _(c):
    for houses in ((5, 6, 7), (1, 3, 11)):
        g = [[p for p in c.occ(h, c.benefics()) if c.own(p) or c.exalted(p) or c.friendly_sign(p)] for h in houses]
        if all(g):
            return [c.Ps([p for x in g for p in x]) + " fill houses %s in friendly, own or exaltation signs" % join(str(h) for h in houses)]


@rule("kulavardhana_yoga", "Kulavardhana Yoga", "Each of the seven planets is in the 5th sign from the Lagna, from the Moon or from the Sun.")
def _(c):
    fifth = {c.sign_of(5), (c.sg[MO] + 4) % 12, (c.sg[SU] + 4) % 12}
    if c.signs() <= fifth:
        return ["the 5th signs from the Lagna, Moon and Sun are %s, and all seven planets are in them" % join(SIGNS[x] for x in sorted(fifth)), _all7(c)]


@rule("harihara_brahma_yoga", "Harihara Brahma Yoga", "Mercury, Jupiter and Venus in the 8th or 12th from the 2nd lord; or Jupiter, the Moon and Mercury in the 4th, 8th or 9th from the 7th lord; or the Sun, Venus and Mars in the 4th, 10th or 11th from the Lagna lord.")
def _(c):
    for h, planets, places in ((2, (ME, JU, VE), (8, 12)), (7, (JU, MO, ME), (4, 8, 9)), (1, (SU, VE, MA), (4, 10, 11))):
        base = c.lord(h)
        if all(p != base and c.h(p, c.sg[base]) in places for p in planets):
            return [c.LP(h), "counted from it, " + join("%s is in the %s" % (c.P(p), th(c.h(p, c.sg[base]))) for p in planets)]


@rule("vanchana_chora_bheethi_yoga", "Vanchana Chora Bheethi Yoga", "The Lagna lord is joined with Saturn, Rahu or Ketu.", "adverse")
def _(c):
    ll = c.lord(1); q = c.joined(ll, (SA, RA, KE))
    if q:
        return [c.LP(1) + " is joined by " + join(PN[p] for p in q)]


# ---------------------------------------------------------------- keys handled elsewhere, left out, or hidden
ALIASES = {"srik_yoga": "maalaa_yoga", "ishu_yoga": "sara_yoga", "nav_yoga": "naukaa_yoga", "veenaa_yoga": "vallaki_yoga",
           "daama_yoga": "dama_yoga", "kedaara_yoga": "kedara_yoga", "soola_yoga": "sula_yoga", "kalanidhi_yoga": "kalaanidhi_yoga",
           "sreenatha_yoga": "sreenaatha_yoga"}

# Classical result is a disease, injury, body or mind condition, death or lifespan, curse, sexual conduct, confinement,
# or a statement about having, losing or numbering children, siblings or spouse. Never listed.
OUT_OF_SCOPE = set("""andha_yoga andha_yoga_288 andha_yoga_289 angaheena_yoga bahu_sthree_yoga bhaga_chumbana_yoga bharyasahavyabhichara_yoga
bhraathru_saapa_sutakshaya_yoga dhurmarana_yoga galakarna_yoga guhyaroga_yoga jananatpurvam_pitru_marana_yoga jara_yoga jarajaputra_yoga
kaalanirdesat_puthranaasa_yoga_229 kaalanirdesat_puthranaasa_yoga_230 karascheda_yoga kshayaroga_yoga kushtaroga_yoga_268 kushtaroga_yoga_269
maathru_saapa_sutakshaya_yoga mathibhramana_yoga_291 mathibhramana_yoga_292 mathibhramana_yoga_293 mathibhramana_yoga_294 mathibhramana_yoga_variation
matrudeerghayur_yoga_196 matrudeerghayur_yoga_197 matrunasa_yoga_198 matrunasa_yoga_199 mooka_yoga netranasa_yoga pisacha_grastha_yoga
pithru_saapa_sutakshaya_yoga pittharoga_yoga pretha_saapa_yoga rogagrastha_yoga sarpaganda_yoga sarpasaapa_yoga_212 sarpasaapa_yoga_213
sarpasaapa_yoga_214 sarpasaapa_yoga_215 sirachcheda_yoga sisnavyadhi_yoga sodaranasa_yoga swetakushta_yoga vaatharoga_yoga vishaprayoga_yoga
vrana_yoga yuddha_marana_yoga
anapathya_yoga aputhra_yoga putrakalatraheena_yoga vamsacheda_yoga eka_puthra_yoga bahu_puthra_yoga_220 bahu_puthra_yoga_221 dattha_puthra_yoga_222
dattha_puthra_yoga_223 suputhra_yoga kaalanirdesat_puthra_yoga_227 kaalanirdesat_puthra_yoga_228 ekabhagini_yoga dwadasa_sahodara_yoga
sapthasankhya_sahodara_yoga sareera_soukhya_yoga dehapushti_yoga dehasthoulya_yoga_114 dehasthoulya_yoga_115 dehasthoulya_yoga_116
krisanga_yoga_112 krisanga_yoga_113 khalwata_yoga buddhi_jada_yoga jada_yoga bhandhana_yoga""".split())

_V = "needs a divisional strength grade (such as Vaiseshikamsa, Parvatamsa or own varga) whose set of charts differs between traditions"
_S = "needs a Shashtiamsa quality or Mandi, which differ between traditions"
_D = "the printed rule and the other classical statement of this yoga do not agree, and it could not be settled"
HIDDEN = {
    "yukthi_samanwithavagmi_yoga_155": _V, "thrikaala_gnana_yoga": _V, "yuddha_praveena_yoga": _V, "bhojana_soukhya_yoga": _V, "annadana_yoga": _V,
    "putramooladdhana_yoga": _V, "shatrumooladdhana_yoga": _V, "kalatramooladdhana_yoga": _V, "bhratrumooladdhanaprapti_yoga": _V, "parihasaka_yoga": _V,
    "yuddhatpaschaddrudha_yoga": _S, "kapata_yoga_204": _S,
    "madhya_vayasi_dhana_yoga": _D, "anthya_vayasi_dhana_yoga": _D,
    "amaranantha_dhana_yoga": "the classical statement (several planets in the 2nd with strong wealth givers) fixes no number or strength test, and the printed summary says something else",
    "swaveeryaddhana_yoga": "needs the single strongest planet of the chart, which depends on the strength system used",
}


@rule("sada_sanchara_yoga", "Sada Sanchara Yoga", "The Lagna lord is in a movable sign.", "mixed")
def _(c):
    if c.sg[c.lord(1)] in MOVABLE:
        return [c.LP(1) + ", a movable sign"]


@rule("mahabhagya_yoga", "Mahabhagya Yoga", "A man born by day with Lagna, Sun and Moon in odd signs, or a woman born by night with all three in even signs.", "conditional")
def _(c):
    par = {c.L % 2, c.sg[SU] % 2, c.sg[MO] % 2}
    if len(par) == 1:
        odd = par == {0}
        if odd == c.day:
            return ["counts only if the birth is %s" % ("male" if odd else "female"), c.lagna(),
                    "%s and %s are also in %s signs" % (c.P(SU), c.P(MO), "odd" if odd else "even"), "the birth is by %s" % ("day" if odd else "night")]


def evaluate(c):
    """{canonical key: formation sentence} for every settled rule that is true in this chart."""
    out = {}
    for k, (_n, _nat, _t, fn) in RULES.items():
        facts = fn(c)
        if facts:
            s = "; ".join(facts)
            out[k] = "In this chart, " + s + "."
    return out


# Check levels. Set from book_cases.py (worked examples shipped with the library's tests) and raja_check.py; test_yogas.py recomputes them.
#   matched_worked_examples : every usable example agrees and at least one of them is a chart where the combination is present
#   traditions_differ       : at least one usable example reads the rule differently; the formation text states the rule followed
#   rule_applied            : the stated classical rule is applied to this chart; no usable example confirms it
MATCHED = set("""adhi_yoga amsaavatara_yoga anaphaa_yoga asatyavadi_yoga ayatnadhanalabha_yoga bahudravyarjana_yoga bandhubhisthyaktha_yoga bhaagya_yoga bhaaskara_yoga budha_yoga chandra_mangala_yoga chatussagara_yoga dama_yoga devendra_yoga dharidhra_yoga dharidhra_yoga_145 dharidhra_yoga_146 dharidhra_yoga_147 dharidhra_yoga_148 dharidhra_yoga_149 dharidhra_yoga_150 dharidhra_yoga_151 dharidhra_yoga_152 dhatrutwa_yoga dhur_yoga duradhara_yoga durmukha_yoga gaja_kesari_yoga gandharva_yoga gola_yoga guru_mangala_yoga harsha_yoga indra_yoga kahala_yoga kalaanidhi_yoga kedara_yoga kemadruma_yoga khadga_yoga kulavardhana_yoga marud_yoga matru_satrutwa_yoga matrumooladdhana_yoga matsya_yoga mridanga_yoga nishturabhashi_yoga paasa_yoga parannabhojana_yoga parvata_yoga raja_bhanga_yoga_299 rajalakshana_yoga ravi_yoga saarada_yoga sarala_yoga saraswathi_yoga siva_yoga sreenaatha_yoga subha_yoga sula_yoga sumukha_yoga trilochana_yoga utthama_graha_yoga vallaki_yoga vanchana_chora_bheethi_yoga vichitra_saudha_prakara_yoga vidyut_yoga vimala_yoga yuga_yoga yukthi_samanwithavagmi_yoga_154""".split())
DIFFERS = set("""bheri_yoga bhratruvriddhi_yoga brahma_yoga buddhimaturya_yoga chaamara_yoga chapa_yoga dharidhra_yoga_144 hara_yoga kusuma_yoga lagnaadhi_yoga lakshmi_yoga makuta_yoga matru_sneha_yoga pushkala_yoga rajabhrashta_yoga sada_sanchara_yoga sankha_yoga satkalatra_yoga satkathadisravana_yoga sraddhannabhuktha_yoga sunaphaa_yoga vasumathi_yoga""".split())
RAJA_LEVEL = {"Raja Yoga": "matched_worked_examples", "Neecha Bhanga Raja Yoga": "matched_worked_examples", "Viparita Raja Yoga": "rule_applied"}
LEVEL_ORDER = ("matched_worked_examples", "rule_applied", "traditions_differ")


def level(key):
    return "matched_worked_examples" if key in MATCHED else "traditions_differ" if key in DIFFERS else "rule_applied"


# BASE: % of 6,000 random charts (1940 to 2025, latitudes 60S to 60N) in which each named combination is formed. See measure.py.
BASE = {"Adhi Yoga": 4.9, "Amala Yoga": 18.8, "Anapha Yoga": 32.9, "Asatyavadi Yoga": 14.7, "Asubha Yoga": 24.8, "Ayatna Griha Prapta Yoga": 7.7, "Ayatnadhanalabha Yoga": 2.0, "Bandhu Pujya Yoga": 51.5, "Bandhubhisthyaktha Yoga": 59.3, "Bhadra Yoga (Pancha Mahapurusha)": 5.5, "Bhagya Yoga": 7.9, "Bharati Yoga": 2.1, "Bheri Yoga": 1.9, "Bhratruvriddhi Yoga": 36.0, "Brahma Yoga": 4.7, "Buddhimaturya Yoga": 23.4, "Chamara Yoga": 5.4, "Chandra Mangala Yoga": 8.6, "Chatussagara Yoga": 0.7, "Dama Yoga": 20.4, "Daridra Yoga": 51.2, "Dhana Yoga": 0.7, "Dur Yoga": 25.5, "Duradhara Yoga": 10.8, "Durmukha Yoga": 11.4, "Gaja Kesari Yoga": 3.6, "Garuda Yoga": 2.3, "Grihanasa Yoga": 11.3, "Guru Mangala Yoga": 18.0, "Hamsa Yoga (Pancha Mahapurusha)": 8.2, "Harihara Brahma Yoga": 1.9, "Harsha Yoga": 8.4, "Kahala Yoga": 10.9, "Kalanidhi Yoga": 0.6, "Kalpadruma Yoga": 4.5, "Kapata Yoga": 25.1, "Kedara Yoga": 27.2, "Kemadruma Yoga": 3.3, "Lakshmi Yoga": 0.9, "Mahabhagya Yoga": 12.5, "Malavya Yoga (Pancha Mahapurusha)": 10.3, "Matru Satrutwa Yoga": 7.5, "Matru Sneha Yoga": 46.0, "Matrumooladdhana Yoga": 14.3, "Mridanga Yoga": 5.5, "Neecha Bhanga Raja Yoga": 37.7, "Nipuna (Budha Aditya) Yoga": 51.2, "Nishkapata Yoga": 65.1, "Nishturabhashi Yoga": 5.8, "Parakrama Yoga": 10.8, "Parannabhojana Yoga": 1.6, "Parijata Yoga": 34.8, "Parvata Yoga": 4.0, "Pasa Yoga": 43.5, "Raja Bhanga Yoga": 0.6, "Raja Yoga": 86.0, "Rajabhrashta Yoga": 5.8, "Rajalakshana Yoga": 0.8, "Ruchaka Yoga (Pancha Mahapurusha)": 7.9, "Sada Sanchara Yoga": 33.4, "Sakata Yoga": 8.7, "Sankha Yoga": 7.3, "Sarala Yoga": 8.5, "Saraswati Yoga": 9.4, "Sasa Yoga (Pancha Mahapurusha)": 9.2, "Satkalatra Yoga": 66.6, "Satkathadisravana Yoga": 2.6, "Sraddhannabhuktha Yoga": 0.7, "Subha Yoga": 9.7, "Sula Yoga": 5.1, "Sumukha Yoga": 8.4, "Sunapha Yoga": 32.2, "Theevrabuddhi Yoga": 2.0, "Trilochana Yoga": 0.7, "Ubhayachari Yoga": 34.5, "Uttama Griha Yoga": 1.2, "Vahana Yoga": 28.2, "Vakchalana Yoga": 9.1, "Vallaki (Veena) Yoga": 1.9, "Vanchana Chora Bheethi Yoga": 23.4, "Vasumati Yoga": 8.2, "Vesi Yoga": 61.9, "Vichitra Saudha Prakara Yoga": 0.7, "Vimala Yoga": 8.4, "Viparita Raja Yoga": 56.6, "Vishnu Yoga": 0.8, "Vosi Yoga": 61.9, "Yuddhatpoorvadridhachitta Yoga": 2.5, "Yukthi Samanwithavagmi Yoga": 10.6}


def yoga_lists(c):
    groups = {"supportive": {}, "adverse": {}, "mixed": {}, "conditional": {}}
    for k, here in evaluate(c).items():
        name, nature, text, _fn = RULES[k]
        g = groups[nature]
        lv = level(k)
        if name in g:                       # one entry per name; further forms are added to it
            g[name]["formed_here"] += " Also: " + here
            g[name]["formation"] += " Or: " + text
            old = g[name]["check_level"]
            if lv != old:       # a name with several forms carries the more cautious level
                g[name]["check_level"] = "traditions_differ" if "traditions_differ" in (lv, old) else "rule_applied"
        else:
            g[name] = {"chart": "D1", "formation": text, "formed_here": here, "independently_verified": lv == "matched_worked_examples", "check_level": lv,
                       "found_in_pct_of_charts": BASE.get(name, "<0.5")}
            if nature == "mixed":
                g[name]["nature"] = "mixed"
    for e in raja_yogas(c):             # Raja, Neecha Bhanga and Viparita forms of the main chart, listed here under their own names
        if not e["chart"].startswith("D1"):
            continue
        name = "Raja Yoga" if e["yoga"] in ("raja_yoga", "dharma_karmadhipati_raja_yoga") else e["name"].split(" (")[0]
        g = groups["supportive"]
        if name in g:
            g[name]["formed_here"] += " Also: " + e["formed_here"]
        else:
            g[name] = {"chart": "D1", "formation": e["description"], "formed_here": e["formed_here"], "independently_verified": True,
                       "check_level": RAJA_LEVEL[name], "found_in_pct_of_charts": BASE.get(name, "<0.5")}

    for g in groups.values():
        for e in g.values():
            e["independently_verified"] = e["check_level"] == "matched_worked_examples"
            if e["check_level"] == "traditions_differ":
                e["formation"] = "Traditions differ on this yoga. Rule followed here: " + e["formation"]

    def rank(d):
        pct = lambda v: v if isinstance(v, (int, float)) else 0.1
        return dict(sorted(d.items(), key=lambda kv: (LEVEL_ORDER.index(kv[1]["check_level"]), pct(kv[1]["found_in_pct_of_charts"]))))
    return {k: rank(v) for k, v in groups.items()}


# ---------------------------------------------------------------- Raja yogas
def _chart_signs(c, dcf):
    if dcf == 1:
        return c
    d = Chart({p: c.nav[p] * 30 + (c.lon[p] * 9) % 30 for p in range(9)}, c.NL * 30 + (c.asc * 9) % 30, c.day)
    return d


def raja_yogas(c0):
    out = []
    for dcf in (1, 9):
        c = _chart_signs(c0, dcf)
        label = "D1 (main chart)" if dcf == 1 else "D9 (Navamsha)"
        pairs, seen = [], set()
        for k in KENDRA:
            for t in TRINE:
                a, b = c.lord(k), c.lord(t)
                if a == b or frozenset((a, b)) in seen:
                    continue
                how = ("are together" if c.conj(a, b) else "aspect each other" if c.asp(a, b) and c.asp(b, a)
                       else "exchange signs" if c.exchange(a, b) else None)
                if how:
                    seen.add(frozenset((a, b)))
                    pairs.append((a, b, how))
        owned = lambda p: join(th((s - c.L) % 12 + 1) for s in sorted(OWN[p], key=lambda s: (s - c.L) % 12))
        say = lambda a, b, how: "%s (lord of the %s) in %s, house %d, and %s (lord of the %s) in %s, house %d, %s." % (
            PN[a], owned(a), SIGNS[c.sg[a]], c.h(a), PN[b], owned(b), SIGNS[c.sg[b]], c.h(b), how)
        dk = {c.lord(9), c.lord(10)}
        for a, b, how in pairs:
            is_dk = {a, b} == dk and len(dk) == 2
            out.append({"yoga": "dharma_karmadhipati_raja_yoga" if is_dk else "raja_yoga", "chart": label, "planets": "%s and %s" % (PN[a], PN[b]),
                        "name": "Dharma Karmadhipati Raja Yoga" if is_dk else "Raja Yoga (kendra lord with trine lord)",
                        "description": "The lords of the 9th and 10th houses are joined, aspect each other or exchange signs." if is_dk else
                                       "A kendra lord and a trine lord are joined, aspect each other or exchange signs.",
                        "formed_here": say(a, b, how),
                        "check_level": RAJA_LEVEL["Raja Yoga"] if dcf == 1 else "rule_applied",
                        "result": "Classically a combination for standing, responsibility and achievement. Its strength follows the condition of the two planets."})
        for n, nm in ((6, "Harsha"), (8, "Sarala"), (12, "Vimala")):
            p = c.lord(n)
            if c.h(p) in DUS:
                out.append({"yoga": "vipareetha_raja_yoga", "chart": label, "planets": PN[p], "name": "Viparita Raja Yoga (%s)" % nm,
                            "description": "The lord of the 6th, 8th or 12th is placed in one of those houses.",
                            "formed_here": "%s, lord of the %s house, is in %s, house %d." % (PN[p], th(n), SIGNS[c.sg[p]], c.h(p)),
                            "check_level": "rule_applied", "result": "Classically a combination for gaining ground through difficulties."})
        for p in SEVEN:
            if not c.debil(p):
                continue
            d = LORD[c.sg[p]]
            ex = [q for q in SEVEN if EXALT[q] == c.sg[p] and q != p]
            why = []
            kend = lambda q: "the Lagna" if c.h(q) in KENDRA else "the Moon" if q != MO and c.kendra_apart(q, MO) else None
            for q, role in [(d, "its sign lord")] + [(q, "the planet exalted in that sign") for q in ex]:
                if q != p and kend(q):
                    why.append("%s, %s, is in a kendra from %s" % (PN[q], role, kend(q)))
            if c.link(d, p):
                why.append("its sign lord %s %s it" % (PN[d], "joins" if c.conj(d, p) else "aspects"))
            if why:
                out.append({"yoga": "neecha_bhanga_raja_yoga", "chart": label, "planets": PN[p], "name": "Neecha Bhanga Raja Yoga",
                            "description": "The debility of a planet is cancelled by a classical condition.",
                            "formed_here": "%s is debilitated in %s, house %d; %s." % (PN[p], SIGNS[c.sg[p]], c.h(p), "; ".join(why)),
                            "check_level": RAJA_LEVEL["Neecha Bhanga Raja Yoga"] if dcf == 1 else "rule_applied",
                            "result": "Classically the weakness is lifted and the planet can support rise after early difficulty."})
    return sorted(out, key=lambda e: LEVEL_ORDER.index(e["check_level"]))


# ---------------------------------------------------------------- quoted classical texts: wording limits
# A sentence of a quoted text is removed when it speaks of health or the body, death or lifespan, children or the loss of a relative,
# marital or sexual conduct, legal or money risk, or uses frightening or insulting words. The server's own filter runs first.
LIMIT_RE = re.compile(r"\b(?:" + "|".join([
    # health and body
    r"ill|illness\w*|ill[- ]health|unhealthy|health\w*|disease\w*|sick\w*|ailments?|wound\w*|injur\w*|pains?|painful|body|bodily|constitution|stomach|heart|liver|lungs?|skin",
    r"blood\w*|bile|bilious|limbs?|scars?|itch\w*|eruptions?|poison\w*|accidents?|cuts|burns|nervous\w*|nerves?|mental\w*|insan\w*|mad|madness|fits|surgery|surgical",
    r"defects?|defective|deform\w*|physical\w*|barren\w*|lame\w*|ears?|teeth|tooth|dropsy|swellings?|bleed\w*|abortions?|steril\w*|digest\w*|chest|throat|headaches?",
    r"complaints?|menstru\w*|menses|vitality|dysentery|rheumat\w*|an(?:a)?emi\w*|urin\w*|kidneys?|breasts?|stout|obes\w*|bald\w*|dumb|deaf|blind\w*|eyes?|eyesight|fever\w*",
    # death and lifespan
    r"dea(?:d|th)\w*|die[sd]?|dying|demise|kill\w*|murder\w*|suicid\w*|drown\w*|fatal\w*|perish\w*|orphan\w*|bereave\w*|widow\w*|longevity|long[- ]lived|short[- ]lived|life ?span|long life|short life|\d+(?:st|nd|rd|th) (?:year|age)|age of \d+",
    r"(?:loss of|lose|loses|losing) (?:(?:his|her|the|their) )?(?:wife|husband|father|mother|parents?|brothers?|sisters?|relatives?)",
    # children
    r"child\w*|sons?|daughters?|progeny|offspring|(?:no|male|female) issues?|issueless|pregnan\w*",
    # marital and sexual conduct
    r"wives|women|concubin\w*|illicit|harlots?|vices?|vicious|debauch\w*|passion\w*|sex\w*|chaste|chastity|unchaste|divorc\w*|adulter\w*|immoral\w*|lust\w*|(?:second|two|another) (?:wife|wives|marriage\w*)|marr\w+ (?:twice|more than once)",
    # legal and money risk
    r"imprison\w*|prisons?|jail\w*|bondage|litigat\w*|law ?suits?|courts?|gambl\w*|speculat\w*|invest\w*|lotter\w*|stocks?|debts?|penury|bankrupt\w*|loss of (?:wealth|money|property)",
    r"morals?|emaciat\w*|flatulence|spleen|obscene|suffer\w*|poverty|exile|misfortunes?|harm\w*|trouble\w*|gloom\w*|loss(?:es)?|lose[sd]?|losing",
    r"(?:more than one|bad for|only one) marriages?|marries only once|happiness from (?:wife|husband)",
    # fear and insult
    r"misery|miserable|wretched\w*|cruel\w*|wicked\w*|danger\w*|ruin\w*|disgrace\w*|calamit\w*|evil\w*|thie\w+|theft\w*|crimin\w*|stupid\w*|fool\w*|dull\w*|idiot\w*|destroy\w*|destruct\w*|violen\w*|unhappy|unhappiness|sorrow\w*|grief|curse\w*"]) + r")\b", re.I)
REMOVED_TEXT = "(every sentence of this statement concerned a matter this service does not read, such as health, lifespan or family loss, and was removed)"


def limit_text(text):
    """(text with the out of limit sentences removed, number removed)"""
    if not text or text.startswith("(every sentence"):
        return (REMOVED_TEXT if text else text), 0
    parts = [x for x in re.split(r"(?<=[.!?;])\s+", text.strip()) if x]
    keep = [x for x in parts if not LIMIT_RE.search(x)]
    out = " ".join(keep).strip().rstrip(";")
    if out:
        out = out[0].upper() + out[1:]
    return out or REMOVED_TEXT, len(parts) - len(keep)


def limit_predictions(d, c):
    """Filter the quoted texts and state where each planet or house lord sits in this chart."""
    removed = 0
    for key in ("moon_sign_texts", "planet_in_house", "lord_in_house"):
        for row in d.get(key, []):
            row["text"], n = limit_text(row.get("text", ""))
            removed += n
    for row in d.get("planet_in_house", []):
        if row.get("planet") in PN:
            p = PN.index(row["planet"])
            row["in_this_chart"] = "%s is in %s, house %d." % (PN[p], SIGNS[c.sg[p]], c.h(p))
    for row in d.get("lord_in_house", []):
        n = row.get("lord_of_house")
        if isinstance(n, int):
            p = c.lord(n)
            row["in_this_chart"] = "%s, lord of the %s house (%s), is in %s, house %d." % (PN[p], th(n), SIGNS[c.sign_of(n)], SIGNS[c.sg[p]], c.h(p))
    if isinstance(d.get("removed"), dict):
        d["removed"]["sentences"] = d["removed"].get("sentences", 0) + removed
        d["removed"]["reason"] = ("website section (not a classical text); sentences on health, death or lifespan, children or family loss, marital or sexual conduct, "
                                  "legal or money risk, remedies or gemstones, and frightening wording")
    return d


# ---------------------------------------------------------------- server wiring
def build_chart(S, year, month, day, hour, minute, latitude, longitude, tz, ayanamsa):
    drik = S["_imports"]()[0]
    swe = S["swe"]
    drik.set_ayanamsa_mode(ayanamsa)
    place = drik.Place("birth", latitude, longitude, tz)
    jd = S["_jd_from_dob"](year, month, day, hour, minute, tz)
    pp = drik.dhasavarga(jd, place, 1)
    longs = {p: s * 30 + d for p, (s, d) in pp[:9]}
    a = drik.ascendant(jd, place)
    ut = jd - tz / 24.0
    xx = swe.calc_ut(ut, swe.SUN, swe.FLG_SWIEPH | swe.FLG_EQUATORIAL)[0]
    alt = swe.azalt(ut, swe.EQU2HOR, (longitude, latitude, 0.0), 0.0, 0.0, (xx[0], xx[1], xx[2]))[1]
    return Chart(longs, a[0] * 30 + a[1], alt > -0.833)


NOTE = ("Each combination listed was checked from the chart positions; formed_here names what forms it in this chart and formation states the rule. "
        "independently_verified is true only for matched_worked_examples. check_level: matched_worked_examples = the rule agrees with every usable worked example for it; rule_applied = the classical rule is applied "
        "to this chart with no worked example to confirm it; traditions_differ = some worked examples read it differently. Better checked ones come first. "
        "Where traditions differ the narrower reading is used, so a combination not listed may still be counted by some astrologers. "
        "Combinations whose rule could not be settled are not listed, nor are those whose classical result concerns health, lifespan, children or other "
        "sensitive matters (not_listed_out_of_scope is the number of such rules, the same for every chart). found_in_pct_of_charts is the share of random charts with a combination of the same name: a common one says little about a person. "
        "depends_on_birth_sex lists a combination that counts only for the sex stated in its sentence. A combination present is not the same as one active now: "
        "classically it acts in the periods of its planets, and its strength follows their condition.")


def install(S):
    if S.get("_KJ_YOGAS_V2"):
        return
    S["_KJ_YOGAS_V2"] = True

    def _compute(fn_name, args, kwargs, render):
        names = ("year", "month", "day", "hour", "minute", "place", "latitude", "longitude", "timezone_offset", "ayanamsa")
        a = {"place": "", "latitude": 0.0, "longitude": 0.0, "timezone_offset": 0.0, "ayanamsa": "LAHIRI"}
        a.update(zip(names, args)); a.update(kwargs)
        try:
            rc = S["_kj_resolve_coords"](a["place"], a["latitude"], a["longitude"], a["timezone_offset"])
            if isinstance(rc, str):
                return rc
            c = build_chart(S, a["year"], a["month"], a["day"], a["hour"], a["minute"], rc[0], rc[1], rc[2], a["ayanamsa"])
            return json.dumps(render(c), indent=2)
        except Exception as e:
            S["log"].error("%s error: %s" % (fn_name, e), exc_info=True)
            return json.dumps({"error": S["_KJ_GENERIC_ERR"]})

    def render_yogas(c):
        g = yoga_lists(c)
        return {"yogas_found": g["supportive"], "adverse_yogas_found": g["adverse"], "mixed_or_neutral_yogas_found": g["mixed"],
                "depends_on_birth_sex": g["conditional"], "count": len(g["supportive"]), "adverse_count": len(g["adverse"]),
                # fields kept from the earlier output: nothing is listed and then removed now; the second counts rules never listed for any chart
                "removed_as_false_positive": 0, "not_listed_out_of_scope": len(OUT_OF_SCOPE),
                "rules_checked": len(RULES), "note": NOTE}

    def render_raja(c):
        found = raja_yogas(c)
        out = {"raja_yogas": found, "raja_yogas_found": len(found), "rules_checked": 4,
               "charts_checked": ["D1 (main chart)", "D9 (Navamsha)"]}
        if not found:
            out["summary"] = ("None of the checked Raja Yoga forms is present in the main chart or the Navamsha: a kendra lord with a trine lord "
                              "(including the 9th and 10th lords), Viparita Raja Yoga, and Neecha Bhanga Raja Yoga. Other combinations are listed by the general yogas analysis.")
        out["note"] = "Raja Yoga presence does not mean it is active; activation depends on the running dasha."
        return out

    for name, render in (("get_yogas", render_yogas), ("get_raja_yoga_details", render_raja)):
        old = S[name]

        def make(old, name, render):
            @functools.wraps(old)
            def new(*args, **kwargs):
                return _compute(name, args, kwargs, render)
            return new
        S[name] = make(old, name, render)             # calls made inside the server (summary report)
        S["mcp"]._tool_manager._tools[name].fn = S[name]   # calls made through the tool interface; schema is unchanged

    prior = S["get_classical_text_predictions"]

    @functools.wraps(prior)
    def predictions(*args, **kwargs):
        raw = prior(*args, **kwargs)
        try:
            d = json.loads(raw)
            if "error" in d or "planet_in_house" not in d:
                return raw
        except Exception:
            return raw
        return _compute("get_classical_text_predictions", args, kwargs, lambda c: limit_predictions(d, c))
    S["get_classical_text_predictions"] = predictions
    S["mcp"]._tool_manager._tools["get_classical_text_predictions"].fn = predictions
