from django.conf import settings
from django.contrib import messages
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver

from .cart import MAX_QTY_PER_LINE
from .models import SavedCart


@receiver(user_logged_in)
def merge_guest_cart(sender, request, user, **kwargs):
    """Items added before logging in are merged into the cart saved on the account (quantities add up)."""
    if request is None or not hasattr(request, "session"):
        return
    guest = request.session.pop(settings.CART_SESSION_ID, None) or {}
    saved, _ = SavedCart.objects.get_or_create(user=user)
    merged = dict(saved.data or {})
    for key, qty in guest.items():
        merged[key] = min(int(merged.get(key, 0)) + int(qty), MAX_QTY_PER_LINE)
    if merged != (saved.data or {}):
        saved.data = merged
        saved.save(update_fields=["data", "updated_at"])
    if hasattr(request, "_cart_data"):
        del request._cart_data          # reload from the account cart on the next Cart(request)
    if guest:
        messages.success(request, "Welcome back! The items in your bag have been added to your saved cart.")
    elif merged:
        messages.info(request, "Welcome back! Your saved cart is waiting for you.")


from content.mailer import money, send_brand_mail, shop_inbox, site_url
from django.db.models.signals import post_save, pre_save

from content.models import SiteSettings

from .models import Order

_STATUS_MAIL = {
    "confirmed": ("is confirmed", "We have received your payment and confirmed your order. We will pack it with care."),
    "packed": ("is packed", "Your order is carefully packed and will be dispatched shortly."),
    "shipped": ("has been dispatched", "Your order is on its way!"),
    "delivered": ("was delivered", "Your order has been delivered. We hope you love it! "
                                    "Please keep in mind: returns are accepted only for damaged products reported with an "
                                    "unboxing video within 24 hours of delivery."),
    "cancelled": ("was cancelled", "Your order has been cancelled. If this was not expected, please contact us."),
}


@receiver(pre_save, sender=Order)
def _remember_status(sender, instance, **kwargs):
    instance._old_status = Order.objects.filter(pk=instance.pk).values_list("status", flat=True).first() if instance.pk else None


@receiver(post_save, sender=Order)
def _notify(sender, instance, created, **kwargs):
    cfg = SiteSettings.load()
    if created:
        inbox = shop_inbox()
        if inbox:                                                   # alert the shop about the new order
            details = [("Order", instance.number), ("Customer", f"{instance.full_name}\n{instance.phone}"),
                       ("Total", f"{money(instance.total)} ({instance.get_payment_method_display()})"),
                       ("Ship to", "\n".join(instance.address_lines))]
            if instance.is_gift:
                details.append(("GIFT ORDER", f"Pack as a gift, no price slip.\nFrom: {instance.gift_from or '-'}\nMessage: {instance.gift_message or '-'}"))
            send_brand_mail(inbox, f"New order {instance.number} - {money(instance.total)}", "New order received",
                            ["A new order was just placed on the website."], details=details,
                            button=("Open in admin", f"{site_url()}/admin/orders/order/{instance.pk}/change/"), audience="shop",
                            reply_to=[instance.email])
        return
    old = getattr(instance, "_old_status", None)
    if old and old != instance.status and instance.status in _STATUS_MAIL:
        title, text = _STATUS_MAIL[instance.status]
        details = [("Order", instance.number), ("Total", money(instance.total))]
        if instance.status == "shipped" and instance.tracking_number:
            details += [("Courier", instance.courier or "-"), ("Tracking number", instance.tracking_number)]
        send_brand_mail(instance.email, f"Your order {instance.number} {title} - {cfg.store_name}",
                        f"Your order {title}", [f"Hi {instance.full_name},", text], details=details,
                        button=("Track your order", f"{site_url()}/track-order/?number={instance.number}"),
                        note=f"Questions? Call us on {cfg.phone} or just reply to this email.",
                        preheader=f"Order {instance.number} {title}")


from .models import DamageClaim


@receiver(pre_save, sender=DamageClaim)
def _remember_claim_status(sender, instance, **kwargs):
    instance._old_status = DamageClaim.objects.filter(pk=instance.pk).values_list("status", flat=True).first() if instance.pk else None


def _claim_text(c):
    if c.status == "approved":
        if c.resolution == "replacement":
            return "Your damage claim has been approved. We will send you a replacement piece and share the tracking details soon."
        if c.resolution == "refund":
            return "Your damage claim has been approved. Your refund will be processed to your original payment method."
        return "Your damage claim has been approved. We will arrange the refund / replacement and update you shortly."
    if c.status == "rejected":
        return "We reviewed your damage claim and could not approve it."
    if c.status == "refunded":
        amt = f" of Rs {c.refund_amount:.0f}" if c.refund_amount else ""
        return (f"Your refund{amt} for the damaged product has been processed to your original payment method. "
                "It usually reaches your account in 5-7 working days.")
    if c.status == "replacement_shipped":
        track = f"\nCourier: {c.replacement_courier or '-'}\nTracking number: {c.replacement_tracking or '-'}"
        return "Good news - your replacement has been shipped." + track
    return ""


@receiver(post_save, sender=DamageClaim)
def _notify_claim(sender, instance, created, **kwargs):
    cfg = SiteSettings.load()
    order = instance.order
    if created:
        inbox = shop_inbox()
        if inbox:
            send_brand_mail(inbox, f"Damage claim for order {order.number}", "New damage claim",
                            [f"{order.full_name} reported damage on order {order.number}."],
                            details=[("Customer", f"{order.full_name}\n{order.phone}"), ("Item(s)", instance.items),
                                     ("What is wrong", instance.description)],
                            button=("Review the claim", f"{site_url()}/admin/orders/damageclaim/{instance.pk}/change/"),
                            audience="shop", reply_to=[order.email])
        send_brand_mail(order.email, f"We received your damage claim - order {order.number}", "We have your claim",
                        [f"Hi {order.full_name},", f"We have received your damage claim for order {order.number}. "
                         "Our team will review your video / photo and email you the result shortly."],
                        details=[("Order", order.number), ("Item(s)", instance.items)],
                        button=("View your claim", f"{site_url()}/account/claims/{instance.pk}/"))
        return
    old = getattr(instance, "_old_status", None)
    if old and old != instance.status and _claim_text(instance):
        paragraphs = [f"Hi {order.full_name},", _claim_text(instance)]
        if instance.admin_response:
            paragraphs.append(f"Note from us: {instance.admin_response}")
        send_brand_mail(order.email, f"Update on your damage claim - order {order.number}", "Update on your damage claim",
                        paragraphs, details=[("Order", order.number), ("Claim", f"#{instance.pk}")],
                        button=("View your claim", f"{site_url()}/account/claims/{instance.pk}/"))
