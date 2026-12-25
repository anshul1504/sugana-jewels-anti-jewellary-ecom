"""One place that sends every customer / shop email as a branded HTML mail (with a plain-text copy)."""
import logging
from decimal import Decimal

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.templatetags.static import static

logger = logging.getLogger(__name__)


def site_url():
    return settings.SITE_URL.rstrip("/")


def absolute(path):
    return path if path.startswith("http") else site_url() + path


def money(value):
    return "Rs {:,.0f}".format(Decimal(value))


def send_brand_mail(to, subject, heading, paragraphs=(), details=(), items=(), summary=(), button=None, note="",
                    reply_to=None, preheader="", audience="customer"):
    """to: address or list. details: [(label, value)]. items: [(name, qty, price_text)].
    summary: [(label, value, bold?)]. button: (label, url). Returns True when the mail was handed to the mail server."""
    from .models import SiteSettings
    cfg = SiteSettings.load()
    to = [to] if isinstance(to, str) else list(to)
    if not to:
        return False
    context = {
        "cfg": cfg, "subject": subject, "heading": heading, "paragraphs": list(paragraphs), "details": list(details),
        "items": list(items), "summary": list(summary), "button": button, "note": note, "preheader": preheader or heading,
        "logo_url": absolute(static("images/logo-sugana.png")), "home_url": site_url() + "/", "audience": audience,
        "whatsapp_url": f"https://wa.me/{cfg.whatsapp}" if cfg.whatsapp else "",
    }
    html = render_to_string("emails/brand.html", context)
    lines = [heading, ""] + [p for p in paragraphs]
    if details:
        lines += [""] + [f"{k}: {v}" for k, v in details]
    if items:
        lines += [""] + [f"- {n} x {q}  {p}" for n, q, p in items]
    if summary:
        lines += [""] + [f"{k}: {v}" for k, v, _ in summary]
    if button:
        lines += ["", f"{button[0]}: {button[1]}"]
    if note:
        lines += ["", note]
    lines += ["", " | ".join(x for x in (cfg.store_name, cfg.phone if cfg.show_phone_contacts else "", cfg.support_email or cfg.email) if x)]
    msg = EmailMultiAlternatives(subject, "\n".join(lines), settings.DEFAULT_FROM_EMAIL, to,
                                 reply_to=reply_to or ([cfg.support_email or cfg.email] if (cfg.support_email or cfg.email) else None))
    msg.attach_alternative(html, "text/html")
    try:
        msg.send(fail_silently=False)
        return True
    except Exception:                      # never break a checkout or a form because the mail server is down
        logger.exception("Could not send email %r to %s", subject, to)
        return False


def shop_inbox():
    """Where the shop's own alerts go (empty if the store email was never set)."""
    from .models import SiteSettings
    email = SiteSettings.load().email
    return email if email and email != "hello@example.com" else ""


def help_line(cfg, urgent=False):
    """'Need help?' sentence for emails: mentions the phone only when the shop shows its number."""
    if cfg.show_phone_contacts:
        return ("Need help urgently? Call us on " if urgent else "Questions? Call us on ") + f"{cfg.phone} or just reply to this email."
    return "Questions? Just reply to this email and we will help you." if not urgent else "Need help urgently? Just reply to this email."
