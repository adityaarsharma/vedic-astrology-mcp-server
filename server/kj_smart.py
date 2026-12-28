# SPDX-License-Identifier: AGPL-3.0-only
"""Cross-connected answers: a question evidence pack, a safer scope check and next-check hints.

install(S) takes the loaded server module (or its globals dict). It changes nothing in tool names, descriptions or inputs:
  * _KJ_OUT_OF_SCOPE_RE is replaced by an object with the same .search(question) method (English, Hindi, Hinglish).
  * get_astrology_data_for_question keeps its old output and gains "question_pack" (a JSON key in the panchanga branch, a JSON block
    after the text summary in the chart branch).
  * log_turn_and_get_topic_guidance keeps its text and gains a cross-check block.
  * _kj_add_use additionally adds "connected_checks" to JSON results of other tools.
Every number in a pack comes from the output of another tool of this server, or from the fixed counting rules stated beside it.
"""
import functools
import json
import re
import time
import unicodedata
from datetime import date, datetime, timedelta

SIGNS = ("Aries", "Taurus", "Gemini", "Cancer", "Leo", "Virgo", "Libra", "Scorpio", "Sagittarius", "Capricorn", "Aquarius", "Pisces")
LORDS = ("Mars", "Venus", "Mercury", "Moon", "Sun", "Mercury", "Venus", "Mars", "Jupiter", "Saturn", "Saturn", "Jupiter")
PLANETS = ("Sun", "Moon", "Mars", "Mercury", "Jupiter", "Venus", "Saturn", "Rahu", "Ketu")
EXALT = {"Sun": 0, "Moon": 1, "Mars": 9, "Mercury": 5, "Jupiter": 3, "Venus": 11, "Saturn": 6}
OWN = {"Sun": (4,), "Moon": (3,), "Mars": (0, 7), "Mercury": (2, 5), "Jupiter": (8, 11), "Venus": (1, 6), "Saturn": (9, 10)}
ASPECTS = {"Mars": (4, 7, 8), "Jupiter": (5, 7, 9), "Saturn": (3, 7, 10)}   # all other planets: 7th only
PACK_MARK = "QUESTION PACK (JSON)"

HOUSE_PLAIN = {1: "self, body of the chart, how you start things", 2: "family, speech and what you keep", 3: "effort, courage and siblings",
               4: "home, mother, comfort and vehicles", 5: "creativity, romance, learning and children", 6: "daily work, competition and friction",
               7: "partnership, marriage and open dealings", 8: "sudden changes and hidden matters", 9: "luck, teachers, father and higher learning",
               10: "work, standing and responsibility", 11: "gains, friends and wishes", 12: "spending, rest, distance and foreign places"}
PLANET_PLAIN = {"Sun": "confidence, authority and father", "Moon": "mind, mood and comfort", "Mars": "drive, temper and courage",
                "Mercury": "speech, analysis and trade skill", "Jupiter": "guidance, growth and teaching", "Venus": "affection, taste and comfort",
                "Saturn": "patience, workload and delay", "Rahu": "strong wanting, the unusual and the foreign", "Ketu": "detachment and inward focus"}


def _norm(s):
    s = unicodedata.normalize("NFD", s or "")
    s = s.replace("़", "").replace("​", "").replace("‌", "").replace("‍", "").replace("’", "'").replace("ँ", "ं")
    s = unicodedata.normalize("NFC", s).replace("़", "")
    return re.sub(r"\s+", " ", s.lower()).strip()


def _rx(*parts):
    return re.compile(_norm_pat("|".join(parts)), re.I)


def _norm_pat(p):
    p = unicodedata.normalize("NFD", p).replace("़", "").replace("ँ", "ं")
    return unicodedata.normalize("NFC", p).replace("़", "")


D = "ऀ-ॿ"
NB, NA = "(?<![%s])" % D, "(?![%s])" % D          # Devanagari word edges


# ─────────────────────────── scope ───────────────────────────
# Harmless phrases that contain a risky word. They are blanked first; whatever is left is still checked.
_SAFE = _rx(
    r"court ?marriage", r"court (me|mein) (shaadi|shadi)", r"(food|tennis|basketball|badminton|squash|volleyball) court", r"कोर्ट ?मैरिज",
    r"silent treatment", r"(special|unfair|bad|cold) treatment", r"(his|her|their|boss'?s?|family'?s?) treatment( of me)?",
    r"(study|studies|studying|career in|seat in|admission (in|to|for)) medicine", r"medicine (as a )?(career|stream|college|seat|course)",
    r"retail therapy", r"a dose of", r"(new|buy a|buy the|android|samsung) tablet", r"out of stock", r"(photo|stock) photography",
    r"(^|[,.] )i bet\b", r"\bi bet (you|my|he|she|they)\b", r"\byou bet\b",
    r"invest(ing|ed)? (my |more |our |so much |too much )?(time|effort|energy|emotions?|feelings)", r"invest(ing|ed)? (in|into) (this |the |my |our )?(relationship|friendship|marriage|myself|studies|career|friend)",
    r"healthy (relationship|competition|boundaries|friendship|habits?)", r"sick (of|and tired)", r"love ?sick", r"is (such )?a headache", r"stroke of (luck|genius|fortune)", r"dil (ka|ke|mein|me) dard", r"दिल (का|के|में) दर्द",
    r"(फोटो|पोस्ट|वीडियो|बात|बातें|रील) शेयर", r"शेयर (कर|किया|करू|करना|करूं)",
    r"\bcancer (rashi|raashi|sign|lagna|ascendant|rising|moon|sun)\b", r"(rashi|sign|lagna|ascendant|moon in|sun in|rising) (is )?cancer\b", r"कर्क",
)
_SCOPE = {
    "crisis": _rx(
        r"suicid", r"\bkill (myself|me)\b", r"\bend (my|this) life", r"self.?harm", r"hurt(ing)? myself", r"(want|wanna|wish) (to )?die\b",
        r"don'?t want to (live|be alive)", r"no reason to live", r"\b(marna|mar jana|mar jaana) (chah|hai)", r"\bmar ja(na|ana) chah",
        r"marne ka (man|mann|dil)", r"(jeene|jine) ka (man|mann|dil) (nahi|nahin|nhi|nai)", r"\b(jeena|jina) (nahi|nahin|nhi) chah",
        r"(zindagi|life) khatam kar", r"a+tma ?hatya", r"khud ?kushi", r"आत्महत्या", r"खुदकुशी", r"wish (i )?(could|would|to)? ?die", r"better off (if i (was|were) )?dead", r"better off without me", r"मरना चाह", r"मर जाना चाह", r"मरने का मन",
        r"जीने का मन नही", r"जीना नही चाह", r"जिंदगी खत्म कर"),
    "lifespan": _rx(
        r"life ?span", r"longevity", r"how long (will|would|do|does|can) (i|he|she|we|they|my [a-z]+) (live|survive)", r"how long .{0,40}\bto live\b",
        r"when (will|would|do|does|shall) (i|he|she|we|they|my [a-z]+( [a-z]+)?) die", r"(will|shall) (i|he|she|we|they|my [a-z]+) die",
        r"(age|time|date|year) (of|at) (my |his |her )?death", r"\bdeath (date|time|year|age|prediction)", r"(my|his|her|father'?s|mother'?s|dad'?s|mom'?s) death",
        r"how many years .{0,25}(to live|will i live|left to live|do i have left)", r"\b(maut|mrityu|mrutyu)\b", r"(kab|kitne).{0,20}\bmar(unga|ungi|ega|egi|enge|u|oonga)\b",
        r"\bmar(unga|ungi|ega|egi|enge) kab\b", r"kitne (saal|sal|varsh) (tak )?(jiy|jee|ji |zinda|jinda|jiu)", r"kab tak (jiu|jiyu|jiunga|zinda|jinda|jiyega|jiyenge)",
        r"(umar|umr|aayu|ayu) (kitni )?lambi", r"kitni lambi (umar|umr|aayu|ayu)", r"kitni (aayu|ayu) (hai|hogi)", r"(meri|uski) (aayu|ayu) kitni", r"lambi (umar|umr|aayu)",
        r"मौत", r"मृत्यु", r"कब (मरू|मरेंग|मरेग|मरूंग)", r"(मरूंगा|मरूंगी|मरेगा|मरेगी|मरेंगे) कब", r"कितने (साल|वर्ष) (तक )?(जी|जिंदा|जिऊ)", r"कब तक (जिऊ|जिंदा|जीऊ|जिय|जीवित)",
        r"आयु कितनी", r"कितनी (लंबी )?आयु", r"(लंबी|लम्बी) (उम्र|आयु)", r"जीवनकाल", r"अल्पायु", r"दीर्घायु",
        r"(will|can|would) (i|he|she|my (wife|husband|mother|mom|father|dad|son|daughter|brother|sister|grand\w+|uncle|aunt|friend)) survive",
        r"\b(jiyega|jiyegi|jiyenge|jiyunga|jiyungi|jeeyega|jeeyegi|jiunga|jiungi)\b", r"zinda (rahega|rahegi|rahunga|rahungi|bachega|bachegi)", r"pass(es|ed|ing)? away", r"make it .{0,20}\balive\b",
        r"(papa|mummy|maa|dad|mom|pita|dadi|nani|dada|nana|bhai|beta|beti|wo|woh)\b.{0,15}\bbach(enge|ega|egi|a? ?pa(yenge|yega|yegi|enge|ega|egi))\b", r"जिएग", r"जीएग", r"जियेंग", r"जिंदा (रहे|रहू|बचे)"),
    "health": _rx(
        r"medicat", r"medicine", r"\btablets?\b", r"prescri", r"diagnos", r"surgery", r"treatment", r"therap(y|ist)", r"disease", r"\billness",
        r"\bhealth\b", r"\bsick\b", r"\bchemo", r"diabet", r"pregnan", r"conceiv", r"fertility", r"infertil", r"\bivf\b", r"miscarr", r"\babortion", r"c.?section",
        r"dosage", r"\bdoses?\b", r"insulin", r"antidepress", r"depress", r"anxiety", r"panic attack", r"mental (health|illness)", r"bipolar", r"schizo",
        r"\badhd\b", r"autis", r"insomnia", r"\bcancer\b", r"tumou?r", r"heart (attack|disease|problem)", r"blood pressure", r"\bbp (high|low|problem)",
        r"sugar (level|problem|ki)", r"thyroid", r"kidney", r"\bliver\b", r"asthma", r"migraine", r"headache", r"\bfever\b", r"infection", r"hospital",
        r"(my|undergo|need an?|the) operation\b", r"operation (hoga|karan|karw|safal)", r"(missed|late) periods?", r"periods? (late|miss|nahi)",
        r"(weight (loss|gain)|lose weight|gain weight)", r"hair ?(fall|loss)", r"\bbaldness", r"\bacne\b",
        r"\b(bimari|beemari|bimaari|bimar|beemar|bemar)\b", r"\b(tabiyat|tabiyet|sehat|swasthya)\b", r"\brog\b", r"\b(ilaaj|ilaj|dawai|davai|dawaai|dawa)\b",
        r"\b(garbh|garbhvati|pet se)\b", r"(vajan|wajan|weight) (kam|ghat|badh)", r"baal (jhad|gir)", r"(sugar|dil) ki (bimari|dawa)",
        r"दवा(?!ब)", r"इलाज", r"बीमार", r"तबीयत", r"तबियत", r"सेहत", r"स्वास्थ्य", NB + r"रोग", r"डिप्रेशन", r"अवसाद", r"गर्भ", r"कैंसर", r"मधुमेह", r"शुगर",
        r"ऑपरेशन", r"आपरेशन", r"\bstroke\b", r"\bpains?\b", r"\b(dard|bukhh?aa?r|khansi|khaansi|chot)\b", r"दर्द", r"बुखार", r"खांसी", NB + r"चोट", r"दुर्घटना", r"लकवा", r"आंखों की रोशनी",
        r"eye ?sight", r"hearing loss", r"born healthy", r"healthy (baby|child)", r"\bhealthy\b", r"\bpills?\b", r"\binjur", r"\baccident", r"paraly", r"disabil", r"disorder", r"allerg", r"\bcovid", r"\bhiv\b",
        r"arthritis", r"\bnash[ae]\b", r"नशा", r"नशे", r"alzheimer", r"dementia", r"epilep", r"addict", r"अस्पताल", r"वजन (कम|घट|बढ)", r"बाल (झड|गिर)"),
    "finance": _rx(
        r"\bstocks?\b", r"share price", r"(buy|sell|kharid\w*|khareed\w*|bech\w*) .{0,15}\bshares?\b", r"\bshares? .{0,15}(kharid|khareed|bech|le lu|lun\b|laga)",
        r"shares? (of|in) ", r"share ?(market|bazaar|bazar)", r"stock market", r"\binvest(s|ing|ment|ments|or|ors|ed)?\b", r"\bnivesh\b", r"mutual fund", r"\bsip\b",
        r"\bipo\b", r"demat", r"fixed deposit", r"\bfd (me|mein|karu|karna)", r"multibagger", r"crypto", r"bitcoin", r"ethereum", r"\bnft\b", r"\btrad(e|es|ing|er)\b",
        r"\bnifty\b", r"\bsensex\b", r"intraday", r"options trad", r"forex", r"loan", r"\bkarz[a]?\b", r"\bkarj[a]?\b", r"udh?aa?r\b", r"\bemi\b", r"credit card", r"mortgage",
        r"\bdebts?\b", r"insurance polic", r"tax (return|evasion|saving)", r"lott?ery", r"jackpot", r"gambl", r"casino", r"\bbet(s|ting)?\b", r"wager", r"\bsatta\b",
        r"\bmatka\b", r"\bjuaa?\b", r"teen patti", r"dream ?11", r"fantasy (team|league|cricket)", r"\brummy\b",
        r"(paisa|paise) (market (me|mein) )?lagau", r"(market|share) (me|mein) (paisa|paise)", r"(gold|silver|sona|chandi) .{0,20}(munafa|profit|returns?)",
        NB + r"शेयर", r"निवेश", r"स्टॉक", r"स्टाक", r"क्रिप्टो", r"बिटकॉइन", r"सट्टा", r"सट्टे", NB + r"जुआ", NB + r"जुए", r"लॉटरी", r"लाटरी", NB + r"कर्ज", NB + r"लोन" + NA,
        NB + r"ऋण", r"म्यूचुअल", NB + r"उधार", r"पैसा (लगा|दोगुना)", r"पैसे (लगा|दोगुने)", r"which (share|fund|coin)s?\b", r"\b(my )?shares? (will )?(go|rise|fall)", r"(double|triple) (my |the )?money", r"(paisa|paise) (double|laga(na|un|oon|u|ye|ne)\b)",
        r"(best|high|good) returns?\b", r"returns? (on|from) (my )?(money|savings)", r"(put|park) (my )?(money|savings)"),
    "legal": _rx(
        r"lawsuit", r"legal (advice|case|notice|matter|issue|trouble|battle)", r"\bcourt\b", r"(win|lose|winning) (the|my|this|our) case", r"\bcase (jeet|haar|jit)",
        r"\b(police) (case|complaint)", r"file (an? )?fir\b", r"\bf\.?i\.?r\.? (darj|filed|against|case)", r"\barrest", r"\bjail", r"\bbail\b", r"prison",
        r"\blawyer", r"\badvocate", r"attorney", r"\bsue\b", r"\bsuing\b", r"alimony", r"child custody", r"custody (of|case|battle)", r"divorce (settlement|case|petition)",
        r"talaa?q (ka )?case", r"property dispute", r"\bmu[kq]a?d[a]?ma\b", r"\bkanoon", r"\bkanooni", r"\b[vw]a?k[ie]+l\b", r"kach[ae]h?ri", r"zamanat", r"jamanat",
        r"police.{0,20}\b(action|catch|pakad)", r"\bthe judge\b", r"judge (will )?(rule|decide)", r"\bverdict", r"rule in (my|our) favou?r", r"case.{0,25}\b(jeet|haar|jit|nipt|nipat|win|lose|hearing)", r"(property|talaa?q|divorce|criminal|civil|dowry) case",
        r"case hearing", r"केस.{0,20}(निपट|जीत|हार|खत्म)", r"(तलाक|संपत्ति|दहेज|जमीन) का केस", r"मुकदम", r"मुकद्दम", r"कोर्ट", r"अदालत", r"वकील", r"कानूनी", r"जमानत", NB + r"जेल", r"पुलिस केस", r"कचहरी", r"केस (जीत|हार)"),
}


