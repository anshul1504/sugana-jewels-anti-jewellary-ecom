"""Product catalogue feed for Meta (Facebook / Instagram) Commerce Manager, Dynamic Product Ads and Shops."""
from xml.sax.saxutils import escape

from django.conf import settings
from django.http import HttpResponse

from content.models import SiteSettings

from .models import Product


def _abs(path):
    return path if path.startswith("http") else settings.SITE_URL.rstrip("/") + path


def meta_catalog(request):
    cfg = SiteSettings.load()
    products = Product.objects.filter(is_active=True, category__is_active=True).select_related("category").prefetch_related("images")
    items = []
    for p in products:
        images = [i for i in p.images.all()]
        if not images:
            continue
        mrp = p.display_mrp if p.discount_percent else p.price
        desc = (p.short_description + " " + p.description).strip()[:4900] or p.name
        extra = "".join(f"<g:additional_image_link>{escape(_abs(i.image.url))}</g:additional_image_link>" for i in images[1:10])
        sale = f"<g:sale_price>{p.final_price:.2f} INR</g:sale_price>" if p.final_price < mrp else ""
        items.append(
            "<item>"
            f"<g:id>{escape(p.sku)}</g:id><g:title>{escape(p.name[:150])}</g:title><g:description>{escape(desc)}</g:description>"
            f"<g:link>{escape(_abs(p.get_absolute_url()))}</g:link><g:image_link>{escape(_abs(images[0].image.url))}</g:image_link>{extra}"
            f"<g:availability>{'in stock' if p.in_stock else 'out of stock'}</g:availability><g:condition>new</g:condition>"
            f"<g:price>{mrp:.2f} INR</g:price>{sale}<g:brand>{escape(cfg.store_name)}</g:brand>"
            f"<g:product_type>{escape(p.category.name)}</g:product_type><g:google_product_category>Apparel &amp; Accessories &gt; Jewelry</g:google_product_category>"
            "</item>")
    xml = ('<?xml version="1.0" encoding="UTF-8"?><rss version="2.0" xmlns:g="http://base.google.com/ns/1.0"><channel>'
           f"<title>{escape(cfg.store_name)}</title><link>{escape(_abs('/'))}</link><description>{escape(cfg.tagline)}</description>"
           + "".join(items) + "</channel></rss>")
    return HttpResponse(xml, content_type="application/xml; charset=utf-8")
