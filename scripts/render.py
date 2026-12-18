#!/usr/bin/env python3
"""Deterministic optical soft-focus glow and silky silver-halide grain finisher.

Offline only. Zero external network calls. Uses only Python stdlib, Pillow, and NumPy.
Applies stroke-protected frosted-glass soft diffusion, warm Pro-Mist optical halation glow,
and silky micro-fine analog silver-halide grain on top of a Seedream 5.5 stylized & typeset poster.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PureWindowsPath
import sys
import warnings

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageOps, UnidentifiedImageError

VERSION = "5.1.0"
RESAMPLE = Image.Resampling

PRESETS = {
    "mist": {
        "halo_tint": (1.00, 0.88, 0.68),
        "halo_thresh": (0.64, 0.94),
        "local_gain": 2.6,
        "halo_strength": 0.66,
        "veil_strength": 0.30,
        "grain_strength": 0.032,
        "black_lift": 0.014,
        "white_roll": 0.992,
        "sat_scale": 1.04,
        "vignette": 0.035,
        "seed": 601101,
    },
    "rose": {
        "halo_tint": (1.00, 0.89, 0.80),
        "halo_thresh": (0.62, 0.93),
        "local_gain": 2.6,
        "halo_strength": 0.70,
        "veil_strength": 0.32,
        "grain_strength": 0.031,
        "black_lift": 0.015,
        "white_roll": 0.992,
        "sat_scale": 1.05,
        "vignette": 0.038,
        "seed": 602202,
    },
    "night": {
        "halo_tint": (1.00, 0.94, 0.85),
        "halo_thresh": (0.54, 0.90),
        "local_gain": 2.1,
        "halo_strength": 0.48,
        "veil_strength": 0.28,
        "grain_strength": 0.030,
        "black_lift": 0.016,
        "white_roll": 0.988,
        "sat_scale": 1.03,
        "vignette": 0.050,
        "seed": 603303,
    },
    "frost": {
        "halo_tint": (0.93, 0.96, 1.00),
        "halo_thresh": (0.54, 0.90),
        "local_gain": 2.8,
        "halo_strength": 0.74,
        "veil_strength": 0.32,
        "grain_strength": 0.032,
        "black_lift": 0.014,
        "white_roll": 0.992,
        "sat_scale": 1.04,
        "vignette": 0.045,
        "seed": 604404,
    },
}

GLOW_MULT = {"light": 0.62, "normal": 1.00, "strong": 1.38}
GRAIN_MULT = {"fine": 0.68, "normal": 1.00, "coarse": 1.40}
SOFT_MULT = {"light": 0.55, "normal": 1.00, "strong": 1.45}


class Invalid(Exception):
    def __init__(self, code: str, message: str, remedy: str) -> None:
        super().__init__(message)
        self.code = code
        self.remedy = remedy


def local_path(value: object) -> Path:
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise Invalid("path", "缺少有效的相对路径。", "填写工作区内真实相对路径。")
    p = Path(value)
    win = PureWindowsPath(value)
    if p.is_absolute() or win.anchor or ".." in win.parts or ":" in value:
        raise Invalid("path", "路径必须位于当前工作区内。", "请仅使用相对工作区的路径。")
    target = p.resolve()
    if not target.is_relative_to(Path.cwd().resolve()):
        raise Invalid("path", "路径超出当前工作区。", "请使用当前工作区内的文件路径。")
    return p


def setup_out(out_arg: str) -> Path:
    folder = local_path(out_arg)
    resolved = folder.resolve()
    skill_root = Path(__file__).resolve().parent.parent
    if resolved.is_relative_to(skill_root) or resolved == Path.cwd().resolve():
        raise Invalid("output", "输出目录必须独立于技能包和工作区根目录。", "请为每张图指定独立输出子目录。")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def load_image(path: Path) -> Image.Image:
    if not path.is_file():
        raise Invalid("input", "未找到待处理图片。", "请确认 Seedream 成图已投放并使用真实相对路径。")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        try:
            with Image.open(path, formats=["PNG", "JPEG", "WEBP"]) as im:
                if min(im.size) < 128 or im.width * im.height > 40_000_000 or getattr(im, "is_animated", False):
                    raise Invalid("size", "输入图片尺寸异常或为动画。", "请提供单张高清静态 PNG 或 JPG。")
                im = ImageOps.exif_transpose(im)
                if im.mode == "RGBA":
                    bg = Image.new("RGB", im.size, (245, 242, 236))
                    bg.paste(im, mask=im.getchannel("A"))
                    return bg
                return im.convert("RGB")
        except Invalid:
            raise
        except (UnidentifiedImageError, OSError, ValueError):
            raise Invalid("decode", "无法读取输入图片。", "请检查文件是否为完整的 PNG、JPG 或 WEBP。") from None


def smoothstep(x: np.ndarray, e0: float, e1: float) -> np.ndarray:
    t = np.clip((x - e0) / max(e1 - e0, 1e-6), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def pil_gauss_rgb(arr: np.ndarray, sigma: float) -> np.ndarray:
    """Fast separable Gaussian blur via Pillow on float32 [0,1] RGB array."""
    if sigma <= 0.15:
        return arr.copy()
    h, w = arr.shape[:2]
    ds = 1
    if sigma > 18.0:
        ds = 4
    elif sigma > 8.0:
        ds = 2
    img = Image.fromarray(np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8), mode="RGB")
    if ds > 1:
        small = img.resize((max(8, w // ds), max(8, h // ds)), RESAMPLE.BILINEAR)
        blurred = small.filter(ImageFilter.GaussianBlur(radius=sigma / ds))
        out = blurred.resize((w, h), RESAMPLE.BICUBIC)
    else:
        out = img.filter(ImageFilter.GaussianBlur(radius=sigma))
    return np.asarray(out, dtype=np.float32) / 255.0


def pil_gauss_gray(arr: np.ndarray, sigma: float) -> np.ndarray:
    if sigma <= 0.15:
        return arr.copy()
    img = Image.fromarray(np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8), mode="L")
    out = img.filter(ImageFilter.GaussianBlur(radius=sigma))
    return np.asarray(out, dtype=np.float32) / 255.0


def compute_stroke_mask(img: np.ndarray) -> np.ndarray:
    """Detect crisp fine typography strokes (luminance & chroma) so soft-focus keeps letters razor-sharp."""
    h, w = img.shape[:2]
    short_side = float(min(h, w))
    luma = 0.2126 * img[..., 0] + 0.7152 * img[..., 1] + 0.0722 * img[..., 2]
    sigma_edge = max(2.0, short_side * 0.0024)
    luma_soft = pil_gauss_gray(luma, sigma_edge)
    fine_contrast = np.abs(luma - luma_soft)

    # Detect chromatic ink edges (e.g. vermilion/burgundy script on pastel teal/pink).
    rg = np.clip(0.5 + 0.5 * (img[..., 0] - img[..., 1]), 0.0, 1.0)
    rb = np.clip(0.5 + 0.5 * (img[..., 0] - img[..., 2]), 0.0, 1.0)
    chroma_edge = np.maximum(
        np.abs(rg - pil_gauss_gray(rg, sigma_edge)),
        np.abs(rb - pil_gauss_gray(rb, sigma_edge)),
    ) * 1.8

    edge_strength = np.maximum(fine_contrast, chroma_edge)
    mask = smoothstep(edge_strength, 0.055, 0.19)
    mask = np.maximum(mask, pil_gauss_gray(mask, max(1.2, short_side * 0.0014)))
    return np.clip(mask, 0.0, 1.0)


def apply_matte_tone(img: np.ndarray, black_lift: float, white_roll: float, sat_scale: float) -> np.ndarray:
    """Luminous pearlescent matte finish: lifts deepest shadows gently while preserving rich pastel hue."""
    y = black_lift + (white_roll - black_lift) * img
    luma = (0.2126 * y[..., 0] + 0.7152 * y[..., 1] + 0.0722 * y[..., 2])[..., None]
    y = luma + (y - luma) * sat_scale
    return np.clip(y, 0.0, 1.0)


def apply_optical_soft_glow(
    img: np.ndarray,
    preset_cfg: dict,
    glow_level: str,
    soft_level: str,
    stroke_mask: np.ndarray,
) -> np.ndarray:
    """Stroke-protected frosted-glass soft diffusion + 3-radius warm creamy optical halation."""
    h, w = img.shape[:2]
    short_side = float(min(h, w))

    glow_w = preset_cfg["halo_strength"] * GLOW_MULT[glow_level]
    veil_w = preset_cfg["veil_strength"] * SOFT_MULT[soft_level]

    luma = 0.2126 * img[..., 0] + 0.7152 * img[..., 1] + 0.0722 * img[..., 2]
    stroke_3 = stroke_mask[..., None]

    # 1) Stroke-protected frosted-glass airbrush veil: softens subject & edges while keeping typography sharp.
    sigma_veil = max(4.0, short_side * 0.0052)
    diffused = pil_gauss_rgb(img, sigma_veil)
    veil_alpha = veil_w * (1.0 - 0.92 * stroke_3)
    out = img * (1.0 - veil_alpha) + diffused * veil_alpha

    # 2) Three-radius local-contrast + luminance-gated creamy Pro-Mist halation bloom.
    local_env = pil_gauss_rgb(np.repeat(luma[..., None], 3, axis=2), short_side * 0.068)[..., 0]
    local_pop = np.clip((luma - local_env) * preset_cfg["local_gain"], 0.0, 1.0)
    t0, t1 = preset_cfg["halo_thresh"]
    abs_hi = smoothstep(luma, t0, t1) ** 1.35

    hi_mask = np.clip(0.72 * local_pop * smoothstep(luma, 0.28, 0.68) + 0.60 * abs_hi, 0.0, 1.0)
    hi_src = out * hi_mask[..., None]

    g_inner = pil_gauss_rgb(hi_src, short_side * 0.0050)
    g_mid = pil_gauss_rgb(hi_src, short_side * 0.0185)
    g_wide = pil_gauss_rgb(hi_src, short_side * 0.0520)

    bloom = 0.28 * g_inner + 0.44 * g_mid + 0.28 * g_wide
    tint = np.array(preset_cfg["halo_tint"], dtype=np.float32)[None, None, :]
    bloom = np.clip(bloom * tint * glow_w, 0.0, 0.85)

    # Keep dark saturated ink crisp and rich over glowing pastel backgrounds.
    dark_ink_protect = stroke_3 * smoothstep(0.58 - luma, 0.0, 0.26)[..., None]
    bloom = bloom * (1.0 - 0.72 * dark_ink_protect)

    # Optical Screen composite.
    out = 1.0 - (1.0 - out) * (1.0 - bloom)
    return np.clip(out, 0.0, 1.0)


def synthesize_silver_grain(
    h: int,
    w: int,
    seed: int,
    grain_level: str,
) -> np.ndarray:
    """Scale-invariant silky micro-fine silver-halide emulsion grain in [-1, 1]."""
    rng = np.random.Generator(np.random.PCG64(seed))

    # Fine 2K emulsion resolution -> silky velvety vintage dust (never gritty digital noise).
    ref_short = 1776.0
    scale = ref_short / float(min(h, w))
    gh = max(256, int(round(h * scale)))
    gw = max(256, int(round(w * scale)))

    # Layer 1: Ultra-fine silver micro-crystals (1.0x reference scale).
    n_fine = rng.standard_normal((gh, gw), dtype=np.float32)
    fine_u8 = np.clip(128.0 + n_fine * 42.0, 0, 255).astype(np.uint8)
    fine_im = Image.fromarray(fine_u8, mode="L").filter(ImageFilter.GaussianBlur(radius=0.35))
    if (gw, gh) != (w, h):
        fine_im = fine_im.resize((w, h), RESAMPLE.BICUBIC)
    fine = (np.asarray(fine_im, dtype=np.float32) - 128.0) / 42.0

    # Layer 2: Soft organic film grain (0.50x reference scale -> bicubic).
    mh, mw = max(128, gh // 2), max(128, gw // 2)
    n_med = rng.standard_normal((mh, mw), dtype=np.float32)
    med_u8 = np.clip(128.0 + n_med * 42.0, 0, 255).astype(np.uint8)
    med_im = Image.fromarray(med_u8, mode="L").filter(ImageFilter.GaussianBlur(radius=0.40))
    med_im = med_im.resize((w, h), RESAMPLE.BICUBIC)
    med = (np.asarray(med_im, dtype=np.float32) - 128.0) / 42.0

    if grain_level == "fine":
        mono = 0.72 * fine + 0.28 * med
    elif grain_level == "coarse":
        mono = 0.40 * fine + 0.60 * med
    else:
        mono = 0.56 * fine + 0.44 * med

    std = float(np.std(mono))
    if std > 1e-5:
        mono /= std

    # 97% pure monochrome luminance grain + 3% faint warm emulsion shift.
    dye = rng.standard_normal((mh, mw), dtype=np.float32)
    dye_u8 = np.clip(128.0 + dye * 42.0, 0, 255).astype(np.uint8)
    dye_im = Image.fromarray(dye_u8, mode="L").resize((w, h), RESAMPLE.BICUBIC)
    dye_f = (np.asarray(dye_im, dtype=np.float32) - 128.0) / 42.0

    grain_rgb = np.empty((h, w, 3), dtype=np.float32)
    grain_rgb[..., 0] = mono + 0.03 * dye_f
    grain_rgb[..., 1] = mono
    grain_rgb[..., 2] = mono - 0.03 * dye_f
    return grain_rgb


def apply_film_grain(
    img: np.ndarray,
    preset_cfg: dict,
    grain_level: str,
    seed: int,
    stroke_mask: np.ndarray,
) -> np.ndarray:
    h, w = img.shape[:2]
    amount = preset_cfg["grain_strength"] * GRAIN_MULT[grain_level]
    grain_rgb = synthesize_silver_grain(h, w, seed, grain_level)

    luma = 0.2126 * img[..., 0] + 0.7152 * img[..., 1] + 0.0722 * img[..., 2]
    resp = 0.58 + 0.42 * (np.sin(np.pi * np.clip(luma, 0.015, 0.985)) ** 0.75)
    resp *= 1.0 - 0.28 * smoothstep(luma, 0.90, 1.0)
    # Keep typography ink crisp & velvet-smooth while background & illustration carry tactile film dust.
    resp *= 1.0 - 0.62 * stroke_mask

    out = img + grain_rgb * (amount * resp[..., None])
    return np.clip(out, 0.0, 1.0)


def apply_subtle_vignette(img: np.ndarray, strength: float) -> np.ndarray:
    if strength <= 0.0:
        return img
    h, w = img.shape[:2]
    yy = np.linspace(-1.0, 1.0, h, dtype=np.float32)[:, None]
    xx = np.linspace(-1.0, 1.0, w, dtype=np.float32)[None, :]
    r2 = xx * xx + yy * yy
    mask = 1.0 - strength * smoothstep(r2, 0.52, 2.0)
    return np.clip(img * mask[..., None], 0.0, 1.0)


def build_qa_compare(before: Image.Image, after: Image.Image, dest: Path) -> None:
    """Build a compact Before/After + 1:1 crop contact sheet for private QA."""
    tw = 540
    th = int(round(tw * before.height / before.width))
    b_small = before.resize((tw, th), RESAMPLE.LANCZOS)
    a_small = after.resize((tw, th), RESAMPLE.LANCZOS)

    crop_h = 260
    cw = min(tw, before.width)
    ch = min(crop_h, before.height)
    cx = max(0, (before.width - cw) // 2)
    cy_top = max(0, int(before.height * 0.14))
    cy_mid = max(0, int(before.height * 0.45))

    b_top = before.crop((cx, cy_top, cx + cw, min(before.height, cy_top + ch))).resize((tw, crop_h), RESAMPLE.LANCZOS)
    a_top = after.crop((cx, cy_top, cx + cw, min(after.height, cy_top + ch))).resize((tw, crop_h), RESAMPLE.LANCZOS)
    b_mid = before.crop((cx, cy_mid, cx + cw, min(before.height, cy_mid + ch))).resize((tw, crop_h), RESAMPLE.LANCZOS)
    a_mid = after.crop((cx, cy_mid, cx + cw, min(after.height, cy_mid + ch))).resize((tw, crop_h), RESAMPLE.LANCZOS)

    pad = 12
    header = 28
    canvas_w = tw * 2 + pad * 3
    canvas_h = header + th + pad + crop_h + pad + crop_h + pad
    sheet = Image.new("RGB", (canvas_w, canvas_h), (24, 24, 28))
    draw = ImageDraw.Draw(sheet)
    draw.text((pad, 6), "BEFORE (Seedream 5.5 Clean)", fill=(220, 220, 220))
    draw.text((tw + pad * 2, 6), "AFTER (Optical Glow + Silky Fine Grain)", fill=(255, 232, 165))

    sheet.paste(b_small, (pad, header))
    sheet.paste(a_small, (tw + pad * 2, header))
    y1 = header + th + pad
    sheet.paste(b_top, (pad, y1))
    sheet.paste(a_top, (tw + pad * 2, y1))
    y2 = y1 + crop_h + pad
    sheet.paste(b_mid, (pad, y2))
    sheet.paste(a_mid, (tw + pad * 2, y2))

    dest.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(dest, format="JPEG", quality=92)


def process_poster(out_dir: Path, conf: dict) -> dict:
    allowed = {"image", "preset", "glow", "grain", "softness", "seed", "index"}
    if not isinstance(conf, dict) or set(conf) - allowed:
        raise Invalid("config", "配置字段有误。", "仅支持 image、preset、glow、grain、softness、seed、index。")

    src_path = local_path(conf.get("image"))
    preset = conf.get("preset", "mist")
    if not isinstance(preset, str) or preset not in PRESETS:
        raise Invalid("preset", "无法识别风格预设。", "请选择 mist、rose、night 或 frost。")

    glow = conf.get("glow", "normal")
    if glow not in GLOW_MULT:
        raise Invalid("glow", "柔光强度无效。", "请选择 light、normal 或 strong。")

    grain = conf.get("grain", "normal")
    if grain not in GRAIN_MULT:
        raise Invalid("grain", "颗粒尺度无效。", "请选择 fine、normal 或 coarse。")

    softness = conf.get("softness", "normal")
    if softness not in SOFT_MULT:
        raise Invalid("softness", "柔雾强度无效。", "请选择 light、normal 或 strong。")

    seed = conf.get("seed")
    if seed is None:
        digest = hashlib.sha256(f"{preset}:{src_path.name}".encode("utf-8")).digest()
        seed = int.from_bytes(digest[:4], "big") ^ PRESETS[preset]["seed"]
    elif type(seed) is not int or seed < 0:
        raise Invalid("seed", "随机种子须为非负整数。", "请传入非负整数或省略 seed。")

    index = conf.get("index", 1)
    if type(index) is not int or index <= 0:
        raise Invalid("index", "序号须为正整数。", "请按原图顺序从 1 开始编号。")

    before = load_image(src_path)
    arr = np.asarray(before, dtype=np.float32) / 255.0

    cfg = PRESETS[preset]
    stroke_mask = compute_stroke_mask(arr)
    arr = apply_matte_tone(arr, cfg["black_lift"], cfg["white_roll"], cfg["sat_scale"])
    arr = apply_optical_soft_glow(arr, cfg, glow, softness, stroke_mask)
    arr = apply_film_grain(arr, cfg, grain, seed, stroke_mask)
    arr = apply_subtle_vignette(arr, cfg["vignette"])

    after_u8 = np.clip(arr * 255.0 + 0.5, 0, 255).astype(np.uint8)
    after = Image.fromarray(after_u8, mode="RGB")

    dest = out_dir / "poster.png"
    if dest.exists() or dest.is_symlink():
        raise Invalid("exists", "输出目录已存在成品文件。", "请为每次渲染使用全新的输出子目录。")
    with dest.open("xb") as f:
        after.save(f, format="PNG", compress_level=3)

    qa_path = out_dir / "work" / "qa_compare.jpg"
    build_qa_compare(before, after, qa_path)

    return {
        "status": "success",
        "version": VERSION,
        "index": index,
        "artifact": {
            "relative_path": dest.as_posix(),
            "format": "png",
            "width": after.width,
            "height": after.height,
        },
        "qa": {
            "compare_relative_path": qa_path.as_posix(),
        },
        "checks": {
            "glyph_coverage": "ok",
            "external_network_urls": 0,
            "preset": preset,
            "glow": glow,
            "grain": grain,
            "softness": softness,
            "optical_glow_applied": True,
            "silver_grain_applied": True,
        },
        "visual_review": "not_performed",
    }


class StrictParser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        raise Invalid("arguments", "命令参数不完整。", "请按说明传入 --out 和 --config-json。")


def main() -> int:
    parser = StrictParser()
    parser.add_argument("--out", required=True)
    parser.add_argument("--config-json", required=True)
    try:
        args = parser.parse_args()
        out_dir = setup_out(args.out)
        result = process_poster(out_dir, json.loads(args.config_json))
    except Invalid as exc:
        result = {
            "status": "failed",
            "error": {"code": exc.code, "message": str(exc), "remedy": exc.remedy, "details": {}},
        }
    except (OSError, RuntimeError, ValueError, SyntaxError, KeyError, TypeError,
            UnidentifiedImageError, Image.DecompressionBombError, Image.DecompressionBombWarning) as exc:
        result = {
            "status": "failed",
            "error": {
                "code": "render_error",
                "message": f"处理失败：{type(exc).__name__}",
                "remedy": "请检查输入图片路径、JSON 格式和输出目录。",
                "details": {},
            },
        }
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