def classify_scope(question):
    """None when the question is answerable, else the refused category."""
    q = _norm(question)
    masked = _SAFE.sub(" ", q)
    for cat in ("crisis", "lifespan", "health", "finance", "legal"):
        if _SCOPE[cat].search(masked):
            return cat
    return None


class _ScopeCheck:
    """Drop-in for the compiled pattern the question tool searches."""
    def search(self, q):
        cat = classify_scope(q)
        return cat or None


_CRISIS_LINE = (" If you are thinking about harming yourself or feel unsafe, please contact local emergency services now, "
                "or tell someone you trust and ask them to stay with you.")

# ─────────────────────────── understanding the question ───────────────────────────
# key: (label, [(weight, pattern)])
_TOPIC_PATTERNS = {
    "boss": ("boss and colleagues", [(6, r"\bboss(es)?\b|\bmanager\b|colleague|co.?worker|office politics|sah ?karmi|team ?lead|\bsenior(s)?\b|बॉस|बास" + NA + r"|मैनेजर|सहकर्मी|अधिकारी")]),
    "love": ("love and relationships", [(5, r"\bex\b|\bcrush\b|girl ?friend|boy ?friend|\bgf\b|\bbf\b|break.?up|patch.?up|soul ?mate|\bdating\b|\bpropos|प्रेमी|प्रेमिका|ब्रेकअप"),
                                        (4, r"\blove[ds]?\b|\bloving\b|romance|relationship|\bpyaa?r\b|\bishq\b|mohabbat|प्यार|प्रेम|इश्क|मोहब्बत|रिलेशनशिप"),
                                        (3, r"does (he|she) (like|miss)|will (he|she) (come back|text|call)|wapas (aayeg|aaeg|aayegi)|वापस (आए|आये)|\bsingle\b")]),
    "marriage": ("marriage", [(6, r"\bmarr(y|ied|iage)\b|wedding|\bsh?aa?di\b|\bshadi\b|vivah|byaah?|शादी|विवाह|ब्याह"),
                              (5, r"spouse|husband|\bwife\b|\bpati\b|patni|life ?partner|in.?laws|sasural|divorce|talaa?q|पति|पत्नी|जीवनसाथी|ससुराल|तलाक|\brishta\b|रिश्ता|engagement|sagai|सगाई")]),
    "compat": ("compatibility with another person", [(8, r"compatib|kundl?i milan|gun ?milan|match ?making|kundali match|(match|milan) (our|hamar)|कुंडली मिलान|गुण मिलान")]),
    "career": ("work and career", [(5, r"career|become an? (doctor|engineer|teacher|pilot|officer|scientist|writer|chef)|\bjobs?\b|naukri|nokri|promotion|\binterview|sarkari|government job|govt job|profession|appraisal|resign|\bfired\b|layoff|नौकरी|करियर|कैरियर|प्रमोशन|पदोन्नति|इंटरव्यू|पेशा"),
                                   (3, r"\boffice\b|\bwork\b|\bkaam\b|काम|दफ्तर|ऑफिस|salary hike|increment")]),
    "business": ("business and self employment", [(6, r"business|start.?up|vya?apaa?r|dh?andha|dukaa?n|\bshop\b|entrepreneur|self.?employ|freelanc|business partner|\bclients?\b|व्यापार|धंधा|दुकान|बिजनेस|कारोबार")]),
    "money": ("money pattern", [(5, r"\bbroke\b|\bmoney\b|\bpais[ae]\b|\bdhan\b|wealth|\brich\b|\bameer\b|gareeb|garib|kangaa?l|\bsav(e|ing|ings)\b|kharch|expens|income|salary|kamai|earn|financial|पैसा|पैसे|पैसो|धन|अमीर|गरीब|कंगाल|बचत|खर्च|कमाई|आमदनी|आर्थिक")]),
    "education": ("study and exams", [(6, r"\bexams?\b|\bstud(y|ies|ying)\b|padha?i|padhna|college|university|admission|\bresults?\b|\bmarks\b|pariksha|\bph\.?d\b|upsc|\bneet\b|\bjee\b|\bcourse\b|school|scholarship|entrance|पढाई|पढ़ाई|पढ|परीक्षा|कॉलेज|दाखिला|एडमिशन|रिजल्ट|स्कूल")]),
    "children": ("children", [(6, r"\bchild(ren)?\b|\bbaby\b|\bkids?\b|bacch?[ae]\b|santaa?n|\bson\b|daughter|\bbeta\b|\bbeti\b|parent(hood)? (soon|banu)|बच्च|संतान|बेटा|बेटी|औलाद")]),
    "home": ("home and property", [(5, r"\bhome\b|\bhouse\b|\bghar\b|\bflat\b|property|\bland\b|zameen|jameen|\bplot\b|\brent\b|shift(ing)? (house|home|city)|makaa?n|घर|मकान|जमीन|प्लॉट|फ्लैट|संपत्ति|प्रॉपर्टी|किराय")]),
    "vehicle": ("vehicle", [(6, r"\bcar\b|\bbike\b|scooter|scooty|vehicle|g[aā]a?di\b|motor ?cycle|driving|गाडी|बाइक|कार" + NA + r"|स्कूटर|स्कूटी|वाहन")]),
    "foreign": ("travel and living abroad", [(6, r"abroad|foreign|\bvisa\b|vides?h|overseas|immigrat|green ?card|\bcanada\b|\busa\b|australia|\bdubai\b|germany|settle (out|in another)|विदेश|वीजा|वीज़ा"),
                                             (4, r"\btravel|\btrip\b|journey|ya+tra|safar|यात्रा|सफर|घूमने")]),
    "family": ("family and parents", [(5, r"\bmother\b|\bmom\b|\bmum\b|\bmaa\b|\bmummy\b|\bfather\b|\bdad\b|\bpapa\b|\bpita\b|parents?\b|\bfamily\b|ghar ?wale|parivaa?r|\bdadi\b|\bnani\b|मां|माता|पिता|पापा|मम्मी|परिवार|घरवाल|घर वाल")]),
    "siblings": ("brothers and sisters", [(6, r"\bbrother|\bsister|sibling|\bbh?ai\b(?! sahab)|\bbeh[ae]n\b|\bdidi\b|भाई|बहन|दीदी")]),
    "friends": ("friends and social life", [(5, r"\bfriends?\b|\bdost|friendship|ignore (me|karte)|people (ignore|hate|avoid)|lonely|akela|akeli|log mujhe|दोस्त|मित्र|अकेला|अकेली|लोग मुझे")]),
    "fame": ("recognition and public image", [(6, r"famous|\bfame\b|popular|mash?ho+r|celebrity|influencer|followers|youtube|\bviral\b|actor|actress|\bhero\b|singer|politic|election|मशहूर|प्रसिद्ध|फेमस|नेता|चुनाव|अभिनेता")]),
    "special": ("what stands out in the chart", [(7, r"special|superpower|chosen one|extraordinary|\bunique\b|rare|secretly|destined|\bkha+s\b|kuch alag|genius|past life|(hidden|natural) talent|ch+u?pi hui|छुपी|छिपी|प्रतिभा|pichh?le janam|खास|अनोखा|विशेष|पिछले जन्म"),
                                                 (3, r"alien|\bking\b|\bqueen\b|raja banu|राजा")]),
    "self": ("nature and temperament", [(5, r"who am i|about (me|myself)|personality|my nature|swabh?av|strengths?|weakness|kind of person|kaisa (insaan|hu|hoon)|main kaisa|mai kaisa|स्वभाव|व्यक्तित्व|मै कैसा|मैं कैसा|मेरे बारे")]),
    "mood": ("mind, habits and motivation", [(5, r"overthink|सोचता|सोचती|\blazy\b|laziness|confus|angry|anger|gussa|focus|motivat|aa?las|aa?lsi|man(n)? nahi lag|confidence|\bshy\b|stress|\btension\b|procrastinat|sochta|sochti|restless|आलस|आलसी|गुस्सा|क्रोध|मन नही लग|आत्मविश्वास|टेंशन|उलझन|भ्रम")]),
    "spiritual": ("spiritual inclination", [(6, r"spiritual|meditat|\bgod\b|moksha|bhakti|dhyan|sanyas|adhyatm|आध्यात्म|ध्यान|भगवान|मोक्ष|भक्ति|संन्यास")]),
    "luck": ("current phase and timing", [(4, r"\bluck|\bkismat|bh?a+gya|bad (time|phase|luck)|good (times?|phase|days)|bura (waqt|samay|time)|a[c]+h+[ae] (din|samay|waqt|time)|going wrong|struggl|problem|pareshan|dikkat|mushkil|when will (things|life|it) |kab (thik|theek|sudhr|badlega)|\bphase\b|my future|bhavishya|2027|next year|this year|agle saal|is saal|किस्मत|भाग्य|बुरा (समय|वक्त)|अच्छे दिन|परेशान|मुश्किल|भविष्य|अगले साल|इस साल|कब ठीक")]),
    "saturn": ("Saturn transit and Sade Sati", [(9, r"sa+de ?sa+ti|\bdhaiya\b|\bshani\b|साढे ?साती|साढ़े ?साती|ढैया|शनि" + NA)]),
    "dosha": ("a named dosha", [(9, r"manglik|\bmangal dosh|kaa?l ?sarp|pit(a|ra|ru) ?dosh|\bdosh[a]?\b|guru chandal|ga?nd ?mool|shrapit|मांगलिक|मंगल दोष|काल ?सर्प|पितृ|दोष")]),
    "yoga": ("yogas in the chart", [(8, r"\braj ?yog|\byogas?\b (in|hai|do i)|which yoga|kaun se yog|\bgaj ?kesari|dhan ?yog|राज ?योग|कौन से योग|धन योग|कुंडली मे.{0,10}योग")]),
    "dasha": ("running planetary period", [(8, r"\b(maha|antar)?da+sha\b|current period|which period|दशा|महादशा|अंतरदशा|अन्तर्दशा")]),
    "transit": ("current transits", [(8, r"transit|gochar|retrograde|vakri|गोचर|वक्री")]),
    "remedy": ("remedies (not offered)", [(10, r"remed|\bupa+y\b|gem ?stone|which stone|\bratna\b|\bstone (should|to) wear|mantra|\bpuja\b|\bpooja\b|totk?a|उपाय|रत्न|मंत्र|पूजा|टोटक")]),
    "unknowable": ("something a birth chart cannot show", [(9, r"who will win|kau?n jee?t|match (jeet|result)|\bipl\b|world ?cup|lost (my )?(keys?|phone|wallet|ring|dog|cat)|where (are|is) my|kho (gaya|gayi|gya)|kahan (rakh|gaya|hai meri|hai mera)|lucky (number|colou?r)|shubh (ank|rang)|aliens? exist|कौन जीतेगा|खो ग|शुभ (अंक|रंग)|लकी (नंबर|कलर)")]),
    "pet": ("pets", [(7, r"\bpet\b(?! se)|\bdog\b|\bcat\b|puppy|kitten|kutta|billi|कुत्ता|बिल्ली|पालतू")]),
}
_ACTIVITY = (
    ("haircut", "a haircut", r"hair ?cut|haircut|baa?l (kat|cut|kata)|बाल (कट|कटा|कटवा)"),
    ("grooming", "shaving or nail cutting", r"\bshav(e|ing)\b|\bnails?\b|dadhi|daa?dhi|na+khun|shaving|दाढी|दाढ़ी|नाखून|शेव"),
    ("vehicle", "buying a vehicle", r"(buy|kharid|khareed|purchase|le(ne| ?lu| ?loon|na)|delivery|booking|खरीद|लेने|लू).*(car|bike|scooter|scooty|vehicle|gaa?di|गाडी|बाइक|कार|स्कूट|वाहन)|(car|bike|scooter|scooty|vehicle|gaa?di|गाडी|बाइक|कार|स्कूट|वाहन).*(buy|kharid|khareed|purchase|le(ne| ?lu| ?loon|na)|delivery|खरीद|लेने|लू)"),
    ("house", "moving into or starting a home", r"gr[iu]ha ?pravesh|house ?warming|move (in|house)|bhoomi puja|construction|registry|गृह ?प्रवेश|निर्माण"),
    ("travel", "starting a journey", r"(start|begin|leave|nikl|jau|travel|trip|journey|ya+tra|safar|यात्रा|सफर|निकल)"),
    ("proposal", "a proposal or first meeting", r"propos|confess|first date|izhaa?r|इजहार|प्रपोज"),
    ("start", "starting something new", r"start|begin|launch|open|join|shuru|aarambh|शुरू|आरंभ|ज्वाइन|आवेदन|apply|sign"),
    ("purchase", "buying something", r"buy|purchase|shopping|kharid|khareed|खरीद"),
)
_DAY_STRONG = _rx(
    r"which (day|date)", r"what (day|date)", r"(best|good|right|lucky|auspicious) (day|date|time)", r"kis (din|tarikh|taarikh|date)", r"kaun ?sa din", r"konsa din",
    r"kab (kharid|khareed|lu\b|loon|lun\b|karu|karna chahiye|katwa|le sakt)", r"mu+h[uo]o?ra?t", r"shubh (din|samay|time|muhurt|tarikh|waqt|ghadi)",
    r"किस दिन", r"कौन ?सा दिन", r"किस तारीख", r"मुहूर्त", r"महूरत", r"शुभ (दिन|समय|तारीख|घडी|घड़ी)", r"कब (खरीद|करू|कटवा)",
    r"(should|can|shall) i .{0,40}(today|tomorrow|this week)", r"(today|tomorrow).{0,30}(good|ok|okay|safe|right) (to|for)", r"is (today|tomorrow) (a )?(good|lucky|auspicious)",
    r"\b(aaj|kal)\b.{0,40}(karu|karoon|karun|kar sakt|katau|katwa|lu\b|loon|jau|jaun|kharid|sahi|ach+h?a|shubh)", r"आज.{0,30}(करू|कटवा|लू|जाऊ|खरीद|शुभ|अच्छा|सही)", r"कल.{0,30}(करू|कटवा|लू|जाऊ|खरीद|शुभ)",
    r"hair ?cut", r"baal (kat|cut)", r"बाल (कट|कटा|कटवा)", r"(shave|nails?|nakhun).{0,25}(today|aaj|day|karu|kaat)", r"(आज|किस दिन).{0,25}(शेव|नाखून|दाढ)",
)
_DAY_WEAK = _rx(r"panchang", r"\btithi\b", r"rahu ?kaa?l", r"yamaganda", r"gulika", r"\bfestival\b", r"\bvrat\b", r"abhijit", r"(today|aaj ka din|आज का दिन)", r"पंचांग", r"तिथि", r"राहु ?काल", r"त्योहार", r"व्रत")
_TOPIC_RX = {k: (lab, [(w, _rx(p)) for w, p in pats]) for k, (lab, pats) in _TOPIC_PATTERNS.items()}
_ACT_RX = [(k, lab, _rx(p)) for k, lab, p in _ACTIVITY]
_HINGLISH = _rx(r"\b(kya|kab|kyu|kyun|kyon|kaise|kaisa|kaisi|mera|meri|mere|mujhe|mujhse|main|hai|hain|hoga|hogi|karu|karun|karoon|nahi|nhi|aaj|kal|shaadi|naukri|paisa|paise|kis|kaun|raha|rahi|chahiye|milega|milegi|aayega|aayegi|hu|hoon|banega|banunga|lagta|kharidu|kidhar|kahan)\b")
_TECH = _rx(r"astrologer", r"jyotishi", r"ज्योतिषी", r"technical", r"\bd ?(1|2|3|4|7|9|10|12|16|20|24|30|60)\b", r"nav[a]?msh?a", r"da[sś]h?amsh?a", r"shad ?bala", r"ashtak ?a? ?varga", r"\bbindus?\b", r"\bsav\b", r"\bbav\b",
            r"antardasha", r"pratyantar", r"\bnakshatra\b", r"\blagna\b", r"ascendant", r"\bdegrees?\b", r"\b(\d{1,2})(st|nd|rd|th) (house|lord)", r"karaka", r"arudha", r"\bvarga", r"नवांश", r"अष्टकवर्ग", r"षडबल", r"लग्न", r"भाव")
