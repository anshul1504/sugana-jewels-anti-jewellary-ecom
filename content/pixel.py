"""Meta (Facebook) Pixel events. Views add events here; base.html sends them to the Pixel after PageView.

* page(request, ...)  - an event for the page that is being rendered now (ViewContent, Search, InitiateCheckout, Purchase)
* queue(request, ...) - an event for the NEXT page the visitor sees (after a redirect: sign-up, contact form, add to cart)
Nothing is sent unless a Pixel ID is saved in Admin -> Site settings.
"""
import json


def _event(name, params, event_id=None):
    e = {"name": name, "params": {k: v for k, v in params.items() if v not in (None, "")}}
    if event_id:
        e["eventID"] = event_id
    return e


def page(request, name, event_id=None, **params):
    if not hasattr(request, "pixel_events"):
        request.pixel_events = []
    request.pixel_events.append(_event(name, params, event_id))


def queue(request, name, event_id=None, **params):
    request.session.setdefault("pixel_events", []).append(_event(name, params, event_id))
    request.session.modified = True


def product_params(product, quantity=1):
    return {"content_ids": [product.sku], "content_type": "product", "content_name": product.name,
            "content_category": product.category.name, "value": float(product.final_price) * quantity, "currency": "INR"}


def render_events(request):
    """JSON for the template (safe to put inside a <script> tag), or '' when there is nothing to send."""
    events = list(getattr(request, "pixel_events", []))
    if hasattr(request, "session"):
        events += request.session.pop("pixel_events", [])
    if not events:
        return ""
    return json.dumps(events).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
