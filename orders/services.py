"""Order business rules shared by views, webhook, admin and management commands."""
from datetime import timedelta

from django.db import transaction
from django.db.models import F
from django.db.models.functions import Greatest
from django.utils import timezone

from catalog.models import Product
from catalog.stock import log_movement

from .models import Order


def _line_key(item):
    return item.size or ""


def reserve_stock(order):
    """Take stock for every item again (used when a payment arrives for an auto-cancelled order). Returns bool."""
    items = list(order.items.select_related("product"))
    products = {p.pk: p for p in Product.objects.select_for_update().filter(pk__in=[i.product_id for i in items if i.product_id])}
    for i in items:
        p = products.get(i.product_id)
        if p is None or p.size_limit(i.size) < i.quantity:
            return False
    for i in items:
        p = products[i.product_id]
        if i.size and p.size_stock:
            sizes = dict(p.size_stock)
            sizes[i.size] = max(int(sizes.get(i.size, 0)) - i.quantity, 0)
            Product.objects.filter(pk=p.pk).update(size_stock=sizes, stock=sum(int(v) for v in sizes.values()),
                                                   sold_count=F("sold_count") + i.quantity)
            p.size_stock = sizes
        else:
            Product.objects.filter(pk=p.pk).update(stock=F("stock") - i.quantity, sold_count=F("sold_count") + i.quantity)
        log_movement(p.pk, "online", i.size if p.size_stock else "", -i.quantity, "online_order", f"Order {order.number} (re-reserved)")
    return True


def restock_order(order):
    """Put the pieces of a cancelled order back on the shelf (size-wise too)."""
    for item in order.items.all():
        if not item.product_id:
            continue
        prod = Product.objects.filter(pk=item.product_id).first()
        if not prod:
            continue
        if item.size and prod.size_stock and item.size in prod.size_stock:
            sizes = dict(prod.size_stock)
            sizes[item.size] = int(sizes[item.size]) + item.quantity
            Product.objects.filter(pk=prod.pk).update(size_stock=sizes, stock=sum(int(v) for v in sizes.values()),
                                                      sold_count=Greatest(F("sold_count") - item.quantity, 0))
        else:
            Product.objects.filter(pk=prod.pk).update(stock=F("stock") + item.quantity,
                                                      sold_count=Greatest(F("sold_count") - item.quantity, 0))
        log_movement(prod.pk, "online", item.size if prod.size_stock else "", item.quantity, "order_cancelled",
                     f"Order {order.number}")


def _note(order, text):
    stamp = timezone.now().strftime("%d %b %Y %H:%M")
    order.admin_note = (order.admin_note + "\n" if order.admin_note else "") + f"[{stamp}] {text}"


def mark_paid(order_pk, payment_id=""):
    """Idempotent: safe to call from the browser callback AND the webhook. Returns (order, newly_paid)."""
    with transaction.atomic():
        order = Order.objects.select_for_update().get(pk=order_pk)
        if order.is_paid:
            return order, False
        order.is_paid = True
        order.paid_at = timezone.now()
        if payment_id:
            order.payment_reference = payment_id
        if order.status == "cancelled":
            # payment arrived after we released the stock (customer paid late) - try to take the stock back
            if reserve_stock(order):
                order.status = "confirmed"
                _note(order, "Payment received after auto-cancel; stock re-reserved and order confirmed.")
            else:
                _note(order, "PAYMENT RECEIVED AFTER CANCELLATION and stock is gone - REFUND THIS ORDER.")
        elif order.status == "pending":
            order.status = "confirmed"
        order.save()
    return order, True


def expire_unpaid_orders(minutes=45):
    """Cancel online-payment orders that were never paid and give the stock back. Returns how many."""
    cutoff = timezone.now() - timedelta(minutes=minutes)
    stale = Order.objects.filter(payment_method="razorpay", is_paid=False, status="pending", created_at__lt=cutoff)
    count = 0
    for order in stale:
        with transaction.atomic():
            order = Order.objects.select_for_update().get(pk=order.pk)
            if order.is_paid or order.status != "pending":
                continue
            restock_order(order)
            order.status = "cancelled"
            _note(order, f"Auto-cancelled: online payment not completed within {minutes} minutes.")
            order.save()
            count += 1
    return count


def refund_order(order, amount=None, note=""):
    """Refund a paid Razorpay order (fully, or `amount` rupees). Returns (ok, message)."""
    from . import razorpay_client as rz
    if order.refund_id:
        return True, f"already refunded ({order.refund_id})"
    if order.payment_method != "razorpay" or not order.is_paid or not order.payment_reference:
        return False, "not a paid Razorpay order - refund it manually from your bank / UPI"
    try:
        result = rz.refund(order.payment_reference, amount=amount, note=note or f"Refund for order {order.number}")
    except rz.RazorpayError as exc:
        return False, str(exc)
    order.refund_id = result.get("id", "")
    order.admin_note = (order.admin_note + "\n" if order.admin_note else "") + f"Refunded via Razorpay ({order.refund_id})" + (f" Rs {amount}" if amount else "") + "."
    order.save(update_fields=["refund_id", "admin_note", "updated_at"])
    return True, order.refund_id
