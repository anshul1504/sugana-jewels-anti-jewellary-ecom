from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.db.models import Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from catalog.models import Product
from orders.forms import STATES, clean_phone, clean_pincode
from orders.models import Order

from .models import Address, WishlistItem


def _next_url(request):
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    return nxt if nxt.startswith("/") and not nxt.startswith("//") else ""


def _is_ajax(request):
    return request.headers.get("x-requested-with") == "XMLHttpRequest"


def _popup_redirect(request, tab):
    """Login/register live in a popup; a plain GET sends visitors home and opens it."""
    nxt = _next_url(request)
    url = f"/?auth={tab}"
    if nxt:
        from urllib.parse import quote
        url += f"&next={quote(nxt)}"
    return redirect(url)


def _auth_error(request, message, tab):
    if _is_ajax(request):
        return JsonResponse({"ok": False, "error": message, "tab": tab})
    messages.error(request, message)
    return _popup_redirect(request, tab)


def _auth_ok(request, target):
    if _is_ajax(request):
        return JsonResponse({"ok": True, "redirect": target})
    return redirect(target)


def _find_user(email):
    return User.objects.filter(email__iexact=email, is_active=True).order_by("id").first() if email else None


@require_POST
def password_forgot(request):
    """Popup step 1: email a reset link. The answer is always the same, so nobody can probe which emails have accounts."""
    from django.contrib.auth.tokens import default_token_generator
    from django.utils.encoding import force_bytes
    from django.utils.http import urlsafe_base64_encode

    from content.mailer import send_brand_mail, site_url
    from content.utils import throttled
    email = request.POST.get("email", "").strip().lower()
    if "@" not in email:
        return _auth_error(request, "Please enter the email address of your account.", "forgot")
    if throttled(request, "pwforgot", 5, 3600):
        return _auth_error(request, "Too many reset requests. Please try again in an hour or contact us.", "forgot")
    user = _find_user(email)
    if user and user.has_usable_password():
        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        link = f"{site_url()}/?auth=reset&uid={uid}&token={token}"
        send_brand_mail(user.email, "Reset your password", f"Hi {user.first_name or 'there'}, reset your password",
                        ["We received a request to reset the password of your account. Tap the button below to choose a new one."],
                        button=("Choose a new password", link),
                        note="This link works for a limited time. If you did not ask for it, you can safely ignore this email - your password will stay the same.",
                        preheader="Choose a new password for your account")
    msg = "If an account exists for this email, we have sent a link to reset the password. Please check your inbox (and spam folder)."
    if _is_ajax(request):
        return JsonResponse({"ok": True, "message": msg})
    messages.success(request, msg)
    return redirect("home")


@require_POST
def password_reset_apply(request):
    """Popup step 2: the emailed link opens the popup, the customer sets the new password here."""
    from django.contrib.auth.password_validation import validate_password
    from django.contrib.auth.tokens import default_token_generator
    from django.core.exceptions import ValidationError
    from django.utils.encoding import force_str
    from django.utils.http import urlsafe_base64_decode
    try:
        user = User.objects.get(pk=force_str(urlsafe_base64_decode(request.POST.get("uid", ""))))
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None
    if not user or not default_token_generator.check_token(user, request.POST.get("token", "")):
        return _auth_error(request, "This reset link is invalid or has expired. Please request a new one.", "forgot")
    pw1, pw2 = request.POST.get("password", ""), request.POST.get("password2", "")
    if pw1 != pw2:
        return _auth_error(request, "The two passwords do not match.", "reset")
    try:
        validate_password(pw1, user)
    except ValidationError as exc:
        return _auth_error(request, " ".join(exc.messages), "reset")
    user.set_password(pw1)
    user.save()
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    messages.success(request, "Your password has been changed. You are now logged in.")
    return _auth_ok(request, "/account/")


