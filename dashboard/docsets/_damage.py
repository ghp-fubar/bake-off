"""Damage profiles for the dirty docset: the ways a real document arrives ruined.

Each function takes a clean rendered page and returns a wrecked one. They are
deliberately harsher than generate_stress.py's scanify/hardify, because the point of
docs-dirty-64 is the region where OCR falls apart and a vision model may not: thermal
fax, third-generation photocopies, crumpled paper, bleed-through, phone photos in bad
light, handwriting.

Every function consumes the caller's seeded RNG so a regenerated set reproduces
byte-for-byte. Ground truth is decided before any of this runs, so a page can be
destroyed arbitrarily without the answer key drifting.
"""
import math

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageOps


def _noise_field(w, h, rng, cell=48, blur=18):
    """Smooth low-frequency noise, used as a displacement or shading map."""
    small = Image.new("L", (max(2, w // cell), max(2, h // cell)))
    small.putdata([rng.randrange(256) for _ in range(small.width * small.height)])
    return small.resize((w, h), Image.BICUBIC).filter(ImageFilter.GaussianBlur(blur))


def _displace(img, dxmap, dymap, amount):
    """Warp by a per-pixel offset map. Mesh-free, so creases bend text convincingly."""
    w, h = img.size
    src = img.load()
    out = Image.new("RGB", (w, h), (255, 255, 255))
    dst = out.load()
    dxp, dyp = dxmap.load(), dymap.load()
    for y in range(h):
        for x in range(w):
            sx = int(x + (dxp[x, y] - 128) / 128.0 * amount)
            sy = int(y + (dyp[x, y] - 128) / 128.0 * amount)
            if 0 <= sx < w and 0 <= sy < h:
                dst[x, y] = src[sx, sy]
            else:
                dst[x, y] = (250, 249, 246)
    return out


def crumple(img, rng, amount=7):
    """Balled-up paper: creases displace the text and shade along the folds."""
    w, h = img.size
    img = _displace(img, _noise_field(w, h, rng, 42, 16), _noise_field(w, h, rng, 42, 16), amount)
    # fold shading: a few straight creases plus the crumple field
    shade = _noise_field(w, h, rng, 70, 26).point(lambda v: 128 + (v - 128) // 2)
    sd = ImageDraw.Draw(shade)
    for _ in range(rng.randrange(3, 6)):
        if rng.random() < 0.5:
            y = rng.randrange(h)
            sd.line([(0, y), (w, y + rng.randrange(-40, 40))], fill=rng.randrange(70, 105),
                    width=rng.randrange(3, 7))
        else:
            x = rng.randrange(w)
            sd.line([(x, 0), (x + rng.randrange(-40, 40), h)], fill=rng.randrange(70, 105),
                    width=rng.randrange(3, 7))
    shade = shade.filter(ImageFilter.GaussianBlur(6))
    lit = ImageEnhance.Brightness(img).enhance(1.18)
    dim = ImageEnhance.Brightness(img).enhance(0.52)
    img = Image.composite(lit, dim, shade)
    return img.filter(ImageFilter.GaussianBlur(1.1))


def faxify(img, rng):
    """Thermal fax, Group 3: coarse vertical resolution, hard threshold, ragged edges,
    white dropout lines where the roller slipped, and a transmission header.

    The threshold is the cruel part - a fax has no greys, so anything faint on the
    original is simply gone and thin strokes break into fragments. That is the exact
    failure OCR cannot recover from and a page reader sometimes can."""
    w, h = img.size
    g = ImageOps.grayscale(img)
    g = ImageEnhance.Contrast(g).enhance(1.25)
    # 200 x 100 dpi: horizontal detail survives, vertical is halved and interpolated back
    g = g.resize((w, h // 2), Image.BILINEAR).resize((w, h), Image.BILINEAR)
    px = g.load()                                   # noisy threshold: ragged, not clean
    for y in range(h):
        cut = 168 + rng.randrange(-26, 26)
        for x in range(w):
            px[x, y] = 255 if px[x, y] > cut + rng.randrange(-14, 14) else 0
    d = ImageDraw.Draw(g)
    for _ in range(rng.randrange(8, 18)):          # roller slip: a line of the page lost
        y = rng.randrange(h)
        d.rectangle([0, y, w, y + rng.randrange(1, 4)], fill=255)
    for _ in range(rng.randrange(1, 4)):           # dirty read head: a dark vertical rule
        x = rng.randrange(w)
        d.line([(x, 0), (x, h)], fill=0, width=rng.randrange(1, 3))
    for _ in range(rng.randrange(900, 2200)):      # thermal speckle
        d.point((rng.randrange(w), rng.randrange(h)), fill=rng.choice((0, 255)))
    img = g.convert("RGB").rotate(rng.uniform(0.8, 2.4) * rng.choice((-1, 1)),
                                  expand=False, fillcolor=(255, 255, 255),
                                  resample=Image.BICUBIC)
    hd = ImageDraw.Draw(img)                        # transmission header
    hd.rectangle([0, 0, w, 24], fill=(255, 255, 255))
    hd.line([(0, 24), (w, 24)], fill=(0, 0, 0), width=1)
    hd.text((8, 6), f"FAX FROM {rng.randrange(200,999)}-{rng.randrange(1000,9999)}"
                    f"   P.{rng.randrange(1,9)}   {rng.randrange(1,13):02d}/{rng.randrange(1,29):02d}"
                    f"   {rng.randrange(0,24):02d}:{rng.randrange(0,60):02d}",
            fill=(0, 0, 0))
    return img


def photocopy(img, rng, generations=3):
    """A copy of a copy of a copy: contrast crush, drift, dirt on the platen."""
    for g in range(generations):
        img = ImageEnhance.Contrast(img).enhance(1.34)
        img = ImageEnhance.Brightness(img).enhance(rng.uniform(0.90, 1.02))
        img = img.filter(ImageFilter.GaussianBlur(0.75))
        img = img.rotate(rng.uniform(0.2, 0.7) * rng.choice((-1, 1)), expand=False,
                         fillcolor=(248, 248, 246), resample=Image.BICUBIC)
        d = ImageDraw.Draw(img)
        w, h = img.size
        for _ in range(rng.randrange(200, 500) * (g + 1)):
            x, y = rng.randrange(w), rng.randrange(h)
            v = rng.randrange(60, 190)
            d.point((x, y), fill=(v, v, v))
        if rng.random() < 0.5:                      # platen dirt: a recurring smudge
            sx, sy = rng.randrange(w), rng.randrange(h)
            d.ellipse([sx, sy, sx + rng.randrange(8, 26), sy + rng.randrange(8, 26)],
                      fill=(rng.randrange(90, 150),) * 3)
    edge = ImageDraw.Draw(img)                      # dark band down one edge
    w, h = img.size
    if rng.random() < 0.7:
        bw = rng.randrange(8, 22)
        edge.rectangle([0, 0, bw, h] if rng.random() < 0.5 else [w - bw, 0, w, h],
                       fill=(rng.randrange(40, 90),) * 3)
    return img


def bleedthrough(img, back, rng, strength=0.20):
    """Thin paper: the reverse side shows through, mirrored and faint."""
    back = ImageOps.mirror(back).resize(img.size, Image.BILINEAR)
    back = ImageEnhance.Brightness(back).enhance(1.25).filter(ImageFilter.GaussianBlur(1.2))
    return Image.blend(img, back, strength)


def lowres(img, rng, factor=None):
    """Someone photographed the screen, or scanned at 72 dpi and saved as JPEG."""
    # hard, not impossible: past about 5x the glyphs stop being recoverable by anyone,
    # and a page no careful human can read measures nothing
    factor = factor or rng.uniform(3.4, 5.0)
    w, h = img.size
    small = img.resize((max(1, int(w / factor)), max(1, int(h / factor))), Image.BILINEAR)
    img = small.resize((w, h), Image.BICUBIC)
    return img.filter(ImageFilter.GaussianBlur(rng.uniform(0.3, 0.9)))


def water_damage(img, rng):
    """Coffee, rain, or a leaking roof: blooms that swallow whole fields."""
    w, h = img.size
    over = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    od = ImageDraw.Draw(over)
    for _ in range(rng.randrange(2, 5)):
        cx, cy = rng.randrange(w), rng.randrange(h)
        r = rng.randrange(70, 190)
        for k in range(6, 0, -1):
            rr = int(r * k / 6)
            od.ellipse([cx - rr, cy - rr, cx + rr, cy + rr],
                       fill=(150 + rng.randrange(-20, 20), 110, 60, 16))
        od.ellipse([cx - r, cy - r, cx + r, cy + r], outline=(120, 82, 40, 70), width=6)
    over = over.filter(ImageFilter.GaussianBlur(5))
    img = Image.alpha_composite(img.convert("RGBA"), over).convert("RGB")
    # ink runs where it got wet
    smear = img.filter(ImageFilter.GaussianBlur(7.0))
    mask = _noise_field(w, h, rng, 90, 30).point(lambda v: 255 if v > 150 else 0)
    return Image.composite(smear, img, mask.filter(ImageFilter.GaussianBlur(10)))


def torn(img, rng):
    """A corner or edge is gone, and the page sits on a dark surface."""
    w, h = img.size
    mask = Image.new("L", (w, h), 255)
    md = ImageDraw.Draw(mask)
    side = rng.randrange(4)
    pts, steps = [], 26
    for i in range(steps + 1):
        t = i / steps
        j = rng.randrange(-16, 16)
        if side == 0:
            pts.append((int(t * w), max(0, int(h * rng.uniform(0.10, 0.16)) + j)))
        elif side == 1:
            pts.append((int(t * w), min(h, int(h * rng.uniform(0.84, 0.90)) + j)))
        elif side == 2:
            pts.append((max(0, int(w * rng.uniform(0.10, 0.16)) + j), int(t * h)))
        else:
            pts.append((min(w, int(w * rng.uniform(0.84, 0.90)) + j), int(t * h)))
    poly = {0: pts + [(w, 0), (0, 0)], 1: pts + [(w, h), (0, h)],
            2: pts + [(0, h), (0, 0)], 3: pts + [(w, h), (w, 0)]}[side]
    md.polygon(poly, fill=0)
    dark = Image.new("RGB", (w, h), (26, 24, 22))
    return Image.composite(img, dark, mask)


def dim_photo(img, rng):
    """Handheld photo in a badly lit room: uneven exposure, blur, colour cast."""
    w, h = img.size
    img = img.rotate(rng.uniform(-4, 4), expand=False, fillcolor=(60, 56, 52),
                     resample=Image.BICUBIC)
    grad = Image.new("L", (w, h))
    gd = ImageDraw.Draw(grad)
    cx, cy = rng.randrange(w // 4, 3 * w // 4), rng.randrange(h // 4, 3 * h // 4)
    for r in range(max(w, h), 0, -14):
        v = max(20, 255 - int(240 * r / max(w, h)))
        gd.ellipse([cx - r, cy - r, cx + r, cy + r], fill=v)
    grad = grad.filter(ImageFilter.GaussianBlur(60))
    dark = ImageEnhance.Brightness(img).enhance(0.34)
    img = Image.composite(img, dark, grad)
    r, g, b = img.split()                            # tungsten cast
    img = Image.merge("RGB", (r.point(lambda v: min(255, int(v * 1.06))), g,
                              b.point(lambda v: int(v * 0.88))))
    img = img.filter(ImageFilter.GaussianBlur(rng.uniform(1.6, 3.0)))
    return ImageEnhance.Contrast(img).enhance(0.68)


def jpeg_rot(img, rng, quality=None):
    """Saved, mailed, resaved: blocking artefacts around every glyph."""
    import io
    q = quality or rng.randrange(14, 30)
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=q)
    buf.seek(0)
    return Image.open(buf).convert("RGB")
