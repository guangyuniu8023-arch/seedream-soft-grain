#!/usr/bin/env python3
"""Apply highlight diffusion and monochrome grain to one finished illustration."""
import argparse
import hashlib
import json
import math
from pathlib import Path, PureWindowsPath
import random
import sys

from PIL import Image, ImageChops, ImageFilter, ImageOps, PngImagePlugin

VERSION = "4.1.0"
STAMP = "soft-grain-finish"
RESAMPLE = Image.Resampling
BLUR = ImageFilter.GaussianBlur
LIMIT = 12_000_000


class Problem(Exception):
    def __init__(self, code, message, remedy):
        super().__init__(message)
        self.code = code
        self.remedy = remedy


class Parser(argparse.ArgumentParser):
    def error(self, message):
        raise Problem("arguments", "启动参数不完整。", "指定输出目录和一项完整的参数。")


def local(value):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise Problem("path", "缺少本地路径。", "请使用工作区内的相对路径。")
    win = PureWindowsPath(value)
    path = Path(value.replace("\\", "/"))
    if (win.anchor or ".." in win.parts or ":" in value
            or path == Path(".") or not path.resolve().is_relative_to(Path.cwd().resolve())):
        raise Problem("path", "路径超出当前工作区。", "请填入投放后得到的真实相对路径，用正斜线分隔。")
    return path


def parameters(raw):
    try:
        cfg = json.loads(raw)
    except (ValueError, RecursionError):
        raise Problem("json", "参数格式有误。", "请传入一个有效的 JSON 对象。") from None
    if (not isinstance(cfg, dict) or "title_box" not in cfg
            or set(cfg) - {"image", "index", "glow", "grain", "title_box"}):
        raise Problem("config", "缺少标题范围或有未知字段。", "只填序号、图像、标题范围和两项强度。无字时范围填 null。")
    idx = cfg.get("index")
    if type(idx) is not int or not 1 <= idx <= 999999:
        raise Problem("index", "缺少正确的序号。", "按素材顺序从 1 开始编号。")
    for field in ("glow", "grain"):
        value = cfg.setdefault(field, 50)
        if type(value) is not int or not 0 <= value <= 100:
            raise Problem("strength", "强度超出范围。", "柔光和颗粒分别使用 0 到 100 的整数。")
    box = cfg["title_box"]
    if box is not None:
        if (not isinstance(box, list) or len(box) != 4
                or not all(type(n) in (int, float) and 0 <= n <= 1 for n in box)
                or box[0] >= box[2] or box[1] >= box[3]):
            raise Problem("title_box", "标题范围无效。", "根据带字原稿填写左、上、右、下四个比例，范围 0 到 1。")
    return cfg


def read_source(path):
    if not path.is_file():
        raise Problem("missing", "没有找到原稿。", "核对该项实际投放路径，不要重新生图。")
    with Image.open(path, formats=["PNG", "JPEG", "WEBP"]) as im:
        if min(im.size) < 32 or im.width * im.height > LIMIT or getattr(im, "n_frames", 1) != 1:
            raise Problem("size", "需要单帧常规尺寸图像。", "建议用当前任务返回的 2K 原稿。")
        if STAMP in im.info:
            raise Problem("finished", "这张图已处理过。", "要改强度，请取回同次模型返回的未处理原稿。")
        oriented = ImageOps.exif_transpose(im)
        if "A" in oriented.getbands() or "transparency" in oriented.info:
            alpha = oriented.convert("RGBA").getchannel("A")
            if alpha.getextrema()[0] != 255:
                raise Problem("alpha", "原稿含透明区域。", "请选择同次任务中背景完整的满版图。")
        rgb = oriented.convert("RGB")
        rgb.info.clear()
        return rgb


def ramp(value):
    x = max(0.0, min(1.0, value))
    return x*x*(3.0-2.0*x)