def login_view(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")
    if request.method != "POST":
        return _popup_redirect(request, "login")
    ident = request.POST.get("username", "").strip().lower()
    password = request.POST.get("password", "")
    from django.core.cache import cache
    throttle_key = f"loginfail:{request.META.get('REMOTE_ADDR', '')}:{ident}"
    if cache.get(throttle_key, 0) >= 5:
        return _auth_error(request, "Too many failed attempts. Please wait 15 minutes or reset your password.", "login")
    user = authenticate(request, username=ident, password=password)
    if user is None and "@" in ident:  # legacy users whose username differs from their email
        match = User.objects.filter(email__iexact=ident).first()
        if match:
            user = authenticate(request, username=match.username, password=password)
    if not user:
        cache.set(throttle_key, cache.get(throttle_key, 0) + 1, 900)
        return _auth_error(request, "Incorrect email or password.", "login")
    cache.delete(throttle_key)
    login(request, user)
    if not request.POST.get("remember"):
        request.session.set_expiry(0)
    return _auth_ok(request, _next_url(request) or "/account/")


def register_view(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")
    if request.method != "POST":
        return _popup_redirect(request, "register")
    email = request.POST.get("email", "").strip().lower()
    password = request.POST.get("password", "")
    name = request.POST.get("name", "").strip()
    error = None
    from django.contrib.auth.password_validation import validate_password
    from django.core.exceptions import ValidationError

    from content.utils import throttled
    if throttled(request, "register", 8, 3600):
        return _auth_error(request, "Too many sign-ups from this device. Please try again later.", "register")
    pw_error = None
    try:
        validate_password(password)
    except ValidationError as exc:
        pw_error = " ".join(exc.messages)
    if not name:
        error = "Please enter your name."
    elif "@" not in email or "." not in email.split("@")[-1]:
        error = "Please enter a valid email address."
    elif pw_error:
        error = pw_error
    elif User.objects.filter(username=email).exists() or User.objects.filter(email__iexact=email).exists():
        error = "An account with this email already exists. Please log in."
    if error:
        return _auth_error(request, error, "register")
    first, _, last = name.partition(" ")
    user = User.objects.create_user(username=email, email=email, password=password,
                                    first_name=first[:150], last_name=last[:150])
    login(request, user)
    from content import pixel
    pixel.queue(request, "CompleteRegistration", status=True)
    from content.mailer import send_brand_mail, site_url
    send_brand_mail(user.email, "Welcome to Sugana Jewels", f"Welcome, {user.first_name or 'and thank you for joining'}!",
                    ["Your account is ready. You can now track your orders, save your wishlist and check out faster.",
                     "Explore our anti-tarnish and demi-fine collection - elegant jewellery for every day and every occasion."],
                    button=("Start shopping", f"{site_url()}/shop/"), preheader="Your Sugana Jewels account is ready")
    return _auth_ok(request, _next_url(request) or "/account/")


@require_POST
def logout_view(request):
    logout(request)
    return redirect("home")


ACTIVE_STATUSES = ["pending", "confirmed", "packed", "shipped"]


@login_required
def dashboard(request):
    from django.db.models import Q, Sum
    from django.utils import timezone

    from orders.models import Coupon, DamageClaim
    user = request.user
    orders = user.orders.all()
    spent = orders.filter(is_paid=True).exclude(status__in=["cancelled", "returned"]).aggregate(t=Sum("total"))["t"] or 0
    now = timezone.now()
    offers = Coupon.objects.filter(is_active=True, is_public=True, valid_from__lte=now) \
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=now))
    return render(request, "accounts/dashboard.html", {
        "recent_orders": orders.prefetch_related("items")[:3],
        "stats": {"orders": orders.count(), "active": orders.filter(status__in=ACTIVE_STATUSES).count(),
                  "spent": spent, "wishlist": user.wishlist.count(), "addresses": user.addresses.count(),
                  "claims": DamageClaim.objects.filter(user=user).exclude(status__in=["rejected", "refunded"]).count()},
        "wishlist_items": user.wishlist.select_related("product").prefetch_related("product__images")[:4],
        "offers": offers,
        "needs_payment": orders.filter(payment_method="razorpay", is_paid=False, status="pending")[:3],
        "default_address": user.addresses.filter(is_default=True).first() or user.addresses.first(),
    })


@login_required
def orders_list(request):
    qs = request.user.orders.prefetch_related("items")
    status = request.GET.get("status", "all")
    if status == "active":
        qs = qs.filter(status__in=ACTIVE_STATUSES)
    elif status in ("delivered", "cancelled", "returned"):
        qs = qs.filter(status=status)
    q = request.GET.get("q", "").strip()
    if q:
        qs = qs.filter(Q(number__icontains=q) | Q(items__name__icontains=q)).distinct()
    tabs = [("all", "All"), ("active", "In progress"), ("delivered", "Delivered"), ("cancelled", "Cancelled")]
    return render(request, "accounts/orders.html", {"orders": qs, "status": status, "q": q, "tabs": tabs})


@login_required
def order_detail(request, number):
    order = get_object_or_404(Order, number=number, user=request.user)
    return render(request, "accounts/order_detail.html", {
        "order": order, "claims": order.claims.all(),
        "reviewable": [i for i in order.items.select_related("product") if i.product_id] if order.status == "delivered" else [],
    })


