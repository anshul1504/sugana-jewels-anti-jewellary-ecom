"""Stock for two sales channels: the website ("online") and the physical store ("offline").

Website orders only ever touch online stock. Offline stock is managed by the shop (admin), and every change -
website order, offline sale, restock, damage, transfer - is written to the StockMovement ledger.
"""
from django.db import transaction

from .models import Product, StockMovement

CHANNELS = ("online", "offline")
# reasons where the sign is implied; the user only types a positive number of pieces
SIGN = {"opening": 1, "restock": 1, "return": 1, "offline_sale": -1, "damage": -1}


def _fields(channel):
    return ("stock", "size_stock") if channel == "online" else ("offline_stock", "offline_size_stock")


def balance(product, channel, size=""):
    total_f, size_f = _fields(channel)
    sizes = getattr(product, size_f) or {}
    if size and sizes:
        return int(sizes.get(size, 0))
    return int(getattr(product, total_f))


def validate_change(product, channel, size, change):
    """Return an error message, or None when the change is allowed."""
    if channel not in CHANNELS:
        return "Choose online or offline."
    sized = bool(product.size_stock)
    if sized and not size:
        return f"This product is sold in sizes ({', '.join(product.size_stock)}). Please choose a size."
    if sized and size not in product.size_stock:
        return f"Unknown size '{size}'. Valid sizes: {', '.join(product.size_stock)}."
    if not sized and size:
        return "This product has no separate sizes - leave the size empty."
    if balance(product, channel, size if sized else "") + change < 0:
        return f"Not enough {channel} stock ({balance(product, channel, size if sized else '')} available)."
    return None


@transaction.atomic
def adjust_stock(product_id, channel, change, size="", reason="correction", note="", user=None, log=True):
    product = Product.objects.select_for_update().get(pk=product_id)
    error = validate_change(product, channel, size, change)
    if error:
        raise ValueError(error)
    total_f, size_f = _fields(channel)
    if product.size_stock:
        sizes = dict(getattr(product, size_f) or {})
        sizes[size] = int(sizes.get(size, 0)) + change
        setattr(product, size_f, sizes)
        setattr(product, total_f, sum(int(v) for v in sizes.values()))
        new_balance = sizes[size]
        if channel == "online":
            # the website mirrors the sizes it can sell; keep the size list in sync
            product.size_stock = sizes
    else:
        new_balance = int(getattr(product, total_f)) + change
        setattr(product, total_f, new_balance)
    product.save(update_fields=[total_f, size_f, "updated_at"])
    if log:
        StockMovement.objects.create(product=product, channel=channel, size=size or "", change=change,
                                     balance_after=new_balance, reason=reason, note=(note or "")[:200], user=user)
    return new_balance


@transaction.atomic
def transfer_stock(product_id, qty, to_channel, size="", note="", user=None):
    """Move pieces between the shop shelf and the website."""
    qty = abs(int(qty))
    src = "offline" if to_channel == "online" else "online"
    adjust_stock(product_id, src, -qty, size, "transfer_out", note or f"Moved to {to_channel}", user)
    adjust_stock(product_id, to_channel, qty, size, "transfer_in", note or f"Moved from {src}", user)


def log_movement(product_id, channel, size, change, reason, note=""):
    """Record a change that the caller has already applied (website orders, cancellations)."""
    product = Product.objects.filter(pk=product_id).first()
    if product:
        StockMovement.objects.create(product=product, channel=channel, size=size or "", change=change,
                                     balance_after=balance(product, channel, size), reason=reason, note=note[:200])
