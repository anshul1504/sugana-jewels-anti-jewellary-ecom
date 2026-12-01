"""Cancel online-payment orders that were never paid and release their stock.

Run it every few minutes (cron / scheduler):  python manage.py expire_unpaid_orders --minutes 45
"""
from django.core.management.base import BaseCommand

from orders.services import expire_unpaid_orders


class Command(BaseCommand):
    help = "Cancel unpaid online orders older than N minutes and put the stock back"

    def add_arguments(self, parser):
        parser.add_argument("--minutes", type=int, default=45)

    def handle(self, *args, **opts):
        n = expire_unpaid_orders(opts["minutes"])
        self.stdout.write(self.style.SUCCESS(f"Cancelled {n} unpaid order(s)."))
