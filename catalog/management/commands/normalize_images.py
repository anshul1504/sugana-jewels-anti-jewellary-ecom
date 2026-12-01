"""Re-frame every product photo to the same 4:5 canvas and mark the worn-on-model shots.

Usage: python manage.py normalize_images
Safe to run again; it skips images that are already 1000x1250.
"""
import os

from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from PIL import Image

from catalog.imaging import CANVAS, normalise
from catalog.models import Category, Collection, Product, ProductImage


class Command(BaseCommand):
    help = "Normalise product photos to one frame and pick consistent category / collection images"

    def handle(self, *args, **opts):
        done = 0
        for pi in ProductImage.objects.select_related("product").iterator():
            try:
                path = pi.image.path
                with Image.open(path) as im:
                    already = im.size == CANVAS
                content, life = normalise(path)
            except Exception as exc:  # unreadable file: leave as is
                self.stderr.write(f"skip {pi.pk}: {exc}")
                continue
            changed = False
            if not already:
                old = pi.image.name
                pi.image.save(f"{pi.product.slug}-{pi.position + 1}.jpg", content, save=False)
                if old and old != pi.image.name and os.path.exists(os.path.join(os.path.dirname(path), os.path.basename(old))):
                    try:
                        os.remove(path)
                    except OSError:
                        pass
                changed = True
            if pi.is_lifestyle != life:
                pi.is_lifestyle = life
                changed = True
            if changed:
                pi.save()
                done += 1
        self.stdout.write(f"Normalised/updated {done} photos.")
        self.pick_showcase_images()

    def pick_showcase_images(self):
        """Category tiles and collection cards use a worn-on-model photo, so they all look alike."""
        for cat in Category.objects.all():
            pick = None
            for p in cat.products.filter(is_active=True).order_by("id"):
                if p.lifestyle_image is not None and p.images.filter(is_lifestyle=True).exists():
                    pick = p
                    break
            pick = pick or cat.products.order_by("id").first()
            if pick and pick.lifestyle_image:
                img = pick.lifestyle_image
                cat.image.save(f"{cat.slug}.jpg", ContentFile(img.read()), save=True)
        used = set()
        for col in Collection.objects.order_by("position", "id"):
            # a different kind of jewellery for each collection card
            pick = None
            for p in col.products.filter(images__is_lifestyle=True).order_by("id").distinct():
                if p.category_id not in used:
                    pick = p
                    used.add(p.category_id)
                    break
            pick = pick or col.products.first()
            if pick and pick.lifestyle_image:
                col.image.save(f"{col.slug}.jpg", ContentFile(pick.lifestyle_image.read()), save=True)
        self.stdout.write("Category and collection images updated.")
