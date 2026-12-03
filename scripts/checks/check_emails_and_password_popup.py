import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]      # the project folder (where manage.py is)
sys.path.insert(0, str(ROOT))
import os, sys, re
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()
from django.test.utils import setup_test_environment
setup_test_environment()
from django.conf import settings
settings.ALLOWED_HOSTS.append("testserver")
from django.core import mail
from django.core.cache import cache
from django.test import Client
from django.contrib.auth import get_user_model
from catalog.models import Product
from content.models import SiteSettings
from orders.models import Order, OrderItem

H = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


def check(l, c):
    print(("PASS " if c else "FAIL ") + l)


User = get_user_model()
cfg = SiteSettings.load()
old_email = cfg.email
cfg.email = "info@suganajewels.com"
cfg.save()
cache.clear()

# --- 1. checkout confirmation mail is a branded html mail with the items table
p = Product.objects.filter(is_active=True, stock__gte=2).exclude(size_stock__isnull=False).first() or Product.objects.filter(is_active=True, stock__gte=2).first()
def buyer():
    """A logged-in customer: checkout now needs an account."""
    from django.contrib.auth import get_user_model
    U = get_user_model()
    buyer.n = getattr(buyer, "n", 0) + 1
    email = f"buyer{buyer.n}.check@example.com"
    U.objects.filter(username=email).delete()
    U.objects.create_user(email, email, "Buyer#2026pass", first_name="Check")
    cl = Client()
    cl.login(username=email, password="Buyer#2026pass")
    return cl


c = buyer()
c.post(f"/cart/add/{p.id}/", {"quantity": 1, "next": "/cart/"})
mail.outbox.clear()
c.post("/checkout/", {"full_name": "Mail Tester", "email": "mt@example.com", "phone": "9876543210", "line1": "1 Test Street", "city": "Indore",
                      "state": "Madhya Pradesh", "pincode": "452016", "payment_method": "upi"})
cust = [m for m in mail.outbox if m.to == ["mt@example.com"]]
shop = [m for m in mail.outbox if m.to == ["info@suganajewels.com"]]
check("customer gets an order confirmation", len(cust) == 1 and "confirmed" in cust[0].subject)
html = cust[0].alternatives[0][0] if cust and cust[0].alternatives else ""
check("it is a branded HTML mail (logo, items table, total, track button)", all(k in html for k in ["logo-sugana.png", p.name[:12], "Total", "Track your order", "Indore"]))
check("plain-text copy is attached too", bool(cust and cust[0].body and p.name[:12] in cust[0].body))
check("shop gets 'New order' alert with admin link and customer reply-to", len(shop) == 1 and "/admin/orders/order/" in shop[0].alternatives[0][0] and shop[0].reply_to == ["mt@example.com"])
check("from address is the store mailbox", settings.DEFAULT_FROM_EMAIL in cust[0].from_email)

# --- 2. order status mail
o = Order.objects.filter(email="mt@example.com").first()
mail.outbox.clear()
o.courier, o.tracking_number, o.status = "DTDC", "D777", "shipped"
o.save()
sm = [m for m in mail.outbox if m.to == ["mt@example.com"]]
check("shipped mail has courier + tracking + track link", sm and "D777" in sm[0].alternatives[0][0] and f"number={o.number}" in sm[0].alternatives[0][0])
check("track page pre-fills the order number from the email link", f'value="{o.number}"' in c.get(f"/track-order/?number={o.number}").content.decode())

# --- 3. contact form
mail.outbox.clear()
cache.clear()
Client().post("/contact/", {"name": "Riya", "email": "riya@example.com", "phone": "", "topic": "order", "order_number": "", "message": "Where is my parcel please?"})
check("contact: shop alert (reply-to visitor) + auto-reply sent", any(m.to == ["info@suganajewels.com"] and m.reply_to == ["riya@example.com"] for m in mail.outbox)
      and any(m.to == ["riya@example.com"] for m in mail.outbox))