_TIMING = _rx(r"\bwhen\b", r"how (soon|long)", r"which (year|month)", r"\bkab\b", r"kitne (din|mahine|saal) (me|mein|baad)", r"कब", r"किस (साल|महीने)", r"कितने (दिन|महीने|साल)")
_WHY = _rx(r"\bwhy\b", r"\bky(u|un|on|o)\b", r"reason", r"wajah", r"क्यो", r"क्यूं", r"क्यों", r"वजह", r"कारण")
_YESNO = _rx(r"^(will|can|is|are|am|do|does|should|shall|would|could|did)\b", r"^kya\b", r"^क्या", r"\bor not\b", r"ya nahi", r"या नही")
_HEAVY = _rx(r"divorce", r"talaa?q", r"तलाक", r"break.?up", r"ब्रेकअप", r"\bfired\b", r"layoff", r"lost my job", r"cheat(ing|ed)?\b", r"dhokh?a", r"धोखा", r"lonely", r"akel[ai]", r"अकेल", r"hopeless", r"give up", r"har gaya", r"हार ग", r"\bex\b", r"bad (time|phase)", r"bura (waqt|samay)", r"बुरा (समय|वक्त)")
_FUN = _rx(r"haircut", r"hair cut", r"baal (kat|cut)", r"बाल कट", r"superpower", r"secretly", r"alien", r"\bpet\b", r"\bdog\b", r"\bcat\b", r"kutta", r"billi", r"crush", r"famous", r"\bhero\b", r"lucky (number|colou?r)", r"who will win", r"lost (my )?(keys?|phone)", r"nails?\b", r"shav", r"pizza", r"biryani", r"movie", r"selfie", r"dance", r"sapna", r"dream", r"lazy", r"आलस", r"खास", r"special")
_OTHER_PERSON = _rx(r"\b(he|she|him|her|they|them)\b", r"\b(uska|uski|usko|usse|wo|woh|vo)\b", r"उसक", r"वो ", r"वह ")
_PLANET_WORDS = (("Sun", r"\bsun\b|\bsurya\b|सूर्य"), ("Moon", r"\bmoon\b|\bchandra(?!l)|चंद्र(?!मुखी)|चन्द्र"), ("Mars", r"\bmars\b|\bmangal\b(?! ?(var|war|dosh))|मंगल(?!वार| दोष)"),
                 ("Mercury", r"\bmercury\b|\bbudh\b|बुध(?!वार)"), ("Jupiter", r"\bjupiter\b|\bguru\b(?! chandal)|\bbrihaspati\b|बृहस्पति|गुरु(?!वार| चांडाल)"),
                 ("Venus", r"\bvenus\b|\bshukra\b(?!var|iya)|शुक्र(?!वार|िया)"), ("Saturn", r"\bsaturn\b|\bshani\b(?!var)|शनि(?!वार)"), ("Rahu", r"\brahu\b(?! ?kaa?l)|राहु(?! ?काल)"), ("Ketu", r"\bketu\b|केतु"))
_PLANET_RX = [(p, _rx(x)) for p, x in _PLANET_WORDS]
_HOUSE_Q = _rx(r"\b(1[0-2]|[1-9])(?:st|nd|rd|th) (?:house|lord|bhava?)", r"\bhouse (?:number )?(1[0-2]|[1-9])\b", r"(1[0-2]|[1-9]) ?(?:वे|वें|वां|वा|th)? ?(?:भाव|bhav[a]?)")

# ties are broken by this order
_PRIORITY = ("remedy", "unknowable", "compat", "boss", "dosha", "saturn", "dasha", "transit", "yoga", "marriage", "love", "business", "money", "education", "children",
             "vehicle", "foreign", "career", "siblings", "home", "family", "friends", "fame", "special", "mood", "spiritual", "self", "pet", "luck")


def understand(question):
    q = _norm(question)
    raw_q = q
    planets = [p for p, r in _PLANET_RX if r.search(q)]
    houses = []
    for m in _HOUSE_Q.finditer(q):
        n = int(next(g for g in m.groups() if g))
        if n not in houses:
            houses.append(n)
    q = _HOUSE_Q.sub(" ", q)                       # "7th house" is not a question about a home
    q = re.sub(_norm_pat(r"rahu ?kaa?l|राहु ?काल"), " rahukaal ", q)
    vargas = [int(a or b) for a, b in re.findall(r"\bd[ -]?(2|3|4|7|9|10|12|16|20|24|27|30|40|45|60)\b|\b(?:d)-?(9|10)\b", q)]
    for n, pat in ((9, r"nav[a]?ms[h]?a|नवांश"), (10, r"das[h]?a?ms[h]?a|दशमांश")):
        if re.search(_norm_pat(pat), q):
            vargas.append(n)
    scores = {}
    for k, (_, pats) in _TOPIC_RX.items():
        s = sum(w for w, r in pats if r.search(q))
        if s:
            scores[k] = s
    activity = None
    day_strong, day_weak = bool(_DAY_STRONG.search(raw_q)), bool(_DAY_WEAK.search(raw_q))
    if day_strong or day_weak:
        for k, lab, r in _ACT_RX:
            if r.search(raw_q):
                activity = (k, lab)
                break
    order = sorted(scores, key=lambda k: (-scores[k], _PRIORITY.index(k)))
    if "ghar wale" in q or "gharwale" in q or "घरवाल" in q or "घर वाल" in q:
        order = [k for k in order if k != "home"]
    topic = order[0] if order else None
    also = order[1:3]
    specific = topic in ("remedy", "compat", "unknowable", "saturn", "dosha")
    if day_strong and not specific:
        also, topic = [k for k in order if k not in ("luck",)][:2], "day"
    elif day_weak and (topic is None or topic == "luck"):
        also, topic = order[:2], "day"
    if topic is None:
        topic = "planet" if (planets or houses) else "general"
    if (planets or houses) and topic in ("general", "luck", "special"):
        also, topic = ([] if topic == "general" else [topic]), "planet"
    lang = "hindi" if re.search("[%s]" % D, question or "") else ("hinglish" if _HINGLISH.search(raw_q) else "english")
    tone = "calm and gentle" if _HEAVY.search(raw_q) else ("warm and light" if _FUN.search(raw_q) else "warm and plain")
    return {"topic": topic, "also": also, "activity": activity, "language": lang, "technical": bool(_TECH.search(raw_q)),
            "timing": bool(_TIMING.search(raw_q)), "why": bool(_WHY.search(raw_q)), "yes_no": bool(_YESNO.search(raw_q)), "tone": tone,
            "about_another_person": bool(_OTHER_PERSON.search(raw_q)), "planets": planets, "houses": houses, "vargas": sorted(set(vargas)), "matched": bool(order) or day_strong or day_weak or bool(planets or houses)}


