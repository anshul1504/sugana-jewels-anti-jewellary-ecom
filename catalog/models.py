from decimal import Decimal

from django.conf import settings
from django.db import models
from django.db.models import Avg, Count
from django.utils import timezone
from django.urls import reverse
from django.utils.text import slugify


def unique_slug(instance, value, field="slug"):
    base = slugify(value)[:200] or "item"
    slug, n = base, 2
    Model = instance.__class__
    while Model.objects.filter(**{field: slug}).exclude(pk=instance.pk).exists():
        slug = f"{base}-{n}"
        n += 1
    return slug


class Category(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    image = models.ImageField(upload_to="categories/", blank=True)
    position = models.PositiveIntegerField(default=0, help_text="Lower number shows first")
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "name"]
        verbose_name_plural = "categories"

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Collection(models.Model):
    name = models.CharField(max_length=100, unique=True)
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    description = models.TextField(blank=True)
    image = models.ImageField(upload_to="collections/", blank=True)
    position = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "name"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name


class Product(models.Model):
    STONE_CHOICES = [
        ("none", "No Stone / Plain Metal"),
        ("american_diamond", "American Diamond (CZ)"),
        ("kundan", "Kundan"),
        ("polki", "Polki"),
        ("pearl", "Pearl"),
        ("meenakari", "Meenakari"),
        ("crystal", "Crystal / Glass"),
        ("beads", "Beads"),
    ]
    MATERIAL_CHOICES = [
        ("antitarnish", "Anti-Tarnish / Demi-Fine"),
        ("brass", "Brass"),
        ("alloy", "Alloy"),
        ("copper", "Copper"),
        ("silver_plated", "Silver Plated"),
        ("stainless", "Stainless Steel (Anti-tarnish)"),
        ("german_silver", "German Silver"),
        ("resin", "Resin / Acrylic"),
        ("fabric", "Thread / Fabric"),
    ]

    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    sku = models.CharField("SKU", max_length=40, unique=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, related_name="products")
    collections = models.ManyToManyField(Collection, blank=True, related_name="products")
    short_description = models.CharField(max_length=300, blank=True)
    description = models.TextField(blank=True)
    care_instructions = models.TextField(
        blank=True,
        default="Avoid contact with water, perfumes and chemicals. Store in a dry pouch or box after use "
                "and wipe gently with a soft cotton cloth to keep the shine for longer.",
    )

    price = models.DecimalField("selling price (₹)", max_digits=9, decimal_places=2)
    mrp = models.DecimalField("MRP (₹)", max_digits=9, decimal_places=2, null=True, blank=True,
                              help_text="Leave empty if there is no discount")

    material = models.CharField(max_length=20, choices=MATERIAL_CHOICES, default="brass")
    stone_type = models.CharField(max_length=20, choices=STONE_CHOICES, default="none")
    finish_options = models.CharField(
        "finish / colour options", max_length=200, blank=True,
        help_text="Comma separated, e.g. Gold, Rose Gold, Silver, Oxidised")
    size_options = models.CharField(
        max_length=200, blank=True,
        help_text="Comma separated, e.g. 6, 7, 8 (rings) or Adjustable. Leave blank if not applicable")
    size_stock = models.JSONField(
        default=dict, blank=True,
        help_text='Optional stock per size, e.g. {"16": 3, "17": 3, "18": 3}. When set, total stock is the sum.')
    weight_grams = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)
    plating = models.CharField(max_length=100, blank=True, help_text="e.g. 1 Gram Gold Plated")

    stock = models.PositiveIntegerField("online stock", default=10, help_text="Pieces available on the website")
    offline_stock = models.PositiveIntegerField(default=0, help_text="Pieces in the physical store (never shown on the website)")
    offline_size_stock = models.JSONField(
        default=dict, blank=True,
        help_text='Optional store stock per size, e.g. {"16": 1, "17": 2}. When set, the store total is the sum.')
    is_active = models.BooleanField(default=True)
    is_featured = models.BooleanField(default=False, help_text="Show on the home page")
    is_bestseller = models.BooleanField(default=False)
    is_new = models.BooleanField(default=False)
    sold_count = models.PositiveIntegerField(default=0, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.name

    def get_absolute_url(self):
        return reverse("catalog:detail", args=[self.slug])

    @property
    def main_image(self):
        img = self.images.first()
        return img.image if img else None

    @property
    def lifestyle_image(self):
        """Worn-on-model photo when there is one, otherwise the main photo (used for hero, tiles, promo cards)."""
        for img in self.images.all():
            if img.is_lifestyle:
                return img.image
        return self.main_image

    @property
    def in_stock(self):
        return self.stock > 0

    @property
    def sale_info(self):
        """(price after the best live sale, that Sale or None). Cached on the instance for this request."""
        if not hasattr(self, "_sale_info"):
            from .sales import price_after_sale
            self._sale_info = price_after_sale(self)
        return self._sale_info

    @property
    def final_price(self):
        return self.sale_info[0]

    @property
    def active_sale(self):
        return self.sale_info[1]

    @property
    def display_mrp(self):
        """Crossed-out price: own MRP, else the store-wide markup; during a sale at least the normal price."""
        base_mrp = None
        if self.mrp and self.mrp > self.price:
            base_mrp = self.mrp
        else:
            from math import ceil
            from content.models import SiteSettings
            pct = SiteSettings.cached_discount()
            if pct and pct < 90:
                base_mrp = Decimal(ceil(float(self.price) / (1 - pct / 100) / 10) * 10)
        if self.active_sale:
            return base_mrp or self.price
        return base_mrp

    @property
    def discount_percent(self):
        mrp = self.display_mrp
        if mrp and mrp > self.final_price:
            return int(round((mrp - self.final_price) / mrp * 100))
        return 0

    @property
    def savings(self):
        mrp = self.display_mrp
        return (mrp - self.final_price) if mrp and mrp > self.final_price else Decimal("0")

    @property
    def total_stock(self):
        return self.stock + self.offline_stock

    def size_limit(self, size):
        """How many pieces can be bought for this size (falls back to total stock)."""
        if size and self.size_stock:
            try:
                return max(int(self.size_stock.get(size, 0)), 0)
            except (TypeError, ValueError):
                return 0
        return self.stock

    @property
    def finishes(self):
        return [x.strip() for x in self.finish_options.split(",") if x.strip()]

    @property
    def sizes(self):
        return [x.strip() for x in self.size_options.split(",") if x.strip()]

    def rating_summary(self):
        data = self.reviews.filter(is_approved=True).aggregate(avg=Avg("rating"), n=Count("id"))
        return {"avg": round(data["avg"] or 0, 1), "count": data["n"]}


class ProductImage(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="images")
    image = models.ImageField(upload_to="products/")
    position = models.PositiveIntegerField(default=0)
    is_lifestyle = models.BooleanField(default=False, editable=False,
                                       help_text="Worn-on-model photo (detected automatically)")

    class Meta:
        ordering = ["position", "id"]

    def __str__(self):
        return f"{self.product.name} image {self.pk}"


class Review(models.Model):
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="reviews")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL)
    name = models.CharField(max_length=100)
    email = models.EmailField(blank=True)
    rating = models.PositiveSmallIntegerField(default=5)
    comment = models.TextField()
    verified_purchase = models.BooleanField(default=False, editable=False)
    is_approved = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} - {self.product} ({self.rating} stars)"


