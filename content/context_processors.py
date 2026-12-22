import os

from django.conf import settings

from catalog.models import Category, Collection

from orders.cart import Cart

from . import pixel
from .models import BlogPost, SiteSettings


def _asset_version():
    """Changes whenever our css/js files change, so browsers never show a stale design."""
    newest = 0
    for rel in ("css/store.css", "css/custom.css", "js/store.js"):
        try:
            newest = max(newest, int(os.path.getmtime(os.path.join(settings.BASE_DIR, "static", rel))))
        except OSError:
            pass
    return newest


def site(request):
    wishlist_count = 0
    wishlist_ids = set()
    if request.user.is_authenticated:
        wishlist_ids = set(request.user.wishlist.values_list("product_id", flat=True))
        wishlist_count = len(wishlist_ids)
    return {
        "site": SiteSettings.load(),
        "pixel_events_json": pixel.render_events(request),
        "asset_v": _asset_version(),
        "has_sale": bool(__import__("catalog.sales", fromlist=["active_sales"]).active_sales()),
        "nav_categories": Category.objects.filter(is_active=True, products__is_active=True).distinct(),
        "has_blog": BlogPost.objects.filter(is_published=True).exists(),
        "nav_collections": Collection.objects.filter(is_active=True),
        "cart_count": len(Cart(request)),
        "wishlist_count": wishlist_count,
        "wishlist_ids": wishlist_ids,
    }