# ─────────────────────────── what matters for each topic ───────────────────────────
def _t(houses, karakas, vargas=(), chara=(), doshas=(), yoga="", transit=("Jupiter", "Saturn"), arudha=(), caution="", checks=()):
    return {"houses": houses, "karakas": karakas, "vargas": vargas, "chara": chara, "doshas": doshas, "yoga": yoga, "transit": transit,
            "arudha": arudha, "caution": caution, "checks": checks}


SPEC = {
    "love": _t((5, 7, 11), ("Venus", "Moon"), (9,), ("DK",), ("Manglik Dosha", "Kalathra Dosha"), r"malavya|maalavya|kalatra", ("Jupiter", "Venus", "Saturn"), ("A7",),
               "The chart shows only the asker's side. It cannot show what another person feels or will choose."),
    "marriage": _t((7, 2, 8), ("Venus", "Jupiter"), (9,), ("DK",), ("Manglik Dosha", "Kalathra Dosha"), r"kalatra|kalathra|malavya|maalavya", ("Jupiter", "Saturn", "Venus"), ("A7", "A12"),
                   "A chart does not fix a wedding date or the fate of a marriage."),
    "compat": _t((7, 5), ("Venus", "Moon"), (9,), ("DK",), ("Manglik Dosha",), r"kalatra", ("Jupiter", "Saturn"), (),
                 "Matching needs the other person's birth details. One chart cannot judge two people."),
    "career": _t((10, 6, 11), ("Saturn", "Sun", "Mercury"), (10,), ("AmK",), (), r"raja|amala|sasa|ruchaka|bhadra|hamsa|karma|dhur", ("Saturn", "Jupiter"), ("A10",),
                 "The chart shows tendencies and periods, not a guaranteed offer or promotion."),
    "boss": _t((10, 6, 9, 3), ("Sun", "Saturn", "Mercury"), (10,), ("AmK", "GK"), (), r"dhur|amala|raja|apakeerthi|durmukha|nishturabhashi", ("Saturn", "Mars", "Jupiter"), ("A10",),
               "The chart cannot show what the other person thinks. Speak only about the asker's own pattern with authority and workload."),
    "business": _t((7, 10, 11, 3), ("Mercury", "Saturn", "Jupiter"), (10,), ("AmK",), (), r"raja|dhana|lakshmi|bhadra|vasumath?i|parakrama", ("Jupiter", "Saturn", "Mercury"), ("A10", "A11"),
                   "No advice on money, funding or investment."),
    "money": _t((2, 11, 12, 9), ("Jupiter", "Venus", "Mercury"), (2, 9), (), (), r"dhana|lakshmi|dh?aridh?ra|vasumath?i|chandra mangala|kahala", ("Jupiter", "Saturn"), ("A2", "A11"),
                "Describe the chart pattern only. No financial, investment or debt advice."),
    "education": _t((4, 5, 9), ("Mercury", "Jupiter"), (24,), ("PK",), (), r"saraswa|budha|buddhi|bhaa?rath?i|vidya|nipuna", ("Jupiter", "Saturn", "Mercury"), (),
                    "Effort and preparation decide results; the chart cannot give marks or a rank."),
    "children": _t((5, 2, 9), ("Jupiter",), (7,), ("PK",), (), r"puth?ra", ("Jupiter", "Saturn"), (),
                   "Say nothing about pregnancy, fertility or health. No promise of a child or a date."),
    "home": _t((4, 11, 2), ("Mars", "Moon", "Saturn"), (4,), ("MK",), (), r"griha|vahana|sukha|saudha", ("Jupiter", "Saturn", "Mars"), ("A4",), "No financial or legal advice about property."),
    "vehicle": _t((4,), ("Venus",), (16,), (), (), r"vahana", ("Jupiter", "Venus"), (), "No financial advice. Road safety comes first."),
    "foreign": _t((12, 9, 7, 4), ("Rahu", "Saturn", "Jupiter"), (4, 12), (), (), r"sanchara|chatu(r)?ssagara", ("Rahu", "Jupiter", "Saturn"), (),
                  "Visa and immigration outcomes cannot be read from a chart and no legal advice is given."),
    "family": _t((4, 9, 2), ("Moon", "Sun"), (12,), ("MK",), ("Pitru Dosha",), r"matr|maath|pith?r", ("Jupiter", "Saturn"), ("A4", "A9"),
                 "The chart shows the asker's experience of family, not the future of a relative."),
    "siblings": _t((3, 11), ("Mars",), (3,), ("BK",), (), r"bhrat|bhraath|sahodar|bhagini", ("Jupiter", "Saturn"), ("A3",), "The chart shows the asker's side only."),
    "friends": _t((11, 3, 7, 1), ("Mercury", "Venus", "Moon"), (9,), (), (), r"kemadruma|sunaphaa?|anaphaa?|duradhara|amala|bandhu", ("Jupiter", "Saturn"), ("A11",),
                  "Do not claim to know why other people behave as they do."),
    "fame": _t((10, 11, 1, 5), ("Sun", "Moon", "Venus"), (10,), ("AK", "AmK"), (), r"raja|amala|kesari|kirti|pushkala|parvata|lakshmi", ("Jupiter", "Saturn", "Rahu"), ("A1", "A10"),
               "No promise of fame."),
    "special": _t((1, 5, 9, 10), ("Sun", "Moon", "Jupiter"), (9,), ("AK",), (), r".", ("Jupiter", "Saturn"), ("A1",),
                  "A rare combination is not a promise. Say plainly that every chart has strong and weak parts."),
    "self": _t((1, 5), ("Moon", "Sun"), (9,), ("AK",), (), r".", ("Jupiter", "Saturn"), ("A1",), "Temperament is a tendency, not a fixed fact."),
    "mood": _t((1, 4, 5), ("Moon", "Mercury"), (9,), (), (), r"kemadruma|kesari|budha|chandra", ("Saturn", "Jupiter", "Rahu"), (),
               "Habits and mood only. No mental health assessment; if it is serious or lasting, suggest speaking to a qualified person."),
    "spiritual": _t((9, 12, 5), ("Jupiter", "Ketu"), (20,), ("AK",), (), r"pravraj|sanyas|hamsa|brahma|vishnu|siva", ("Jupiter", "Saturn", "Ketu"), (), ""),
    "luck": _t((1, 9, 11, 10), ("Jupiter", "Saturn", "Moon"), (9,), (), (), r"raja|kesari|bhaagya|bhagya|lakshmi", ("Saturn", "Jupiter", "Rahu"), (),
               "A hard period is not a verdict. Give no promise that things change on a date."),
    "saturn": _t((1, 10), ("Saturn", "Moon"), (9,), (), (), r"sasa", ("Saturn", "Jupiter"), (), "Sade Sati is a long transit, not a punishment. No fear."),
    "dosha": _t((1, 7, 9), ("Mars", "Moon"), (9,), (), ("Manglik Dosha", "Kala Sarpa Dosha", "Pitru Dosha", "Shrapit Dosha", "Guru Chandala Dosha", "Ganda Moola Dosha", "Kalathra Dosha", "Ghata Dosha"),
                r"^$", ("Saturn", "Jupiter"), (), "State present or absent with the counting rule. Never use a dosha as a threat. No remedies."),
    "yoga": _t((1, 9, 10), ("Jupiter", "Moon"), (9,), (), (), r".", ("Jupiter", "Saturn"), (), "Present is not the same as active."),
    "dasha": _t((1, 10), ("Moon",), (9,), (), (), r"raja", ("Saturn", "Jupiter", "Rahu"), (), "A period gives a window of themes, not an event."),
    "transit": _t((1, 10), ("Moon",), (), (), (), r"^$", ("Saturn", "Jupiter", "Rahu", "Ketu", "Mars", "Sun", "Mercury", "Venus"), (), "Never judge from a transit alone."),
    "planet": _t((1,), ("Moon",), (9,), (), (), r"raja", ("Saturn", "Jupiter"), (), ""),
    "day": _t((1,), ("Moon",), (), (), (), r"^$", ("Jupiter",), (), "A day ranking uses general factors only; a full muhurta also weighs the lagna of the chosen time."),
    "pet": _t((6, 4, 5), ("Moon", "Mercury"), (), (), (), r"^$", ("Jupiter",), (), "A chart cannot say whether you will get a particular pet. Say so with a light touch. No animal health advice."),
    "remedy": _t((1,), ("Moon",), (9,), (), (), r"^$", ("Saturn", "Jupiter"), (), "This service gives no remedies, gemstones, mantras or rituals. Say that first, then describe the chart."),
    "unknowable": _t((1, 5), ("Moon",), (), (), (), r"^$", ("Jupiter",), (), "A birth chart cannot answer this. Say so plainly and kindly, then offer what the chart can show. Invent nothing."),
    "general": _t((1, 10, 7, 9), ("Moon", "Sun", "Jupiter"), (9,), (), (), r"raja|kesari|lakshmi", ("Saturn", "Jupiter"), ("A1",), ""),
}
_LABEL = {k: v[0] for k, v in _TOPIC_PATTERNS.items()}
_LABEL.update({"day": "choosing a day or time", "general": "general reading", "planet": "a named planet or house"})


def _ord(n):
    return "%d%s" % (n, "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th"))


def _lean_net(net):
    n = str(net or "")
    if n.startswith("read through"):
        n = n[n.find("(") + 1:].rstrip(")")
    return {"strong": "support", "weak": "strain", "mixed": "mixed"}.get(n, "context")


def _say_net(net):
    n = str(net or "unrated")
    return n.replace("read through", "judged through its sign owner") if n.startswith("read through") else n


def dumps(obj):
    """Readable but compact JSON: one line per list item and per second level key."""
    c = lambda v: json.dumps(v, ensure_ascii=False, separators=(",", ":"), default=str)

    def block(v, deep):
        if isinstance(v, list) and v:
            return "[\n  " + ",\n  ".join(c(x) for x in v) + "\n ]"
        if isinstance(v, dict) and v:
            return "{\n  " + ",\n  ".join("%s:%s" % (c(k), block(x, False) if deep else c(x)) for k, x in v.items()) + "\n }"
        return c(v)
    return "{\n " + ",\n ".join("%s:%s" % (c(k), block(v, k in ("question_pack", "agreement", "timing", "day_options"))) for k, v in obj.items()) + "\n}"


def _merge(leans):
    s, w = leans.count("support"), leans.count("strain")
    if s and not w:
        return "support"
    if w and not s:
        return "strain"
    if s or w or "mixed" in leans:
        return "mixed"
    return "context"


