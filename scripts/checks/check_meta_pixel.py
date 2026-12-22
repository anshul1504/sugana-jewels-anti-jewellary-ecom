"""Meta Pixel events and the Meta catalogue feed.   python scripts/checks/check_meta_pixel.py"""
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django

django.setup()
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.test import Client
from django.test.utils import setup_test_environment

setup_test_environment()
settings.ALLOWED_HOSTS.append("testserver")

from catalog.models import Product
from content.models import SiteSettings
from orders.models import Order, OrderItem

H = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
PIXEL = "1163938899949298"


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)


def events(html):
    m = re.search(r"var evs=(\[.*?\]);evs\.forEach", html, re.S)
    return json.loads(m.group(1)) if m else []


cfg = SiteSettings.load()
old = (cfg.meta_pixel_id, cfg.facebook_domain_verification)
cache.clear()
U = get_user_model()
U.objects.filter(email__endswith=".pixel@example.com").delete()

# --- nothing is sent without a Pixel ID
cfg.meta_pixel_id = ""
cfg.save()
check("no Pixel ID -> no Pixel code on the site", "fbevents.js" not in Client().get("/").content.decode())

cfg.meta_pixel_id = PIXEL
cfg.facebook_domain_verification = "abc123verify"
cfg.save()
home = Client().get("/").content.decode()
check("Pixel base code: init with the right ID + PageView", f"fbq('init','{PIXEL}')" in home and "fbq('track','PageView')" in home)
check("noscript fallback image is present", f"facebook.com/tr?id={PIXEL}" in home)
check("domain verification meta tag is present", 'name="facebook-domain-verification" content="abc123verify"' in home)

p = Product.objects.filter(is_active=True, stock__gte=2).exclude(size_stock__isnull=False).first() or Product.objects.filter(is_active=True, stock__gte=2).first()
c = Client()
ev = events(c.get(p.get_absolute_url()).content.decode())
check("product page sends ViewContent with sku, price, INR", ev and ev[0]["name"] == "ViewContent" and ev[0]["params"]["content_ids"] == [p.sku]
      and ev[0]["params"]["currency"] == "INR" and ev[0]["params"]["value"] == float(p.final_price))
ev = events(c.get("/shop/?q=earrings").content.decode())
check("search sends a Search event with the words typed", ev and ev[0]["name"] == "Search" and ev[0]["params"]["search_string"] == "earrings")

res = c.post(f"/cart/add/{p.id}/", {"quantity": "2"}, **H).json()
check("ajax add-to-cart returns AddToCart data (id, value for 2 pieces)", res["ok"] and res["pixel"]["content_ids"] == [p.sku] and res["pixel"]["value"] == float(p.final_price) * 2)
c2 = Client()
c2.post(f"/cart/add/{p.id}/", {"quantity": "1", "next": "/cart/"})
ev = events(c2.get("/cart/").content.decode())
check("normal (non-ajax) add-to-cart fires AddToCart on the next page, once", ev and ev[0]["name"] == "AddToCart" and not events(c2.get("/cart/").content.decode()))

# --- logged-in buyer: checkout + purchase
email = "buyer.pixel@example.com"
u = U.objects.create_user(email, email, "Pixel#2026pass")
b = Client()
b.login(username=email, password="Pixel#2026pass")
b.post(f"/cart/add/{p.id}/", {"quantity": "1", "next": "/cart/"})
b.get("/cart/")                                   # consume the AddToCart event
ev = events(b.get("/checkout/").content.decode())
check("checkout page sends InitiateCheckout with items and value", ev and ev[0]["name"] == "InitiateCheckout" and ev[0]["params"]["content_ids"] == [p.sku] and ev[0]["params"]["num_items"] == 1)

o = Order.objects.create(user=u, full_name="P T", email=email, phone="9876543210", line1="x", city="c", state="s", pincode="452001",
                         payment_method="razorpay", is_paid=True, status="confirmed", subtotal=500, total=500)
OrderItem.objects.create(order=o, product=p, name=p.name, sku=p.sku, price=500, quantity=1)
unpaid = Order.objects.create(user=u, full_name="P T", email=email, phone="9876543210", line1="x", city="c", state="s", pincode="452001",
                              payment_method="razorpay", is_paid=False, status="pending", subtotal=500, total=500)
ev = events(b.get(f"/order/{o.number}/thank-you/").content.decode())
check("paid order thank-you page sends Purchase (value, items, event id = order number)",
      ev and ev[0]["name"] == "Purchase" and ev[0]["params"]["value"] == 500.0 and ev[0]["params"]["content_ids"] == [p.sku] and ev[0].get("eventID") == o.number)
check("refreshing the thank-you page does not send Purchase twice", not events(b.get(f"/order/{o.number}/thank-you/").content.decode()))
check("an unpaid order sends no Purchase", not events(b.get(f"/order/{unpaid.number}/thank-you/").content.decode()))

# --- sign-up and contact form
r = Client()
reg = r.post("/account/register/", {"name": "Pix Reg", "email": "new.pixel@example.com", "password": "Sugana#Test2026"}, **H).json()
check("sign-up sends CompleteRegistration on the next page", reg.get("ok") and any(e["name"] == "CompleteRegistration" for e in events(r.get("/account/").content.decode())))
cache.clear()
f = Client()
f.post("/contact/", {"name": "Pix", "email": "lead.pixel@example.com", "phone": "", "topic": "order", "order_number": "", "message": "Where is my parcel please?"})
check("contact form sends a Lead event", any(e["name"] == "Lead" for e in events(f.get("/contact/?sent=1").content.decode())))

# --- catalogue feed
r = Client().get("/feeds/meta-catalog.xml")
check("catalogue feed answers with xml", r.status_code == 200 and "xml" in r["Content-Type"])
root = ET.fromstring(r.content)
ns = {"g": "http://base.google.com/ns/1.0"}
items = root.findall(".//item")
total = Product.objects.filter(is_active=True, category__is_active=True, images__isnull=False).distinct().count()
check(f"feed lists every active product with a photo ({len(items)} / {total})", len(items) == total)
first = items[0]
check("feed items have id, title, link, image, price in INR, availability, brand",
      all(first.find(f"g:{k}", ns) is not None and (first.find(f"g:{k}", ns).text or "") for k in ("id", "title", "link", "image_link", "price", "availability", "brand"))
      and first.find("g:price", ns).text.endswith(" INR") and first.find("g:link", ns).text.startswith("http"))
check("sale prices are lower than the listed price", all(float(i.find("g:sale_price", ns).text.split()[0]) < float(i.find("g:price", ns).text.split()[0])
                                                         for i in items if i.find("g:sale_price", ns) is not None))

# restore
cfg.meta_pixel_id, cfg.facebook_domain_verification = old
cfg.save()
for o2 in Order.objects.filter(email=email):
    o2.items.all().delete()
    o2.delete()
U.objects.filter(email__endswith=".pixel@example.com").delete()
from content.models import ContactMessage
ContactMessage.objects.filter(email="lead.pixel@example.com").delete()
cache.clear()
