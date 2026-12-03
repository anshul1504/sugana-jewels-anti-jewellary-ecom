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
from decimal import Decimal
from datetime import timedelta
from django.conf import settings
settings.ALLOWED_HOSTS.append("testserver")
from django.test import Client
from django.utils import timezone
from catalog.models import Product, Sale, Category
from catalog import sales as engine
from orders.models import Order

def check(label, cond):
    print(("PASS " if cond else "FAIL ") + label)

H = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}
Sale.objects.all().delete(); engine.invalidate()
p = Product.objects.filter(size_stock={}, stock__gt=5, price__gte=500).first()
other_cat = Category.objects.exclude(pk=p.category_id).first()
base = p.price
now = timezone.now()

check("no sale -> final price equals normal price", Product.objects.get(pk=p.pk).final_price == base and Product.objects.get(pk=p.pk).active_sale is None)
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
check("no sale -> no Sale link in the menu", b"nav-sale" not in c.get("/").content)

# 1. percentage flash sale on everything with countdown
flash = Sale.objects.create(name="Midnight Flash", kind="flash", discount_mode="percent", value=Decimal("30"), scope="all",
                            ends_at=now + timedelta(hours=2), tagline="Only for 2 hours")
engine.invalidate()
pp = Product.objects.get(pk=p.pk)
expected = (base * Decimal("0.70")).quantize(Decimal("1"))
check(f"30% flash sale: {base} -> {pp.final_price}", pp.final_price == expected and pp.active_sale == flash)
home = c.get("/").content.decode()
check("home page shows the sale banner with countdown", "Midnight Flash" in home and "js-countdown" in home and "30% OFF" in home)
check("menu shows a red 'Sale' link", "nav-sale" in home)
page = c.get(p.get_absolute_url()).content.decode()
check("product page shows sale strip + countdown + sale price", "FLASH SALE" in page and "js-countdown" in page and f"₹{int(expected):,}" in page)
shop = c.get("/shop/?sale=1").content.decode()
check("/shop/?sale=1 lists sale products with FLASH SALE badge", "FLASH SALE" in shop)
check("dedicated sale page works", c.get(f"/sale/{flash.slug}/").status_code == 200)

# 2. cart + order charge the SALE price
c.post(f"/cart/add/{p.id}/", {"quantity": "2"}, **H)
cart = c.get("/cart/")
check("cart line uses the sale price", cart.context["lines"][0]["unit_price"] == expected and cart.context["totals"]["subtotal"] == expected * 2)
c.post("/checkout/", {"full_name": "Sale Tester", "email": "sale@example.com", "phone": "9866677788", "line1": "1 Rd", "city": "Indore",
                      "state": "Madhya Pradesh", "pincode": "452016", "payment_method": "upi"})
o = Order.objects.latest("created_at"); item = o.items.first()
check("order stores the sale price and the right total", item.price == expected and o.subtotal == expected * 2)

# 3. best of two sales wins; fixed price; flat off; scoped sales
Sale.objects.create(name="All At 399", kind="festival", discount_mode="fixed_price", value=Decimal("399"), scope="products").products.add(p)
engine.invalidate(); pp = Product.objects.get(pk=p.pk)
check("two live sales: the lowest price wins (30% vs fixed 399)", pp.final_price == min(expected, Decimal("399")))
Sale.objects.all().delete(); engine.invalidate()
s2 = Sale.objects.create(name="Rs 100 Off", kind="custom", discount_mode="amount_off", value=Decimal("100"), scope="categories")
s2.categories.add(p.category); engine.invalidate()
check("flat Rs 100 off for the chosen category", Product.objects.get(pk=p.pk).final_price == base - 100)
if other_cat and other_cat.products.exists():
    op = other_cat.products.first()
    check("category sale does not touch other categories", Product.objects.get(pk=op.pk).final_price == op.price)
# 4. timing
s2.starts_at = now + timedelta(days=1); s2.save()
check("scheduled (future) sale is not applied yet", Product.objects.get(pk=p.pk).final_price == base and s2.status == "Scheduled")
s2.starts_at = now - timedelta(days=2); s2.ends_at = now - timedelta(days=1); s2.save()
check("ended sale is not applied", Product.objects.get(pk=p.pk).final_price == base and s2.status == "Ended")
s2.ends_at = None; s2.is_active = False; s2.save()
check("switched-off sale is not applied", Product.objects.get(pk=p.pk).final_price == base and s2.status == "Off")
check("price never goes below Rs 1 / above normal", Sale(discount_mode="amount_off", value=Decimal("99999")).apply(Decimal("500")) == Decimal("1")
      and Sale(discount_mode="fixed_price", value=Decimal("900")).apply(Decimal("500")) == Decimal("500"))

# 5. admin
adm = Client(); adm.login(username="admin", password="admin12345")
for url in ["/admin/catalog/sale/", "/admin/catalog/sale/add/"]:
    check(f"admin page {url}", adm.get(url).status_code == 200)
r = adm.post("/admin/catalog/sale/add/", {"name": "Diwali Dhamaka", "slug": "diwali-dhamaka", "kind": "festival", "badge_text": "", "tagline": "Festive prices",
             "is_active": "on", "discount_mode": "percent", "value": "25", "scope": "all", "starts_at_0": "2026-11-01", "starts_at_1": "00:00:00",
             "show_on_home": "on", "show_countdown": "on", "priority": "0"})
check("owner can create a sale from the admin form", Sale.objects.filter(slug="diwali-dhamaka").exists())

o.delete(); Sale.objects.all().delete(); engine.invalidate()
Product.objects.filter(pk=p.pk).update(stock=p.stock, sold_count=p.sold_count)
print("done")

from django.contrib.auth import get_user_model as _gum
_gum().objects.filter(email__endswith=".check@example.com").delete()
