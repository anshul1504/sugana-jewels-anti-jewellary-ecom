import random
import string
from datetime import timedelta
from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class Coupon(models.Model):
    PERCENT, FIXED = "percent", "fixed"
    code = models.CharField(max_length=30, unique=True)
    discount_type = models.CharField(
        max_length=10, choices=[(PERCENT, "Percent (%)"), (FIXED, "Fixed amount (Rs)")], default=PERCENT)
    value = models.DecimalField(max_digits=8, decimal_places=2)
    max_discount = models.DecimalField(max_digits=8, decimal_places=2, null=True, blank=True,
                                       help_text="Cap for percentage coupons")
    min_order = models.DecimalField("minimum order (Rs)", max_digits=9, decimal_places=2, default=0)
    valid_from = models.DateTimeField(default=timezone.now)
    valid_to = models.DateTimeField(null=True, blank=True)
    usage_limit = models.PositiveIntegerField(null=True, blank=True, help_text="Total uses allowed. Empty = unlimited")
    per_customer_limit = models.PositiveIntegerField(
        default=1, help_text="How many times one customer (same account / email / phone) can use it. 0 = unlimited")
    is_public = models.BooleanField(default=False, help_text="Show this offer in the cart under 'Available offers'")
    description = models.CharField(max_length=140, blank=True, help_text="Short text shown with the offer")
    used_count = models.PositiveIntegerField(default=0, editable=False)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.code

    def save(self, *args, **kwargs):
        self.code = self.code.upper().strip()
        super().save(*args, **kwargs)

    def used_by(self, user=None, email="", phone=""):
        """How many (not cancelled) orders this customer already placed with this coupon."""
        from django.db.models import Q
        q = Q()
        if user is not None and getattr(user, "is_authenticated", False):
            q |= Q(user=user)
        if email:
            q |= Q(email__iexact=email)
        if phone:
            q |= Q(phone=phone)
        if not q:
            return 0
        return Order.objects.filter(coupon_code__iexact=self.code).filter(q).exclude(status="cancelled").count()

    def evaluate(self, subtotal):
        """Return (discount, error_message)."""
        now = timezone.now()
        if not self.is_active or self.valid_from > now or (self.valid_to and self.valid_to < now):
            return Decimal("0"), "This coupon is not valid right now."
        if self.usage_limit is not None and self.used_count >= self.usage_limit:
            return Decimal("0"), "This coupon has been fully used."
        if subtotal < self.min_order:
            return Decimal("0"), f"Add items worth Rs {self.min_order:.0f} or more to use this coupon."
        if self.discount_type == self.PERCENT:
            disc = subtotal * self.value / 100
            if self.max_discount:
                disc = min(disc, self.max_discount)
        else:
            disc = self.value
        return min(disc, subtotal).quantize(Decimal("0.01")), ""


def generate_order_number():
    return "JW" + timezone.now().strftime("%y%m%d") + "".join(random.choices(string.digits, k=4))


