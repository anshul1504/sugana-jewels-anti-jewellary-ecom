"""Checkout needs an account; the cart survives login; every payment method is shown.  python scripts/checks/check_checkout_login.py"""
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
from django.core.cache import cache

from catalog.models import Product
from orders.models import Order

H = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)


cache.clear()
U = get_user_model()
U.objects.filter(email="login.gate.check@example.com").delete()
p = Product.objects.filter(is_active=True, stock__gte=2).exclude(size_stock__isnull=False).first() or Product.objects.filter(is_active=True, stock__gte=2).first()
before = Order.objects.count()

g = Client()
g.post(f"/cart/add/{p.id}/", {"quantity": "1", "next": "/cart/"}, **H)
r = g.get("/checkout/")
check("guest opening /checkout/ is sent to the login popup", r.status_code == 302 and "auth=login" in r["Location"] and "checkout" in r["Location"])
data = {"full_name": "Guest", "email": "guest@example.com", "phone": "9876543210", "line1": "1 St", "city": "Indore", "state": "Madhya Pradesh", "pincode": "452016", "payment_method": "razorpay"}
r = g.post("/checkout/", data)
check("guest cannot place an order by posting to /checkout/", r.status_code == 302 and Order.objects.count() == before)
cart = g.get("/cart/").content.decode()
check("cart shows 'Login to Checkout' for guests", "Login to Checkout" in cart and 'data-next="/checkout/"' in cart)
home = g.get("/?auth=login&next=%2Fcheckout%2F&msg=checkout").content.decode()
check("login popup is available on the redirect target", 'id="authModal"' in home)

# register through the popup with the cart still in the session -> cart is kept, checkout opens
cache.clear()
reg = g.post("/account/register/", {"name": "Gate Tester", "email": "login.gate.check@example.com", "password": "Sugana#Test2026", "next": "/checkout/"}, **H).json()
check("sign-up from the popup returns to /checkout/", reg.get("ok") and reg.get("redirect") == "/checkout/")
settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET = "rzp_test_dummy", "dummy"      # pretend Razorpay is switched on
page = g.get("/checkout/").content.decode()
check("after login the same cart is on the checkout page", g.get("/checkout/").status_code == 200 and p.name[:15] in page)
check("every payment method is listed: UPI, cards, net banking, wallets", all(k in page for k in ("UPI", "Credit &amp; Debit Cards", "Net Banking", "Wallets")))
check("site no longer says 'UPI only'", "Secure UPI Payment" not in g.get("/").content.decode() and "Pay by UPI" not in g.get("/how-to-order/").content.decode())
settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET = "", ""
U.objects.filter(email="login.gate.check@example.com").delete()
cache.clear()
