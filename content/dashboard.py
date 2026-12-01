"""Numbers shown at the top of the admin home page (the shop owner's daily dashboard)."""
from datetime import timedelta

from django.contrib.auth.models import User
from django.db.models import Sum
from django.utils import timezone

from catalog.models import Product
from orders.models import DamageClaim, Order

from .models import SiteSettings


def dashboard_metrics():
    now = timezone.localtime()
    today = now.replace(hour=0, minute=0, second=0, microsecond=0)
    live = Order.objects.exclude(status="cancelled")

    def window(since):
        qs = live.filter(created_at__gte=since)
        return {"orders": qs.count(), "revenue": qs.filter(is_paid=True).aggregate(t=Sum("total"))["t"] or 0}

    t = SiteSettings.load().low_stock_threshold
    active = Product.objects.filter(is_active=True)
    return {
        "today": window(today),
        "week": window(today - timedelta(days=6)),
        "month": window(today - timedelta(days=29)),
        "to_ship": Order.objects.filter(status__in=("confirmed", "packed")).count(),
        "shipped": Order.objects.filter(status="shipped").count(),
        "awaiting_payment": Order.objects.filter(is_paid=False).exclude(status__in=("cancelled", "returned")).count(),
        "open_claims": DamageClaim.objects.filter(status="open").count(),
        "new_customers": User.objects.filter(is_staff=False, date_joined__gte=today - timedelta(days=6)).count(),
        "threshold": t,
        "low_online": active.filter(stock__gt=0, stock__lte=t).order_by("stock")[:8],
        "out_online": active.filter(stock=0).count(),
        "low_offline": active.filter(offline_stock__gt=0, offline_stock__lte=t).order_by("offline_stock")[:8],
        "empty_offline": active.filter(offline_stock=0).count(),
        "online_pieces": active.aggregate(t=Sum("stock"))["t"] or 0,
        "offline_pieces": active.aggregate(t=Sum("offline_stock"))["t"] or 0,
        "top_products": Product.objects.filter(sold_count__gt=0).order_by("-sold_count")[:5],
        "recent_orders": Order.objects.order_by("-created_at")[:6],
    }
