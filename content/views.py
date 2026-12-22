from django.contrib import messages
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from .pages import INFO
from .policies import POLICIES
from .models import FAQ, BlogPost, ContactMessage, SiteSettings, Subscriber, Testimonial


def policy_page(key):
    def view(request):
        return render(request, "pages/policy.html", {"policy": POLICIES[key]})
    return view


def info_page(key):
    def view(request):
        return render(request, "pages/info.html", {"page": INFO[key], "key": key})
    return view


def gift_guide(request):
    from catalog.models import Product
    base = Product.objects.filter(is_active=True)
    groups = []
    for label, lo, hi in [("Under \u20b9499", 0, 499), ("\u20b9500 - \u20b9999", 500, 999), ("\u20b91,000 and above", 1000, None)]:
        qs = base.filter(price__gte=lo)
        if hi:
            qs = qs.filter(price__lte=hi)
        items = [p for p in qs.order_by("?")[:40] if p.main_image][:3]
        if items:
            q = f"?min_price={lo}" + (f"&max_price={hi}" if hi else "")
            groups.append({"label": label, "items": items, "url": "/shop/" + q})
    ideas = [("For sisters & friends", "Dainty earrings or a slim bracelet.", "/shop/category/earrings/"),
             ("For mothers", "A classic neck chain that suits sarees and suits.", "/shop/category/neck-chains/"),
             ("For partners", "A minimal chain or delicate bracelet.", "/shop/category/bracelets/"),
             ("For colleagues", "Studs: universally loved, no size guessing.", "/shop/category/earrings/")]
    return render(request, "pages/gift_guide.html", {
        "groups": groups, "ideas": ideas, "posts": BlogPost.objects.filter(is_published=True, category="gifting")[:2]})


def offers(request):
    from django.db.models import Q
    from django.utils import timezone

    from catalog.sales import active_sales
    from orders.models import Coupon
    now = timezone.now()
    coupons = Coupon.objects.filter(is_active=True, is_public=True, valid_from__lte=now).filter(
        Q(valid_to__isnull=True) | Q(valid_to__gte=now))
    return render(request, "pages/offers.html", {"sales": [x for x, _ in active_sales()], "coupons": coupons})


def about(request):
    from catalog.models import Product
    photo = Product.objects.filter(is_active=True, is_featured=True).first() or Product.objects.filter(is_active=True).first()
    return render(request, "pages/about.html", {
        "testimonials": Testimonial.objects.filter(is_active=True)[:3], "about_product": photo})


def testimonials(request):
    return render(request, "pages/testimonials.html",
                  {"testimonials": Testimonial.objects.filter(is_active=True)})


def faqs(request):
    return render(request, "pages/faqs.html", {"faqs": FAQ.objects.filter(is_active=True)})


def blog(request):
    posts = BlogPost.objects.filter(is_published=True)
    cat = request.GET.get("cat", "")
    if cat in dict(BlogPost.CATEGORIES):
        posts = posts.filter(category=cat)
    else:
        cat = ""
    page = Paginator(posts, 9).get_page(request.GET.get("page"))
    return render(request, "pages/blog.html", {"page": page, "cat": cat, "categories": BlogPost.CATEGORIES})


def blog_detail(request, slug):
    post = get_object_or_404(BlogPost, slug=slug, is_published=True)
    others = (BlogPost.objects.filter(is_published=True, category=post.category).exclude(pk=post.pk)[:3]
              or BlogPost.objects.filter(is_published=True).exclude(pk=post.pk)[:3])
    return render(request, "pages/blog_detail.html", {"post": post, "others": others})


def contact(request):
    import re

    from django.core.exceptions import ValidationError
    from django.core.validators import validate_email

    from .utils import throttled
    cfg = SiteSettings.load()
    initial = {}
    if request.user.is_authenticated:
        addr = request.user.addresses.first()
        initial = {"name": request.user.get_full_name(), "email": request.user.email, "phone": addr.phone if addr else ""}
    data, errors = (request.POST if request.method == "POST" else initial), {}
    if request.method == "POST":
        if request.POST.get("website"):                     # honeypot - bots fill this in
            return redirect("content:contact")
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        phone = re.sub(r"\D", "", request.POST.get("phone", ""))[-10:]
        topic = request.POST.get("topic", "other")
        order_number = request.POST.get("order_number", "").strip().upper()[:20]
        message = request.POST.get("message", "").strip()
        if len(name) < 2:
            errors["name"] = "Please enter your name."
        try:
            validate_email(email)
        except ValidationError:
            errors["email"] = "Please enter a valid email address."
        if request.POST.get("phone", "").strip() and not re.fullmatch(r"[6-9]\d{9}", phone):
            errors["phone"] = "Enter a valid 10-digit mobile number (or leave it empty)."
        if topic not in dict(ContactMessage.TOPICS):
            topic = "other"
        if len(message) < 10:
            errors["message"] = "Please tell us a little more (at least 10 characters)."
        if not errors and throttled(request, "contact", 5, 3600):
            errors["general"] = "You have sent several messages already. Please try again later or call us."
        if not errors:
            ContactMessage.objects.create(name=name[:100], email=email[:254], phone=phone, topic=topic,
                                          order_number=order_number, message=message[:5000])
            topic_label = dict(ContactMessage.TOPICS)[topic]
            from .mailer import send_brand_mail, shop_inbox
            inbox = shop_inbox()
            if inbox:
                send_brand_mail(inbox, f"[{topic_label}] New message from {name}", "New message from the website",
                                [message], details=[("From", f"{name}\n{email}"), ("Phone", phone or "-"),
                                                   ("Topic", topic_label), ("Order", order_number or "-")],
                                audience="shop", reply_to=[email])
            send_brand_mail(email, f"We received your message - {cfg.store_name}", "Thanks for getting in touch",
                            [f"Hi {name},", f"We have received your message about \"{topic_label}\" and will get back to you as soon as possible."],
                            details=[("Your message", message[:400])],
                            note=f"Need help urgently? Call us on {cfg.phone}" + (f" or message us on WhatsApp." if cfg.whatsapp else "."))
            from . import pixel
            pixel.queue(request, "Lead", content_name=topic_label)
            messages.success(request, "Thank you! We have received your message and will reply shortly.")
            return redirect("/contact/?sent=1")
    return render(request, "pages/contact.html", {
        "form": data, "errors": errors, "topics": ContactMessage.TOPICS, "sent": request.GET.get("sent") == "1",
        "faq_preview": FAQ.objects.filter(is_active=True)[:3]})


@require_POST
def subscribe(request):
    email = request.POST.get("mail", "").strip().lower()
    if "@" in email and "." in email.split("@")[-1]:
        _, created = Subscriber.objects.get_or_create(email=email[:254])
        messages.success(request, "You are subscribed! Watch your inbox for offers." if created
                         else "You are already subscribed. Thank you!")
    else:
        messages.error(request, "Please enter a valid email address.")
    nxt = request.POST.get("next", "/")
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "/")
