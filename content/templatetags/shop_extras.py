from decimal import Decimal, InvalidOperation

from django import template
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def inr(value):
    """Format a number as Indian rupees: 1234567.5 -> ₹12,34,567.50 (drops .00)."""
    try:
        d = Decimal(value)
    except (InvalidOperation, TypeError, ValueError):
        return value
    sign = "-" if d < 0 else ""
    d = abs(d).quantize(Decimal("0.01"))
    whole, frac = f"{d:.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        parts = []
        while len(head) > 2:
            parts.insert(0, head[-2:])
            head = head[:-2]
        if head:
            parts.insert(0, head)
        whole = ",".join(parts) + "," + tail
    out = f"{sign}₹{whole}"
    if frac != "00":
        out += f".{frac}"
    return out


@register.filter
def stars(rating, total=5):
    try:
        rating = int(round(float(rating)))
    except (TypeError, ValueError):
        rating = 0
    html = "".join(
        '<i class="fa-solid fa-star"></i>' if i < rating else '<i class="fa-regular fa-star"></i>'
        for i in range(int(total))
    )
    return mark_safe(html)


@register.filter
def get_item(mapping, key):
    try:
        return mapping.get(key)
    except AttributeError:
        return None


@register.simple_tag
def querystring(request, **kwargs):
    """Current GET params with the given keys replaced (None removes)."""
    q = request.GET.copy()
    for k, v in kwargs.items():
        if v is None or v == "":
            q.pop(k, None)
        else:
            q[k] = v
    return q.urlencode()
