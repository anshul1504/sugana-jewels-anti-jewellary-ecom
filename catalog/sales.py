"""Sales engine: finds the best active sale for a product (cached for 30 seconds)."""
import time
from decimal import ROUND_HALF_UP, Decimal

from django.db.models import Q
from django.utils import timezone

_CACHE = {"t": 0.0, "items": []}
TTL = 30


def invalidate():
    _CACHE["t"] = 0.0


def _load():
    from .models import Sale
    now = timezone.now()
    live = Sale.objects.filter(is_active=True, starts_at__lte=now).filter(Q(ends_at__isnull=True) | Q(ends_at__gte=now))
    return [(sale, sale.product_ids()) for sale in live.order_by("-priority", "id")]


def active_sales():
    """List of (Sale, set_of_product_ids) that are live right now."""
    if time.time() - _CACHE["t"] > TTL:
        _CACHE["items"] = _load()
        _CACHE["t"] = time.time()
    return _CACHE["items"]


def sale_product_ids():
    ids = set()
    for _, pids in active_sales():
        ids |= pids
    return ids


def price_after_sale(product):
    """Return (price, sale). The lowest price among all live sales wins; no sale -> (product.price, None)."""
    base = product.price
    best_price, best_sale = base, None
    now = timezone.now()
    for sale, ids in active_sales():
        if product.pk not in ids or (sale.ends_at and sale.ends_at < now):
            continue
        candidate = sale.apply(base)
        if candidate < best_price:
            best_price, best_sale = candidate, sale
    return best_price, best_sale


def round_rupee(value):
    return Decimal(value).quantize(Decimal("1"), rounding=ROUND_HALF_UP)