class StockMovement(models.Model):
    """Ledger of every stock change, per channel (website / physical store)."""
    CHANNELS = [("online", "Website (online)"), ("offline", "Physical store (offline)")]
    REASONS = [
        ("opening", "Opening stock"),
        ("restock", "Restock / new purchase"),
        ("return", "Customer return (undamaged)"),
        ("offline_sale", "Offline store sale"),
        ("damage", "Damaged / lost"),
        ("correction", "Stock correction (+ or -)"),
        ("transfer_to_online", "Move pieces: store -> website"),
        ("transfer_to_offline", "Move pieces: website -> store"),
        ("transfer_in", "Transfer in"),
        ("transfer_out", "Transfer out"),
        ("online_order", "Website order"),
        ("order_cancelled", "Website order cancelled / released"),
        ("import", "Stock import"),
    ]
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name="movements")
    channel = models.CharField(max_length=7, choices=CHANNELS, default="offline")
    size = models.CharField(max_length=30, blank=True, help_text="Only for products sold in sizes (e.g. rings)")
    change = models.IntegerField(help_text="Number of pieces. Use a positive number; the reason decides add / remove "
                                           "(only 'Stock correction' uses + or - as typed).")
    balance_after = models.IntegerField(default=0, editable=False)
    reason = models.CharField(max_length=20, choices=REASONS, default="restock")
    note = models.CharField(max_length=200, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.product.sku} {self.channel} {self.change:+d}"


