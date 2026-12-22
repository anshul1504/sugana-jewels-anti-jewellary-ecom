import json
from decimal import Decimal

from django.contrib import messages
from django.db import transaction
from django.db.models import F
from django.http import HttpResponse, JsonResponse
from django.conf import settings
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from accounts.models import Address
from catalog.models import Product
from content.models import SiteSettings

from catalog.stock import log_movement

from .cart import Cart
from .forms import CheckoutForm
from .models import Coupon, Order, OrderItem
from . import razorpay_client as rz
from content import pixel
from .pricing import calculate_totals
from .services import expire_unpaid_orders, mark_paid


PAYMENT_HELP = {
    "razorpay": "Choose UPI, credit / debit card, net banking or wallet on the next screen - secured by Razorpay. Orders are processed after successful payment.",
    "upi": "Orders are processed after successful payment.",
}


def _safe_next(request, default="orders:cart"):
    nxt = request.POST.get("next", "")
    if nxt.startswith("/") and not nxt.startswith("//"):
        return nxt
    return default


def cart_detail(request):
    cart = Cart(request)
    lines = cart.lines()
    totals = calculate_totals(cart.subtotal(), request.session.get("coupon", ""), user=request.user)
    if totals["coupon_error"]:
        messages.error(request, totals["coupon_error"])
        request.session.pop("coupon", None)
        totals = calculate_totals(cart.subtotal(), "", user=request.user)
    from django.db.models import Q
    from django.utils import timezone
    offers = Coupon.objects.filter(is_active=True, is_public=True, valid_from__lte=timezone.now()) \
        .filter(Q(valid_to__isnull=True) | Q(valid_to__gte=timezone.now()))
    suggestions = Product.objects.filter(is_active=True, is_bestseller=True) \
        .exclude(id__in=[l["product"].id for l in lines]).prefetch_related("images")[:3]
    savings = sum((l["product"].savings * l["quantity"] for l in lines), Decimal("0"))
    return render(request, "orders/cart.html", {"lines": lines, "totals": totals, "suggestions": suggestions,
                                                "savings": savings, "offers": offers})


@require_POST
def cart_add(request, product_id):
    product = get_object_or_404(Product, pk=product_id, is_active=True)
    wants_json = request.headers.get("x-requested-with") == "XMLHttpRequest"
    if not product.in_stock:
        msg, ok = f"Sorry, {product.name} is out of stock.", False
    else:
        try:
            qty = max(1, int(request.POST.get("quantity", 1)))
        except ValueError:
            qty = 1
        finish = request.POST.get("finish", "").strip()
        size = request.POST.get("size", "").strip()
        # only accept options that the product really offers
        if finish and finish not in product.finishes:
            finish = ""
        if size and size not in product.sizes:
            size = ""
        if product.finishes and not finish:
            finish = product.finishes[0]
        if product.sizes and not size:
            if len(product.sizes) > 1:
                msg = "Please choose a size."
                if wants_json:
                    return JsonResponse({"ok": False, "message": msg, "cart_count": len(Cart(request))})
                messages.error(request, msg)
                return redirect(product.get_absolute_url())
            size = product.sizes[0]
        if size and product.size_limit(size) <= 0:
            msg = f"Size {size} is sold out. Please choose another size."
            if wants_json:
                return JsonResponse({"ok": False, "message": msg, "cart_count": len(Cart(request))})
            messages.error(request, msg)
            return redirect(product.get_absolute_url())
        Cart(request).add(product, qty, finish, size)
        msg, ok = f"{product.name} added to your cart.", True
        add_event = pixel.product_params(product, qty)
    if wants_json:
        return JsonResponse({"ok": ok, "message": msg, "cart_count": len(Cart(request)), "pixel": add_event if ok else None})
    if ok:
        pixel.queue(request, "AddToCart", **add_event)
    (messages.success if ok else messages.error)(request, msg)
    if ok and request.POST.get("buy_now"):
        return redirect("orders:checkout")
    return redirect(_safe_next(request))


@require_POST
def cart_update(request):
    cart = Cart(request)
    for key in list(cart.data.keys()):
        field = f"qty_{key}"
        if field in request.POST:
            try:
                cart.set_quantity(key, int(request.POST[field]))
            except ValueError:
                pass
    messages.success(request, "Cart updated.")
    return redirect("orders:cart")


@require_POST
def cart_remove(request):
    Cart(request).remove(request.POST.get("key", ""))
    return redirect("orders:cart")


