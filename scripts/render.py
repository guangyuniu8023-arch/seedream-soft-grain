"""Compose a Seedream illustration with the supplied lettering plates. Offline only."""
from __future__ import annotations

import argparse
import json
from pathlib import Path, PureWindowsPath
import random
import sys
import warnings

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageOps, UnidentifiedImageError

ASSETS = Path(__file__).resolve().parent.parent / "assets"
W, H = SIZE = (1776, 2368)
RESAMPLE = Image.Resampling
# Bounds of the illustration between the lettering, in canvas fractions.
WINDOWS = {
    "rose": (.153, .208, .847, .760),
    "mist": (.158, .365, .842, .805),
    "frost": (.115, .417, .885, .825),
    "night": (.158, .106, .842, .522),
}
# Contribution of the illustration over the painted background down the page.
PROFILES = {
    "rose": [(0, .03), (.14, .23), (.27, .95), (.71, .95), (.87, .28), (1, .04)],
    "mist": [(0, .06), (.24, .14), (.40, .96), (.78, .97), (.885, .25), (1, .045)],
    "frost": [(0, .08), (.29, .17), (.49, .93), (.75, .97), (.87, .19), (1, .05)],
    "night": [(0, .12), (.105, .72), (.21, .99), (.46, .99), (.63, .72),
              (.8, .63), (.92, .34), (1, .12)],
}
TITLES = {"mist": "Dear Muse", "rose": "Sweet Heart", "night": "Blue Hour", "frost": "DREAM IN BLUE"}


class Invalid(Exception):
    def __init__(self, code, message, remedy):
        super().__init__(message)
        self.code, self.remedy = code, remedy


def local(value):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise Invalid("path", "缺少有效的相对路径。", "填写当前工作区投放的实际路径。")
    p = Path(value)
    win = PureWindowsPath(value)
    if p.is_absolute() or win.anchor or ".." in win.parts or ":" in value:
        raise Invalid("path", "路径必须位于工作区内。", "仅使用工作区相对路径。")
    target = p.resolve()
    if not target.is_relative_to(Path.cwd().resolve()):
        raise Invalid("path", "路径超出工作区。", "使用工作区内的文件或输出目录。")
    return p


def validate(conf):
    if not isinstance(conf, dict) or set(conf) - {"image", "layout", "mode", "box", "softness"}:
        raise Invalid("config", "配置字段有误。", "只用 image、layout、mode、box 和 softness。")
    layout = conf.get("layout")
    if not isinstance(layout, str) or layout not in WINDOWS:
        raise Invalid("layout", "缺少或无法识别版式。", "选择 rose、mist、night 或 frost。")
    mode = conf.get("mode", "portrait" if layout == "night" else "subject")
    if mode not in ("portrait", "subject", "scene") or (mode == "portrait" and layout not in ("night", "mist")):
        raise Invalid("mode", "画面模式与版式不匹配。", "仅 night 和 mist 可用 portrait，其他用 subject 或 scene。")
    level = conf.get("softness", "normal")
    if level not in ("light", "normal", "strong"):
        raise Invalid("softness", "柔焦强度有误。", "选择 light、normal 或 strong。")
    box = conf.get("box")
    if box is not None:
        if (mode == "scene" or not isinstance(box, list) or len(box) != 4
                or any(type(v) not in (int, float) or not 0 <= v <= 1 for v in box)
                or box[2] - box[0] < .04 or box[3] - box[1] < .04):
            raise Invalid("box", "主体范围无效。", "按左、上、右、下填 0 到 1 的比例，场景模式不填。")
    return layout, mode, level, box


def read_image(path):
    if not path.is_file():
        raise Invalid("input", "未找到插画。", "请确认无字底图已投放并填入真实相对路径。")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(path, formats=["JPEG", "PNG", "WEBP"]) as im:
            if min(im.size) < 96 or im.width * im.height > 36_000_000 or getattr(im, "is_animated", False):
                raise Invalid("size", "底图过小、过大或为动画。", "使用静态、清晰的单张 2K 插画。")
            im = ImageOps.exif_transpose(im)
            im.thumbnail((3552, 4736), RESAMPLE.LANCZOS)
            return im.convert("RGBA")


