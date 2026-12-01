import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()
_LINK = re.compile(r"\[([^\]]+)\]\((/[^)\s]*)\)")


def _inline(text):
    return _LINK.sub(lambda m: f'<a href="{m.group(2)}">{m.group(1)}</a>', escape(text))


@register.filter
def blogfmt(text):
    """Blank line = paragraph, '## ' = heading, '- ' = bullet, [text](/path/) = internal link."""
    out, bullets = [], []

    def flush():
        if bullets:
            out.append("<ul>" + "".join(f"<li>{_inline(b)}</li>" for b in bullets) + "</ul>")
            bullets.clear()
    for block in (text or "").replace("\r", "").split("\n\n"):
        for line in block.split("\n"):
            line = line.strip()
            if not line:
                continue
            if line.startswith("## "):
                flush(); out.append(f"<h2>{_inline(line[3:])}</h2>")
            elif line.startswith("- "):
                bullets.append(line[2:])
            else:
                flush(); out.append(f"<p>{_inline(line)}</p>")
        flush()
    return mark_safe("\n".join(out))


@register.filter
def inlinefmt(text):
    """Escape text and turn [label](/path/) into internal links (no block formatting)."""
    return mark_safe(_inline(text or ""))


@register.filter
def is_list(value):
    return isinstance(value, (list, tuple))


@register.filter
def jsonstr(value):
    """JSON-encode a string for use inside a JSON-LD script tag."""
    import json
    return mark_safe(json.dumps(str(value), ensure_ascii=False).replace("<", "\u003c").replace(">", "\u003e").replace("&", "\u0026"))


@register.simple_tag
def cover_style(slug=""):
    """Inline CSS variable with the header cover photo of a category (falls back to the default cover)."""
    import os

    from django.conf import settings
    from django.templatetags.static import static
    name = slug if slug and os.path.exists(os.path.join(settings.BASE_DIR, "static", "images", "covers", f"cover-{slug}.jpg")) else "default"
    return mark_safe(f"--cover:url({static(f'images/covers/cover-{name}.jpg')})")


_CATEGORY_PHOTO = {"rings": "s09", "neck-chains": "s06", "earrings": "s07", "bracelets": "s05"}


@register.simple_tag
def lifestyle(key):
    """Static URL of one of the client's lifestyle photos. `key` is a category slug or a name like 's03'."""
    from django.templatetags.static import static
    name = _CATEGORY_PHOTO.get(key, key)
    return static(f"images/lifestyle/ls-{name}.jpg")
