"""Search: multi-word, plurals, Hinglish names, SKU codes, relevance order, live suggestions.  Run: python scripts/checks/check_search.py"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django

django.setup()
from django.conf import settings
from django.test import Client
from django.test.utils import setup_test_environment

setup_test_environment()
settings.ALLOWED_HOSTS.append("testserver")
from django.core.cache import cache

from catalog.models import Product
from catalog.search import annotate_rank, search_filter


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)


def hits(q):
    return list(Product.objects.filter(is_active=True).filter(search_filter(q)).distinct())


cache.clear()
c = Client()
earr = hits("earrings")
check(f"'earrings' finds earrings only ({len(earr)})", earr and all(p.category.name == "Earrings" or "earring" in (p.name + p.description).lower() for p in earr))
rings = hits("ring")
check(f"'ring' does NOT return Earrings ({len(rings)} hits)", rings and not any(p.category.name == "Earrings" for p in rings))
check("'gold necklace' (two words) finds golden chains / pendants", len(hits("gold necklace")) > 0)
jh = hits("jhumka")
check("'jhumka' (Hinglish) finds earrings (and the earring sets)", jh and all(p.category.name == "Earrings" or "earring" in (p.name + p.description).lower() for p in jh))
check("'kada' finds bracelets / bangles", hits("kada") and all(p.category.name == "Bracelets" for p in hits("kada")))
check("'anguthi' finds rings", hits("anguthi") and all(p.category.name == "Rings" for p in hits("anguthi")))
sku = Product.objects.filter(sku="RA-3").first()
check("'ra3' / 'RA 3' / 'ra-3' find the product with that SKU", sku and all(sku in hits(q) for q in ("ra3", "RA 3", "ra-3")))
check("gibberish finds nothing", hits("xqzvbn") == [])
check("typing 'ear' (partial word) finds earrings", len(hits("ear")) > 0)
ranked = list(annotate_rank(Product.objects.filter(is_active=True).filter(search_filter("pearl")), "pearl").order_by("-search_rank", "-id")[:3])
check("best match first: top 'pearl' results have pearl in the name", ranked and all("pearl" in p.name.lower() for p in ranked))

r = c.get("/shop/?q=gold+necklace")
html = r.content.decode()
check("shop page shows results for a 2-word search + 'Best match' sort", r.status_code == 200 and "Best match" in html)
check("shop page with a search keeps working when empty", c.get("/shop/?q=xqzvbn").status_code == 200)

d = c.get("/search/suggest/?q=pearl").json()
check("suggest api returns products with image, price, url", d["total"] > 0 and d["products"] and all(k in d["products"][0] for k in ("name", "url", "price", "image", "category")))
check("suggest api matches categories for 'ring'", any(x["name"] == "Rings" for x in c.get("/search/suggest/?q=ring").json()["categories"]))
check("suggest api ignores 1-letter queries", c.get("/search/suggest/?q=a").json()["total"] == 0)
check("suggest api is rate limited (150/min)", (lambda: [c.get("/search/suggest/?q=pearl", REMOTE_ADDR="8.8.4.4") for _ in range(152)][-1].json()["total"] == 0)())
home = c.get("/").content.decode()
check("search popup has the live results box and popular searches", 'id="searchResults"' in home and "Popular searches" in home and 'data-suggest-url' in home)
cache.clear()