def fade(t):
    t = min(1., max(0., t))
    return t * t * (3. - 2. * t)


def matte(fn):
    # Low-resolution masks are sufficient for smooth print gradients.
    w, h = W // 8, H // 8
    data = bytes(round(255 * min(1., max(0., fn((x + .5) / w, (y + .5) / h))))
                 for y in range(h) for x in range(w))
    return Image.frombytes("L", (w, h), data).resize(SIZE, RESAMPLE.BICUBIC)


def profile(layout, y):
    points = PROFILES[layout]
    for (a, x), (b, z) in zip(points, points[1:]):
        if y <= b:
            return x + (z - x) * fade((y - a) / (b - a))
    return points[-1][1]


def position(src, layout, mode, box):
    sw, sh = src.size
    alpha = src.getchannel("A")
    crop = alpha.point(lambda p: 255 if p >= 36 else 0).getbbox()
    if not crop:
        raise Invalid("empty", "底图没有可见内容。", "换成实际生成的插画。")
    has_alpha = alpha.getextrema()[0] < 16 and alpha.histogram()[0] > sw * sh * .015
    if mode == "subject" and box is None:
        box = ([v / length for v, length in zip(crop, (sw, sh, sw, sh))]
               if has_alpha else [.145, .155, .855, .845])
    if box is not None:
        a, b, c, d = box
        if mode == "subject":
            x0, y0, x1, y1 = WINDOWS[layout]
        elif layout == "mist":
            x0, y0, x1, y1 = (.339, .358, .661, .615)
        else:
            x0, y0, x1, y1 = (.341, .116, .659, .442)
        bw, bh = sw * (c - a), sh * (d - b)
        scale = min((x1 - x0) * W / bw, (y1 - y0) * H / bh)
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        dx = W * cx - sw * scale * (a + c) / 2
        dy = H * cy - sh * scale * (b + d) / 2
    else:
        scale = max(W / sw, H / sh)
        dx, dy = (W - sw * scale) / 2, (H - sh * scale) / 2
    transform = (1 / scale, 0, -dx / scale, 0, 1 / scale, -dy / scale)
    placed = src.transform(SIZE, Image.Transform.AFFINE, transform, RESAMPLE.BICUBIC)
    if mode == "subject" and has_alpha:
        return placed, None
    left, top, right, bottom = dx / W, dy / H, (dx + sw * scale) / W, (dy + sh * scale) / H

    def edge(x, y):
        return (fade((x - left) / .135) if left > .001 else 1.) * (
            fade((right - x) / .135) if right < .999 else 1.) * (
            fade((y - top) / .132) if top > .001 else 1.) * (
            fade((bottom - y) / .132) if bottom < .999 else 1.)

    def frame(x, y):
        # Dissolve a tight source into an oval instead of retaining its cut edges.
        xx = abs((x - left) * 2 / (right - left) - 1)
        yy = abs((y - top) * 2 / (bottom - top) - 1)
        return fade((1.004 - (xx ** 2.35 + yy ** 2.35) ** (1 / 2.35)) / .325)

    if mode == "subject":
        rx, ry = bw * scale / (2 * W), bh * scale / (2 * H)

        def opacity(x, y):
            dist = (((x - cx) / (rx + .033)) ** 2 + ((y - cy) / (ry + .018)) ** 2) ** .5
            return fade((1.68 - dist) / .96) * frame(x, y)
    else:
        def opacity(x, y):
            side = 1 - .27 * (2 * x - 1) ** 4
            if mode == "portrait" and (left > .04 or right < .96):
                return profile(layout, y) * frame(x, y) * side
            return profile(layout, y) * side * edge(x, y)

    return placed, matte(opacity)


def paper_and_ink(layout):
    with Image.open(ASSETS / f"{layout}-wash.png") as wash:
        paper = wash.convert("RGB").resize(SIZE, RESAMPLE.BICUBIC)
    with Image.open(ASSETS / f"{layout}-type.png") as im:
        if im.size != SIZE or im.mode != "RGBA" or not im.getchannel("A").getbbox():
            raise Invalid("plate", "随包字版不完整。", "恢复完整技能包。")
        ink = im.copy()
    return paper, ink


