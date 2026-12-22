from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.contrib.sitemaps.views import sitemap
from django.http import HttpResponse
from django.urls import include, path

from content.sitemaps import BlogSitemap, CategorySitemap, CollectionSitemap, ProductSitemap, StaticSitemap

from catalog import feeds as catalog_feeds
from catalog import views as catalog_views

SITEMAPS = {"static": StaticSitemap, "products": ProductSitemap, "categories": CategorySitemap, "blog": BlogSitemap, "collections": CollectionSitemap}


def robots(request):
    base = f"{request.scheme}://{request.get_host()}"
    lines = ["User-agent: *", "Disallow: /admin/", "Disallow: /account/", "Disallow: /cart/", "Disallow: /checkout/",
             "Disallow: /pay/", "Disallow: /order/", "Disallow: /track-order/", "Disallow: /razorpay/", "Disallow: /home/more/",
             "Disallow: /*?q=", "Disallow: /*?sort=", "Disallow: /*?min_price=", "Disallow: /*?max_price=",
             "Disallow: /*?cat=", "Disallow: /*&page=", "", f"Sitemap: {base}/sitemap.xml"]
    return HttpResponse(chr(10).join(lines) + chr(10), content_type="text/plain")


def manifest(request):
    from django.http import JsonResponse
    from django.templatetags.static import static

    from content.models import SiteSettings
    cfg = SiteSettings.load()
    return JsonResponse({
        "name": cfg.store_name, "short_name": cfg.store_name[:12], "start_url": "/", "display": "standalone",
        "background_color": "#FDF8F3", "theme_color": "#B3773E", "description": cfg.tagline,
        "icons": [{"src": static("images/logo-sugana.png"), "sizes": "512x512", "type": "image/png"}]},
        content_type="application/manifest+json")


urlpatterns = [
    path("sitemap.xml", sitemap, {"sitemaps": SITEMAPS}, name="sitemap"),
    path("robots.txt", robots),
    path("feeds/meta-catalog.xml", catalog_feeds.meta_catalog, name="meta_catalog"),
    path("manifest.webmanifest", manifest, name="manifest"),
    path("admin/", admin.site.urls),
    path("", catalog_views.home, name="home"),
    path("", include("catalog.urls")),
    path("", include("orders.urls")),
    path("account/", include("accounts.urls")),
    path("", include("content.urls")),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif settings.SERVE_MEDIA:
    from django.urls import re_path
    from django.views.static import serve
    urlpatterns += [re_path(r"^media/(?P<path>.*)$", serve, {"document_root": settings.MEDIA_ROOT})]

admin.site.site_header = "Jewellery Store Admin"
admin.site.site_title = "Store Admin"
admin.site.index_title = "Manage your store"