@require_POST
def cart_clear(request):
    Cart(request).clear()
    return redirect("orders:cart")


@require_POST
def apply_coupon(request):
    code = request.POST.get("coupon", "").strip()
    if request.POST.get("remove"):
        request.session.pop("coupon", None)
        messages.info(request, "Coupon removed.")
    elif code:
        totals = calculate_totals(Cart(request).subtotal(), code, user=request.user)
        if totals["coupon_error"]:
            messages.error(request, totals["coupon_error"])
        else:
            request.session["coupon"] = code.upper()
            messages.success(request, f"Coupon {code.upper()} applied. You saved Rs {totals['discount']:.0f}.")
    return redirect(request.POST.get("back") if request.POST.get("back") in ("/checkout/", "/cart/") else "orders:cart")


def checkout(request):
    if not request.user.is_authenticated:      # an account is needed to buy: the cart is kept and merges after login
        return redirect("/?auth=login&next=%2Fcheckout%2F&msg=checkout")
    expire_unpaid_orders()          # release stock held by abandoned online-payment orders
    cart = Cart(request)
    lines = [l for l in cart.lines() if not l["out_of_stock"]]
    if not lines:
        messages.info(request, "Your cart is empty. Add something you like first!")
        return redirect("catalog:list")

    initial = {}
    saved_addresses = []
    if request.user.is_authenticated:
        initial["email"] = request.user.email
        initial["full_name"] = request.user.get_full_name()
        saved_addresses = list(request.user.addresses.all())
        use = request.GET.get("address")
        addr = next((a for a in saved_addresses if str(a.id) == use), saved_addresses[0] if saved_addresses else None)
        if addr:
            initial.update(full_name=addr.full_name, phone=addr.phone, line1=addr.line1, line2=addr.line2,
                           city=addr.city, state=addr.state, pincode=addr.pincode)

    if request.method == "GET":
        pixel.page(request, "InitiateCheckout", content_ids=[l["product"].sku for l in lines], content_type="product",
                   num_items=sum(l["quantity"] for l in lines), value=float(cart.subtotal()), currency="INR")
    form = CheckoutForm(request.POST or None, initial=initial)
    payment_method = request.POST.get("payment_method") or form.fields["payment_method"].initial
    totals = calculate_totals(cart.subtotal(), request.session.get("coupon", ""), payment_method, user=request.user)

    if request.method == "POST" and form.is_valid():
        order = _place_order(request, form, lines, totals)
        if order is None:
            return redirect("orders:cart")
        if order.payment_method == "razorpay":
            return redirect("orders:pay", number=order.number)
        return redirect("orders:success", number=order.number)

    savings = sum((l["product"].savings * l["quantity"] for l in lines), Decimal("0"))
    return render(request, "orders/checkout.html", {
        "savings": savings, "form": form, "lines": lines, "totals": totals, "saved_addresses": saved_addresses,
        "payment_method": payment_method,
        "payment_options": [(val, label, PAYMENT_HELP.get(val, "")) for val, label in form.fields["payment_method"].choices],
    })