class Order(models.Model):
    STATUS = [
        ("pending", "Pending"),
        ("confirmed", "Confirmed"),
        ("packed", "Packed"),
        ("shipped", "Shipped"),
        ("delivered", "Delivered"),
        ("cancelled", "Cancelled"),
        ("returned", "Returned"),
    ]
    PAYMENT = [("razorpay", "Online Payment (UPI / Card / NetBanking)"), ("upi", "UPI / Online Payment"),
               ("cod", "Cash on Delivery")]

    number = models.CharField(max_length=20, unique=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL,
                             related_name="orders")
    full_name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=15)
    line1 = models.CharField(max_length=200)
    line2 = models.CharField(max_length=200, blank=True)
    city = models.CharField(max_length=80)
    state = models.CharField(max_length=80)
    pincode = models.CharField(max_length=6)
    notes = models.TextField(blank=True)
    is_gift = models.BooleanField("is a gift", default=False, help_text="Pack as a gift (no price slip, add the message card)")
    gift_message = models.CharField(max_length=250, blank=True, help_text="Printed on the message card")
    gift_from = models.CharField("gift from", max_length=80, blank=True, help_text="Name to write on the card")

    payment_method = models.CharField(max_length=10, choices=PAYMENT, default="upi")
    is_paid = models.BooleanField(default=False)
    payment_reference = models.CharField(max_length=100, blank=True)
    razorpay_order_id = models.CharField(max_length=40, blank=True, db_index=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    refund_id = models.CharField(max_length=40, blank=True)
    admin_note = models.TextField(blank=True, help_text="Internal notes - never shown to the customer")
    status = models.CharField(max_length=12, choices=STATUS, default="pending")
    courier = models.CharField(max_length=60, blank=True)
    tracking_number = models.CharField(max_length=60, blank=True)

    subtotal = models.DecimalField(max_digits=10, decimal_places=2)
    discount = models.DecimalField(max_digits=10, decimal_places=2, default=0)
    shipping = models.DecimalField(max_digits=8, decimal_places=2, default=0)
    total = models.DecimalField(max_digits=10, decimal_places=2)
    coupon_code = models.CharField(max_length=30, blank=True)

    delivered_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if self.status == "delivered" and not self.delivered_at:
            self.delivered_at = timezone.now()
        if not self.number:
            n = generate_order_number()
            while Order.objects.filter(number=n).exists():
                n = generate_order_number()
            self.number = n
        super().save(*args, **kwargs)

    def __str__(self):
        return self.number

    @property
    def item_count(self):
        return sum(i.quantity for i in self.items.all())

    @property
    def address_lines(self):
        parts = [self.line1, self.line2, f"{self.city}, {self.state} - {self.pincode}"]
        return [p for p in parts if p]

    CLAIM_WINDOW_HOURS = 24

    @property
    def claim_deadline(self):
        return self.delivered_at + timedelta(hours=self.CLAIM_WINDOW_HOURS) if self.delivered_at else None

    @property
    def claim_window_open(self):
        return bool(self.status == "delivered" and self.delivered_at and timezone.now() <= self.claim_deadline)

    @property
    def can_report_damage(self):
        return self.claim_window_open and not self.claims.exclude(status="rejected").exists()

    @property
    def can_cancel(self):
        return self.status in ("pending", "confirmed")      # paid orders too: they are refunded automatically


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey("catalog.Product", null=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=200)
    sku = models.CharField(max_length=40, blank=True)
    image_url = models.CharField(max_length=300, blank=True)
    finish = models.CharField(max_length=50, blank=True)
    size = models.CharField(max_length=30, blank=True)
    price = models.DecimalField(max_digits=9, decimal_places=2)
    quantity = models.PositiveIntegerField(default=1)

    @property
    def line_total(self):
        return self.price * self.quantity

    def __str__(self):
        return f"{self.quantity} x {self.name}"


class SavedCart(models.Model):
    """A logged-in customer's cart, stored in the database so it follows them across devices and logins."""
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="saved_cart")
    data = models.JSONField(default=dict, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Cart of {self.user}"


class DamageClaim(models.Model):
    """A customer's report of a damaged product (policy: unboxing video within 24 hours of delivery)."""
    STATUS = [("open", "Open - under review"), ("approved", "Approved"), ("rejected", "Rejected"),
              ("replacement_shipped", "Replacement shipped"), ("refunded", "Refunded")]
    RESOLUTIONS = [("", "Not decided"), ("refund", "Refund"), ("replacement", "Replacement")]
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name="claims")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="claims")
    items = models.CharField("damaged item(s)", max_length=250, help_text="Which product(s) arrived damaged")
    description = models.TextField("what is damaged?")
    evidence = models.FileField("unboxing video / photo", upload_to="claims/%Y/%m/")
    extra_photo = models.ImageField(upload_to="claims/%Y/%m/", blank=True)
    status = models.CharField(max_length=20, choices=STATUS, default="open")
    resolution = models.CharField(max_length=12, choices=RESOLUTIONS, blank=True, default="",
                                  help_text="How you will make it right for the customer")
    refund_amount = models.DecimalField("refund amount (Rs)", max_digits=9, decimal_places=2, null=True, blank=True,
                                        help_text="Needed for 'Refund via Razorpay'. Leave empty to refund the full order.")
    replacement_courier = models.CharField(max_length=60, blank=True)
    replacement_tracking = models.CharField(max_length=60, blank=True)
    admin_response = models.TextField(blank=True, help_text="Shown to the customer")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"Claim #{self.pk} - {self.order.number}"

    def save(self, *args, **kwargs):
        if self.status != "open" and not self.resolved_at:
            self.resolved_at = timezone.now()
        super().save(*args, **kwargs)
