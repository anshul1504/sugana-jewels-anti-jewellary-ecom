from decimal import Decimal

from django.conf import settings

from catalog.models import Product

from .models import SavedCart

MAX_QTY_PER_LINE = 10


def make_key(product_id, finish="", size=""):
    return f"{product_id}|{finish}|{size}"


class Cart:
    """Session based cart. Works for guests too; no database rows until checkout."""

    def __init__(self, request):
        self.request = request
        self.session = request.session
        # One shared dict per request, so the header counter and the views never disagree or re-query.
        if not hasattr(request, "_cart_data"):
            if request.user.is_authenticated:
                saved = SavedCart.objects.filter(user=request.user).first()
                request._cart_data = dict(saved.data) if saved else {}
            else:
                request._cart_data = self.session.setdefault(settings.CART_SESSION_ID, {})
        self.data = request._cart_data

    def _save(self):
        if self.request.user.is_authenticated:
            SavedCart.objects.update_or_create(user=self.request.user, defaults={"data": self.data})
        else:
            self.session[settings.CART_SESSION_ID] = self.data
            self.session.modified = True

    def add(self, product, quantity=1, finish="", size="", replace=False):
        key = make_key(product.id, finish, size)
        current = 0 if replace else self.data.get(key, 0)
        limit = product.size_limit(size)
        qty = max(1, min(current + quantity, MAX_QTY_PER_LINE, max(limit, 1)))
        self.data[key] = qty
        self._save()
        return qty

    def set_quantity(self, key, quantity):
        if key not in self.data:
            return
        if quantity <= 0:
            del self.data[key]
        else:
            self.data[key] = min(quantity, MAX_QTY_PER_LINE)
        self._save()

    def remove(self, key):
        if key in self.data:
            del self.data[key]
            self._save()

    def clear(self):
        self.data.clear()
        self.session.pop("coupon", None)
        self.session.pop(settings.CART_SESSION_ID, None)
        self.session.modified = True
        if self.request.user.is_authenticated:
            SavedCart.objects.filter(user=self.request.user).delete()

    def lines(self):
        """List of dicts: key, product, finish, size, quantity, unit_price, total."""
        ids = {int(k.split("|")[0]) for k in self.data}
        products = Product.objects.filter(id__in=ids, is_active=True).prefetch_related("images")
        by_id = {p.id: p for p in products}
        out = []
        for key, qty in list(self.data.items()):
            pid, finish, size = key.split("|")
            product = by_id.get(int(pid))
            if not product:
                del self.data[key]  # product removed/hidden by admin
                self._save()
                continue
            qty = min(qty, max(product.size_limit(size), 0)) or 0
            out.append({
                "key": key,
                "product": product,
                "finish": finish,
                "size": size,
                "quantity": qty,
                "unit_price": product.final_price,
                "total": product.final_price * qty,
                "out_of_stock": qty == 0,
            })
        return out

    def __len__(self):
        return sum(self.data.values())

    def subtotal(self):
        return sum((l["total"] for l in self.lines()), Decimal("0"))