@login_required
@require_POST
def reorder(request, number):
    """'Buy again': put the available items of an old order back in the cart."""
    from orders.cart import Cart
    order = get_object_or_404(Order, number=number, user=request.user)
    cart, added, skipped = Cart(request), 0, []
    for item in order.items.select_related("product"):
        p = item.product
        if p and p.is_active and p.size_limit(item.size) > 0:
            cart.add(p, item.quantity, item.finish, item.size)
            added += 1
        else:
            skipped.append(item.name)
    if added:
        messages.success(request, f"{added} item(s) from order {order.number} were added to your cart.")
    if skipped:
        messages.warning(request, "Not available right now: " + ", ".join(skipped))
    return redirect("orders:cart")


ALLOWED_EVIDENCE = (".mp4", ".mov", ".webm", ".m4v", ".3gp", ".jpg", ".jpeg", ".png", ".webp")
MAX_EVIDENCE_MB = 60


@login_required
def claims(request):
    from orders.models import DamageClaim
    return render(request, "accounts/claims.html", {"claims": DamageClaim.objects.filter(user=request.user).select_related("order")})


@login_required
def claim_new(request, number):
    import os

    from orders.models import DamageClaim
    order = get_object_or_404(Order, number=number, user=request.user)
    if not order.can_report_damage:
        if order.status != "delivered":
            messages.error(request, "You can report damage once the order has been delivered.")
        elif not order.claim_window_open:
            messages.error(request, "The 24-hour window to report damage for this order has closed. Please contact us.")
        else:
            messages.error(request, "A damage claim is already open for this order.")
        return redirect("accounts:order_detail", number=number)
    errors = {}
    if request.method == "POST":
        items = request.POST.get("items", "").strip()
        description = request.POST.get("description", "").strip()
        evidence = request.FILES.get("evidence")
        photo = request.FILES.get("extra_photo")
        if not items:
            errors["items"] = "Tell us which item(s) are damaged."
        if len(description) < 10:
            errors["description"] = "Please describe the damage (at least a few words)."
        if not evidence:
            errors["evidence"] = "The unboxing video (or a clear photo) is required."
        elif os.path.splitext(evidence.name)[1].lower() not in ALLOWED_EVIDENCE:
            errors["evidence"] = "Please upload a video (mp4, mov, webm) or a photo (jpg, png)."
        elif evidence.size > MAX_EVIDENCE_MB * 1024 * 1024:
            errors["evidence"] = f"The file is too large (maximum {MAX_EVIDENCE_MB} MB)."
        if photo and os.path.splitext(photo.name)[1].lower() not in (".jpg", ".jpeg", ".png", ".webp"):
            errors["extra_photo"] = "The extra photo must be a jpg, png or webp image."
        if not errors:
            claim = DamageClaim.objects.create(order=order, user=request.user, items=items[:250], description=description,
                                               evidence=evidence, extra_photo=photo)
            messages.success(request, "Your damage claim has been submitted. We will review it and update you by email.")
            return redirect("accounts:claim_detail", pk=claim.pk)
    return render(request, "accounts/claim_form.html", {"order": order, "errors": errors, "form": request.POST})


@login_required
def claim_detail(request, pk):
    from orders.models import DamageClaim
    claim = get_object_or_404(DamageClaim, pk=pk, user=request.user)
    return render(request, "accounts/claim_detail.html", {"claim": claim})


@login_required
@require_POST
def cancel_order(request, number):
    order = get_object_or_404(Order, number=number, user=request.user)
    if order.can_cancel:
        from orders.services import restock_order
        order.status = "cancelled"
        order.save(update_fields=["status", "updated_at"])
        restock_order(order)
        if order.is_paid:


            from content.models import SiteSettings
            from orders.services import refund_order
            ok, info = refund_order(order, note=f"Customer cancelled order {order.number}")
            if ok:
                messages.success(request, f"Order {order.number} has been cancelled and your refund has been started. "
                                          "It usually reaches your account in 5-7 working days.")
            else:
                order.admin_note = (order.admin_note + "\n" if order.admin_note else "") + f"REFUND PENDING after cancellation: {info}"
                order.save(update_fields=["admin_note", "updated_at"])
                cfg = SiteSettings.load()
                from content.mailer import money, send_brand_mail, shop_inbox, site_url
                if shop_inbox():
                    send_brand_mail(shop_inbox(), f"Refund needed - order {order.number}", "Refund needed",
                                    [f"{order.full_name} cancelled paid order {order.number} ({money(order.total)}). "
                                     f"The automatic refund failed or is not possible: {info}"],
                                    details=[("Order", order.number), ("Customer", f"{order.full_name}\n{order.phone}"), ("Paid by", order.get_payment_method_display())],
                                    button=("Open the order", f"{site_url()}/admin/orders/order/{order.pk}/change/"), audience="shop")
                messages.success(request, f"Order {order.number} has been cancelled. We will process your refund and email you shortly.")
        else:
            messages.success(request, f"Order {order.number} has been cancelled.")
    else:
        messages.error(request, "This order can no longer be cancelled online. Please contact us.")
    return redirect("accounts:order_detail", number=number)


