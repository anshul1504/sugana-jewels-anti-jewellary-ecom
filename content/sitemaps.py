from django.contrib.sitemaps import Sitemap
from django.urls import reverse

from catalog.models import Category, Product

from .models import BlogPost


class StaticSitemap(Sitemap):
    priority = 0.6
    changefreq = "monthly"

    def items(self):
        return ["home", "catalog:list", "content:about", "content:contact", "content:faqs", "content:how_to_order",
                "content:care", "content:anti_tarnish", "content:size_guide", "content:gift_guide", "content:offers", "content:blog", "content:delivery", "content:returns", "content:privacy", "content:terms"]

    def location(self, name):
        return reverse(name)


class ProductSitemap(Sitemap):
    priority = 0.8
    changefreq = "weekly"

    def items(self):
        return Product.objects.filter(is_active=True)

    def lastmod(self, obj):
        return obj.updated_at


class CategorySitemap(Sitemap):
    priority = 0.7
    changefreq = "weekly"

    def items(self):
        return Category.objects.filter(is_active=True)

    def location(self, obj):
        return reverse("catalog:category", args=[obj.slug])


class BlogSitemap(Sitemap):
    priority = 0.6
    changefreq = "monthly"

    def items(self):
        return BlogPost.objects.filter(is_published=True)

    def lastmod(self, obj):
        return obj.published_at


class CollectionSitemap(Sitemap):
    priority = 0.6
    changefreq = "weekly"

    def items(self):
        from catalog.models import Collection
        return Collection.objects.filter(is_active=True)

    def location(self, obj):
        return reverse("catalog:collection", args=[obj.slug])
