"""Run every regression check and print one line per script.   python scripts/checks/run_all.py

The checks use your local development database (they create temporary demo data and remove it again).
Never run them against the live site's database.  For the live site use:  python scripts/checks/check_live_site.py https://suganajewels.com
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CHECKS = ["check_product_cards", "check_search", "check_seo_and_pages", "check_stock", "check_admin_stock_edit", "check_sales_and_coupons",
          "check_checkout_login", "check_meta_pixel", "check_hide_phone", "check_checkout_and_razorpay", "check_gift_option", "check_returns_and_refunds", "check_customer_dashboard",
          "check_emails_and_password_popup"]
env = dict(os.environ, PYTHONIOENCODING="utf-8", PYTHONUTF8="1")


def run(*args):
    return subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True)


run("manage.py", "create_demo_customer")
failed = 0
for name in CHECKS:
    out = run(str(HERE / f"{name}.py"))
    lines = out.stdout.splitlines()
    ok = sum(1 for x in lines if x.startswith("PASS"))
    bad = [x for x in lines if x.startswith("FAIL")] + (["crashed: " + out.stderr.strip().splitlines()[-1]] if out.returncode and not any(x.startswith("FAIL") for x in lines) and out.stderr.strip() else [])
    failed += len(bad)
    print(f"{name:<34} {ok:>3} passed, {len(bad)} failed")
    for b in bad:
        print("     ", b)
# leave the development database clean
run("manage.py", "shell", "-c",
    "from catalog.models import Product, StockMovement\nfrom orders.models import SavedCart\n"
    "Product.objects.filter(offline_stock__gt=0).update(offline_stock=0, offline_size_stock={})\n"
    "StockMovement.objects.all().delete(); SavedCart.objects.all().delete()")
print("\nALL GOOD" if not failed else f"\n{failed} problem(s) found")
sys.exit(1 if failed else 0)
