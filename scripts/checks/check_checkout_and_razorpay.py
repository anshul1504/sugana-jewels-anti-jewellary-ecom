import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]      # the project folder (where manage.py is)
sys.path.insert(0, str(ROOT))
import os, sys, json, hmac, hashlib
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()
from django.test.utils import setup_test_environment
setup_test_environment()
from django.conf import settings
settings.ALLOWED_HOSTS.append("testserver")
settings.RAZORPAY_KEY_ID = "rzp_test_ABC123"
settings.RAZORPAY_KEY_SECRET = "secret_xyz"
settings.RAZORPAY_WEBHOOK_SECRET = "whsec_abc"
from datetime import timedelta
from django.core import mail
from django.test import Client
from django.utils import timezone
from catalog.models import Product
from orders import razorpay_client as rz
from orders.models import Order
from orders.services import expire_unpaid_orders

calls = {"orders": 0, "refunds": []}
def fake_create(order):
    calls["orders"] += 1
    assert rz.to_paise(order.total) == int(order.total * 100)
    return {"id": f"order_TEST{order.pk}"}
rz.create_order = fake_create
rz.refund = lambda pid, amount=None, note="": (calls["refunds"].append(pid) or {"id": "rfnd_TEST1"})

H = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
p = Product.objects.filter(size_options="", stock__gt=5).first()
stock0 = p.stock
good = {"full_name": "Pay Tester", "email": "pt@example.com", "phone": "9833344455", "line1": "1 Road", "city": "Indore",
        "state": "Madhya Pradesh", "pincode": "452016", "payment_method": "razorpay"}
def sign(oid, pid): return hmac.new(b"secret_xyz", f"{oid}|{pid}".encode(), hashlib.sha256).hexdigest()
def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)
    return cond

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


c = buyer(); c.post(f"/cart/add/{p.id}/", {"quantity": "2"}, **H)
page = c.get("/checkout/").content.decode()
check("checkout offers Razorpay payment", 'value="razorpay"' in page and "Continue to Secure Payment" in page)
r = c.post("/checkout/", good)
o = Order.objects.latest("created_at")
check(f"order created unpaid & redirected to /pay/ ({r['Location']})", r["Location"] == f"/pay/{o.number}/" and not o.is_paid and o.status == "pending")
p.refresh_from_db(); check("stock reserved for the unpaid order", p.stock == stock0 - 2)
check("customer gets no 'order confirmed' email before payment", not any(good["email"] in m.to for m in mail.outbox))
page = c.get(f"/pay/{o.number}/"); o.refresh_from_db()
html = page.content.decode()
check("pay page renders with Razorpay options", page.status_code == 200 and "rzp-options" in html and f"order_TEST{o.pk}" in html and o.razorpay_order_id == f"order_TEST{o.pk}")
check("secret key never exposed on the page", "secret_xyz" not in html)
c.get(f"/pay/{o.number}/"); check("Razorpay order reused on reload (not created twice)", calls["orders"] == 1)
other = Client()
check("another visitor cannot open someone else's pay page", other.get(f"/pay/{o.number}/").status_code == 302)

oid = o.razorpay_order_id
bad = c.post("/pay/verify/", {"razorpay_order_id": oid, "razorpay_payment_id": "pay_FAKE", "razorpay_signature": "deadbeef"})
o.refresh_from_db(); check("forged signature rejected, order stays unpaid", bad.status_code == 400 and not o.is_paid)
ok = c.post("/pay/verify/", {"razorpay_order_id": oid, "razorpay_payment_id": "pay_REAL1", "razorpay_signature": sign(oid, "pay_REAL1")})
o.refresh_from_db()
check("valid signature marks order paid + confirmed", ok.json()["ok"] and o.is_paid and o.status == "confirmed" and o.payment_reference == "pay_REAL1" and o.paid_at)
check("customer got confirmation email after payment", any("confirmed" in m.subject for m in mail.outbox))
page = c.get(ok.json()["redirect"]).content.decode(); check("thank-you page shows Paid", "Payment received" in page)

body = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_REAL1", "order_id": oid}}}}).encode()
wsig = hmac.new(b"whsec_abc", body, hashlib.sha256).hexdigest()
n_mail = len(mail.outbox)
r = Client().post("/razorpay/webhook/", data=body, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE=wsig)
check("webhook accepted & idempotent (no duplicate email)", r.status_code == 200 and len(mail.outbox) == n_mail)
r = Client().post("/razorpay/webhook/", data=body, content_type="application/json", HTTP_X_RAZORPAY_SIGNATURE="bad")
check("webhook with bad signature rejected", r.status_code == 400)

# customer closes the browser after paying -> webhook alone confirms the order
c2 = buyer(); c2.post(f"/cart/add/{p.id}/", {"quantity": "1"}, **H); c2.post("/checkout/", dict(good, phone="9833344466"))
o2 = Order.objects.latest("created_at"); c2.get(f"/pay/{o2.number}/"); o2.refresh_from_db()
body2 = json.dumps({"event": "order.paid", "payload": {"payment": {"entity": {"id": "pay_REAL2", "order_id": o2.razorpay_order_id}}}}).encode()
Client().post("/razorpay/webhook/", data=body2, content_type="application/json",
              HTTP_X_RAZORPAY_SIGNATURE=hmac.new(b"whsec_abc", body2, hashlib.sha256).hexdigest())
o2.refresh_from_db(); check("webhook alone confirms an order when the browser was closed", o2.is_paid and o2.status == "confirmed")

# abandoned payment is released after the timeout
c3 = buyer(); c3.post(f"/cart/add/{p.id}/", {"quantity": "1"}, **H); c3.post("/checkout/", dict(good, phone="9833344477"))
o3 = Order.objects.latest("created_at"); p.refresh_from_db(); before = p.stock
Order.objects.filter(pk=o3.pk).update(created_at=timezone.now() - timedelta(minutes=90))
n = expire_unpaid_orders(45); o3.refresh_from_db(); p.refresh_from_db()
check("abandoned unpaid order auto-cancelled and stock returned", n == 1 and o3.status == "cancelled" and p.stock == before + 1)
body3 = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_LATE", "order_id": o3.razorpay_order_id or "x"}}}}).encode()
o3.razorpay_order_id = "order_LATE"; o3.save()
body3 = json.dumps({"event": "payment.captured", "payload": {"payment": {"entity": {"id": "pay_LATE", "order_id": "order_LATE"}}}}).encode()
Client().post("/razorpay/webhook/", data=body3, content_type="application/json",
              HTTP_X_RAZORPAY_SIGNATURE=hmac.new(b"whsec_abc", body3, hashlib.sha256).hexdigest())
o3.refresh_from_db(); check("late payment on an expired order re-reserves stock and confirms it", o3.is_paid and o3.status == "confirmed")

# refund from admin
from django.contrib.auth.models import User
from django.contrib import admin as dj_admin
from orders.admin import OrderAdmin
from django.test import RequestFactory
ma = OrderAdmin(Order, dj_admin.site)
req = RequestFactory().post("/"); req.user = User.objects.filter(is_superuser=True).first()
from django.contrib.messages.storage.fallback import FallbackStorage
req.session = {}; req._messages = FallbackStorage(req)
ma.refund_via_razorpay(req, Order.objects.filter(pk=o.pk))
o.refresh_from_db(); check("admin refund action calls Razorpay and records the refund", calls["refunds"] == ["pay_REAL1"] and o.refund_id == "rfnd_TEST1" and o.status == "cancelled")

# paid orders cannot be self-cancelled
u = User.objects.create_user("pcancel@example.com", "pcancel@example.com", "password123")
c4 = Client(); c4.login(username="pcancel@example.com", password="password123")
check("paid confirmed order CAN be cancelled (auto refund); shipped cannot", Order(status="confirmed", is_paid=True).can_cancel and Order(status="pending", is_paid=False).can_cancel and not Order(status="shipped", is_paid=True).can_cancel)

# cleanup
for x in (o, o2, o3): x.delete()
u.delete()
Product.objects.filter(pk=p.pk).update(stock=stock0)
print("done")

from django.contrib.auth import get_user_model as _gum
_gum().objects.filter(email__endswith=".check@example.com").delete()