@login_required
def addresses(request):
    return render(request, "accounts/addresses.html", {"addresses": request.user.addresses.all()})


@login_required
def address_edit(request, pk=None):
    instance = get_object_or_404(Address, pk=pk, user=request.user) if pk else None
    errors = {}
    data = request.POST if request.method == "POST" else None
    if data:
        vals = {k: data.get(k, "").strip() for k in
                ("full_name", "phone", "line1", "line2", "city", "state", "pincode")}
        for k in ("full_name", "line1", "city", "state"):
            if not vals[k]:
                errors[k] = "Required"
        try:
            vals["phone"] = clean_phone(vals["phone"])
        except Exception as e:
            errors["phone"] = e.messages[0]
        try:
            vals["pincode"] = clean_pincode(vals["pincode"])
        except Exception as e:
            errors["pincode"] = e.messages[0]
        if not errors:
            obj = instance or Address(user=request.user)
            for k, v in vals.items():
                setattr(obj, k, v)
            obj.is_default = bool(data.get("is_default")) or not request.user.addresses.exists()
            obj.save()
            messages.success(request, "Address saved.")
            return redirect("accounts:addresses")
        messages.error(request, "Please fix the highlighted fields.")
    return render(request, "accounts/address_form.html", {
        "obj": instance, "errors": errors, "form_data": data, "states": STATES})


@login_required
@require_POST
def address_delete(request, pk):
    get_object_or_404(Address, pk=pk, user=request.user).delete()
    messages.success(request, "Address removed.")
    return redirect("accounts:addresses")


@login_required
def account_details(request):
    user = request.user
    if request.method == "POST":
        first = request.POST.get("first_name", "").strip()
        last = request.POST.get("last_name", "").strip()
        email = request.POST.get("email", "").strip().lower()
        new_pw = request.POST.get("new_password", "")
        error = None
        if not first:
            error = "Please enter your first name."
        elif "@" not in email:
            error = "Please enter a valid email."
        elif User.objects.filter(email__iexact=email).exclude(pk=user.pk).exists():
            error = "That email is used by another account."
        elif new_pw:
            if not user.check_password(request.POST.get("current_password", "")):
                error = "Current password is incorrect."
            elif len(new_pw) < 8:
                error = "New password must be at least 8 characters."
        if error:
            messages.error(request, error)
        else:
            user.first_name, user.last_name, user.email = first, last, email
            if new_pw:
                user.set_password(new_pw)
            user.save()
            if new_pw:
                update_session_auth_hash(request, user)
            messages.success(request, "Your details have been updated.")
            return redirect("accounts:details")
    return render(request, "accounts/details.html")


@login_required
def wishlist(request):
    items = request.user.wishlist.select_related("product").prefetch_related("product__images")
    return render(request, "accounts/wishlist.html", {"items": items})


@require_POST
def wishlist_toggle(request, product_id):
    ajax = request.headers.get("x-requested-with") == "XMLHttpRequest"
    if not request.user.is_authenticated and ajax:
        return JsonResponse({"ok": False, "login": True})
    if not request.user.is_authenticated:
        nxt = request.POST.get("next", "/")
        nxt = nxt if nxt.startswith("/") and not nxt.startswith("//") else "/"
        from urllib.parse import quote
        return redirect(f"/?auth=login&next={quote(nxt)}&msg=wishlist")
    product = get_object_or_404(Product, pk=product_id, is_active=True)
    item, created = WishlistItem.objects.get_or_create(user=request.user, product=product)
    if ajax:
        if not created:
            item.delete()
        return JsonResponse({"ok": True, "added": created, "count": request.user.wishlist.count(),
                             "message": f"{product.name} saved to your wishlist." if created else "Removed from your wishlist."})
    if not created:
        item.delete()
        messages.info(request, "Removed from wishlist.")
    else:
        messages.success(request, f"{product.name} saved to your wishlist.")
    nxt = request.POST.get("next", "")
    return redirect(nxt if nxt.startswith("/") and not nxt.startswith("//") else "accounts:wishlist")