@transaction.atomic
def _place_order(request, form, lines, totals):
    # Lock the product rows so two customers cannot buy the last piece together.
    products = {p.id: p for p in Product.objects.select_for_update().filter(id__in=[l["product"].id for l in lines])}
    for l in lines:
        p = products[l["product"].id]
        available = p.size_limit(l["size"])
        if available < l["quantity"]:
            messages.error(request, f"Sorry, only {available} of '{p.name}' left in stock. Please update your cart.")
            return None

    cd = form.cleaned_data
    coupon_code = totals["coupon"].code if totals["coupon"] else ""
    payment_method = cd["payment_method"]
    totals = calculate_totals(sum(l["total"] for l in lines), coupon_code, payment_method,
                              user=request.user, email=cd["email"], phone=cd["phone"])
    if coupon_code and totals["coupon_error"]:        # e.g. this email/phone already used the coupon
        request.session.pop("coupon", None)
        messages.error(request, totals["coupon_error"] + " The coupon was removed - please review your order.")
        return None
    order = Order.objects.create(
        user=request.user if request.user.is_authenticated else None,
        full_name=cd["full_name"], email=cd["email"], phone=cd["phone"],
        line1=cd["line1"], line2=cd["line2"], city=cd["city"], state=cd["state"], pincode=cd["pincode"],
        notes=cd["notes"], payment_method=payment_method,
        is_gift=cd["is_gift"], gift_message=cd["gift_message"].strip() if cd["is_gift"] else "",
        gift_from=cd["gift_from"].strip() if cd["is_gift"] else "",
        subtotal=totals["subtotal"], discount=totals["discount"],
        shipping=totals["shipping"] + totals["cod_fee"], total=totals["total"], coupon_code=coupon_code,
    )
    for l in lines:
        p = products[l["product"].id]
        img = p.main_image
        OrderItem.objects.create(
            order=order, product=p, name=p.name, sku=p.sku, image_url=img.url if img else "",
            finish=l["finish"], size=l["size"], price=p.final_price, quantity=l["quantity"],
        )
        if l["size"] and p.size_stock:
            sizes = dict(p.size_stock)
            sizes[l["size"]] = max(int(sizes.get(l["size"], 0)) - l["quantity"], 0)
            Product.objects.filter(pk=p.pk).update(size_stock=sizes, stock=sum(int(v) for v in sizes.values()),
                                                   sold_count=F("sold_count") + l["quantity"])
            p.size_stock = sizes
        else:
            Product.objects.filter(pk=p.pk).update(stock=F("stock") - l["quantity"],
                                                   sold_count=F("sold_count") + l["quantity"])
        log_movement(p.pk, "online", l["size"] if p.size_stock else "", -l["quantity"], "online_order", f"Order {order.number}")
    if totals["coupon"]:
        Coupon.objects.filter(pk=totals["coupon"].pk).update(used_count=F("used_count") + 1)

    if request.user.is_authenticated and cd.get("save_address") and not request.user.addresses.filter(
            line1=cd["line1"], pincode=cd["pincode"]).exists():
        Address.objects.create(user=request.user, full_name=cd["full_name"], phone=cd["phone"], line1=cd["line1"],
                               line2=cd["line2"], city=cd["city"], state=cd["state"], pincode=cd["pincode"],
                               is_default=not request.user.addresses.exists())

    Cart(request).clear()
    request.session["last_order"] = order.number
    if payment_method != "razorpay":      # online orders get their email once the payment is confirmed
        transaction.on_commit(lambda: _send_confirmation(order))
    return order


def _send_confirmation(order):
    from content.mailer import money, send_brand_mail, site_url
    cfg = SiteSettings.load()
    items = [(i.name + (f" ({i.size})" if getattr(i, "size", "") else ""), i.quantity, money(i.line_total)) for i in order.items.all()]
    summary = [("Subtotal", money(order.subtotal), False)]
    if order.discount:
        summary.append((f"Discount{' (' + order.coupon_code + ')' if order.coupon_code else ''}", "- " + money(order.discount), False))
    summary.append(("Shipping", "Free" if not order.shipping else money(order.shipping), False))
    summary.append(("Total", money(order.total), True))
    paragraphs = [f"Hi {order.full_name},", f"Thank you for shopping with {cfg.store_name}! We have received your order and will pack it with care."]
    if order.is_gift:
        paragraphs.append("We will pack it as a gift" + (" with your message card." if order.gift_message else "."))
    send_brand_mail(order.email, f"Order {order.number} confirmed - {cfg.store_name}", "Thank you for your order!", paragraphs,
                    details=[("Order number", order.number), ("Payment", order.get_payment_method_display()),
                             ("Delivering to", "\n".join(order.address_lines))],
                    items=items, summary=summary,
                    button=("Track your order", f"{site_url()}/track-order/?number={order.number}"),
                    note="Please record an unboxing video when you open the parcel. Returns and refunds are accepted only for damaged "
                         "products reported within 24 hours of delivery.", preheader=f"Order {order.number} is confirmed")


def _can_access(request, order):
    return request.session.get("last_order") == order.number or (
        request.user.is_authenticated and order.user_id == request.user.id)


def order_success(request, number):
    order = get_object_or_404(Order, number=number)
    if not _can_access(request, order):
        return redirect("orders:track")
    if order.is_paid:
        sent = request.session.get("pixel_purchases", [])
        if order.number not in sent:
            items = list(order.items.all())
            pixel.page(request, "Purchase", event_id=order.number, value=float(order.total), currency="INR", content_type="product",
                       content_ids=[i.sku for i in items], num_items=sum(i.quantity for i in items),
                       contents=[{"id": i.sku, "quantity": i.quantity, "item_price": float(i.price)} for i in items])
            request.session["pixel_purchases"] = sent + [order.number]
    return render(request, "orders/order_success.html", {"order": order, "cfg": SiteSettings.load()})


