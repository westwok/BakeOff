"""Name clean-up and fuzzy matching for ingredients and suppliers."""
import re

from rapidfuzz import fuzz, process

TYPO_FIXES = {
    r"\bsainburys\b": "sainsburys",
    r"\bsainsbuys\b": "sainsburys",
    r"\bsainsbury\b": "sainsburys",
    r"\bmorisons\b": "morrisons",
    r"\bcosto\b": "costco",
    r"\bgroud\b": "ground",
    r"\bsunflour\b": "sunflower",
    r"\bsunlower\b": "sunflower",
    r"\bwallnuts?\b": "walnuts",
    r"\bchoclate\b": "chocolate",
    r"\bvanila\b": "vanilla",
    r"\bmuscavodo\b": "muscovado",
    r"\bbicobante\b": "bicarbonate",
    r"\braspberrys\b": "raspberries",
    r"\bstrawberrys\b": "strawberries",
    r"\bblackberrys\b": "blackberries",
    r"\bcardomom\b": "cardamom",
    r"\bcardomon\b": "cardamom",
    r"\bcardamon\b": "cardamom",
    r"\bcarrway\b": "caraway",
    r"\bcarraway\b": "caraway",
    r"\bmazipan\b": "marzipan",
    r"\bcurrents\b": "currants",
    r"\bredcurrents\b": "redcurrants",
    r"\bcelophane\b": "cellophane",
    r"\bmascapone\b": "mascarpone",
    r"\bphiladephia\b": "philadelphia",
    r"\bingri?e?d[ie]+a?nts?\b": "ingredients",
    r"\bingreid[ie]+a?nts?\b": "ingredients",
    r"\bfull fat milk\b": "whole milk",
    r"\bsour cream\b": "soured cream",
    r"\bbaking soda\b": "bicarbonate of soda",
    r"\bnielsen massey\b": "neilsen massey",
    r"\bwatgego\b": "watergo",
    r"\bisgny\b": "isigny",
    r"\bcinamon\b": "cinnamon",
    r"\bcaremel\b": "caramel",
    r"\btyme\b": "thyme",
    r"\bmeduim\b": "medium",
}

# words that must agree for two names to be the same ingredient
DISTINGUISHING = {
    "light", "dark", "white", "milk", "plain", "strong", "self", "wholemeal", "rye", "organic",
    "fresh", "frozen", "dried", "ground", "whole", "flaked", "nibbed", "golden", "caster", "icing",
    "granulated", "demerara", "brown", "double", "whipping", "soured", "green", "black", "red",
    "fine", "coarse", "seed", "seeds", "paste", "extract", "powder", "stick", "sticks", "pods",
    "jam", "curd", "juice", "zest", "oil", "sugar", "flour", "cream", "cheese", "chocolate",
}


def clean(name):
    """Lower-case, typo-fixed, whitespace-collapsed form used for matching."""
    s = name.lower().replace("&amp;", "&").strip()
    s = re.sub(r"\s+", " ", s)
    for pat, rep in TYPO_FIXES.items():
        s = re.sub(pat, rep, s)
    return s


# whole-name synonyms applied after clean-up (key -> preferred key)
SYNONYMS = {
    "chocolate 70%": "dark chocolate 70%",
    "pistachios": "pistachio nuts",
    "fresh strawberries": "strawberries",
    "philadelphia": "cream cheese",
    "full fat cream cheese": "cream cheese",
}


def matching_key(name):
    """clean() minus bracketed/size notes, e.g. 'Eggs (Free Range) 68g each' -> 'eggs'."""
    s = re.sub(r"\(.*?\)", "", clean(name))
    s = re.sub(r"\b\d+\s*g each\b", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return SYNONYMS.get(s, s)


def display(name):
    """Tidy name for a new canonical entry, keeping the original's capitals (e.g. 'HB')."""
    raw_case = {w.lower(): w for w in re.findall(r"[\w%&'.-]+", name)}
    words = []
    for w in matching_key(name).split(" "):
        orig = raw_case.get(w)
        if orig and not orig.islower():
            words.append(orig[:1].upper() + orig[1:])
        else:
            words.append(w[:1].upper() + w[1:])
    return " ".join(words)


def _numbers(s):
    return set(re.findall(r"\d+", s))


def compatible(a, b):
    """Guard against merging e.g. 'Dark Chocolate 70%' with 'Dark Chocolate 50%'."""
    if _numbers(a) != _numbers(b):
        return False
    wa = set(a.split()) & DISTINGUISHING
    wb = set(b.split()) & DISTINGUISHING
    return wa == wb


def _plural_key(s):
    return " ".join(w[:-1] if len(w) > 3 and w.endswith("s") else w for w in s.split())


def best_match(name, candidates, threshold=88):
    """Return (candidate, score) for the best compatible match, or (None, 0).

    candidates: dict of matching_key -> canonical display name.
    """
    key = matching_key(name)
    if key in candidates:
        return candidates[key], 100
    pk = _plural_key(key)
    for ck, disp in candidates.items():
        if _plural_key(ck) == pk:
            return disp, 99
    for ck, score, _ in process.extract(key, list(candidates), scorer=fuzz.WRatio, limit=5):
        if score >= threshold and compatible(key, ck):
            return candidates[ck], round(score)
    return None, 0


# suppliers are compared on letters/digits only: 'Chocolate Trading' ~ 'chocolatetradingco.com'
SUPPLIER_SYNONYMS = {
    "bwol": "buywholefoodsonline",
    "bwfo": "buywholefoodsonline",
    "bwho": "buywholefoodsonline",
}


def supplier_key(name):
    s = re.sub(r"[^a-z0-9]", "", clean(name))
    return SUPPLIER_SYNONYMS.get(s, s)


def best_supplier_match(name, candidates):
    """candidates: dict supplier_key -> display name. Exact, prefix (>=5 chars) or near-identical."""
    key = supplier_key(name)
    if key in candidates:
        return candidates[key], 100
    for ck, disp in candidates.items():
        short, long_ = sorted((key, ck), key=len)
        if len(short) >= 5 and long_.startswith(short):
            return disp, 95
    hit = process.extractOne(key, list(candidates), scorer=fuzz.ratio, score_cutoff=92)
    if hit:
        return candidates[hit[0]], round(hit[1])
    return None, 0


EACH_WORDS = re.compile(
    r"\b(eggs?|lemons?|oranges?|limes?|piping bags?|cases?|pods?|sticks?|boards?|ribbon|cellophane|"
    r"tonka beans?|bananas?|pears?|apples?|nutmeg|muffin cases?|cinnamon stick)\b",
    re.I,
)
LIQUID_WORDS = re.compile(
    r"\b(milk|cream|oil|extract|rum|brandy|vodka|kirsch|armagnac|water|vinegar|aquafaba)\b", re.I
)


def guess_unit(name, pack_sizes=()):
    n = clean(name)
    if re.search(r"\b(powder|paste|jam|curd|zest)\b", n):
        return "g"
    if re.search(r"\b(extract|oil)\b", n):
        return "ml"
    if EACH_WORDS.search(n):
        sizes = [s for s in pack_sizes if s]
        if not sizes or max(sizes) <= 120:
            return "each"
    if LIQUID_WORDS.search(n) and "cheese" not in n:
        return "ml"
    return "g"