def protect_ink(image, box):
    """Estimate strokes from local contrast in the observed title region, without OCR."""
    if box is None:
        return None
    w, h = image.size
    bounds = (int(w*box[0]), int(h*box[1]), math.ceil(w*box[2]), math.ceil(h*box[3]))
    patch = image.crop(bounds)
    if min(patch.size) < 3:
        raise Problem("title_box", "标题范围过小。", "框住全部笔画并稍留余量。")
    # Local contrast catches hairlines. A wider surround also protects the
    # interiors of heavier strokes and light ink crossing a pale object.
    def contrast(scale):
        ref = patch.filter(BLUR(max(2.0, min(w, h)*scale)))
        r, g, b = ImageChops.difference(patch, ref).split()
        return ImageChops.lighter(ImageChops.lighter(r, g), b)

    strength = ImageChops.lighter(contrast(.004), contrast(.031))
    core = strength.point([round(255*ramp((x-12)/24)) for x in range(256)])
    core = core.filter(ImageFilter.MaxFilter(3))
    if core.getextrema()[1] < 255:
        raise Problem("title_contrast", "所选区域内未找到足够清晰的笔画。", "请核对原稿的实际标题位置和可读性。")
    size = min(w, h)
    edge = core.filter(BLUR(max(.75, size * .001)))
    mask = ImageChops.lighter(core, edge)
    return bounds, mask


def diffuse(image, level, guard):
    """Diffuse the light already in the image. Keep shadows and distinct edges."""
    if not level:
        return image
    side = min(image.size)
    luminance = image.convert("L")
    # Diffusion is strongest on quiet surfaces. Thin contours keep their definition.
    detail = ImageChops.difference(luminance, luminance.filter(BLUR(max(.75, side*.0012))))
    mix = detail.point([round(level*2.35*(1-.77*ramp((v-4)/26))) for v in range(256)])
    soft = Image.composite(image.filter(BLUR(max(1, side*.0036))), image, mix)
    del mix
    # Remove letter strokes from the light source to avoid a halo around the title.
    # A broad pale face or bright sky must not act like a lamp. Prefer peaks
    # above their local surround, preserving a subtle veil on wide highlights.
    surround = luminance.filter(BLUR(max(2.0, side*.022)))
    peaks = ImageChops.subtract(luminance, surround).point([
        round(255*(.18+.82*ramp((v-2)/43))) for v in range(256)
    ])
    highlights = luminance.point([round(255*ramp((v-128)/111)) for v in range(256)])
    highlights = ImageChops.multiply(highlights, peaks)
    del surround, peaks
    if guard:
        bounds, mask = guard
        highlights.paste(0, bounds, mask)
    small = max(1.0, side / 480.0)
    dims = tuple(max(1, round(n/small)) for n in image.size)
    bright = Image.composite(image, Image.new("RGB", image.size), highlights)
    bright = bright.resize(dims, RESAMPLE.BOX)
    del highlights
    near = bright.filter(BLUR(max(1.0, side*.010/small)))
    far = bright.filter(BLUR(max(2.0, side*.036/small)))
    light = Image.blend(near, far, .43).resize(image.size, RESAMPLE.BILINEAR)
    # Screen with the local light colour, rolling off smoothly near white.
    amount = luminance.point([round(level*2.38*(1-.8*ramp((v-123)/126))) for v in range(256)])
    keep = detail.point([round(255*(1-.54*ramp((v-4)/25))) for v in range(256)])
    amount = ImageChops.multiply(amount, keep)
    return Image.composite(ImageChops.screen(soft, light), soft, amount)


