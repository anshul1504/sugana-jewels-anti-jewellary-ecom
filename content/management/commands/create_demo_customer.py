"""Create (or remove) a demo customer with sample orders so the customer dashboard can be tried out.

    python manage.py create_demo_customer            # login: demo.customer@example.com / Demo@12345
    python manage.py create_demo_customer --delete   # remove it again (do this before going live)
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.utils import timezone

from accounts.models import Address, WishlistItem
from catalog.models import Product
from orders.models import Order, OrderItem

EMAIL, PASSWORD = "demo.customer@example.com", "Demo@12345"


class Command(BaseCommand):
    help = "Create a demo customer account with sample orders (or delete it with --delete)"

    def add_arguments(self, parser):
        parser.add_argument("--delete", action="store_true")

    def handle(self, *args, **opts):
        from django.conf import settings
        from django.core.management.base import CommandError
        if not settings.DEBUG:
            raise CommandError("Demo accounts can only be created in development (DJANGO_DEBUG=1), never on the live site.")
        Order.objects.filter(email=EMAIL).delete()
        User.objects.filter(username=EMAIL).delete()      # cascades addresses and wishlist
        if opts["delete"]:
            self.stdout.write("Demo customer removed.")
            return
        user = User.objects.create_user(EMAIL, EMAIL, PASSWORD, first_name="Demo", last_name="Customer")
        Address.objects.create(user=user, full_name="Demo Customer", phone="9876543210",
                               line1="12, Sample Lane, Vijay Nagar", city="Indore", state="Madhya Pradesh",
                               pincode="452010", is_default=True)
        products = list(Product.objects.filter(is_active=True, size_stock={}, stock__gt=3).order_by("id")[:12])
        for p in products[8:11]:
            WishlistItem.objects.create(user=user, product=p)

        now = timezone.now()

        def make(idx, status, paid, method, hours_ago, courier="", tracking="", delivered_hours_ago=None):
            picks = products[idx:idx + 2]
            subtotal = sum(p.price for p in picks)
            shipping = Decimal("0") if subtotal >= 999 else Decimal("79")
            o = Order.objects.create(
                user=user, full_name="Demo Customer", email=EMAIL, phone="9876543210",
                line1="12, Sample Lane, Vijay Nagar", city="Indore", state="Madhya Pradesh", pincode="452010",
                payment_method=method, is_paid=paid, payment_reference=("pay_DEMO%d" % idx) if paid else "",
                status=status, courier=courier, tracking_number=tracking,
                subtotal=subtotal, shipping=shipping, total=subtotal + shipping)
            for p in picks:
                img = p.main_image
                OrderItem.objects.create(order=o, product=p, name=p.name, sku=p.sku,
                                         image_url=img.url if img else "", price=p.price, quantity=1)
            placed = now - timedelta(hours=hours_ago)
            Order.objects.filter(pk=o.pk).update(
                created_at=placed, paid_at=placed if paid else None,
                delivered_at=(now - timedelta(hours=delivered_hours_ago)) if delivered_hours_ago is not None else None)
            return o

        make(0, "delivered", True, "razorpay", 52, "Delhivery", "DL100200300", delivered_hours_ago=2)    # claim window open
        make(2, "shipped", True, "razorpay", 30, "Delhivery", "DL100200301")
        make(4, "pending", False, "razorpay", 0.15)                                                          # still to pay
        make(6, "delivered", True, "upi", 24 * 9, "India Post", "EE123456789IN", delivered_hours_ago=24 * 5)
        make(7, "cancelled", False, "razorpay", 24 * 12)
        self.stdout.write(self.style.SUCCESS("Demo customer ready -> %s / %s" % (EMAIL, PASSWORD)))
