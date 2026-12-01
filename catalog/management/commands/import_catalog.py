"""Import the client's real catalogue from the downloaded Google Drive folders.

Expected layout (what Drive gives you):
    catalog_import/
        Earrings/   549 x 6 ( ERA 3 )/ Scanned_...-01.jpg, -02.jpg, -03.jpg
        NeckChain/  999 x 6 ( NA 30 )/ ...
        Rings/      675 x 6 ( RA 16 ) Adjustable/ ...
        Bracelet/   Kada Bracelet ( 36 pieces )/ 549 x 6 ( KB 1 )/ ...
                    Chain Bracelet ( 21 pieces )/ ...

Every folder named "PRICE x QTY ( CODE )" becomes one product:
    PRICE -> selling price, QTY -> stock, CODE -> SKU, photos -> gallery (sorted by file name).

Usage:  python manage.py import_catalog [--source catalog_import] [--replace-demo]
Safe to re-run: products whose SKU already exists are skipped.
"""
import io
import re
from decimal import Decimal
from pathlib import Path

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.management.base import BaseCommand
from PIL import Image, ImageOps

from catalog.imaging import normalise
from catalog.models import Category, Collection, Product, ProductImage

SIZE_RE = re.compile(r"([\d][\d\s,]*)\(\s*([\d\s\-]+)\)")
FOLDER_RE = re.compile(r"(\d{3,5})\s*\S{1,3}\s*(\d{1,3})(.*?)\(\s*([A-Za-z]+)\s*(\d+)\s*\)\s*(.*)$")


def sizes_from_words(text):
    """'baby size', 'standard size', 'free size / free hand', '2.4 size' -> list of size labels."""
    t = re.sub(r"[^\w\s.]", " ", text.lower())
    out = []
    if "baby" in t:
        out.append("Baby size")
    if "standard" in t:
        out.append("Standard size")
    if "free" in t:
        out.append("Free size")
    m = re.search(r"(\d\.\d)\s*size", t)
    if m:
        out.append(f"{m[1]} size")
    return out

CATEGORIES = {
    "Earrings": ("Earrings", "Earrings", 1),
    "NeckChain": ("Neck Chains", "Neck Chain", 0),
    "Rings": ("Rings", "Ring", 2),
    "Bracelet": ("Bracelets", "Bracelet", 3),
}
INTRO = {
    "Earrings": "Elegant Anti-Tarnish & Demi-Fine earrings, designed to add a touch of sparkle to every look.",
    "Neck Chains": "A graceful Anti-Tarnish & Demi-Fine neck chain that pairs beautifully with everyday and occasion wear.",
    "Rings": "A stylish Anti-Tarnish & Demi-Fine ring with beautiful finishing, made to be worn and loved.",
    "Bracelets": "A refined Anti-Tarnish & Demi-Fine bracelet that complements every style and occasion.",
}


def optimise(path):
    return normalise(path)      # (jpeg ContentFile in the shared 4:5 frame, is_lifestyle)