# --- 4. popup forgot / reset password
u = User.objects.create_user("fp.user@example.com", "fp.user@example.com", "OldPass#2026x", first_name="Fiona")
mail.outbox.clear()
cache.clear()
c2 = Client()
r = c2.post("/account/password-forgot/", {"email": "fp.user@example.com"}, **H).json()
check("forgot (popup, ajax) answers ok with a message", r.get("ok") is True and "reset" in r.get("message", "").lower())
fm = [m for m in mail.outbox if m.to == ["fp.user@example.com"]]
link = re.search(r'href="([^"]*auth=reset[^"]+)"', fm[0].alternatives[0][0]).group(1).replace("&amp;", "&") if fm else ""
check("reset mail carries a popup link (?auth=reset&uid=..&token=..)", "uid=" in link and "token=" in link)
mail.outbox.clear()
r2 = c2.post("/account/password-forgot/", {"email": "nobody@example.com"}, **H).json()
check("unknown email gets the same answer and no mail", r2 == r and not mail.outbox)
home = Client().get("/?auth=reset&uid=x&token=y").content.decode()
check("login popup contains the forgot + reset panes (no separate page)", 'data-pane="forgot"' in home and 'data-pane="reset"' in home and 'data-switch="forgot"' in home)
check("old reset page url now just opens the popup", Client().get("/account/password-reset/").headers["Location"] == "/?auth=forgot")
uid = re.search(r"uid=([^&]+)", link).group(1)
token = re.search(r"token=([^&\"]+)", link).group(1)
bad = c2.post("/account/password-reset-apply/", {"uid": uid, "token": "wrong", "password": "BrandNew#2026", "password2": "BrandNew#2026"}, **H).json()
check("bad token is refused", bad["ok"] is False)
mis = c2.post("/account/password-reset-apply/", {"uid": uid, "token": token, "password": "BrandNew#2026", "password2": "Different#2026"}, **H).json()
check("mismatching passwords are refused", mis["ok"] is False and mis["tab"] == "reset")
weak = c2.post("/account/password-reset-apply/", {"uid": uid, "token": token, "password": "12345678", "password2": "12345678"}, **H).json()
check("weak password is refused by the validators", weak["ok"] is False)
good = c2.post("/account/password-reset-apply/", {"uid": uid, "token": token, "password": "BrandNew#2026", "password2": "BrandNew#2026"}, **H).json()
u.refresh_from_db()
check("valid link sets the new password and logs the customer in", good["ok"] is True and u.check_password("BrandNew#2026") and c2.get("/account/").status_code == 200)
again = Client().post("/account/password-reset-apply/", {"uid": uid, "token": token, "password": "Another#2026x", "password2": "Another#2026x"}, **H).json()
check("the same link cannot be used twice", again["ok"] is False)
cache.clear()
for _ in range(6):
    Client().post("/account/password-forgot/", {"email": "x@y.com"}, REMOTE_ADDR="9.9.9.9", **H)
check("forgot is rate limited (5/hour)", Client().post("/account/password-forgot/", {"email": "x@y.com"}, REMOTE_ADDR="9.9.9.9", **H).json()["ok"] is False)

# --- 5. welcome mail on sign-up
mail.outbox.clear()
cache.clear()
Client().post("/account/register/", {"name": "New Customer", "email": "welcome.me@example.com", "password": "Sugana#Test2026"}, **H)
check("sign-up sends a welcome mail", any(m.to == ["welcome.me@example.com"] and "Welcome" in m.subject for m in mail.outbox))

# cleanup
User.objects.filter(email__in=["fp.user@example.com", "welcome.me@example.com"]).delete()
for oo in Order.objects.filter(email="mt@example.com"):
    oo.items.all().delete()
    oo.delete()
from content.models import ContactMessage
ContactMessage.objects.filter(email="riya@example.com").delete()
cfg.email = old_email
cfg.save()
cache.clear()

from django.contrib.auth import get_user_model as _gum
_gum().objects.filter(email__endswith=".check@example.com").delete()
