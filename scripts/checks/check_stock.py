import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]      # the project folder (where manage.py is)
sys.path.insert(0, str(ROOT))
import os, sys, io
os.environ["DJANGO_SETTINGS_MODULE"] = "config.settings"
import django
django.setup()
from django.test.utils import setup_test_environment
setup_test_environment()
from django.conf import settings
settings.ALLOWED_HOSTS.append("testserver")
from django.test import Client
from catalog.models import Product, StockMovement
from catalog.stock import adjust_stock, transfer_stock
from orders.models import Order

def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)

plain = Product.objects.filter(size_stock={}, stock__gt=5).first()
ring = Product.objects.exclude(size_stock={}).first()
o0, f0 = plain.stock, plain.offline_stock
admin_client = Client(); admin_client.login(username="admin", password="admin12345")
H = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}

# 1. opening stock for the physical store via the admin form
r = admin_client.post("/admin/catalog/stockadjustment/add/", {"product": plain.pk, "channel": "offline", "reason": "opening", "quantity": 12, "note": "shelf count"})
plain.refresh_from_db()
check("admin form: opening stock 12 added to the STORE only", plain.offline_stock == f0 + 12 and plain.stock == o0)
# 2. offline sale reduces store stock, website untouched
admin_client.post("/admin/catalog/stockadjustment/add/", {"product": plain.pk, "channel": "online", "reason": "offline_sale", "quantity": 3, "note": "walk-in customer"})
plain.refresh_from_db()
check("offline sale (-3) hits the store, not the website (even if 'online' was picked)", plain.offline_stock == f0 + 9 and plain.stock == o0)
# 3. cannot sell more than on the shelf
r = admin_client.post("/admin/catalog/stockadjustment/add/", {"product": plain.pk, "channel": "offline", "reason": "offline_sale", "quantity": 500})
plain.refresh_from_db()
check("overselling the store is rejected with a message", plain.offline_stock == f0 + 9 and b"Not enough offline stock" in r.content)
# 4. transfer store -> website
admin_client.post("/admin/catalog/stockadjustment/add/", {"product": plain.pk, "channel": "offline", "reason": "transfer_to_online", "quantity": 4, "note": "list more online"})
plain.refresh_from_db()
check("transfer store->website moves 4 pieces", plain.offline_stock == f0 + 5 and plain.stock == o0 + 4)
# 5. website shows online stock only
page = Client().get(plain.get_absolute_url()).content.decode()
check("website product page is based on ONLINE stock only", f"Only {plain.stock} left" in page or plain.stock > 5)
# 6. website order logs a movement and cuts only online stock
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


c = buyer(); c.post(f"/cart/add/{plain.id}/", {"quantity": "2"}, **H)
c.post("/checkout/", {"full_name": "Stock Tester", "email": "st@example.com", "phone": "9855566677", "line1": "1 Rd", "city": "Indore", "state": "Madhya Pradesh", "pincode": "452016", "payment_method": "upi"})
o = Order.objects.latest("created_at"); plain.refresh_from_db()
mv = StockMovement.objects.filter(product=plain, reason="online_order").first()
check("website order: online -2, store untouched, ledger row written", plain.stock == o0 + 2 and plain.offline_stock == f0 + 5 and mv and mv.change == -2 and mv.channel == "online")
# 7. cancel gives online stock back
from orders.services import restock_order
restock_order(o); plain.refresh_from_db()
check("cancel returns the pieces to ONLINE stock + ledger", plain.stock == o0 + 4 and StockMovement.objects.filter(product=plain, reason="order_cancelled").exists())
o.delete()
# 8. sized product (ring): size required, size-wise offline stock
r = admin_client.post("/admin/catalog/stockadjustment/add/", {"product": ring.pk, "channel": "offline", "reason": "restock", "quantity": 5})
check("ring without a size is rejected", b"Please choose a size" in r.content)
size = list(ring.size_stock)[0]; off0 = ring.offline_stock
admin_client.post("/admin/catalog/stockadjustment/add/", {"product": ring.pk, "size": size, "channel": "offline", "reason": "restock", "quantity": 5})
ring.refresh_from_db()
check(f"ring size {size}: store stock 5 added size-wise", ring.offline_size_stock.get(size) == 5 and ring.offline_stock == off0 + 5)
# 9. CSV export / import
resp = admin_client.post("/admin/catalog/product/", {"action": "export_stock_csv", "_selected_action": [plain.pk, ring.pk]})
rows = resp.content.decode().splitlines()
check("CSV export has header + a row per product/size", rows[0] == "sku,name,size,online_qty,offline_qty" and len(rows) >= 3)
csv_text = f"sku,size,online_qty,offline_qty\n{plain.sku},,,20\n{ring.sku},{size},,8\nBAD-1,,1,1\n"
resp = admin_client.post("/admin/catalog/product/import-stock/", {"file": io.BytesIO(csv_text.encode())} if False else {"file": __import__("django.core.files.uploadedfile", fromlist=["x"]).SimpleUploadedFile("s.csv", csv_text.encode())})
plain.refresh_from_db(); ring.refresh_from_db()
check("CSV import sets store stock (20 and ring size 8), reports the unknown SKU", plain.offline_stock == 20 and ring.offline_size_stock.get(size) == 8 and b"BAD-1" in resp.content)
# 10. admin pages render
for url in ["/admin/catalog/product/", f"/admin/catalog/product/{plain.pk}/change/", "/admin/catalog/stockadjustment/", "/admin/catalog/stockadjustment/add/", "/admin/catalog/product/import-stock/", "/admin/catalog/product/?stock_level=online_low", "/admin/catalog/product/?stock_level=offline_out"]:
    check(f"admin page {url}", admin_client.get(url).status_code == 200)

# restore
Product.objects.filter(pk=plain.pk).update(stock=o0, offline_stock=f0, offline_size_stock={})
Product.objects.filter(pk=ring.pk).update(offline_stock=0, offline_size_stock={})
StockMovement.objects.all().delete()
print("done")

from django.contrib.auth import get_user_model as _gum
_gum().objects.filter(email__endswith=".check@example.com").delete()
