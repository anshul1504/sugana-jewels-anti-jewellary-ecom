from decimal import Decimal

from content.models import SiteSettings

from .models import Coupon


def calculate_totals(subtotal, coupon_code="", payment_method="upi", user=None, email="", phone=""):
    """Single place that decides discount, shipping, COD fee and grand total."""
    cfg = SiteSettings.load()
    discount, coupon_error, coupon = Decimal("0"), "", None
    if coupon_code:
        coupon = Coupon.objects.filter(code__iexact=coupon_code).first()
        if coupon:
            discount, coupon_error = coupon.evaluate(subtotal)
            if not coupon_error and coupon.per_customer_limit and \
                    coupon.used_by(user, email, phone) >= coupon.per_customer_limit:
                coupon_error = "You have already used this coupon."
        else:
            coupon_error = "Invalid coupon code."
        if coupon_error:
            coupon = None
            discount = Decimal("0")
    after_discount = subtotal - discount
    shipping = Decimal("0") if after_discount >= cfg.free_shipping_above or subtotal == 0 else cfg.shipping_charge
    cod_fee = Decimal("0")
    total = after_discount + shipping + cod_fee
    return {
        "subtotal": subtotal,
        "discount": discount,
        "shipping": shipping,
        "cod_fee": cod_fee,
        "total": total,
        "coupon": coupon,
        "coupon_error": coupon_error,
        "free_shipping_above": cfg.free_shipping_above,
        "amount_for_free_shipping": max(cfg.free_shipping_above - after_discount, Decimal("0")),
    }