class Command(BaseCommand):
    help = "Import real products from catalog_import/ (Drive download)"

    def add_arguments(self, parser):
        parser.add_argument("--source", default=str(Path(settings.BASE_DIR) / "catalog_import"))
        parser.add_argument("--refresh-images", action="store_true",
                            help="Re-create the photos of existing products from the folders (after changing the photo framing)")
        parser.add_argument("--replace-demo", action="store_true",
                            help="Delete existing demo products, categories and collections first")

    def handle(self, *args, **opts):
        root = Path(opts["source"])
        if not root.exists():
            self.stderr.write(f"Folder not found: {root}")
            return
        if opts["replace_demo"]:
            Product.objects.filter(sku__startswith="SJ-").delete()
            Collection.objects.all().delete()
            self.stdout.write("Removed demo products and collections.")

        created = skipped = bad = 0
        for key, (cat_name, noun, position) in CATEGORIES.items():
            base = root / key
            if not base.exists():
                continue
            cat, _ = Category.objects.get_or_create(name=cat_name, defaults={"position": position})
            # product folders may sit directly in the category folder or one level deeper (bracelet types)
            product_dirs = []
            for d in sorted(base.iterdir()):
                if not d.is_dir():
                    continue
                if FOLDER_RE.search(d.name):
                    product_dirs.append((d, noun))
                else:
                    sub_noun = re.sub(r"\(.*?\)", "", d.name).strip() or noun
                    for dd in sorted(d.iterdir()):
                        if dd.is_dir() and FOLDER_RE.search(dd.name):
                            product_dirs.append((dd, sub_noun))
            for d, product_noun in product_dirs:
                m = FOLDER_RE.search(d.name)
                price, qty, words, prefix, num, rest = int(m[1]), int(m[2]), m[3], m[4].upper(), m[5], m[6].strip()
                word_sizes = sizes_from_words(words)
                sku = f"{prefix}-{num}"
                existing = Product.objects.filter(sku=sku).first()
                if existing and not opts["refresh_images"]:
                    skipped += 1
                    continue
                images = sorted(p for p in d.rglob("*") if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"))
                size_stock = {}
                for sub in d.rglob("*"):
                    if sub.is_dir():
                        sm = SIZE_RE.search(sub.name)
                        if sm:
                            sizes = re.findall(r"\d+", sm[1])
                            counts = re.findall(r"\d+", sm[2])
                            if len(sizes) == len(counts):
                                for sz, ct in zip(sizes, counts):
                                    size_stock[sz] = size_stock.get(sz, 0) + int(ct)
                if not images:
                    bad += 1
                    self.stderr.write(f"No images in {d}")
                    continue
                if not size_stock and len(word_sizes) > 1:      # e.g. "x 12 baby size and free size" -> split evenly
                    size_stock = {sz: qty // len(word_sizes) for sz in word_sizes}
                if existing:
                    for old in list(existing.images.all()):
                        old.image.delete(save=False)
                        old.delete()
                    for pos, img in enumerate(images):
                        content, life = optimise(img)
                        pi = ProductImage(product=existing, position=pos, is_lifestyle=life)
                        pi.image.save(f"{existing.slug}-{pos + 1}.jpg", content, save=True)
                    created += 1
                    continue
                product = Product(
                    name=f"{product_noun} {prefix} {num}", sku=sku, category=cat,
                    price=Decimal(price), stock=sum(size_stock.values()) if size_stock else qty,
                    material="antitarnish", plating="Anti-Tarnish Finish", size_stock=size_stock,
                    size_options=(", ".join(size_stock) if size_stock else ", ".join(word_sizes) if word_sizes else
                                  ("Adjustable" if "adjustable" in rest.lower() else "")),
                    short_description=INTRO[cat_name],
                    description=(INTRO[cat_name] + "\n\nDesigned to maintain its shine and elegance for a long time "
                                 "with proper care. Product colours may slightly vary due to lighting and screen settings."),
                )
                product.save()
                for pos, img in enumerate(images):
                    content, life = optimise(img)
                    pi = ProductImage(product=product, position=pos, is_lifestyle=life)
                    pi.image.save(f"{product.slug}-{pos + 1}.jpg", content, save=True)
                created += 1
                if created % 25 == 0:
                    self.stdout.write(f"  ...{created} products imported")

        self.finish(created, skipped, bad)

    def finish(self, created, skipped, bad):
        # Home page + merchandising, derived from the real products
        for cat in Category.objects.all():
            prods = list(cat.products.order_by("id"))
            if not prods:
                continue
            if not cat.image:
                pick = next((p for p in prods if p.images.filter(is_lifestyle=True).exists()), prods[0])
                cat.image.save(f"{cat.slug}.jpg", ContentFile(pick.lifestyle_image.read()), save=True)
            if not cat.products.filter(is_featured=True).exists():
                step = max(len(prods) // 4, 1)
                for p in prods[::step][:4]:
                    Product.objects.filter(pk=p.pk).update(is_featured=True)
                for p in prods[1::step][:4]:
                    Product.objects.filter(pk=p.pk).update(is_bestseller=True)
                for p in prods[-3:]:
                    Product.objects.filter(pk=p.pk).update(is_new=True)

        cols = [
            ("Everyday Elegance", "Light, easy-to-wear pieces for every day.", None, 699),
            ("Statement Pieces", "Standout designs for parties and special occasions.", 700, None),
        ]
        for i, (name, desc, lo, hi) in enumerate(cols):
            col, _ = Collection.objects.get_or_create(name=name, defaults={"description": desc, "position": i})
            qs = Product.objects.all()
            if lo:
                qs = qs.filter(price__gte=lo)
            if hi:
                qs = qs.filter(price__lte=hi)
            col.products.set(qs)
            if not col.image:
                p = qs.filter(images__is_lifestyle=True).first() or qs.filter(images__isnull=False).first()
                if p:
                    col.image.save(f"{col.slug}.jpg", ContentFile(p.lifestyle_image.read()), save=True)
        self.stdout.write(self.style.SUCCESS(f"Imported {created} new products ({skipped} already existed, {bad} skipped)."))
