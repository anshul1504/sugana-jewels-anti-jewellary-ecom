"""Thin Razorpay REST client (no extra SDK needed): create orders, verify signatures, refund.

Keys come from the environment / .env file:
    RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET
"""
import hashlib
import hmac
from decimal import Decimal

import requests
from django.conf import settings

API = "https://api.razorpay.com/v1"


class RazorpayError(Exception):
    pass


def enabled():
    return bool(getattr(settings, "RAZORPAY_KEY_ID", "") and getattr(settings, "RAZORPAY_KEY_SECRET", ""))


def to_paise(amount):
    return int((Decimal(amount) * 100).to_integral_value())


def _request(method, path, **kwargs):
    try:
        resp = requests.request(method, API + path, auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET),
                                timeout=20, **kwargs)
    except requests.RequestException as exc:
        raise RazorpayError("Could not reach the payment gateway. Please try again in a moment.") from exc
    try:
        data = resp.json()
    except ValueError:
        data = {}
    if resp.status_code >= 400:
        raise RazorpayError((data.get("error") or {}).get("description") or "Payment gateway error.")
    return data


def create_order(order):
    """Create a Razorpay order for our Order (amount is always taken from our database)."""
    return _request("POST", "/orders", json={
        "amount": to_paise(order.total), "currency": "INR", "receipt": order.number,
        "notes": {"order_number": order.number},
    })


def fetch_payment(payment_id):
    return _request("GET", f"/payments/{payment_id}")


def refund(payment_id, amount=None, note=""):
    payload = {"notes": {"reason": note[:200]}} if note else {}
    if amount is not None:
        payload["amount"] = to_paise(amount)
    return _request("POST", f"/payments/{payment_id}/refund", json=payload)


def _hmac(secret, message):
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify_payment_signature(razorpay_order_id, razorpay_payment_id, signature):
    """Checkout success callback: signature = HMAC_SHA256(order_id|payment_id, key_secret)."""
    secret = getattr(settings, "RAZORPAY_KEY_SECRET", "")
    if not (secret and razorpay_order_id and razorpay_payment_id and signature):
        return False
    expected = _hmac(secret, f"{razorpay_order_id}|{razorpay_payment_id}".encode())
    return hmac.compare_digest(expected, signature)


def verify_webhook_signature(body, signature):
    """Webhook: signature = HMAC_SHA256(raw body, webhook_secret). Without a secret every webhook is rejected."""
    secret = getattr(settings, "RAZORPAY_WEBHOOK_SECRET", "")
    if not (secret and signature):
        return False
    return hmac.compare_digest(_hmac(secret, body), signature)
