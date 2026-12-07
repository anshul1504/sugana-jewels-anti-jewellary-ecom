"""Stock can be typed on the admin product page; every change lands in the stock history.   python scripts/checks/check_admin_stock_edit.py"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django

django.setup()
from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client
from django.test.utils import setup_test_environment

setup_test_environment()
settings.ALLOWED_HOSTS.append("testserver")

from catalog.models import Product, StockMovement


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)


U = get_user_model()
U.objects.filter(username="stock.edit.check").delete()
U.objects.create_superuser("stock.edit.check", "s@example.com", "Check#2026pass")
c = Client()
c.login(username="stock.edit.check", password="Check#2026pass")

plain = Product.objects.filter(is_active=True, size_stock={}).first()
sized = Product.objects.exclude(size_stock={}).first()
saved = {p.pk: (p.stock, p.offline_stock, p.size_stock, p.offline_size_stock) for p in (plain, sized)}


def form_data(p, **over):
    d = {"name": p.name, "slug": p.slug, "sku": p.sku, "category": p.category_id, "short_description": p.short_description,
         "description": p.description, "care_instructions": p.care_instructions or "", "price": str(p.price), "mrp": p.mrp or "",
         "material": p.material, "stone_type": p.stone_type, "plating": p.plating, "finish_options": p.finish_options,
         "size_options": p.size_options, "weight_grams": p.weight_grams or "", "is_active": "on",
         "stock": p.stock, "offline_stock": p.offline_stock, "size_stock": __import__("json").dumps(p.size_stock),
         "offline_size_stock": __import__("json").dumps(p.offline_size_stock or {}),
         "images-TOTAL_FORMS": 0, "images-INITIAL_FORMS": 0, "images-MIN_NUM_FORMS": 0, "images-MAX_NUM_FORMS": 1000,
         "movements-TOTAL_FORMS": 0, "movements-INITIAL_FORMS": 0, "movements-MIN_NUM_FORMS": 0, "movements-MAX_NUM_FORMS": 1000}
    d.update(over)
    return d


page = c.get(f"/admin/catalog/product/{plain.pk}/change/").content.decode()
check("stock fields are editable inputs now (not read-only text)", 'name="stock"' in page and 'name="offline_stock"' in page and 'name="size_stock"' in page)

before = StockMovement.objects.filter(product=plain).count()
old_stock = plain.stock
r = c.post(f"/admin/catalog/product/{plain.pk}/change/", form_data(plain, stock=old_stock + 7, offline_stock=4), follow=False)
plain.refresh_from_db()
check(f"saving a new website stock number works ({old_stock} -> {plain.stock}) and store stock = 4", r.status_code == 302 and plain.stock == old_stock + 7 and plain.offline_stock == 4)
moves = list(StockMovement.objects.filter(product=plain).order_by("-id")[:2])
check("both changes are written to stock history", StockMovement.objects.filter(product=plain).count() == before + 2
      and {(m.channel, m.change) for m in moves} == {("online", 7), ("offline", 4)} and all(m.note == "Edited on the product page" for m in moves))

r = c.post(f"/admin/catalog/product/{plain.pk}/change/", form_data(plain, stock=-3), follow=False)
check("a negative stock number is refused", r.status_code == 200)

if sized:
    import json
    sizes = dict(sized.size_stock)
    first = sorted(sizes)[0]
    sizes[first] = sizes[first] + 3
    r = c.post(f"/admin/catalog/product/{sized.pk}/change/", form_data(sized, size_stock=json.dumps(sizes), stock=0), follow=False)
    sized.refresh_from_db()
    check("sized product: total follows the sum of the sizes", r.status_code == 302 and sized.stock == sum(sizes.values()) and sized.size_stock[first] == sizes[first])
    check("sized product: only the changed size is logged (+3)", StockMovement.objects.filter(product=sized, size=first, change=3).exists())
    r = c.post(f"/admin/catalog/product/{sized.pk}/change/", form_data(sized, size_stock='{"16": "abc"}'), follow=False)
    check("a size with letters instead of a number is refused", r.status_code == 200)

# put everything back
for p in (plain, sized):
    if p:
        s = saved[p.pk]
        Product.objects.filter(pk=p.pk).update(stock=s[0], offline_stock=s[1], size_stock=s[2], offline_size_stock=s[3])
StockMovement.objects.filter(note="Edited on the product page").delete()
U.objects.filter(username="stock.edit.check").delete()