class StockAdjustment(StockMovement):
    """Admin entry form for changing stock (offline sale, restock, damage, transfer...)."""
    class Meta:
        proxy = True
        verbose_name = "stock adjustment"
        verbose_name_plural = "stock adjustments (add / sell / transfer)"


class Sale(models.Model):
    """A timed offer: Flash Sale, Festival Sale, Clearance... applied to everything or to chosen items."""
    KINDS = [
        ("flash", "Flash Sale (short, countdown)"),
        ("festival", "Festival Sale (Diwali, Raksha Bandhan, Valentine's...)"),
        ("season", "Season Sale (wedding season, summer, winter)"),
        ("clearance", "Clearance Sale"),
        ("category", "Category Offer"),
        ("custom", "Special Offer"),
    ]
    BADGES = {"flash": "FLASH SALE", "festival": "FESTIVE OFFER", "season": "SEASON SALE", "clearance": "CLEARANCE",
              "category": "SPECIAL OFFER", "custom": "SALE"}
    MODES = [("percent", "Percentage off (e.g. 20% off)"), ("amount_off", "Flat amount off each piece (e.g. Rs 100 off)"),
             ("fixed_price", "Fixed sale price for each piece (e.g. all at Rs 499)")]
    SCOPES = [("all", "All products"), ("categories", "Selected categories"), ("collections", "Selected collections"),
              ("products", "Selected products only")]

    name = models.CharField(max_length=100, help_text="Shown to customers, e.g. Diwali Dhamaka")
    slug = models.SlugField(max_length=120, unique=True, blank=True)
    kind = models.CharField(max_length=10, choices=KINDS, default="flash")
    badge_text = models.CharField(max_length=24, blank=True, help_text="Label on product photos. Empty = automatic from the type")
    tagline = models.CharField(max_length=160, blank=True, help_text="One line under the sale name on the banner")
    is_active = models.BooleanField(default=True, help_text="Untick to switch the sale off immediately")

    discount_mode = models.CharField(max_length=12, choices=MODES, default="percent")
    value = models.DecimalField("discount value", max_digits=8, decimal_places=2,
                                help_text="Percent (e.g. 20), or rupees for the other two modes")

    scope = models.CharField("applies to", max_length=12, choices=SCOPES, default="all")
    categories = models.ManyToManyField(Category, blank=True)
    collections = models.ManyToManyField(Collection, blank=True)
    products = models.ManyToManyField(Product, blank=True, related_name="sales")

    starts_at = models.DateTimeField(default=timezone.now)
    ends_at = models.DateTimeField(null=True, blank=True, help_text="Empty = runs until you switch it off")
    show_on_home = models.BooleanField(default=True, help_text="Show a banner on the home page")
    show_countdown = models.BooleanField(default=True, help_text="Show a live countdown (needs an end time)")
    banner_image = models.ImageField(upload_to="sales/", blank=True)
    priority = models.IntegerField(default=0, help_text="Higher number is shown first when several sales run together")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-starts_at"]

    def __str__(self):
        return self.name

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.name)
        super().save(*args, **kwargs)
        from .sales import invalidate
        invalidate()

    @property
    def badge(self):
        return self.badge_text or self.BADGES.get(self.kind, "SALE")

    @property
    def status(self):
        now = timezone.now()
        if not self.is_active:
            return "Off"
        if self.starts_at > now:
            return "Scheduled"
        if self.ends_at and self.ends_at < now:
            return "Ended"
        return "Live"

    @property
    def discount_label(self):
        v = self.value.normalize() if self.value == self.value.to_integral() else self.value
        if self.discount_mode == "percent":
            return f"{int(self.value) if self.value == self.value.to_integral() else self.value}% OFF"
        if self.discount_mode == "amount_off":
            return f"Rs {int(self.value)} OFF"
        return f"ALL AT Rs {int(self.value)}"

    def apply(self, price):
        from .sales import round_rupee
        price = Decimal(price)
        if self.discount_mode == "percent":
            new = round_rupee(price * (Decimal(100) - self.value) / 100)
        elif self.discount_mode == "amount_off":
            new = price - self.value
        else:
            new = self.value
        new = max(new, Decimal("1"))
        return new if new < price else price

    def product_ids(self):
        qs = Product.objects.filter(is_active=True)
        if self.scope == "categories":
            qs = qs.filter(category__in=self.categories.all())
        elif self.scope == "collections":
            qs = qs.filter(collections__in=self.collections.all())
        elif self.scope == "products":
            qs = qs.filter(pk__in=self.products.values_list("pk", flat=True))
        return set(qs.values_list("pk", flat=True))
