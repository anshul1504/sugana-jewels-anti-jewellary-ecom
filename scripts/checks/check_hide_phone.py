"""The phone number / WhatsApp can be hidden from the whole website with one Admin switch.   python scripts/checks/check_hide_phone.py"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django

django.setup()
from django.conf import settings
from django.core import mail
from django.core.cache import cache
from django.test import Client
from django.test.utils import setup_test_environment

setup_test_environment()
settings.ALLOWED_HOSTS.append("testserver")

from catalog.models import Product
from content.models import SiteSettings


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)


cfg = SiteSettings.load()
old = (cfg.show_phone_contacts, cfg.phone, cfg.whatsapp, cfg.email, cfg.support_email)
cfg.phone, cfg.whatsapp = "+91 77459 03365", "917745903365"
cfg.email, cfg.support_email = "info@suganajewels.com", "help@suganajewels.com"
p = Product.objects.filter(is_active=True).first()
pages = ["/", "/contact/", "/about/", "/shop/", p.get_absolute_url(), "/cart/", "/terms-and-conditions/", "/privacy-policy/",
         "/return-and-refund-policy/", "/shipping-policy/", "/how-to-order/", "/blog/", "/faqs/", "/gift-guide/"]


def leaks(client):
    bad = {}
    for u in pages:
        h = client.get(u).content.decode()
        found = [k for k in ("77459", "7745903365", "tel:", "wa.me", "whatsapp-float", "fa-whatsapp") if k in h]
        if found:
            bad[u] = found
    return bad


# ---------- hidden (default)
cfg.show_phone_contacts = False
cfg.save()
cache.clear()
c = Client()
bad = leaks(c)
check("switch OFF: no phone number, tel: link or WhatsApp on any page" + (f"  -> {bad}" if bad else ""), not bad)
contact = c.get("/contact/").content.decode()
check("contact page: email cards are there", "mailto:info@suganajewels.com" in contact and "mailto:help@suganajewels.com" in contact)
check("contact page: no Call / WhatsApp / Instagram cards", "Call us" not in contact and "Start chat" not in contact and "Follow us &rarr;" not in contact)
check("contact form is still there", 'name="message"' in contact)
home = c.get("/").content.decode()
top = home[home.index('class="topbar"'):home.index('<header class="main-header"')]
check("top bar keeps the tagline and social icons but no number", "Anti-Tarnish" in top and "tel:" not in top and "77459" not in top)

# emails and invoice
from orders.models import Order, OrderItem
from django.contrib.auth import get_user_model
U = get_user_model()
U.objects.filter(email="phone.check@example.com").delete()
u = U.objects.create_user("phone.check@example.com", "phone.check@example.com", "Phone#2026pass")
o = Order.objects.create(user=u, full_name="Ph T", email=u.email, phone="9876543210", line1="x", city="c", state="s", pincode="452001",
                         payment_method="razorpay", is_paid=True, status="confirmed", subtotal=500, total=500)
OrderItem.objects.create(order=o, product=p, name=p.name, sku=p.sku, price=500, quantity=1)
mail.outbox.clear()
o.status = "packed"
o.save()
m = [x for x in mail.outbox if x.to == [u.email]]
check("order email: no shop phone number, tells the customer to reply", m and "77459" not in m[0].alternatives[0][0] and "77459" not in m[0].body and "reply to this email" in m[0].body)
b = Client()
b.login(username=u.email, password="Phone#2026pass")
inv = b.get(f"/order/{o.number}/invoice/").content.decode()
check("invoice has no shop phone number (the customer's own number in the bill-to block stays)", "77459" not in inv and "Phone: +91" not in inv)

# ---------- shown again
cfg.show_phone_contacts = True
cfg.save()
cache.clear()
c = Client()
home = c.get("/").content.decode()
contact = c.get("/contact/").content.decode()
check("switch ON: number, WhatsApp and Call card come back", "tel:+91 77459 03365" in home and "whatsapp-float" in home and "Call us" in contact and "wa.me/917745903365" in contact)
mail.outbox.clear()
o.status = "shipped"
o.save()
m = [x for x in mail.outbox if x.to == [u.email]]
check("switch ON: emails mention the phone number again", m and "77459 03365" in m[0].body)

# restore
cfg.show_phone_contacts, cfg.phone, cfg.whatsapp, cfg.email, cfg.support_email = old
cfg.save()
o.items.all().delete()
o.delete()
U.objects.filter(email="phone.check@example.com").delete()
cache.clear()
