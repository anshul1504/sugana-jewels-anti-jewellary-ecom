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
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from orders.models import Order, DamageClaim

H = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)

c = Client()
r = c.post("/account/login/", {"username": "demo.customer@example.com", "password": "Demo@12345"}, **H)
check("demo customer can log in", r.json().get("ok"))
d = c.get("/account/"); html = d.content.decode()
check("dashboard renders with stats, offers, pending-payment alert", d.status_code == 200 and "Total orders" in html and "Payment pending" in html and "WELCOME10" in html)
check("dashboard stats numbers", d.context["stats"]["orders"] == 5 and d.context["stats"]["active"] == 2 and d.context["stats"]["wishlist"] == 3)
for st, n in (("all", 5), ("active", 2), ("delivered", 2), ("cancelled", 1)):
    check(f"orders filter '{st}' -> {n}", len(c.get(f"/account/orders/?status={st}").context["orders"]) == n)
check("order search by number", len(c.get("/account/orders/?q=" + Order.objects.filter(email="demo.customer@example.com").first().number[-6:]).context["orders"]) == 1)

fresh = Order.objects.get(email="demo.customer@example.com", tracking_number="DL100200300")
old = Order.objects.get(email="demo.customer@example.com", tracking_number="EE123456789IN")
pend = Order.objects.get(email="demo.customer@example.com", status="pending")
det = c.get(f"/account/orders/{fresh.number}/"); h = det.content.decode()
check("fresh delivered order offers 'Report Damaged Item' + shows deadline", "Report Damaged Item" in h and "24 hours from delivery" in h)
h2 = c.get(f"/account/orders/{old.number}/").content.decode()
check("old delivered order: damage window closed message, no button", "window to report damage has closed" in h2 and "Report Damaged Item" not in h2)
check("pending online order shows Pay Now + Cancel", "Pay " in c.get(f"/account/orders/{pend.number}/").content.decode() and pend.can_cancel)
check("late claim blocked", c.get(f"/account/orders/{old.number}/report-damage/").status_code == 302)

# buy again
r = c.post(f"/account/orders/{fresh.number}/reorder/", follow=True)
check("buy again puts items in the cart", r.context["cart_count"] == 2)

# claim validation + success
r = c.post(f"/account/orders/{fresh.number}/report-damage/", {"items": "", "description": "bad"})
check("claim form validates (items, description, video required)", r.status_code == 200 and "unboxing video" in r.content.decode())
r = c.post(f"/account/orders/{fresh.number}/report-damage/", {"items": "Earring", "description": "The stone is cracked on one side", "evidence": SimpleUploadedFile("x.exe", b"nope")})
check("wrong file type rejected", r.status_code == 200 and "Please upload a video" in r.content.decode())
mail.outbox.clear()
r = c.post(f"/account/orders/{fresh.number}/report-damage/", {"items": "Earring", "description": "The stone is cracked on one side",
           "evidence": SimpleUploadedFile("unboxing.mp4", b"\x00\x00\x00\x18ftypmp42" + b"0" * 2000, content_type="video/mp4")})
claim = DamageClaim.objects.get(order=fresh)
check("claim submitted, customer emailed", r.status_code == 302 and claim.status == "open" and any("received your damage claim" in m.subject for m in mail.outbox))
check("claim visible to the customer", f"Claim #{claim.pk}" in c.get("/account/claims/").content.decode() and c.get(f"/account/claims/{claim.pk}/").status_code == 200)
check("second claim for same order blocked", not Order.objects.get(pk=fresh.pk).can_report_damage)
other = Client(); other.post("/account/register/", {"name": "Other", "email": "other.cust@example.com", "password": "Sugana#Test2026"}, **H)
check("another customer cannot see the claim", other.get(f"/account/claims/{claim.pk}/").status_code == 404)

# admin handles the claim
adm = Client(); adm.login(username="admin", password="admin12345")
mail.outbox.clear()
adm.post("/admin/orders/damageclaim/", {"action": "approve_refund", "_selected_action": [claim.pk]})
claim.refresh_from_db()
check("admin approves -> status + resolved time + customer email", claim.status == "approved" and claim.resolved_at and any("Update on your damage claim" in m.subject for m in mail.outbox))
for url in ["/admin/", f"/admin/orders/damageclaim/{claim.pk}/change/", "/admin/orders/damageclaim/"]:
    check(f"admin page {url}", adm.get(url).status_code == 200)
idx = adm.get("/admin/").content.decode()
check("owner dashboard shows sales / stock / claims cards", "Orders today" in idx and "Physical store - low stock" in idx and "Open damage claims" in idx)

# cleanup test-only data
DamageClaim.objects.filter(pk=claim.pk).delete()
from django.contrib.auth.models import User
User.objects.filter(email="other.cust@example.com").delete()
print("done")
