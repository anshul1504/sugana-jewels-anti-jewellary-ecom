"""Product photo helpers: every photo becomes the same 4:5 frame and worn-on-model shots are detected."""
import io

from django.core.files.base import ContentFile
from PIL import Image, ImageFilter, ImageOps, ImageStat

CANVAS = (1000, 1250)          # 4:5 portrait
EDGE = 6                        # how many outer pixels are averaged when a photo is extended
LIFESTYLE_SKIN_SHARE = 0.12    # >12% skin-coloured pixels => the piece is shown worn (hand, ear, neck, wrist)


def skin_share(img):
    """Share of skin-toned pixels, measured on a small copy (YCbCr rule of thumb)."""
    small = img.copy()
    small.thumbnail((120, 120))
    ycc = small.convert("YCbCr")
    px = ycc.getdata()
    hits = sum(1 for (y, cb, cr) in px if y > 60 and 80 <= cb <= 113 and 143 <= cr <= 176)
    return hits / max(len(px), 1)


def edge_color(img):
    """Plain studio backdrop? Return its colour so the frame can be filled seamlessly; None for textured backgrounds."""
    w, h = img.size
    t = max(2, int(min(w, h) * 0.02))
    strips = [img.crop((0, 0, w, t)), img.crop((0, h - t, w, h)), img.crop((0, 0, t, h)), img.crop((w - t, 0, w, h))]
    means, spreads = [], []
    for strip in strips:
        stat = ImageStat.Stat(strip)
        means.append(stat.mean[:3])
        spreads.append(max(stat.stddev[:3]))
    if max(spreads) > 12:
        return None
    avg = tuple(int(sum(m[i] for m in means) / 4) for i in range(3))
    if any(abs(m[i] - avg[i]) > 20 for m in means for i in range(3)):
        return None
    return avg


def _extend(fg, size, feather=26):
    """Centre `fg` on a canvas and grow its own edge pixels outwards (then soften them), so there are no bars,
    no blurred copy of the photo and no visible seam where the photo ends."""
    from PIL import ImageDraw
    cw, ch = size
    x0, y0 = (cw - fg.width) // 2, (ch - fg.height) // 2
    row = Image.new("RGB", (cw, fg.height))
    if x0 > 0:
        row.paste(fg.crop((0, 0, EDGE, fg.height)).resize((1, fg.height), Image.BOX).resize((x0, fg.height)), (0, 0))
        row.paste(fg.crop((fg.width - EDGE, 0, fg.width, fg.height)).resize((1, fg.height), Image.BOX).resize((cw - x0 - fg.width, fg.height)), (x0 + fg.width, 0))
    row.paste(fg, (x0, 0))
    canvas = Image.new("RGB", size)
    canvas.paste(row, (0, y0))
    if y0 > 0:
        canvas.paste(row.crop((0, 0, cw, EDGE)).resize((cw, 1), Image.BOX).resize((cw, y0)), (0, 0))
        canvas.paste(row.crop((0, row.height - EDGE, cw, row.height)).resize((cw, 1), Image.BOX).resize((cw, ch - y0 - row.height)), (0, y0 + row.height))
    soft = canvas.filter(ImageFilter.GaussianBlur(16))
    mask = Image.new("L", size, 0)
    d = ImageDraw.Draw(mask)
    d.rectangle((x0, y0, x0 + fg.width - 1, y0 + fg.height - 1), fill=255)
    for k in range(feather):                       # fade the photo into the extension, only on sides that have one
        v = int(255 * k / feather)
        if y0 > 0:
            d.line((x0, y0 + k, x0 + fg.width - 1, y0 + k), fill=v)
            d.line((x0, y0 + fg.height - 1 - k, x0 + fg.width - 1, y0 + fg.height - 1 - k), fill=v)
        if x0 > 0:
            d.line((x0 + k, y0, x0 + k, y0 + fg.height - 1), fill=v)
            d.line((x0 + fg.width - 1 - k, y0, x0 + fg.width - 1 - k, y0 + fg.height - 1), fill=v)
    return Image.composite(canvas, soft, mask)


def normalise(source):
    """Return (ContentFile jpeg, is_lifestyle). `source` is a path or file object.

    Worn / roughly 4:5 photos fill the frame. Any other shape (square, landscape) keeps all of the jewellery in view and
    is extended with its own edge colours instead of cropping it or putting a blurred copy above and below.
    """
    img = ImageOps.exif_transpose(Image.open(source)).convert("RGB")
    lifestyle = skin_share(img) >= LIFESTYLE_SKIN_SHARE
    cw, ch = CANVAS
    if lifestyle or abs((img.width / img.height) - (cw / ch)) < 0.06:         # worn shots / already ~4:5: fill the frame
        out = ImageOps.fit(img, CANVAS, Image.LANCZOS)
    else:
        trim = max(4, int(min(img.size) * 0.012))                 # scanned photos often have a dark 1-2% border
        img = img.crop((trim, trim, img.width - trim, img.height - trim))
        ratio = min(cw / img.width, ch / img.height)
        out = _extend(img.resize((int(img.width * ratio), int(img.height * ratio)), Image.LANCZOS), CANVAS)
    buf = io.BytesIO()
    out.save(buf, "JPEG", quality=86, optimize=True)
    return ContentFile(buf.getvalue()), lifestyle
