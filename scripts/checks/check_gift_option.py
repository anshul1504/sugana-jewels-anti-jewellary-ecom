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
from django.core import mail
from django.test import Client
from catalog.models import Product
from content.models import SiteSettings
from orders.models import Order


def check(l, c):
    print(("PASS " if c else "FAIL ") + l)


cfg = SiteSettings.load()
old_email = cfg.email
cfg.email = "shop@example.org"
cfg.save()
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
h = c.get("/checkout/").content.decode()
check("checkout shows the gift option", 'name="is_gift"' in h and "gift_message" in h)
data = {"full_name": "Gift Tester", "email": "g@example.com", "phone": "9876543210", "line1": "1 Test Street", "city": "Indore",
        "state": "Madhya Pradesh", "pincode": "452016", "payment_method": "upi", "is_gift": "on",
        "gift_message": "Happy Birthday!", "gift_from": "Riya"}
mail.outbox.clear()
r = c.post("/checkout/", data)
o = Order.objects.filter(full_name="Gift Tester").order_by("-id").first()
check("gift order saved with message and sender", r.status_code in (302, 200) and o and o.is_gift and o.gift_message == "Happy Birthday!" and o.gift_from == "Riya")
check("shop alert email mentions the gift", any("GIFT ORDER" in m.body and "Happy Birthday!" in m.body for m in mail.outbox))
if o:
    page = c.get(f"/order/{o.number}/thank-you/").content.decode()
    check("thank-you page shows gift note", "Gift order" in page and "Happy Birthday!" in page)
    adm = Client()
    adm.login(username="admin", password="admin12345")
    check("admin order list + change page work", adm.get("/admin/orders/order/").status_code == 200 and adm.get(f"/admin/orders/order/{o.id}/change/").status_code == 200)
    o.items.all().delete()
    o.delete()
c2 = buyer()
c2.post(f"/cart/add/{p.id}/", {"quantity": 1, "next": "/cart/"})
data.pop("is_gift")
data["full_name"] = "Plain Tester"
c2.post("/checkout/", data)
o2 = Order.objects.filter(full_name="Plain Tester").first()
check("normal order is not a gift and ignores any message", o2 and not o2.is_gift and o2.gift_message == "")
if o2:
    o2.items.all().delete()
    o2.delete()
cfg.email = old_email
cfg.save()

from django.contrib.auth import get_user_model as _gum
_gum().objects.filter(email__endswith=".check@example.com").delete()