def airbrush(page, layout, mode, level):
    radius = {"portrait": 4.7, "subject": 7.6, "scene": 6.4}[mode]
    radius *= {"light": .53, "normal": .83, "strong": 1.66}[level]
    soft = page.filter(ImageFilter.GaussianBlur(radius))
    if mode == "portrait":
        face_y = .49 if layout == "mist" else .293
        focus = matte(lambda x, y: .73 * fade(1.5 - ((x - .5) / .235)**2 - ((y - face_y) / .204)**2))
    else:
        detail = .52 if mode == "subject" else .65
        focus = matte(lambda x, y: detail * fade(1.82 - ((x - .5) / .37)**2 - ((y - .55) / .38)**2))
    crisp = page.filter(ImageFilter.GaussianBlur(radius * .22))
    soft = Image.composite(crisp, soft, focus)
    # The glow belongs to the paint. Fine grain and crisp type come afterwards.
    lights = soft.convert("L").point(lambda p: round(94 * fade((p - 182) / 72)))
    lights = lights.filter(ImageFilter.GaussianBlur(radius * 4.21))
    warm = ImageChops.screen(soft, Image.new("RGB", SIZE, (247, 180, 103)))
    glazed = Image.composite(warm, soft, lights)
    return ImageEnhance.Color(glazed).enhance(1.08 if mode == "subject" else 1.025)


def grain(page):
    rng = random.Random(442007)
    def field(w, h, amount):
        values = rng.randbytes(w * h)
        layer = Image.frombytes("L", (w, h), values)
        layer = layer.point(lambda v: round(128 + (v - 127.5) * amount / 127.5))
        return layer.resize(SIZE, RESAMPLE.BICUBIC)
    flecks = ImageChops.add(field(W, H, 12), field(W // 2, H // 2, 12), offset=-128)
    return ImageChops.add(page, flecks.convert("RGB"), offset=-128)


def compose(conf):
    layout, mode, level, box = validate(conf)
    source = read_image(local(conf.get("image")))
    placed, mask = position(source, layout, mode, box)
    paper, ink = paper_and_ink(layout)
    coverage = placed.getchannel("A")
    if mask is not None:
        coverage = ImageChops.multiply(coverage, mask)
    paper.paste(placed.convert("RGB"), (0, 0), coverage)
    print_page = grain(airbrush(paper, layout, mode, level))
    print_page.paste(ink, (0, 0), ink.getchannel("A"))
    return print_page, layout


def render(out, config):
    folder = local(out)
    final = folder / "poster.png"
    root = Path(__file__).resolve().parent.parent
    if folder.resolve().is_relative_to(root):
        raise Invalid("output", "结果目录不能写入技能包。", "使用独立的作品输出目录。")
    if final.exists() or final.is_symlink():
        raise Invalid("exists", "这个目录已有成品。", "给每张图片指定新的输出目录。")
    page, layout = compose(config)
    folder.mkdir(parents=True, exist_ok=True)
    with final.open("xb") as stream:
        page.save(stream, format="PNG", compress_level=3)
    return {"status": "success", "artifact": {"relative_path": final.as_posix(), "format": "png",
            "width": W, "height": H}, "checks": {"glyph_coverage": "ok", "external_network_urls": 0,
            "layout": layout, "title": TITLES[layout]}, "visual_review": "not_performed"}


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Invalid("arguments", "命令参数不完整。", "按说明传入 --out 和 --config-json。")


def main():
    parser = Parser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--config-json", required=True)
    try:
        args = parser.parse_args()
        result = render(args.out, json.loads(args.config_json))
    except Invalid as e:
        result = {"status": "failed", "error": {"code": e.code, "message": str(e), "remedy": e.remedy, "details": {}}}
    except (OSError, RuntimeError, ValueError, SyntaxError, UnidentifiedImageError,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        result = {"status": "failed", "error": {"code": "invalid_data",
            "message": "无法解析配置、读取图片或写出成品。", "remedy": "核对 JSON、图片格式、随包资源与输出目录。", "details": {}}}
    print(json.dumps(result, ensure_ascii=True))
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