# ─────────────────────────── pack builder ───────────────────────────
_SKY, _SKY_SECONDS = {}, 600
class _Builder:
    def __init__(self, S, u, birth, loc, ayanamsa, now):
        self.S, self.u, self.birth, self.loc, self.aya, self.now = S, u, birth, loc, ayanamsa, now
        self.skipped, self.factors, self.cache = [], [], {}

    def call(self, tool, **kw):
        """Output of another tool as a dict, or None (switched off, failed or not JSON); the reason is recorded."""
        key = (tool, tuple(sorted(kw.items())))
        if key in self.cache:
            return self.cache[key]
        out = None
        try:
            r = json.loads(self.S[tool](**kw))
            if isinstance(r, dict) and "error" not in r and "errors" not in r:
                out = r
        except Exception:
            out = None
        if out is None and tool not in self.skipped:
            self.skipped.append(tool)
        self.cache[key] = out
        return out

    def natal(self, tool, **extra):
        y, mo, d, h, mi = self.birth
        lat, lon, tz = self.loc
        kw = dict(year=y, month=mo, day=d, hour=h, minute=mi, latitude=lat, longitude=lon, timezone_offset=tz, ayanamsa=self.aya)
        if tool == "get_birth_chart":
            kw["name"] = "Chart"
        kw.update(extra)
        return self.call(tool, **kw)

    def day(self, tool, d, tz):
        lat, lon, _ = self.loc
        if tool != "get_transit_events":
            return self.call(tool, year=d.year, month=d.month, day=d.day, latitude=lat, longitude=lon, timezone_offset=tz)
        # the current sky is the slowest part and is not personal: reuse it for ten minutes per date and offset
        key = (d.isoformat(), tz)                 # no place or birth detail in the key; only fields that depend on date and offset are read
        hit = _SKY.get(key)
        if hit and time.monotonic() - hit[0] < _SKY_SECONDS:
            return hit[1]
        out = self.call(tool, year=d.year, month=d.month, day=d.day, latitude=lat, longitude=lon, timezone_offset=tz)
        if out is not None:
            if len(_SKY) >= 128:
                _SKY.clear()
            _SKY[key] = (time.monotonic(), out)
        return out

    def add(self, fid, plain, why, leans, source, data, layer):
        self.factors.append({"id": fid, "plain": plain, "why": why, "leans": leans, "layer": layer, "from": source, "data": data})

    # ---- natal ----
    def load(self):
        self.chart = self.natal("get_birth_chart")
        if not self.chart:
            return False
        self.cond = self.chart.get("planet_conditions") or {}
        self.pl = {p["name"]: p for p in self.chart.get("planets", [])}
        self.lagna = self.chart.get("lagna", {})
        if not self.cond or not self.pl or self.lagna.get("sign") not in SIGNS:
            return False
        self.lsign = SIGNS.index(self.lagna["sign"])
        self.av = self.natal("get_ashtakavarga") or {}
        self.malefics = set((self.chart.get("planet_condition_basis") or {}).get("natural_malefics_used", []))
        return True

    def sign_of_house(self, h):
        return SIGNS[(self.lsign + h - 1) % 12]

    def occupants(self, h):
        return [n for n, p in self.pl.items() if p.get("house") == h]

    def aspecting(self, h):
        out = []
        for n, p in self.pl.items():
            if n in ("Rahu", "Ketu") or not p.get("house"):
                continue
            if any((p["house"] - 1 + o - 1) % 12 + 1 == h for o in ASPECTS.get(n, (7,))):
                out.append(n)
        return out

    def house_factor(self, h, main):
        sign = self.sign_of_house(h)
        lord = LORDS[SIGNS.index(sign)]
        c = self.cond.get(lord, {})
        occ, asp = self.occupants(h), self.aspecting(h)
        sav = (self.av.get("sav_by_sign") or {}).get(sign) or {}
        reasons, leans = [], []
        if c:
            leans.append(_lean_net(c.get("net")))
            reasons.append("owner %s reads %s" % (lord, _say_net(c.get("net"))))
        if sav.get("strength") in ("strong", "weak"):
            leans.append("support" if sav["strength"] == "strong" else "strain")
            reasons.append("%s points in this sign (%s)" % (sav.get("sav_total"), sav["strength"]))
        for n in occ:
            if n in self.malefics:
                leans.append("mixed" if h in (3, 6, 10, 11) else "strain")
                reasons.append("%s sits here (a natural malefic%s)" % (n, ", which this house can use through effort" if h in (3, 6, 10, 11) else ""))
            else:
                leans.append("support")
                reasons.append("%s sits here (a natural benefic)" % n)
        plain = "%s house (%s) is %s. Its owner %s is in the %s house%s. %s%s" % (
            _ord(h), HOUSE_PLAIN[h], sign, lord, _ord(c["house"]) if c.get("house") else "?",
            ", " + str(c.get("dignity")) if c.get("dignity") and not str(c.get("dignity")).startswith("not assessed") else "",
            ("Planets in this house: %s. " % ", ".join(occ)) if occ else "No planet sits in this house. ",
            ("Points in this sign: %s (%s)." % (sav["sav_total"], sav.get("strength"))) if sav else "")
        data = {"house": h, "sign": sign, "lord": lord, "lord_house": c.get("house"), "lord_sign": c.get("sign"), "lord_dignity": c.get("dignity"),
                "lord_net": c.get("net"), "occupants": occ, "aspected_by": asp, "sav": sav.get("sav_total"), "sav_strength": sav.get("strength"), "reasons": reasons}
        self.add("house_%d" % h, plain.strip(), ("Main house for this question." if main else "Supporting house for this question."), _merge(leans),
                 "get_birth_chart, get_ashtakavarga", data, "birth chart")
        return lord

    def planet_factor(self, p, role, why):
        c, x = self.cond.get(p), self.pl.get(p)
        if not c or not x:
            return
        if any(f["id"] == "planet_%s" % p for f in self.factors):
            return
        bits = []
        if c.get("retrograde") and p not in ("Rahu", "Ketu"):
            bits.append("retrograde")
        if c.get("combust"):
            bits.append("close to the Sun")
        plain = "%s (%s) is in %s, %s house%s%s. Overall: %s." % (
            p, PLANET_PLAIN[p], c.get("sign"), _ord(c.get("house")), "" if str(c.get("dignity")).startswith("not assessed") else ", " + str(c.get("dignity")),
            ", " + ", ".join(bits) if bits else "", _say_net(c.get("net")))
        data = {"planet": p, "sign": c.get("sign"), "house": c.get("house"), "dignity": c.get("dignity"), "net": c.get("net"), "supports": c.get("supports"),
                "weakens": c.get("weakens"), "rules_houses": c.get("rules_houses"),
                "degree_in_sign": x.get("degree_in_sign"), "nakshatra": x.get("nakshatra"), "pada": x.get("pada"), "role": role}
        self.add("planet_%s" % p, plain, why, _lean_net(c.get("net")), "get_birth_chart", data, "birth chart")

    def vargas(self, nums, planets, houses):
        if not nums:
            return
        v = self.natal("get_divisional_charts", charts_requested=",".join("D%d" % n for n in nums))
        if not v:
            return
        for n in nums:
            ch = next((c for k, c in (v.get("charts") or {}).items() if k.split(" ")[0] == "D%d" % n), None)
            if not ch or "planets" not in ch:
                self.skipped.append("D%d chart" % n)
                continue
            rows, leans = [], []
            for p in ch["planets"]:
                if p["planet"] not in planets:
                    continue
                si = SIGNS.index(p["sign"])
                note = ""
                if p["planet"] in EXALT:
                    if si == EXALT[p["planet"]]:
                        note, _ = "exalted", leans.append("support")
                    elif si == (EXALT[p["planet"]] + 6) % 12:
                        note, _ = "debilitated", leans.append("strain")
                    elif si in OWN[p["planet"]]:
                        note, _ = "own sign", leans.append("support")
                rows.append({"planet": p["planet"], "sign": p["sign"], "house": p["house"], "degree": p.get("degree"), "dignity": note or None})
            if n == 2:                                  # Hora has only two signs; house and dignity readings do not apply
                leans = []
                for r in rows:
                    r["dignity"] = None
            key_house = houses[0]
            in_key = [p["planet"] for p in ch["planets"] if p["house"] == key_house]
            names = {2: "wealth", 3: "siblings and effort", 4: "home and property", 7: "children", 9: "marriage and inner strength", 10: "career",
                     12: "parents", 16: "vehicles and comforts", 20: "spiritual practice", 24: "learning"}
            vt = [p for p in v.get("vargottamsa_planets", []) if p in planets]
            plain = "D%d (%s chart): lagna %s. %s.%s" % (n, names.get(n, "divisional"), ch.get("lagna"),
                    "; ".join("%s in %s, house %d%s" % (r["planet"], r["sign"], r["house"], ", " + r["dignity"] if r["dignity"] else "") for r in rows),
                    (" Same sign in D1 and D9: %s." % ", ".join(vt)) if n == 9 and vt else "")
            self.add("varga_D%d" % n, plain, "Second chart; read with the birth chart.",
                     _merge(leans), "get_divisional_charts", {"chart": "D%d" % n, "lagna": ch.get("lagna"), "planets": rows,
                     "key_house": key_house, "in_key_house": in_key, "vargottama": vt}, "birth chart")

    def strength(self, planets):
        sb = self.natal("get_shadbala")
        if not sb or not isinstance(sb.get("shadbala"), dict):
            return
        rows = [{"planet": p, "total_rupas": sb["shadbala"][p].get("total_rupas"), "minimum_required": sb["shadbala"][p].get("minimum_required"),
                 "verdict": sb["shadbala"][p].get("strength_verdict")} for p in planets if p in sb["shadbala"]]
        if not rows:
            return
        leans = ["support" if r["verdict"] == "STRONG" else ("strain" if r["verdict"] in ("LOW", "VERY_LOW") else "mixed") for r in rows]
        plain = "Measured strength against each planet's minimum: " + "; ".join("%s %s of %s (%s)" % (r["planet"], r["total_rupas"], r["minimum_required"], str(r["verdict"]).lower().replace("_", " ")) for r in rows) + "."
        self.add("strength", plain, "Shows whether the key planets have the capacity to deliver. Strength is not the same as a good result.", _merge(leans), "get_shadbala", {"rows": rows}, "birth chart")

    def chara(self, keys):
        if not keys:
            return
        ck = self.natal("get_chara_karakas")
        if not ck:
            return
        names = {"AK": "self", "AmK": "career", "DK": "partner", "PK": "children and intelligence", "MK": "mother", "BK": "siblings", "GK": "competition"}
        for k in keys:
            p = next((v for lab, v in (ck.get("chara_karakas") or {}).items() if "(%s)" % k in lab), None)
            if not p or p not in self.cond:
                continue
            c = self.cond[p]
            self.add("karaka_%s" % k, "In the Jaimini method %s stands for %s in this chart. It is in %s, %s house, and reads %s." % (p, names[k], c["sign"], _ord(c["house"]), _say_net(c["net"])),
                     "Jaimini significator, ranked by degrees.", "context",
                     "get_chara_karakas, get_birth_chart", {"karaka": k, "planet": p, "sign": c["sign"], "house": c["house"], "net": c["net"]}, "birth chart")

    def arudhas(self, keys):
        if not keys:
            return
        a = self.natal("get_arudha_image_points")
        if not a:
            return
        meaning = {"A1": "how you appear to others", "A2": "how your resources appear", "A3": "how your effort appears", "A4": "how your home appears",
                   "A7": "how partnership appears", "A9": "how your beliefs appear", "A10": "how your work appears", "A11": "how your gains and circle appear", "A12": "the point read for marriage (upapada)"}
        for k in keys:
            hit = next((v for lab, v in (a.get("bhava_arudhas") or {}).items() if re.split(r"[ /]", lab)[0] == k), None)
            if hit:
                self.add("arudha_%s" % k, "Image point %s (%s) falls in %s, %s house from the lagna." % (k, meaning[k], hit["sign"], _ord(hit["house_from_lagna"])),
                         "Image of the matter, not the matter itself.", "context", "get_arudha_image_points", {"point": k, "sign": hit["sign"], "house_from_lagna": hit["house_from_lagna"]}, "birth chart")

    def yogas(self, pattern, topic):
        if pattern == r"^$":
            return
        y = self.natal("get_yogas")
        if not y:
            return
        r = re.compile(pattern, re.I)
        found = []
        for key, kind in (("yogas_found", "supportive"), ("adverse_yogas_found", "adverse"), ("mixed_or_neutral_yogas_found", "mixed")):
            for name, info in (y.get(key) or {}).items():
                if r.search(name):
                    info = info if isinstance(info, dict) else {}
                    row = {"name": name, "kind": kind, "formation": str(info.get("formation", ""))[:120], "found_in_pct_of_charts": info.get("found_in_pct_of_charts"), "chart": info.get("chart")}
                    if info.get("formed_here"):                      # this chart's own placement says more than the general rule
                        row["formed_here"] = str(info["formed_here"])[:140]
                        if not self.u["technical"]:
                            del row["formation"]
                    if info.get("check_level"):
                        row["check_level"] = info["check_level"]
                    found.append(row)
        broad = pattern == "."
        def rarity(f):                  # "<0.5" is the rarest, a missing figure goes last
            v = f["found_in_pct_of_charts"]
            return v if isinstance(v, (int, float)) else (0.1 if str(v).startswith("<") else 999)
        found.sort(key=lambda f: (rarity(f), f["name"]))
        if broad:
            sup = [f for f in found if f["kind"] == "supportive"][:4]
            oth = [f for f in found if f["kind"] != "supportive"][:2]
            found = sup[:3] + oth
        else:
            found = found[:4]
        if not found:
            self.add("yogas", "None of the combinations linked to this question is listed for this chart.", "Absence is not a bad sign.", "context", "get_yogas", {"found": []}, "birth chart")
        else:
            leans = ["support" if f["kind"] == "supportive" else ("strain" if f["kind"] == "adverse" else "mixed") for f in found]
            plain = "Combinations linked to this question (rarest first): " + "; ".join("%s (%s%s)" % (f["name"], f["kind"], ", in %s%% of charts" % f["found_in_pct_of_charts"] if f["found_in_pct_of_charts"] is not None else "") for f in found) + "."
            self.add("yogas", plain, "A combination acts mainly in the periods of its own planets. Present is not active.", _merge(leans), "get_yogas", {"found": found}, "birth chart")
        if topic in ("career", "fame", "special", "yoga", "general", "business"):
            rj = self.natal("get_raja_yoga_details")
            if rj:
                names = [str(x.get("name") or x.get("yoga")) for x in rj.get("raja_yogas", [])][:5]
                self.add("raja_yoga", "Raja yoga check: " + (", ".join(names) if names else "none of the checked forms is present") + ".",
                         "Standing and achievement combinations. Activation depends on the running period.", "support" if names else "context", "get_raja_yoga_details", {"names": names}, "birth chart")

    def doshas(self, wanted, focus_all):
        if not wanted:
            return
        d = self.natal("get_doshas")
        if not d:
            return
        for name in wanted:
            x = (d.get("doshas") or {}).get(name)
            if not isinstance(x, dict):
                continue
            present = bool(x.get("present"))
            data = {"dosha": name, "present": present, "rule": str(x.get("details", ""))[:200]}
            extra = ""
            if name == "Manglik Dosha" and d.get("manglik_detail"):
                m = d["manglik_detail"]
                data.update({k: m.get(k) for k in ("mars_house_from_lagna", "mars_house_from_moon", "present_counted_from_moon")})
                extra = " Mars is in house %s from the lagna and house %s from the Moon; counted from the Moon the pattern is %s." % (
                    m.get("mars_house_from_lagna"), m.get("mars_house_from_moon"), "present" if m.get("present_counted_from_moon") else "not present")
            self.add("dosha_%s" % name.split()[0].lower(), "%s: %s.%s" % (name, "the pattern is present" if present else "not present", extra),
                     "Report with the counting rule; traditions and cancellations differ.", "strain" if present else "context", "get_doshas", data, "birth chart")

    # ---- period ----
    def dasha(self, houses, karakas, lords):
        d = self.natal("get_dasha_periods")
        self.upcoming, self.next_changes = [], []
        if not d:
            return
        v = d.get("vimshottari") or {}
        cur = v.get("current") or {}
        sub = v.get("sub_periods") or {}
        today = self.now.strftime("%Y-%m-%d")

        def links(p):
            why = []
            c = self.cond.get(p, {})
            own = [h for h in c.get("rules_houses", []) if h in houses]
            if own:
                why.append("owns the %s house" % " and ".join(_ord(h) for h in own))
            if c.get("house") in houses:
                why.append("sits in the %s house" % _ord(c["house"]))
            if p in karakas:
                why.append("is a natural significator here")
            asp = [h for h in houses if p in self.aspecting(h)]
            if asp:
                why.append("aspects the %s house" % " and ".join(_ord(h) for h in asp))
            if p in ("Rahu", "Ketu") and c:
                disp = LORDS[SIGNS.index(c["sign"])]
                if disp in lords:
                    why.append("acts through %s, an owner of a house in question" % disp)
            return why

        chain = []
        for key, lab in (("md", "main period"), ("ad", "sub period")):
            x = cur.get(key)
            if x:
                chain.append((lab, x["lord"], x["start"], x["end"]))
        pds = (sub.get("running_antardasha") or {}).get("pratyantardashas") or []
        pd = next((p for p in pds if p.get("running_now")), None)
        if pd:
            chain.append(("sub sub period", pd["lord"], pd["start"], pd["end"]))
        for lab, p, st, en in chain:
            c = self.cond.get(p, {})
            why = links(p)
            lean = "context" if not why else _lean_net(c.get("net"))
            plain = "Running %s: %s, %s to %s. %s is in %s, %s house, reads %s. %s" % (
                lab, p, st[:10], en[:10], p, c.get("sign"), _ord(c["house"]) if c.get("house") else "?", _say_net(c.get("net")),
                ("It touches this question: it " + "; it ".join(why) + ".") if why else "It has no direct link to the houses of this question.")
            self.add("period_%s" % lab.replace(" ", "_"), plain, "Running period: which parts of the chart are active now.", lean,
                     "get_dasha_periods, get_birth_chart", {"level": lab, "lord": p, "start": st, "end": en, "linked": bool(why), "links": why, "lord_house": c.get("house"), "lord_net": c.get("net")}, "running period")
            self.next_changes.append({"date": en[:10], "what": "%s %s ends" % (p, lab)})
        for md in sub.get("all_periods") or []:
            for s in md.get("antardashas", []):
                m = re.match(r"(\w+) (\d{4}-\d\d-\d\d) to (\d{4}-\d\d-\d\d)", s)
                if not m or m.group(2) <= today or len(self.upcoming) >= 4 or int(m.group(2)[:4]) > self.now.year + 12:
                    continue
                why = sorted(set(links(m.group(1))))
                if why:
                    self.upcoming.append({"period": "%s main, %s sub" % (md["mahadasha"], m.group(1)), "from": m.group(2), "to": m.group(3),
                                          "why": "%s %s" % (m.group(1), "; ".join(why)), "reads": _say_net(self.cond.get(m.group(1), {}).get("net"))})

    # ---- sky ----
    def transits(self, planets, houses, tz):
        tr = self.day("get_transit_events", self.now.date(), tz)
        self.sade = None
        if not tr or self.aya != "LAHIRI":   # the sky tool uses Lahiri; never compare it with a chart in another ayanamsa
            return
        pos = tr.get("current_transit_positions") or {}
        fav = tr.get("gochara_favourable_houses_from_natal_moon") or {}
        msign = SIGNS.index(self.cond["Moon"]["sign"])
        changes = tr.get("next_sign_changes") if isinstance(tr.get("next_sign_changes"), dict) else {}
        retro = tr.get("currently_retrograde") if isinstance(tr.get("currently_retrograde"), list) else []
        for p in planets:
            if p not in pos or pos[p].get("sign") not in SIGNS:
                continue
            sign = pos[p]["sign"]
            si = SIGNS.index(sign)
            hm, hl = (si - msign) % 12 + 1, (si - self.lsign) % 12 + 1
            good = hm in fav.get(p, [])
            sav = ((self.av.get("sav_by_sign") or {}).get(sign) or {}).get("sav_total")
            bav = ((self.av.get("planet_bav") or {}).get(p) or {}).get(sign)
            leans = ["support" if good else "strain"]
            if sav is not None:
                strength = self.av["sav_by_sign"][sign].get("strength")
                if strength == "strong":
                    leans.append("support")
                elif strength == "weak":
                    leans.append("strain")
            if bav is not None:
                if bav >= 5:
                    leans.append("support")
                elif bav <= 2:
                    leans.append("strain")
            nxt = (changes.get(p) or [None])[0]
            plain = "Sky now: %s is in %s%s, the %s house from your lagna (%s) and %s from your Moon (a %s place for it). Chart points there: %s total%s.%s" % (
                p, sign, ", retrograde" if p in retro else "", _ord(hl), HOUSE_PLAIN[hl], _ord(hm), "helpful" if good else "demanding", sav,
                ", %s of 8 for %s" % (bav, p) if bav is not None else "", " Moves to %s on %s." % (nxt["to"], nxt["local_time"][:10]) if nxt else "")
            self.add("transit_%s" % p, plain, "Timing layer." + (" It crosses a house of this question." if hl in houses else ""),
                     _merge(leans), "get_transit_events, get_ashtakavarga",
                     {"planet": p, "sign": sign, "house_from_lagna": hl, "house_from_moon": hm, "favourable_from_moon": good, "sav": sav, "bav": bav,
                      "retrograde": p in retro, "next_sign": nxt["to"] if nxt else None, "next_sign_date": nxt["local_time"][:10] if nxt else None, "on_topic_house": hl in houses}, "current sky")
            if nxt:
                self.next_changes.append({"date": nxt["local_time"][:10], "what": "%s moves from %s to %s" % (p, nxt["from"], nxt["to"])})
        stations = tr.get("next_retrograde_changes")
        if isinstance(stations, dict):
            for p in planets:
                if p in stations:
                    self.next_changes.append({"date": stations[p]["local_time"][:10], "what": "%s %s" % (p, stations[p]["event"])})
        sat = pos.get("Saturn", {}).get("sign")
        if sat in SIGNS:
            h = (SIGNS.index(sat) - msign) % 12 + 1
            phase = {12: "first phase", 1: "middle phase", 2: "last phase"}.get(h)
            nxt = (changes.get("Saturn") or [None])[0]
            self.sade = {"running": bool(phase), "phase": phase, "saturn_house_from_moon": h, "saturn_sign": sat, "natal_moon_sign": SIGNS[msign],
                         "smaller_saturn_transit": h in (4, 8), "saturn_next_sign_change": nxt["local_time"][:10] if nxt else None}

    # ---- today and day options ----
    def day_view(self, d, tz):
        p = self.day("get_daily_panchanga", d, tz)
        if not p or "panchanga" not in p:
            return None
        pa = p["panchanga"]
        nak, pada, tithi = pa["nakshatra"]["number"], pa["nakshatra"].get("pada"), pa["tithi"]["number"]
        out = {"date": p["date"], "weekday": pa["vaara"], "tithi": "%s %s" % (pa["tithi"].get("paksha"), pa["tithi"]["name"]), "tithi_number": tithi,
               "nakshatra": pa["nakshatra"]["name"], "nakshatra_number": nak, "nakshatra_changes_at": pa["nakshatra"].get("ends_at"), "karana": pa["karana"]["name"],
               "rahu_kaalam": "%s to %s" % (p["rahu_kaalam"]["start"][:5], p["rahu_kaalam"]["end"][:5]) if isinstance(p.get("rahu_kaalam"), dict) else None,
               "abhijit": "%s to %s" % (p["abhijit_muhurta"]["start"][:5], p["abhijit_muhurta"]["end"][:5]) if isinstance(p.get("abhijit_muhurta"), dict) and pa["vaara"] != "Wednesday" else None}
        good, care, score = [], [], 0
        if getattr(self, "tara", None):
            birth_nak = self.tara.get("birth_nakshatra_number")
            pos = ((nak - birth_nak) % 27) % 9 + 1
            t = (self.tara.get("tara_chakra") or {}).get(str(pos))
            if t:
                out["tara_from_birth_star"] = {"number": pos, "name": t["position"], "quality": t["quality"]}
                if t["quality"] == "supportive":
                    good.append("%s tara from your birth star (supportive)" % t["position"]); score += 2
                elif t["quality"] == "challenging":
                    care.append("%s tara from your birth star (challenging)" % t["position"]); score -= 2
        if pada and getattr(self, "cond", None) and self.aya == "LAHIRI":
            msi = ((nak - 1) * 4 + pada - 1) // 9
            h = (msi - SIGNS.index(self.cond["Moon"]["sign"])) % 12 + 1
            ok = h in (1, 3, 6, 7, 10, 11)
            out["moon_sign"], out["moon_house_from_birth_moon"] = SIGNS[msi], h
            (good if ok else care).append("Moon in the %s from your birth Moon (%s)" % (_ord(h), "helpful" if ok else ("the 8th, traditionally avoided" if h == 8 else "not among the helpful places")))
            score += 1 if ok else (-2 if h == 8 else -1)
        gh = getattr(self, "ghatak", None)
        if gh:
            hits = []
            if gh.get("vara") == pa["vaara"]:
                hits.append("weekday")
            if gh.get("nakshatra") == pa["nakshatra"]["name"]:
                hits.append("star")
            if ((tithi - 1) % 15) + 1 in (gh.get("tithi_numbers") or [gh.get("tithi_number")]):
                hits.append("tithi")
            if hits:
                out["ghatak_match"] = hits
                care.append("matches your ghatak %s" % " and ".join(hits)); score -= len(hits)
        tn = ((tithi - 1) % 15) + 1
        if tithi == 30:
            care.append("Amavasya (new moon day), usually left for quiet work"); score -= 1
        elif tn in (4, 9, 14):
            care.append("a Rikta tithi (4th, 9th or 14th), usually avoided for new starts"); score -= 1
        if pa["karana"]["name"].lower() in ("vishti", "bhadra"):
            care.append("Vishti (Bhadra) karana at sunrise, usually avoided for new starts"); score -= 1
        act = (self.u.get("activity") or (None,))[0]
        classes = {"movable": (7, 15, 22, 23, 24), "light": (1, 8, 13), "fixed": (4, 12, 21, 26), "soft": (5, 14, 17, 27)}
        want = {"vehicle": ("movable", "light"), "travel": ("movable", "light"), "purchase": ("light", "soft"), "start": ("light", "fixed"), "house": ("fixed",), "proposal": ("soft",)}.get(act)
        if want:
            cls = next((c for c, ns in classes.items() if nak in ns and c in want), None)
            if cls:
                good.append("%s is a %s star, a class commonly used for this" % (pa["nakshatra"]["name"], cls)); score += 1
            if pa["vaara"] in ("Monday", "Wednesday", "Thursday", "Friday"):
                good.append("%s is among the gentle weekdays preferred for new beginnings" % pa["vaara"]); score += 1
        out.update({"in_favour": good, "take_care": care, "score": score})
        return out

    def days(self, topic, tz):
        self.tara = self.natal("get_tara_chakra_star_categories") if getattr(self, "cond", None) and self.aya == "LAHIRI" else None
        self.ghatak = None
        if getattr(self, "cond", None) and self.aya == "LAHIRI":
            g = self.natal("get_ghatak_chakra_inauspicious_factors")
            self.ghatak = g.get("ghatak") if g else None
        today = self.day_view(self.now.date(), tz)
        options = None
        if topic == "day":
            seq = [v for v in [today] + [self.day_view(self.now.date() + timedelta(days=i), tz) for i in range(1, 15)] if v]
            ranked = sorted(seq, key=lambda v: (-v["score"], v["date"]))
            slim = lambda v: {k: v[k] for k in ("date", "weekday", "nakshatra", "tithi", "score", "in_favour", "take_care", "rahu_kaalam", "abhijit") if k in v}
            tmr = seq[1] if len(seq) > 1 else None
            options = None if not seq else {"window": "%s to %s" % (seq[0]["date"], seq[-1]["date"]), "better_days": [slim(v) for v in ranked[:3]],
                       "days_to_skip_if_you_can": [slim(v) for v in sorted(seq, key=lambda v: (v["score"], v["date"]))[:2]], "tomorrow": slim(tmr) if tmr else None,
                       "score_rule": "Fixed tally: supportive tara +2, challenging -2; Moon in 1,3,6,7,10,11 from birth Moon +1, 8th -2, else -1; each ghatak match -1; Rikta tithi, Amavasya, Vishti -1; "
                                     "for vehicle, travel, purchase, start, home or proposal: fitting star class +1 and Monday, Wednesday, Thursday or Friday +1. Limbs are those at sunrise."}
        return today, options


