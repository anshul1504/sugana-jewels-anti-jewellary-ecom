"""Per-product header cover: a wide banner built from the product's own photos.

The file is created the first time the product page is opened (or by `manage.py build_product_covers`)
and rebuilt whenever the product is saved again, so every product has a cover that matches it.
"""
import os

from django.conf import settings
from PIL import Image, ImageDraw, ImageOps

W, H, TW = 1920, 300, 300
FOLDER = "product_covers"


def _path(product):
    return os.path.join(settings.MEDIA_ROOT, FOLDER, f"{product.slug}.jpg")


def cover_url(product):
    """URL of the product's cover, building it if needed. Falls back to None (the page then uses the category cover)."""
    path = _path(product)
    try:
        stale = (not os.path.exists(path)) or os.path.getmtime(path) < product.updated_at.timestamp()
        if stale and not build(product):
            return None
    except Exception:
        return None
    return f"{settings.MEDIA_URL}{FOLDER}/{product.slug}.jpg?v={int(os.path.getmtime(path))}"


def _variants(img):
    """Different crops of one photo so a product with few photos still fills four tiles."""
    w, h = img.size
    full = ImageOps.fit(img, (TW, H), Image.LANCZOS, centering=(0.5, 0.45))
    zoom = img.crop((int(w * .18), int(h * .15), int(w * .82), int(h * .62)))
    low = img.crop((int(w * .1), int(h * .42), int(w * .9), int(h * .92)))
    return full, ImageOps.fit(zoom, (TW, H), Image.LANCZOS), ImageOps.fit(low, (TW, H), Image.LANCZOS)


def build(product):
    photos = []
    for im in product.images.all():
        try:
            photos.append(Image.open(im.image.path).convert("RGB"))
        except Exception:
            continue
    if not photos:
        return False
    tiles = []
    if len(photos) >= 4:
        tiles = [ImageOps.fit(p, (TW, H), Image.LANCZOS, centering=(0.5, 0.45)) for p in photos[:4]]
    else:
        vs = [_variants(p) for p in photos]
        order = [vs[0][0]] + ([vs[1][0]] if len(vs) > 1 else [vs[0][1]])
        order += [vs[0][1], (vs[1][1] if len(vs) > 1 else vs[0][2])]
        if len(photos) == 3:
            order[1] = vs[1][0]
            order[3] = vs[2][0]
        tiles = order[:4]
    bg = Image.new("RGB", (W, H))
    d = ImageDraw.Draw(bg)
    for x in range(W):
        t = x / W
        d.line([(x, 0), (x, H)], fill=tuple(int(a + (b - a) * t) for a, b in zip((251, 241, 234), (246, 226, 209))))
    x0 = W - TW * len(tiles)
    for i, t in enumerate(tiles):
        bg.paste(t, (x0 + i * TW, 0))
    fade = Image.new("L", (W, H), 0)
    fd = ImageDraw.Draw(fade)
    start, span = x0 - 60, 520
    for x in range(0, start):
        fd.line([(x, 0), (x, H)], fill=255)
    for x in range(start, start + span):
        fd.line([(x, 0), (x, H)], fill=max(int(255 * (1 - (x - start) / span)), 0))
    out = Image.composite(Image.new("RGB", (W, H), (251, 241, 234)), bg, fade)
    path = _path(product)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    out.save(path, quality=82, optimize=True, progressive=True)
    return True
