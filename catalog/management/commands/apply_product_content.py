"""Apply the written product names / descriptions (catalog/data/product_content.txt) to the products.

Each line:  SKU|Product name|One-sentence design description|stone type
Safe to re-run. Products you renamed by hand in /admin/ are left alone unless you pass --force.
"""
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from catalog.models import Product, unique_slug

CATEGORY_TEXT = {
    "Neck Chains": "A versatile Anti-Tarnish & Demi-Fine neck chain that layers beautifully with other pieces and suits "
                   "everyday wear, parties and gifting.",
    "Earrings": "Lightweight and comfortable, it pairs easily with ethnic and western outfits and makes a thoughtful gift.",
    "Rings": "Designed to sit comfortably and stack with your other rings. Please check the available sizes before ordering.",
    "Bracelets": "Made to complement everyday outfits as well as festive looks, and it gifts beautifully.",
}
SET_TEXT = "It comes as a coordinated set, so the pendant and earrings match perfectly."
CARE_TEXT = ("Product colours may slightly vary due to lighting and screen settings. Anti-Tarnish jewellery needs proper "
             "care to keep its shine - avoid contact with water, perfumes and chemicals.")


def build_description(name, design, category):
    parts = [design, CATEGORY_TEXT.get(category, "")]
    if " Set" in name or name.endswith("Set"):
        parts.append(SET_TEXT)
    return "\n\n".join(p for p in parts if p) + "\n\n" + CARE_TEXT


class Command(BaseCommand):
    help = "Write names, descriptions and stone type on all products from the content file"

    def add_arguments(self, parser):
        parser.add_argument("--force", action="store_true", help="Also overwrite names you edited by hand")
        parser.add_argument("--file", default=str(Path(settings.BASE_DIR) / "catalog" / "data" / "product_content.txt"))

    def handle(self, *args, **opts):
        updated = skipped = missing = 0
        valid_stones = {c[0] for c in Product.STONE_CHOICES}
        for line in Path(opts["file"]).read_text(encoding="utf-8").splitlines():
            if not line.strip() or line.startswith("#"):
                continue
            sku, name, design, stone = [x.strip() for x in line.split("|")]
            product = Product.objects.filter(sku=sku).select_related("category").first()
            if not product:
                missing += 1
                continue
            generic = product.name.split(" ")[-2:] and product.name.replace("-", " ").split()[-1].isdigit() \
                and product.name.split()[0] in ("Earrings", "Neck", "Ring", "Kada", "Chain", "Bracelet")
            if not generic and not opts["force"]:
                skipped += 1           # already has a hand-written name
                continue
            product.name = name
            product.slug = unique_slug(product, name)
            product.short_description = design
            product.description = build_description(name, design, product.category.name)
            product.stone_type = stone if stone in valid_stones else "none"
            product.save()
            updated += 1
        self.stdout.write(self.style.SUCCESS(f"Updated {updated} products ({skipped} kept, {missing} SKUs not found)."))