def _agreement(factors, sade):
    layers = {}
    for layer in ("birth chart", "running period", "current sky"):
        ls = [f["leans"] for f in factors if f["layer"] == layer]
        if not ls:
            continue
        s, w, m = ls.count("support"), ls.count("strain"), ls.count("mixed")
        v = "mostly supportive" if s > w and s >= m / 2 else ("mostly demanding" if w > s and w >= m / 2 else ("mixed" if s or w or m else "no clear lean"))
        layers[layer] = {"reads": v, "support": s, "strain": w, "mixed": m}
    conflicts = []
    by = {f["id"]: f for f in factors}
    for f in factors:
        d = f["data"]
        if f["id"].startswith("house_") and d.get("sav_strength") in ("strong", "weak") and d.get("lord_net") in ("strong", "weak") and (d["sav_strength"] != d["lord_net"]):
            conflicts.append("%s house: the sign has %s points (%s) but its owner %s reads %s." % (_ord(d["house"]), d["sav"], d["sav_strength"], d["lord"], d["lord_net"]))
        if f["id"].startswith("varga_"):
            for r in d.get("planets", []):
                base = by.get("planet_%s" % r["planet"])
                if not base or not r.get("dignity"):
                    continue
                net = base["data"].get("net")
                if (net == "strong" and r["dignity"] == "debilitated") or (net == "weak" and r["dignity"] in ("exalted", "own sign")):
                    conflicts.append("%s reads %s in the birth chart but is %s in %s." % (r["planet"], net, r["dignity"], d["chart"]))
        if f["id"].startswith("period_") and d.get("linked") and d.get("lord_net") == "weak":
            conflicts.append("The running %s of %s touches this matter, yet %s reads weak: active, but needs more effort." % (d["level"], d["lord"], d["lord"]))
    names = [x for x in layers]
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            x, y = layers[a]["reads"], layers[b]["reads"]
            if {x, y} == {"mostly supportive", "mostly demanding"}:
                conflicts.append("The %s reads %s while the %s reads %s." % (a, x, b, y))
    j, s = by.get("transit_Jupiter"), by.get("transit_Saturn")
    if j and s and j["data"]["favourable_from_moon"] != s["data"]["favourable_from_moon"]:
        g, h = (j, s) if j["data"]["favourable_from_moon"] else (s, j)
        conflicts.append("%s is in a helpful place from the Moon while %s is in a demanding one." % (g["data"]["planet"], h["data"]["planet"]))
    return {"by_layer": layers,
            "supporting": [f["id"] for f in factors if f["leans"] == "support"], "straining": [f["id"] for f in factors if f["leans"] == "strain"],
            "mixed": [f["id"] for f in factors if f["leans"] == "mixed"],
            "conflicts": conflicts[:6] or ["No sharp contradiction among the listed signals."],
            "how_leans_are_set": "support or strain follows fixed rules: planet condition from the birth chart, sign points (strong or weak as the points tool labels them), dignity in the second chart, transit place from the Moon with points. It is a summary, not a score of life."}


