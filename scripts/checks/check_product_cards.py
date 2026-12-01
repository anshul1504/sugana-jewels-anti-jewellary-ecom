import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]      # the project folder (where manage.py is)
sys.path.insert(0, str(ROOT))
import os, sys
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()
from django.test.utils import setup_test_environment
setup_test_environment()
from django.conf import settings
settings.ALLOWED_HOSTS.append("testserver")
from django.db import connection
from django.test import Client
from django.test.utils import CaptureQueriesContext
from catalog.models import Product, Review

def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)

H = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
anon = Client()
with CaptureQueriesContext(connection) as q:
    r = anon.get("/shop/")
html = r.content.decode()
check(f"shop page renders 12 proper cards ({html.count('<article class=\"product-item pcard')})", html.count('<article class="product-item pcard') == 12)
check(f"no N+1 queries on the shop page ({len(q)} queries)", len(q) < 45)
check("cards show category, price, Add to cart", "pcard-cat" in html and "pcard-price" in html and "Add to cart" in html)
check("second photo present for hover swap", 'class="pcard-img alt"' in html)
sized = Product.objects.exclude(size_stock={}).first()
check("size-based product shows 'Select size' instead of Add to cart", "Select size" in anon.get(f"/shop/?q={sized.sku}").content.decode())
sold = Product.objects.filter(is_active=True).first(); old_stock = sold.stock
Product.objects.filter(pk=sold.pk).update(stock=0)
check("sold-out product shows a disabled 'Sold out' button + badge", "pcard-btn disabled" in anon.get(f"/shop/?q={sold.sku}").content.decode())
Product.objects.filter(pk=sold.pk).update(stock=3)
check("low stock shows 'Only 3 left'", "Only 3 left" in anon.get(f"/shop/?q={sold.sku}").content.decode())
Product.objects.filter(pk=sold.pk).update(stock=old_stock)

# wishlist hearts
c = Client(); c.post("/account/login/", {"username": "demo.customer@example.com", "password": "Demo@12345"}, **H)
page = c.get("/shop/?q=" + Product.objects.filter(wishlistitem__user__username="demo.customer@example.com").first().sku).content.decode()
check("saved products show a filled (active) heart", 'class="active"' in page and "fa-solid fa-heart" in page)
free = Product.objects.exclude(wishlistitem__user__username="demo.customer@example.com").first()
r = c.post(f"/account/wishlist/toggle/{free.id}/", {"next": "/shop/"}, **H).json()
check("heart click (ajax) adds to wishlist and returns the new count", r["ok"] and r["added"] and r["count"] == 4)
r = c.post(f"/account/wishlist/toggle/{free.id}/", {"next": "/shop/"}, **H).json()
check("second click removes it", r["ok"] and not r["added"] and r["count"] == 3)
check("anonymous heart click asks to log in (no redirect)", anon.post(f"/account/wishlist/toggle/{free.id}/", {"next": "/shop/"}, **H).json().get("login") is True)

# ratings
p = Product.objects.filter(is_active=True).last()
Review.objects.create(product=p, name="T", rating=4, comment="nice one", is_approved=True)
check("card shows star rating + review count once reviewed", "pcard-rating" in anon.get(f"/shop/?q={p.sku}").content.decode())
Review.objects.filter(name="T", comment="nice one").delete()
check("home page uses the same card", anon.get("/").content.decode().count('<article class="product-item pcard') > 20)
print("done")
