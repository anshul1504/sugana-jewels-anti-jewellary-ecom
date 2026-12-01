import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]      # the project folder (where manage.py is)
sys.path.insert(0, str(ROOT))
import os, sys, re, json
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()
from django.test.utils import setup_test_environment
setup_test_environment()
from django.conf import settings
settings.ALLOWED_HOSTS.append("testserver")
from django.test import Client
from content.models import BlogPost
from catalog.models import Product


def check(l, c):
    print(("PASS " if c else "FAIL ") + l)


def ld(h):
    return [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', h, re.S)]


c = Client()
slug = BlogPost.objects.first().slug
pslug = Product.objects.filter(is_active=True).first().slug
urls = ["/", "/blog/", "/blog/?cat=care", "/gift-guide/", "/offers/", "/anti-tarnish-jewellery/", "/size-guide/", "/contact/",
        "/faqs/", "/about/", "/shop/", "/shop/category/rings/", "/jewellery-care/", "/sitemap.xml", "/robots.txt",
        "/manifest.webmanifest", "/cart/", "/track-order/", f"/blog/{slug}/", f"/product/{pslug}/"]
for u in urls:
    r = c.get(u)
    check(f"{u} -> {r.status_code}", r.status_code == 200)
h = c.get(f"/blog/{slug}/").content.decode()
check("blog post formatting (h2, li, internal link) + BlogPosting", "<h2>" in h and "<li>" in h and 'href="/' in h and "BlogPosting" in h)
for u in ["/", f"/blog/{slug}/", f"/product/{pslug}/", "/anti-tarnish-jewellery/", "/shop/category/rings/"]:
    try:
        n = len(ld(c.get(u).content.decode()))
        ok = n > 0
    except Exception as e:
        ok = False
        print(e)
    check(f"valid JSON-LD on {u}", ok)
ph = c.get(f"/product/{pslug}/").content.decode()
check("product has Product+offers schema", any(x.get("@type") == "Product" and x["offers"]["price"] for x in ld(ph)))
check("filtered shop is noindex", 'content="noindex,follow"' in c.get("/shop/?q=ring").content.decode())
check("plain category is indexable", 'content="index,follow' in c.get("/shop/category/rings/").content.decode())
check("cart/track are noindex", all("noindex,nofollow" in c.get(u).content.decode() for u in ["/cart/", "/track-order/"]))
home = c.get("/").content.decode()
check("home: Store + WebSite schema, en-IN, canonical, manifest", all(k in home for k in ['lang="en-IN"', '"@type":"Store"', "SearchAction", 'rel="canonical"', 'rel="manifest"']))
sm = c.get("/sitemap.xml").content.decode()
check("sitemap has blog, guides, collections, products", all(k in sm for k in ["/blog/", "/size-guide/", "/gift-guide/", "/shop/collection/", "/product/"]))
rb = c.get("/robots.txt").content.decode()
check("robots blocks private + filter urls and lists sitemap", "Disallow: /cart/" in rb and "?q=" in rb and "Sitemap:" in rb)
check("More menu lists the new pages", all(k in home for k in ["Anti-Tarnish Explained", "Size Guide", "Gift Guide", "Offers &amp; Coupons", "Shipping &amp; Returns"]))
check("blog category filter works", "Jewellery Care" in c.get("/blog/?cat=care").content.decode())
titles = {u: re.search(r"<title>(.*?)</title>", c.get(u).content.decode(), re.S).group(1).strip() for u in ["/", "/blog/", "/gift-guide/", f"/product/{pslug}/"]}
check("unique titles: " + str(len(set(titles.values()))) + "/4", len(set(titles.values())) == 4)
print(json.dumps(titles, indent=1)[:600])