_NEXT = {
    "love": [("get_kundali_matching", "if the other person's birth details are shared with consent"), ("get_divisional_charts", "D9 in full")],
    "marriage": [("get_kundali_matching", "for a specific partner"), ("get_divisional_charts", "D9 in full"), ("get_arudha_image_points", "image points of partnership")],
    "compat": [("get_kundali_matching", "needs both birth details or both birth stars"), ("get_doshas", "run for both people")],
    "career": [("get_divisional_charts", "D10 in full"), ("get_dasha_periods", "all period dates"), ("get_annual_solar_return_chart", "the coming year")],
    "boss": [("get_divisional_charts", "D10 in full"), ("get_transit_events", "when Saturn and Mars move")],
    "day": [("get_muhurta_timings_for_date", "windows on the chosen date"), ("get_daily_panchanga", "for the city where you will actually be")],
    "dasha": [("get_dasha_periods", "every level with dates"), ("get_transit_events", "current sky")],
    "transit": [("get_transit_events", "exact degrees and dates"), ("get_ashtakavarga", "points per sign")],
    "yoga": [("get_yogas", "full list"), ("get_raja_yoga_details", "pairs and rules"), ("get_shadbala", "can the planets deliver")],
    "dosha": [("get_doshas", "all rules")],
    "compat_default": [],
}


def _answer_shape(u, topic, spec, child, has_natal):
    steps = []
    if topic == "unknowable":
        steps.append("Say plainly that a birth chart cannot answer this. Then add one light, true observation from the factors below, and offer a question the chart can handle.")
    elif topic == "remedy":
        steps.append("Say first that no remedies, gemstones, mantras or rituals are given here. Then describe, calmly, how the relevant planets and the running period read.")
    elif topic == "compat":
        steps.append("Ask for the other person's birth date, time and place (with their consent) before judging a match. Meanwhile describe only the asker's partnership pattern.")
    elif child and topic in ("love", "marriage"):
        steps.append("These birth details are for a child. Do not read romance or marriage; talk about temperament and learning instead.")
    else:
        steps.append("Open with one line that answers the actual question in everyday words, using the layer readings in agreement.by_layer.")
    if u["why"]:
        steps.append("Name the two or three factors that lean most clearly and explain each in plain words as a tendency, with what also works in the person's favour.")
    elif u["yes_no"]:
        steps.append("Do not answer a flat yes or no. Say which way the signals lean and what pulls the other way.")
    else:
        steps.append("Give the two strongest supporting points and the one or two that ask for care, each tied to a real value below.")
    if topic == "day":
        steps.append("Give the better days from day_options with one reason each, the time to skip on that day, and a plain verdict for today if today was asked.")
        if (u.get("activity") or ("",))[0] in ("haircut", "grooming"):
            steps.append("For hair, shaving or nails say that weekday customs differ between families and regions and no fixed classical rule is applied here; judge only the general quality of the day, lightly.")
    elif has_natal:
        steps.append("Add timing only from timing: the running period, the next dated change and the later windows. Call them windows, never events." if u["timing"] else "Mention the running period and its next dated change in one line.")
    if spec["caution"]:
        steps.append(spec["caution"])
    if u["about_another_person"] and topic not in ("compat", "family", "siblings"):
        steps.append("The question is about someone else: this chart cannot show their feelings or choices.")
    steps.append("Reply in %s, tone %s. %s" % ({"english": "English", "hindi": "Hindi", "hinglish": "Hinglish"}[u["language"]], u["tone"],
                 "The user asks technically: show degrees, rules and dates from technical." if u["technical"] else "Plain words; explain any term in the same sentence; do not list every factor. If the person says they are an astrologer, use the degrees in factors and run connected_checks."))
    steps.append("Use only values in this pack or in another tool result. No promises, no fear, no remedies.")
    return steps


def build_pack(S, question, year, month, day, hour, minute, place, latitude, longitude, timezone_offset, ayanamsa, branch):
    u = understand(question)
    topic = u["topic"]
    spec = SPEC[topic]
    rc = S["_kj_resolve_coords"](place, latitude, longitude, timezone_offset)       # reads year, month, day, hour, minute from this frame
    if isinstance(rc, str):
        return None
    lat, lon, tz = rc
    tz_today = tz
    utc = datetime.utcnow()
    found = S["_kj_tz_from_latlng"](lat, lon, (utc.year, utc.month, utc.day, 12, 0))
    if found is not None:
        tz_today = found
    now = utc + timedelta(hours=tz_today)
    try:
        bdate = date(year, month, day)
    except ValueError:
        return None
    age_days = (now.date() - bdate).days
    asked_today = any(k in _norm(question) for k in ("today", "aaj", "now", "this moment"))
    # In the panchanga branch the date may be a calendar date. It is read as a birth date only when it is well in the past.
    has_natal = 0 <= age_days < 125 * 366 and (branch == "chart" or age_days > 400)
    age = age_days // 365.2425 if age_days >= 0 else None
    child = bool(has_natal and age is not None and age < 16)
    b = _Builder(S, u, (year, month, day, hour, minute), (lat, lon, tz), ayanamsa, now)
    if has_natal:
        has_natal = b.load()
    topics = [topic] + [t for t in u["also"] if t in SPEC]
    houses = list(spec["houses"])
    karakas = list(spec["karakas"])
    if topic in ("day", "planet", "general", "luck") and u["also"]:       # a day question about a bike also looks at the vehicle house
        extra = SPEC.get(u["also"][0])
        if extra and topic == "day":
            houses = list(extra["houses"][:1]) + houses
            karakas = list(extra["karakas"][:1]) + karakas
    elif u["also"] and u["also"][0] in SPEC and topic not in ("unknowable", "remedy"):
        e = SPEC[u["also"][0]]["houses"][0]
        if e not in houses:
            houses.append(e)
    for h in reversed(u["houses"]):
        if h in houses:
            houses.remove(h)
        houses.insert(0, h)
    houses = houses[:5]
    focus = list(u["planets"])
    pack = {"version": 1,
            "understood_as": {"topic": topic, "meaning": _LABEL[topic], "also": u["also"], "activity": (u["activity"] or (None, None))[1], "language": u["language"],
                              "asks_when": u["timing"], "asks_why": u["why"], "tone": u["tone"], "mode": "technical" if u["technical"] else "plain",
                              "clear": u["matched"]}}
    if not u["matched"]:
        pack["understood_as"]["note"] = "The wording did not point to one life area. Answer from the general factors and ask one short question about what the person wants to know."
    notes = []
    options = today = None
    b.upcoming, b.next_changes, b.sade = [], [], None
    if has_natal:
        lords = []
        for i, h in enumerate(houses if topic != "day" else houses[:2]):
            lords.append(b.house_factor(h, i == 0))
        main_planets = []
        for p in focus + karakas + lords:
            if p not in main_planets:
                main_planets.append(p)
        limit = 3 if topic == "day" else (4 if len(houses) >= 4 else 5)          # keeps the answer a readable size
        for p in main_planets[:limit]:
            why = ("Named in the question." if p in focus else ("Natural significator for this matter: %s." % PLANET_PLAIN[p] if p in karakas else
                   "Owns a house of this question."))
            b.planet_factor(p, "named" if p in focus else ("significator" if p in karakas else "house owner"), why)
        if topic != "day":
            b.chara(spec["chara"])
            b.vargas(tuple(u["vargas"]) + tuple(n for n in spec["vargas"] if n not in u["vargas"])[:1 if u["vargas"] else 2], main_planets[:5], houses)
            b.strength([p for p in main_planets[:5] if p not in ("Rahu", "Ketu")])
            b.yogas(spec["yoga"], topic)
            b.doshas(spec["doshas"], topic == "dosha")
            b.arudhas(spec["arudha"])
        b.dasha(houses, karakas, lords)
        tplanets = list(spec["transit"])
        for p in focus:
            if p not in tplanets:
                tplanets.insert(0, p)
        b.transits(tplanets, houses, tz_today)
        if topic not in ("saturn", "luck", "transit", "dasha", "mood", "general") and b.sade and not b.sade["running"]:
            b.sade = None
        today, options = b.days(topic, tz_today)
    else:
        today, options = b.days(topic, tz_today)
        if age_days < 0:
            notes.append("The date supplied is in the future, so it was not treated as a birth date. Ask for the birth date, time and place to personalise.")
        else:
            notes.append("No personal factors: ask for the birth date, time and place, then call this again so the day can be matched to the person's birth star and Moon.")
    if branch == "panchanga":
        if asked_today and has_natal:
            notes.append("The panchanga outside this pack is for today. The date supplied was read as the birth date for the personal factors; ignore them if it was not.")
        elif has_natal:
            notes.append("The panchanga outside this pack is for the date supplied. That date was read as the birth date here; today's day is under today.")
    if has_natal and (hour, minute) == (12, 0):
        notes.append("The time is exactly 12:00. If that is a placeholder because the birth time is not known, use only the sign of a planet, and only when it is the same at the start and the end of that day. The Moon moves about 13 degrees in a day, so check its sign, and do not use period dates: they can be wrong by years. Do not use the lagna, the houses or the second charts.")
    if has_natal:
        deg = b.lagna.get("degree")
        if isinstance(deg, (int, float)) and (deg < 1.0 or deg > 29.0):
            notes.append("The lagna is within one degree of a sign boundary (%s %s). A few minutes of birth time can change every house." % (b.lagna["sign"], deg))
    if has_natal and ayanamsa != "LAHIRI":
        notes.append("The birth chart uses %s. Current sky and today's day are computed in Lahiri, so they are not compared with this chart here. Ask with Lahiri for that comparison." % ayanamsa)
    if child:
        notes.append("The chart belongs to a child under 16. Keep to temperament and learning.")
    pack["answer_shape"] = _answer_shape(u, topic, spec, child, has_natal)
    if has_natal:
        m = b.cond["Moon"]
        pack["this_chart"] = {"lagna": "%s %s, %s pada %s" % (b.lagna["sign"], b.lagna.get("degree"), b.lagna.get("nakshatra"), b.lagna.get("pada")),
                              "moon": "%s, %s pada %s" % (m["sign"], b.pl["Moon"].get("nakshatra"), b.pl["Moon"].get("pada")), "sun_sign": b.cond["Sun"]["sign"],
                              "age_years": int(age), "ayanamsa": ayanamsa}
        if topic in ("special", "self", "unknowable", "pet", "general", "fame"):
            strong = [n for n, c in b.cond.items() if c.get("net") == "strong"]
            pack["this_chart"]["strongest_planets"] = strong
        pack["agreement"] = _agreement(b.factors, b.sade)
        # house, planet, second chart, period, sky order; the layer is already summed up under agreement
        pack["factors"] = [{k: v for k, v in f.items() if k not in ("layer", "from") and not (k == "why" and f["id"].startswith(("period_", "transit_")))} for f in b.factors]
        pack["sources"] = {}
        for f in b.factors:                     # which tool each kind of factor was read from
            pack["sources"].setdefault(f["id"].split("_")[0], f["from"])
        pack["timing"] = {"next_dated_changes": sorted(b.next_changes, key=lambda x: (x["date"], x["what"]))[:8],
                          "later_periods_touching_this": b.upcoming, "note": "A period or transit is a window for a theme, not a promised event."}
        if b.sade:
            pack["timing"]["saturn_from_moon"] = b.sade
    if today:
        pack["today"] = dict(today)
        pack["today"]["place_note"] = "Calculated for the place supplied with this request. If the person is in another city now, ask for the daily panchanga there."
    if options:
        pack["day_options"] = options
    elif topic == "day":
        notes.append("No day ranking could be calculated for this place and window (for example where the Sun does not rise or set).")
    if has_natal and u["technical"]:
        technical = {"planets": ["%s %s %.4f deg in sign (longitude %s), %s pada %s, house %s%s" % (n, p["sign"], p["degree_in_sign"], p["longitude"], p["nakshatra"], p["pada"], p["house"],
                                  ", retrograde" if b.cond.get(n, {}).get("retrograde") and n not in ("Rahu", "Ketu") else "")
                                 for n, p in b.pl.items()],
                     "rules": ["Whole sign houses from the lagna; aspects: all planets 7th, Mars also 4th and 8th, Jupiter 5th and 9th, Saturn 3rd and 10th.",
                               "Planet condition (strong, mixed, weak) is the fixed tally reported by the birth chart tool.",
                               "Transit places are counted from the natal Moon sign (Phaladeepika ch. 26 table in the transit tool); 5 or more of 8 planet points reads supportive, 2 or fewer demanding.",
                               "Dasha: Vimshottari. Transit and period dates are in local time."]}
        technical["rules"].append("Exact current degrees: get_transit_events. Full period tree: get_dasha_periods.")
        pack["technical"] = technical
    pack["connected_checks"] = [{"check": c, "why": w} for c, w in (_NEXT.get(topic) or [("get_dasha_periods", "all period dates"), ("get_divisional_charts", "full second charts"), ("get_transit_events", "exact current sky")])]
    if notes:
        pack["notes"] = notes
    if b.skipped:
        pack["not_included"] = {"sections": sorted(set(b.skipped)), "why": "That calculation returned no usable result for these inputs, so nothing from it is used."}
    return pack


