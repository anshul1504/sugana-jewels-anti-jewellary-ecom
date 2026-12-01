from datetime import timedelta
from pathlib import Path

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from django.utils import timezone

from catalog.models import Product

from content.blog_seed import POSTS
from content.models import BlogPost


class Command(BaseCommand):
    help = "Create (or refresh) the starter blog articles with cover photos taken from the shop products."

    def handle(self, *args, **opts):
        now = timezone.now()
        for i, d in enumerate(POSTS):
            post, created = BlogPost.objects.get_or_create(title=d["title"], defaults={"body": d["body"]})
            post.body, post.excerpt, post.category = d["body"], d["excerpt"], d["category"]
            post.meta_description, post.author = d["meta_description"], "Sugana Jewels"
            prods = list(Product.objects.filter(is_active=True, category__slug=d["image_category"],
                                                images__is_lifestyle=True).distinct().order_by("id"))
            if prods:
                prod = prods[(i * 5 + 2) % len(prods)]
                img = prod.images.filter(is_lifestyle=True).first()
                if img and Path(img.image.path).exists():
                    post.image.save(f"post-{i}.jpg", ContentFile(Path(img.image.path).read_bytes()), save=False)
            post.save()
            BlogPost.objects.filter(pk=post.pk).update(published_at=now - timedelta(days=3 * i + 1))
            self.stdout.write(("created " if created else "updated ") + post.title.encode("ascii", "replace").decode())