def texture(image, level, seed):
    """Two independent grain scales. Use the same lightness offset in all channels."""
    if not level:
        return image
    rng = random.Random(seed)
    side = min(image.size)

    def field(scale, amplitude):
        ratio = min(1.0, scale/side)
        w, h = (max(1, round(n*ratio)) for n in image.size)
        plane = Image.frombytes("L", (w, h), rng.randbytes(w*h))
        if plane.size != image.size:
            plane = plane.resize(image.size, RESAMPLE.BILINEAR)
        return plane.point([128+round((v-127.5)*amplitude*level/6375) for v in range(256)])

    fine = field(1580, 10)
    flecks = field(670, 10)
    noise = ImageChops.add(fine, flecks, offset=-128)
    del fine, flecks
    weight = image.convert("L").point([
        round(255*ramp(min(v, 255-v)/34)*(.78+.22*ramp(min(v, 255-v)/80))) for v in range(256)
    ])
    noise = Image.composite(noise, Image.new("L", image.size, 128), weight)
    return ImageChops.add(image, noise.convert("RGB"), offset=-128)


def apply_finish(source, cfg):
    guard = protect_ink(source, cfg["title_box"])
    # Reuse the same noise field for every strength preview of this artwork.
    thumb = source.resize((32, 32), RESAMPLE.BOX).tobytes()
    seed = int.from_bytes(hashlib.sha256(thumb).digest()[:8], "big")
    result = texture(diffuse(source, cfg["glow"], guard), cfg["grain"], seed)
    if guard:
        box, mask = guard
        if result is not source:
            result.paste(source.crop(box), box, mask)
    return result, guard


def verify(path, source, expected, guard):
    with Image.open(path) as saved:
        if (saved.format != "PNG" or saved.size != source.size or saved.mode != "RGB"
                or saved.info.get(STAMP) != VERSION or ImageChops.difference(saved, expected).getbbox()):
            raise Problem("verify", "写入后的图像校验未通过。", "请保留原稿，检查输出目录与可用空间。")
        if not guard:
            return 0
        box, mask = guard
        hard = mask.point([0]*255+[255])
        delta = ImageChops.difference(saved.crop(box), source.crop(box))
        if ImageChops.multiply(delta, hard.convert("RGB")).getbbox():
            raise Problem("ink", "检测到受保护笔画发生改变。", "请保留原稿并核查标题区域。")
        return mask.histogram()[255]


def run():
    p = Parser(add_help=False)
    p.add_argument("--out", required=True)
    p.add_argument("--config-json", required=True)
    args = p.parse_args()
    cfg = parameters(args.config_json)
    folder = local(args.out)
    path = local(cfg.get("image"))
    if folder.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
        raise Problem("folder", "输出目录位于技能包内。", "请在工作区另建本次任务的独立输出目录。")
    output = folder / ("poster-%03d.png" % cfg["index"])
    if output.exists() or output.is_symlink():
        raise Problem("exists", "该序号已有文件。", "请使用已有结果或为本次调节选择新的输出目录。")
    original = read_source(path)
    result, guard = apply_finish(original, cfg)
    folder.mkdir(parents=True, exist_ok=True)
    meta = PngImagePlugin.PngInfo()
    meta.add_text(STAMP, VERSION)
    with output.open("xb") as stream:
        result.save(stream, format="PNG", pnginfo=meta, compress_level=3)
    count = verify(output, original, result, guard)
    return {"status": "success", "version": VERSION, "index": cfg["index"],
            "artifact": {"relative_path": output.as_posix(), "format": "png",
                         "width": original.width, "height": original.height},
            "checks": {"external_network_urls": 0, "glyph_coverage": "ok",
                       "text_drawn": False, "protected_pixels": count, "pixels_verified": True,
                       "glow": cfg["glow"], "grain": cfg["grain"]},
            "visual_review": "not_performed"}


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        receipt = run()
    except Problem as exc:
        receipt = {"status": "failed", "error": {"code": exc.code, "message": str(exc),
                   "remedy": exc.remedy, "details": {}}}
    except (OSError, ValueError, SyntaxError, RuntimeError, OverflowError,
            MemoryError, Image.DecompressionBombError):
        receipt = {"status": "failed", "error": {"code": "image_io",
                   "message": "图像读写失败。", "remedy": "请核对本项的原稿格式、工作区路径和可用空间。",
                   "details": {}}}
    print(json.dumps(receipt, ensure_ascii=False))
    sys.exit(0 if receipt["status"] == "success" else 1)
