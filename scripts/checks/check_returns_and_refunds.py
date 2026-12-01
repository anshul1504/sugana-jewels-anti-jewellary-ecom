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
from unittest import mock
from django.core import mail
from django.test import Client
from django.contrib.auth import get_user_model
from catalog.models import Product
from orders.models import Order, OrderItem, DamageClaim
from orders import razorpay_client as rz


def check(l, c):
    print(("PASS " if c else "FAIL ") + l)


U = get_user_model()
u = U.objects.get(username="demo.customer@example.com") if U.objects.filter(username="demo.customer@example.com").exists() else U.objects.first()
p = Product.objects.filter(is_active=True, stock__gte=3).first()
p_stock = p.stock


def make(status="confirmed", paid=True):
    o = Order.objects.create(user=u, full_name="T R", email="t@example.com", phone="9876543210", line1="x", city="c", state="s", pincode="452001",
                             payment_method="razorpay", is_paid=paid, payment_reference="pay_TEST123" if paid else "", status=status, subtotal=500, total=500)
    OrderItem.objects.create(order=o, product=p, name=p.name, sku=p.sku, price=500, quantity=1)
    return o


c = Client()
c.login(username=u.username, password="Demo@12345")
# 1. paid order can be cancelled by the customer -> auto refund
o = make()
check("paid confirmed order can be cancelled online", o.can_cancel)
with mock.patch.object(rz, "refund", return_value={"id": "rfnd_1"}) as m:
    r = c.post(f"/account/orders/{o.number}/cancel/")
o.refresh_from_db()
check("cancel -> order cancelled + Razorpay refund created", o.status == "cancelled" and o.refund_id == "rfnd_1" and m.called)
# 2. refund API failure -> cancelled, flagged for the shop
o2 = make()
with mock.patch.object(rz, "refund", side_effect=rz.RazorpayError("boom")):
    c.post(f"/account/orders/{o2.number}/cancel/")
o2.refresh_from_db()
check("refund failure keeps cancel and flags REFUND PENDING", o2.status == "cancelled" and "REFUND PENDING" in o2.admin_note)
o3 = make(status="shipped")
check("shipped order cannot be cancelled", not o3.can_cancel)
# 3. claim flow
o4 = make(status="delivered")
cl = DamageClaim.objects.create(order=o4, user=u, items="x", description="broken", evidence="claims/x.mp4")
mail.outbox.clear()
cl.resolution, cl.status = "replacement", "approved"
cl.save()
check("approve (replacement) email says replacement", any("replacement piece" in m.body for m in mail.outbox))
mail.outbox.clear()
cl.replacement_courier, cl.replacement_tracking, cl.status = "DTDC", "D123456", "replacement_shipped"
cl.save()
check("replacement shipped email carries courier + tracking", any("D123456" in m.body and "DTDC" in m.body for m in mail.outbox))
page = c.get(f"/account/claims/{cl.pk}/").content.decode()
check("customer claim page shows resolution and tracking", "Replacement" in page and "D123456" in page)
# 4. admin refund action for a claim
from django.contrib.admin.sites import site
from orders.admin import DamageClaimAdmin
from django.test import RequestFactory
cl2 = DamageClaim.objects.create(order=make(status="delivered"), user=u, items="y", description="chipped", evidence="claims/y.jpg", refund_amount=300)
adm = DamageClaimAdmin(DamageClaim, site)
req = RequestFactory().get("/")
req.user = U.objects.filter(is_superuser=True).first()
req.session = {}
from django.contrib.messages.storage.fallback import FallbackStorage
req._messages = FallbackStorage(req)
mail.outbox.clear()
with mock.patch.object(rz, "refund", return_value={"id": "rfnd_9"}) as m:
    adm.refund_via_razorpay(req, DamageClaim.objects.filter(pk=cl2.pk))
cl2.refresh_from_db()
check("admin 'refund via Razorpay' refunds the partial amount and marks refunded",
      cl2.status == "refunded" and cl2.resolution == "refund" and m.call_args.kwargs.get("amount") == 300 and any("Rs 300" in x.body for x in mail.outbox))
adm_c = Client(); adm_c.login(username="admin", password="admin12345")
check("admin claim list + change pages load", adm_c.get("/admin/orders/damageclaim/").status_code == 200 and adm_c.get(f"/admin/orders/damageclaim/{cl.pk}/change/").status_code == 200)
check("returns policy page lists replacement/cancel/refund timeline", all(k in c.get("/return-and-refund-policy/").content.decode() for k in ["Replacement or refund", "Cancelling an order", "Refund timeline"]))
for obj in (cl, cl2): obj.delete()
for oo in Order.objects.filter(email="t@example.com"):
    oo.items.all().delete(); oo.delete()
Product.objects.filter(pk=p.pk).update(stock=p_stock)