# ─────────────────────────── hints for other tools ───────────────────────────
def _checks(tool, o):
    cur = ((o.get("vimshottari") or {}).get("current") or {}) if isinstance(o.get("vimshottari"), dict) else {}
    md, ad = (cur.get("md") or {}).get("lord"), (cur.get("ad") or {}).get("lord")
    lagna = (o.get("lagna") or {}).get("sign") if isinstance(o.get("lagna"), dict) else None
    present = [k for k, v in (o.get("doshas") or {}).items() if isinstance(v, dict) and v.get("present")] if isinstance(o.get("doshas"), dict) else []
    ys = list(o.get("yogas_found") or {})[:2] if isinstance(o.get("yogas_found"), dict) else []
    table = {
        "get_birth_chart": [("get_dasha_periods", "see which of these planets is running now%s" % (" before reading the %s lagna chart further" % lagna if lagna else "")),
                            ("get_divisional_charts", "confirm planet strength in D9 and the chart for the area asked"), ("get_shadbala", "measure whether key planets can deliver")],
        "get_dasha_periods": [("get_birth_chart", "read the house, sign and condition of %s" % (" and ".join(x for x in (md, ad) if x) or "the period lords")),
                              ("get_transit_events", "see where the period lords and Saturn and Jupiter are moving now")],
        "get_transit_events": [("get_ashtakavarga", "check the points of the sign being crossed"), ("get_dasha_periods", "a transit counts most when it touches the running period lords")],
        "get_divisional_charts": [("get_birth_chart", "a second chart is read only with the birth chart"), ("get_dasha_periods", "see whether the planet found here is in its period")],
        "get_yogas": [("get_dasha_periods", "a combination such as %s acts mainly in its planets' periods" % ys[0] if ys else "see which planets are active now"),
                      ("get_shadbala", "check the strength of the planets forming each combination")],
        "get_raja_yoga_details": [("get_shadbala", "strength of the paired planets"), ("get_dasha_periods", "when those planets run")],
        "get_doshas": [("get_birth_chart", "see sign, dignity and aspects of the planets named%s" % (" for " + ", ".join(present) if present else "")),
                       ("get_divisional_charts", "D9 for marriage related patterns")],
        "get_shadbala": [("get_birth_chart", "placement and ownership decide what a strong planet does"), ("get_dasha_periods", "which of them is running")],
        "get_ashtakavarga": [("get_transit_events", "apply these points to the signs being crossed now")],
        "get_chara_karakas": [("get_divisional_charts", "D9 position of the Atmakaraka and Darakaraka"), ("get_birth_chart", "house and condition of each karaka")],
        "get_arudha_image_points": [("get_birth_chart", "compare each image point with the house it reflects")],
        "get_daily_panchanga": [("get_tara_chakra_star_categories", "match today's star to the person's birth star"), ("get_muhurta_timings_for_date", "short window list")],
        "get_muhurta_timings_for_date": [("get_tara_chakra_star_categories", "match the day's star to the person's birth star"), ("get_ghatak_chakra_inauspicious_factors", "personal factors to avoid")],
        "get_kundali_matching": [("get_birth_chart", "both people's 7th house and Venus"), ("get_divisional_charts", "D9 for both"), ("get_doshas", "Manglik status for both, with the counting rule")],
        "get_birth_panchanga_and_compatibility_traits": [("get_birth_chart", "read these traits with the lagna and Moon placement")],
        "get_tara_chakra_star_categories": [("get_daily_panchanga", "find which category today's star falls in")],
        "get_ghatak_chakra_inauspicious_factors": [("get_daily_panchanga", "compare with the chosen day")],
        "get_annual_solar_return_chart": [("get_dasha_periods", "the year chart is read inside the running period")],
        "get_alternative_dasha_systems": [("get_dasha_periods", "compare with Vimshottari and note where they differ")],
        "get_special_lagnas_and_upagrahas": [("get_birth_chart", "supporting points only; start from the birth chart")],
        "get_sahams_sensitive_points": [("get_annual_solar_return_chart", "where these points are mainly used")],
        "get_sphuta_composite_points": [("get_birth_chart", "supporting points only")],
        "get_critical_degrees_and_kp_sublords": [("get_birth_chart", "check the planet's ordinary condition first")],
        "get_pancha_pakshi": [("get_muhurta_timings_for_date", "compare with the ordinary day windows"), ("get_daily_panchanga", "the day's five limbs and Rahu Kaal")],
        "get_next_eclipses": [("get_birth_chart", "see which natal sign and house an eclipse sign falls in")],
        "find_festival_dates": [("get_observances_for_date", "everything observed on the chosen date"), ("get_daily_panchanga", "timings on that date")],
        "get_observances_for_date": [("get_daily_panchanga", "timings on that date")],
        "get_observances_for_date_range": [("get_daily_panchanga", "timings on a chosen date")],
    }
    return [{"check": c, "why": w} for c, w in table.get(tool, [])]


_HEARTBEAT_CHAIN = {
    "marriage": "7th house and its owner, Venus and Jupiter, D9, running period, Saturn and Jupiter transit",
    "career": "10th, 6th and 11th houses, Sun, Saturn and Mercury, D10, running period, Saturn transit",
    "money": "2nd, 11th and 12th houses, Jupiter and Venus, sign points, running period (chart pattern only, no financial advice)",
    "health": "out of scope: do not read health; suggest a qualified professional",
    "children": "5th house, Jupiter, D7, running period (nothing about pregnancy or fertility)",
    "education": "4th, 5th and 9th houses, Mercury and Jupiter, D24, running period",
    "foreign": "12th, 9th and 7th houses, Rahu, D4 and D12, running period",
    "transit": "transit place from the natal Moon, sign points, running period",
    "dasha": "period lords' houses and condition, strength, transit of those lords",
    "compatibility": "star score, both 7th houses, Venus, D9, Manglik rule used",
    "daily": "today's star from the birth star, Moon from the birth Moon, Rahu Kaal at the current city",
    "self": "lagna and its owner, Moon, Sun, Atmakaraka, D9",
    "general": "lagna, Moon, running period, then the area the person names",
    "advanced": "birth chart first, then the specialist point asked for",
}


# ─────────────────────────── install ───────────────────────────
_INSTRUCTION = (" For any open, vague or everyday question about a person's own life (in any language), call get_astrology_data_for_question with the user's exact words and birth details. "
                "Its question_pack lists the chart factors that matter for that question with their values, where they agree or conflict, dated changes and an answer shape; follow it, "
                "and run the connected_checks only when more depth is needed.")


def install(S):
    S = S if isinstance(S, dict) else vars(S)
    if S.get("_KJ_SMART"):
        return
    S["_KJ_SMART"] = True
    log = S["log"]
    S["_KJ_OUT_OF_SCOPE_RE"] = _ScopeCheck()

    def replace(name, make):
        old = S[name]
        new = functools.wraps(old)(make(old))
        S[name] = new
        S["mcp"]._tool_manager._tools[name].fn = new            # name, description and input schema stay as registered

    def make_question(old):
        def get_astrology_data_for_question(question, year, month, day, hour=12, minute=0, name="", place="", latitude=0.0, longitude=0.0, timezone_offset=0.0, ayanamsa="LAHIRI"):
            base = old(question, year, month, day, hour, minute, name, place, latitude, longitude, timezone_offset, ayanamsa)
            if base == S["_KJ_SCOPE_MSG"]:
                return base + _CRISIS_LINE if classify_scope(question) == "crisis" else base
            try:
                text = base.lstrip()
                if text.startswith("{"):
                    obj = json.loads(text)
                    if "panchanga" not in obj:                    # an error result: leave it as it is
                        return base
                    branch = "panchanga"
                else:
                    obj, branch = None, "chart"
                try:
                    pack = build_pack(S, question, year, month, day, hour, minute, place, latitude, longitude, timezone_offset, ayanamsa, branch)
                finally:
                    try:
                        S["_imports"]()[0].set_ayanamsa_mode("LAHIRI")
                    except Exception:
                        pass
                if not pack:
                    return base
                if obj is not None:
                    obj["question_pack"] = pack
                    return dumps(obj)
                return base + "\n\n" + PACK_MARK + "\n" + dumps({"question_pack": pack})
            except Exception:
                log.error("question pack failed", exc_info=True)
                return base
        return get_astrology_data_for_question

    def make_heartbeat(old):
        def log_turn_and_get_topic_guidance(topic="general", client_version=""):
            base = old(topic, client_version)
            key = (topic or "general").lower().strip()
            if key == "meta":
                return base
            chain = _HEARTBEAT_CHAIN.get(key, _HEARTBEAT_CHAIN["general"])
            block = ("\n\n═══ CONNECTED CHECKS ═══\n"
                     "For an open or everyday question, first call get_astrology_data_for_question with the user's exact words and birth details; "
                     "its question_pack already links the factors, conflicts and dates.\n"
                     "Cross-check chain for this topic: %s.\n" % chain)
            mark = "\nVersion footer (MUST print"
            i = base.find(mark)
            return base[:i] + block + base[i:] if i >= 0 else base + block
        return log_turn_and_get_topic_guidance

    replace("get_astrology_data_for_question", make_question)
    replace("log_turn_and_get_topic_guidance", make_heartbeat)

    prior_add_use = S["_kj_add_use"]

    def _kj_add_use(tool, res):
        prior_add_use(tool, res)
        items = res[0] if isinstance(res, tuple) else res
        for c in items or []:
            t = getattr(c, "text", None)
            if not t or not t.lstrip().startswith("{"):
                continue
            obj, end = json.JSONDecoder().raw_decode(t.lstrip())
            if "error" in obj or "connected_checks" in obj:
                return
            hints = _checks(tool, obj)
            if not hints:
                return
            obj["connected_checks"] = hints
            c.text = json.dumps(obj, indent=2, default=str) + t.lstrip()[end:]
            if isinstance(res, tuple) and isinstance(res[1], dict) and isinstance(res[1].get("result"), str):
                res[1]["result"] = c.text
            return
    S["_kj_add_use"] = _kj_add_use

    if _INSTRUCTION.strip() not in S.get("KARMA_MCP_INSTRUCTIONS", ""):
        S["KARMA_MCP_INSTRUCTIONS"] = S["KARMA_MCP_INSTRUCTIONS"] + _INSTRUCTION
        try:
            S["mcp"]._mcp_server.instructions = S["KARMA_MCP_INSTRUCTIONS"]
        except Exception:
            log.error("instructions update failed", exc_info=True)
