"""Storefront search: several words, plurals, Hinglish names and SKU codes all work.

Every word the customer types must be found somewhere in the product (name, description, category, stone, material or SKU);
a word also matches its common synonyms (e.g. "jhumka" finds earrings, "kada" finds bracelets and bangles).
"""
import re

from django.db.models import Case, IntegerField, Q, Value, When

# what customers type  ->  words that really appear in our catalogue
SYNONYMS = {
    "necklace": ["chain", "pendant", "necklace"], "chain": ["chain", "necklace", "pendant"], "haar": ["necklace", "chain", "pendant"],
    "mala": ["necklace", "chain"], "pendant": ["pendant", "necklace", "chain"], "locket": ["pendant"],
    "earring": ["earring", "huggie"], "jhumka": ["earring"], "jhumki": ["earring"],
    "jhumke": ["earring"], "bali": ["hoop", "earring", "huggie"], "stud": ["stud", "earring"], "hoop": ["hoop", "huggie", "earring"],
    "tops": ["stud", "earring"], "danglers": ["earring"],
    "ring": ["ring"], "anguthi": ["ring"], "angoothi": ["ring"], "band": ["band", "ring"],
    "bracelet": ["bracelet", "bangle", "cuff", "kada"], "kada": ["bracelet", "bangle", "cuff", "kada"], "bangle": ["bangle", "bracelet", "cuff"],
    "kangan": ["bangle", "bracelet", "cuff"], "cuff": ["cuff", "bangle", "bracelet"],
    "set": ["set"], "sets": ["set"], "combo": ["set"], "gift": ["set"],
    "pearl": ["pearl", "moti"], "moti": ["pearl"], "crystal": ["crystal", "zircon", "stone"], "stone": ["stone", "crystal"],
    "gold": ["gold", "golden"], "golden": ["gold", "golden"], "heart": ["heart"], "evil": ["evil", "eye"], "eye": ["eye", "evil"],
}
SKU_LIKE = re.compile(r"^([a-z]{1,4})[\s\-]*(\d{1,3})$")


def tokens(q):
    return re.findall(r"[\w\-]+", (q or "").lower())[:6]


def _variants(term):
    out = {term}
    if term.endswith("s") and len(term) > 3:
        out.add(term[:-1])                               # earrings -> earring
    for t in list(out):
        out.update(SYNONYMS.get(t, []))
    return out


def _word(field, v):
    """The word `v` starts a word in `field` ("ring" matches "Rings" and "Gold Ring", not "Earrings")."""
    return (Q(**{f"{field}__istartswith": v}) | Q(**{f"{field}__icontains": " " + v}) | Q(**{f"{field}__icontains": "-" + v})
            | Q(**{f"{field}__icontains": chr(10) + v}))


def _term_q(variant):
    return (_word("name", variant) | _word("short_description", variant) | _word("description", variant)
            | Q(sku__icontains=variant) | _word("category__name", variant)
            | Q(stone_type__icontains=variant) | Q(material__icontains=variant))


def search_filter(q):
    """A Q object for Product: all typed words must match (each one directly or through a synonym)."""
    toks = tokens(q)
    if not toks:
        return Q()
    cond = Q()
    for term in toks:
        tq = Q()
        for v in _variants(term):
            tq |= _term_q(v)
        cond &= tq
    m = SKU_LIKE.match((q or "").strip().lower())
    if m:                                               # "ra3", "ra 3", "bra-21" -> SKU RA-3 / BRA-21
        cond |= Q(sku__iexact=f"{m.group(1)}-{m.group(2)}")
    return cond


def annotate_rank(qs, q):
    """Best matches first: whole phrase in the name > a word in the name > a word in the category."""
    phrase = (q or "").strip().lower()
    rank = Case(When(_word("name", phrase), then=Value(8)), default=Value(0), output_field=IntegerField())
    for term in tokens(q):
        for v in _variants(term):
            rank = rank + Case(When(_word("name", v), then=Value(3)), default=Value(0), output_field=IntegerField())
            rank = rank + Case(When(_word("category__name", v), then=Value(1)), default=Value(0), output_field=IntegerField())
    return qs.annotate(search_rank=rank)
