from django.core.management.base import BaseCommand

from catalog.covers import build
from catalog.models import Product


class Command(BaseCommand):
    help = "Build (or rebuild) the header cover image of every product from its own photos."

    def handle(self, *args, **opts):
        ok = 0
        for p in Product.objects.prefetch_related("images"):
            ok += bool(build(p))
        self.stdout.write(f"{ok} product covers built")