def invoice(request, number):
    """Printable invoice (browser: Print -> Save as PDF). Only for paid orders the visitor may access."""
    order = get_object_or_404(Order, number=number)
    if not _can_access(request, order):
        return redirect("orders:track")
    cfg = SiteSettings.load()
    tax = None
    if cfg.gstin and cfg.gst_rate_percent:
        rate = Decimal(cfg.gst_rate_percent)
        taxable = (order.total / (1 + rate / 100)).quantize(Decimal("0.01"))
        tax = {"rate": cfg.gst_rate_percent, "taxable": taxable, "gst": order.total - taxable}
    return render(request, "orders/invoice.html", {"order": order, "cfg": cfg, "tax": tax})


def track_order(request):
    """Guests can look up an order with order number + phone number used at checkout."""
    order = None
    if request.method == "POST":
        number = request.POST.get("number", "").strip().upper()
        phone = "".join(ch for ch in request.POST.get("phone", "") if ch.isdigit())[-10:]
        cand = Order.objects.filter(number=number).first()
        if cand and "".join(ch for ch in cand.phone if ch.isdigit())[-10:] == phone and phone:
            order = cand
            request.session["last_order"] = cand.number      # lets the customer pay a pending order from here
        else:
            messages.error(request, "We could not find an order with those details.")
    return render(request, "orders/track.html", {"order": order, "prefill_number": request.GET.get("number", "")[:20]})


# --------------------------------------------------------------------------- Razorpay online payment
def pay(request, number):
    """Create (or reuse) the Razorpay order and open the payment window."""
    order = get_object_or_404(Order, number=number)
    if not _can_access(request, order):
        return redirect("orders:track")
    if order.is_paid:
        return redirect("orders:success", number=number)
    if order.payment_method != "razorpay" or order.status == "cancelled" or not rz.enabled():
        messages.error(request, "This order can no longer be paid online. Please contact us if you need help.")
        return redirect("orders:success", number=number)
    cfg = SiteSettings.load()
    try:
        if not order.razorpay_order_id:
            created = rz.create_order(order)
            order.razorpay_order_id = created["id"]
            order.save(update_fields=["razorpay_order_id", "updated_at"])
    except rz.RazorpayError as exc:
        return render(request, "orders/pay.html", {"order": order, "error": str(exc)})
    logo = request.build_absolute_uri(static("images/logo-sugana.png"))
    options = {
        "key": settings.RAZORPAY_KEY_ID, "amount": rz.to_paise(order.total), "currency": "INR",
        "name": cfg.store_name, "description": f"Order {order.number}", "image": logo,
        "order_id": order.razorpay_order_id,
        "prefill": {"name": order.full_name, "email": order.email, "contact": order.phone},
        "notes": {"order_number": order.number}, "theme": {"color": "#B3773E"},
    }
    return render(request, "orders/pay.html", {"order": order, "rz_options": options})


@require_POST
def pay_verify(request):
    """Browser callback after a successful payment: verify Razorpay's signature, then mark the order paid."""
    rz_order = request.POST.get("razorpay_order_id", "")
    rz_payment = request.POST.get("razorpay_payment_id", "")
    signature = request.POST.get("razorpay_signature", "")
    order = Order.objects.filter(razorpay_order_id=rz_order).first() if rz_order else None
    if not order or not rz.verify_payment_signature(rz_order, rz_payment, signature):
        return JsonResponse({"ok": False, "error": "We could not verify this payment. If money was deducted, your order "
                                                   "will be confirmed automatically - or please contact us."}, status=400)
    mark_paid(order.pk, rz_payment)
    request.session["last_order"] = order.number
    return JsonResponse({"ok": True, "redirect": reverse("orders:success", args=[order.number])})


@csrf_exempt
@require_POST
def razorpay_webhook(request):
    """Server-to-server confirmation, so an order is confirmed even if the customer closes the browser after paying."""
    if not rz.verify_webhook_signature(request.body, request.headers.get("X-Razorpay-Signature", "")):
        return HttpResponse(status=400)
    try:
        data = json.loads(request.body)
    except ValueError:
        return HttpResponse(status=400)
    if data.get("event") in ("payment.captured", "order.paid"):
        payload = data.get("payload", {})
        payment = (payload.get("payment") or {}).get("entity", {})
        rz_order = payment.get("order_id") or (payload.get("order") or {}).get("entity", {}).get("id")
        order = Order.objects.filter(razorpay_order_id=rz_order).first() if rz_order else None
        if order:
            mark_paid(order.pk, payment.get("id", ""))
    return HttpResponse("ok")
