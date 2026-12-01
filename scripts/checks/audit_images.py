import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]      # the project folder (where manage.py is)
sys.path.insert(0, str(ROOT))
import os, sys, re, collections
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()
from django.test.utils import setup_test_environment
setup_test_environment()
from django.conf import settings
settings.ALLOWED_HOSTS.append("testserver")
from django.test import Client
from catalog.models import Product, Category, ProductImage
from content.models import BlogPost

c = Client()
pages = ["/", "/shop/", "/shop/?page=2", "/blog/", "/about/", "/contact/", "/faqs/", "/gift-guide/", "/offers/", "/size-guide/",
         "/anti-tarnish-jewellery/", "/jewellery-care/", "/cart/", "/track-order/"]
pages += [f"/shop/category/{x.slug}/" for x in Category.objects.all()]
pages += [b.get_absolute_url() for b in BlogPost.objects.all()]
pages += [p.get_absolute_url() for p in Product.objects.filter(is_active=True)]
srcs = collections.defaultdict(set)
bad_pages = []
for u in pages:
    r = c.get(u)
    if r.status_code != 200:
        bad_pages.append((u, r.status_code))
        continue
    h = r.content.decode()
    for m in re.findall(r'(?:src|srcset|data-src)="([^"]+)"', h):
        for s in m.split(","):
            s = s.strip().split(" ")[0]
            if s.startswith(("/static/", "/media/")):
                srcs[s.split("?")[0]].add(u)
    for m in re.findall(r"url\(([^)]+)\)", h):
        m = m.strip("'\" ").split("?")[0]
        if m.startswith(("/static/", "/media/")):
            srcs[m].add(u)
missing = []
for s in srcs:
    rel = s.replace("/static/", "static/", 1) if s.startswith("/static/") else s.replace("/media/", "media/", 1)
    from urllib.parse import unquote
    if not os.path.exists(os.path.join(settings.BASE_DIR, unquote(rel))):
        missing.append((s, sorted(srcs[s])[:2]))
print("pages checked:", len(pages), "bad pages:", bad_pages[:5])
print("distinct image URLs:", len(srcs), "missing:", len(missing))
for m in missing[:15]:
    print("  MISSING", m)
theme = sorted(s for s in srcs if re.search(r"/static/images/(post-|collection-|hero-|about-|product-|testimonial|team|gallery)", s) and "/hero/" not in s and "/covers/" not in s)
print("old theme stock images still used:", len(theme))
for s in theme[:20]:
    print("  ", s, sorted(srcs[s])[:2])
# products
no_img = [p.sku for p in Product.objects.filter(is_active=True) if not p.images.exists()]
files_missing = [i.id for i in ProductImage.objects.all() if not os.path.exists(i.image.path)]
no_life = Product.objects.filter(is_active=True).exclude(images__is_lifestyle=True).distinct().count()
print("active products:", Product.objects.filter(is_active=True).count(), "| without any photo:", len(no_img), no_img[:5], "| image rows with missing file:", len(files_missing),
      "| without a worn/lifestyle photo:", no_life)
nocat = [x.name for x in Category.objects.all() if not x.image]
print("categories without image:", nocat)
nocov = [p.slug for p in Product.objects.filter(is_active=True) if not os.path.exists(os.path.join(settings.MEDIA_ROOT, "product_covers", p.slug + ".jpg"))]
print("products without cover:", len(nocov))
