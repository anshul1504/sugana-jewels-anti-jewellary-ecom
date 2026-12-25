from django.db import models
from django.urls import reverse

from catalog.models import unique_slug


class SiteSettings(models.Model):
    """Single row holding the store-wide details the client can edit in admin."""
    store_name = models.CharField(max_length=80, default="Sugana Jewels")
    tagline = models.CharField(max_length=200, default="Har Roop Me Khubsoorat")
    topbar_text = models.CharField(max_length=200,
                                   default="Anti-Tarnish & Demi-Fine Jewellery | Pan-India Shipping")
    phone = models.CharField(max_length=30, default="+91 77459 03365")
    show_phone_contacts = models.BooleanField(
        "show phone number & WhatsApp on the website", default=False,
        help_text="Off: the phone number and WhatsApp are hidden everywhere (top bar, footer, contact page, emails, chat button) "
                  "and customers can only write by email. Tick it to show them again.")
    whatsapp = models.CharField(max_length=20, blank=True,
                                help_text="Digits only with country code, e.g. 919876543210")
    email = models.EmailField(default="hello@example.com", help_text="General enquiries address (info@). The shop's own alerts - new orders, messages, claims - arrive here")
    support_email = models.EmailField("support email", blank=True, help_text="Order / delivery help address (help@). Customers see it and replies to our emails go here")
    address = models.TextField(default="263 Pushpratan Park Colony, Devguradiya Road, Indore 452016")
    instagram = models.URLField(blank=True)
    facebook = models.URLField(blank=True)
    pinterest = models.URLField(blank=True)
    youtube = models.URLField(blank=True)
    free_shipping_above = models.DecimalField("free shipping above (Rs)", max_digits=8, decimal_places=2, default=999)
    shipping_charge = models.DecimalField("shipping charge (Rs)", max_digits=8, decimal_places=2, default=79)
    default_discount_percent = models.PositiveIntegerField(
        "display discount (%)", default=30,
        help_text="Products without their own MRP show a struck-through MRP so that the selling price equals "
                  "this % off. Set 0 to show no discount. Set a product's own MRP in the product page to override.")
    legal_name = models.CharField("legal business name", max_length=120, blank=True, help_text="Printed on invoices")
    gstin = models.CharField("GSTIN", max_length=15, blank=True, help_text="Leave blank if not GST registered")
    udyam_number = models.CharField("Udyam registration no.", max_length=30, blank=True, help_text="Shown in the footer and on the Terms page")
    shop_act_number = models.CharField("Shop & Establishment reg. no.", max_length=40, blank=True)
    gst_rate_percent = models.PositiveIntegerField(
        "GST rate (%)", default=0, help_text="Prices are GST-inclusive. If set (with GSTIN), invoices show the tax split. "
                                            "Confirm the right rate with your CA.")
    google_analytics_id = models.CharField("Google Analytics ID", max_length=20, blank=True, help_text="e.g. G-XXXXXXXXXX")
    meta_pixel_id = models.CharField("Meta (Facebook) Pixel ID", max_length=20, blank=True,
                                     help_text="Digits only. Needed to run Meta / Instagram ads and measure sales")
    facebook_domain_verification = models.CharField("Meta domain verification code", max_length=60, blank=True,
                                                    help_text="From Meta Business Settings -> Brand safety -> Domains (only the code)")
    low_stock_threshold = models.PositiveIntegerField(default=3, help_text="Products at or below this many pieces are flagged as low stock")
    upi_id = models.CharField("UPI ID", max_length=60, blank=True,
                              help_text="Shown to customers who choose UPI payment")
    google_site_verification = models.CharField("Google Search Console code", max_length=100, blank=True,
                                                help_text="Only the code from the verification meta tag (content=...)")
    bing_site_verification = models.CharField("Bing Webmaster code", max_length=100, blank=True)
    seo_title = models.CharField("home page title", max_length=70, blank=True,
                                 help_text="Shown in Google. Leave blank to use the default.")
    seo_description = models.CharField("home page description", max_length=170, blank=True,
                                       help_text="Shown under the title in Google (about 150 characters).")

    class Meta:
        verbose_name = "site settings"
        verbose_name_plural = "site settings"

    def __str__(self):
        return "Site settings"

    _discount_cache = (0.0, 0)

    @classmethod
    def cached_discount(cls):
        """Discount % cached for 60 seconds so product lists do not query settings for every card."""
        import time
        stamp, value = cls._discount_cache
        if time.time() - stamp > 60:
            value = cls.load().default_discount_percent
            cls._discount_cache = (time.time(), value)
        return value

    def save(self, *args, **kwargs):
        self.pk = 1
        super().save(*args, **kwargs)
        SiteSettings._discount_cache = (0.0, 0)

    @classmethod
    def load(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class BlogPost(models.Model):
    CATEGORIES = [("guides", "Guides"), ("care", "Jewellery Care"), ("style", "Style Tips"), ("gifting", "Gifting")]
    title = models.CharField(max_length=200)
    category = models.CharField(max_length=20, choices=CATEGORIES, default="guides")
    meta_description = models.CharField(max_length=170, blank=True, help_text="Shown in Google. Leave blank to use the excerpt.")
    slug = models.SlugField(max_length=220, unique=True, blank=True)
    excerpt = models.CharField(max_length=300, blank=True)
    body = models.TextField(help_text="Blank line = new paragraph. '## Heading' = sub-heading, '- item' = bullet, "
                                      "[text](/shop/) = link.")
    image = models.ImageField(upload_to="blog/", blank=True)
    author = models.CharField(max_length=80, default="Team")
    is_published = models.BooleanField(default=True)
    published_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-published_at"]

    def save(self, *args, **kwargs):
        if not self.slug:
            self.slug = unique_slug(self, self.title)
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title

    def get_absolute_url(self):
        return reverse("content:blog_detail", args=[self.slug])

    @property
    def reading_minutes(self):
        return max(1, round(len(self.body.split()) / 200))

    @property
    def seo_description(self):
        return self.meta_description or self.excerpt

    @property
    def paragraphs(self):
        return [p.strip() for p in self.body.split("\n\n") if p.strip()]


class Testimonial(models.Model):
    name = models.CharField(max_length=80)
    city = models.CharField(max_length=80, blank=True)
    text = models.TextField()
    rating = models.PositiveSmallIntegerField(default=5)
    photo = models.ImageField(upload_to="testimonials/", blank=True)
    is_active = models.BooleanField(default=True)

    def __str__(self):
        return self.name


class FAQ(models.Model):
    question = models.CharField(max_length=250)
    answer = models.TextField()
    position = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["position", "id"]
        verbose_name = "FAQ"

    def __str__(self):
        return self.question


class ContactMessage(models.Model):
    TOPICS = [("order", "Help with my order"), ("product", "Question about a product"),
              ("damage", "Damaged product / claim"), ("bulk", "Bulk, wedding or gifting enquiry"),
              ("payment", "Payment or refund"), ("other", "Something else")]
    topic = models.CharField(max_length=10, choices=TOPICS, default="other")
    order_number = models.CharField(max_length=20, blank=True)
    name = models.CharField(max_length=100)
    email = models.EmailField()
    phone = models.CharField(max_length=20, blank=True)
    subject = models.CharField(max_length=150, blank=True)
    message = models.TextField()
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.name} - {self.subject or 'message'}"


class Subscriber(models.Model):
    email = models.EmailField(unique=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.email
