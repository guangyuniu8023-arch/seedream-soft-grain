"""Compose a Seedream illustration with the supplied lettering plates. Offline only."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path, PureWindowsPath
import random
import sys
import warnings

from PIL import Image, ImageChops, ImageEnhance, ImageFilter, ImageDraw, ImageOps, UnidentifiedImageError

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


VERSION = "3.0.0"
EXPECTED = {
    "frost-type": "03735f713d354b5c84faf2f782a7d468e90eed1e768c844ca803ba3f84d49056",
    "frost-wash": "46888f9da8bec869c907d759157bf829a970205b1bae708d75164444c78fdbf3",
    "mist-type": "68aba1e3d2206ab4f7d3f7e4700b670d58ea7054e9a146f1d203f41ba7c02391",
    "mist-wash": "2563eaa62ed0aea8faaa55d7b57d8ac6e3169d5315d774fe15a4051868d85519",
    "night-type": "a3aecd9de414022017014fb85a761ceee02eb082a8288cc73b223e447d4b8af5",
    "night-wash": "b035297231f0003d017f06458bbde179c7372160d1a1ba63bc40fdfef2daabd5",
    "rose-type": "d9c98c8d750acc7f4929474d1666047611a329a3b7592f069c7acf0e180d3b71",
    "rose-wash": "1b2e1ac37cba5c86d575d8592ba4657f68b3112f3b8f047ea509117b63f70233",
}
TONES = {
    "rose": "由象牙粉过渡到莓果粉，主体背后有玫瑰色光雾，耳缘或物体上缘有蜜金逆光。",
    "night": "午夜靛蓝和柔蓝紫，发际或形体背后留一层蜂蜜色光雾，肩胸和下半幅压暗。",
    "mist": "上部雾青蓝，下部浅奶黄，柔软的暖光从左上漫入，暗部带淡青色。",
    "frost": "柔钴蓝到冰蓝色雾，底部浮着一层浅蓝柔光，金属和灯光有少量琥珀色亮点。",
}
POSES = {
    "subject": "完整主体居中，占画面高度约七成，四边留出干净色雾。保持真实结构、颜色、比例和朝向，弱化细碎纹理，去掉杂乱环境。",
    "portrait": "保留五官比例、眼神、发型、姿势和服饰。头顶离上边一成，脸在上半幅，肩胸自然延至下沿。眼睛略清楚，头发和衣料向背景柔软溶开。",
    "scene": "铺满画幅。保留原有地平线、光线、人物关系和环境透视，远景化入两三层低对比雾色，主体与关键动作完整可辨。",
}
VISUALS = (
    "单幅3:4竖版无字喷绘插画。只重绘本次附图。"
    "{details}。{pose}{tone}"
    "上世纪喷枪手绘质感，先将实拍细节归纳成饱满的大色团，弱化高频纹理。"
    "轮廓内外缓缓渗色，像隔着磨砂玻璃，受光薄边有奶油色光晕，仅留三至五处细小亮芯。"
    "在失焦形体上再铺清晰细密的随机银盐颗粒，阴影和留白同样可见。"
    "避免锐利硬边、线稿、平面剪影、塑料高光。"
    "整张画面仅含插画。清除原图中的文字及标识，不添加任何文字、字母、数字、符号、标签、界面、边框或拼图。"
)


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


def read_plate(layout, part):
    """Validate decoded pixels, independent of PNG compression and metadata."""
    name = f"{layout}-{part}"
    path = ASSETS / (name + ".png")
    expected = SIZE if part == "type" else (450, 600)
    mode = "RGBA" if part == "type" else "RGB"
    try:
        with Image.open(path, formats=["PNG"]) as src:
            if src.size != expected:
                raise ValueError()
            layer = src.convert(mode)
            if hashlib.sha256(layer.tobytes()).hexdigest() != EXPECTED[name]:
                raise ValueError()
    except (OSError, SyntaxError, ValueError):
        raise Invalid("plate", f"缺少正确的 {layout} 版式资源。", "请检查完整的技能包和素材目录，勿提交生成任务。") from None
    return layer


def paper_and_ink(layout):
    wash = read_plate(layout, "wash")
    return wash.resize(SIZE, RESAMPLE.BICUBIC), read_plate(layout, "type")


def check_ink(page, ink):
    """Verify every solid ink pixel, including microcopy and ornaments."""
    solid = ink.getchannel("A").point(lambda v: 255 if v == 255 else 0)
    diff = ImageChops.difference(page, ink.convert("RGB"))
    hits = solid.histogram()[255]
    if hits < 1000 or any(ImageChops.multiply(ch, solid).getbbox() for ch in diff.split()):
        raise Invalid("ink", "字版像素校验未通过。", "保留底图，核对版式资源与输出文件。")
    return hits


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


def glyph_rows(image):
    """Find repeated tall components on a shared baseline in the upper margin.

    A conservative check for large already-typeset titles, not text recognition.
    Small labels, a single skyline and grain should not be enough to reject art.
    """
    thumb = image.convert("RGB").resize((384, 512), RESAMPLE.LANCZOS)
    plane = thumb.crop((0, 0, 384, 200)).getchannel("G")
    width, height = plane.size

    def components(flags):
        found = []
        for start, value in enumerate(flags):
            if not value:
                continue
            stack = [start]
            flags[start] = 0
            l = r = start % width
            t = b = start // width
            area = 0
            while stack:
                i = stack.pop()
                x, y = i % width, i // width
                area += 1
                l, r, t, b = min(l, x), max(r, x), min(t, y), max(b, y)
                for nxt in (i - width, i + width, i - 1 if x else -1, i + 1 if x + 1 < width else -1):
                    if 0 <= nxt < len(flags) and flags[nxt]:
                        flags[nxt] = 0
                        stack.append(nxt)
            w, h = r - l + 1, b - t + 1
            if (t >= 4 and b < height - 1 and 16 <= h <= 67 and 3 <= w <= 1.8 * h
                    and .125 <= area / (w * h) <= .87):
                found.append((l, r, t, b, h))
        return found

    bands = []
    for threshold, light in ((202, True), (225, True), (122, False), (88, False)):
        bits = plane.point(lambda g: 1 if (g >= threshold) == light else 0)
        letters = components(bytearray(bits.tobytes()))
        for _, _, top, bottom, height0 in letters:
            matches = [s for s in letters if abs(s[3] - bottom) <= 3
                       and .62 <= s[4] / height0 <= 1.55]
            if len(matches) < 4 or min(x[0] for x in matches) > 80:
                continue
            span = max(x[1] for x in matches) - min(x[0] for x in matches)
            if span >= 82 and sum(s[1]-s[0] for s in matches) >= .49 * span:
                bands.append((bottom, len(matches), span))
    return bands


def header_warning(image):
    rows = glyph_rows(image)
    return (any(count >= 6 and span >= 129 for _, count, span in rows) or
            any(17 <= abs(a[0] - b[0]) <= 85 for a in rows for b in rows))


def compose(source, layout, mode, level, box):
    placed, mask = position(source, layout, mode, box)
    paper, ink = paper_and_ink(layout)
    coverage = placed.getchannel("A")
    if mask is not None:
        coverage = ImageChops.multiply(coverage, mask)
    paper.paste(placed.convert("RGB"), (0, 0), coverage)
    print_page = grain(airbrush(paper, layout, mode, level))
    print_page.paste(ink, (0, 0), ink.getchannel("A"))
    return print_page, ink


def photo_digest(path):
    obj = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 18), b""):
            obj.update(block)
    return obj.hexdigest()


def setup(out):
    folder = local(out)
    base = folder.resolve()
    root = Path(__file__).resolve().parent.parent
    if base.is_relative_to(root) or base == Path.cwd().resolve():
        raise Invalid("output", "结果目录必须独立。", "在工作区内为每个序号指定新的输出子目录。")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def write_file(folder, name, page):
    dest = folder / name
    if dest.exists() or dest.is_symlink():
        raise Invalid("exists", "此位置已有成品。", "使用现有结果或换一个全新的任务目录。")
    with dest.open("xb") as f:
        page.save(f, format="PNG", compress_level=3)
    return dest


def receipt(file, page, **info):
    return {"status": "success", "version": VERSION,
            "artifact": {"relative_path": file.as_posix(), "format": "png",
                         "width": page.width, "height": page.height},
            "checks": {"glyph_coverage": "ok", "external_network_urls": 0, **info},
            "visual_review": "not_performed"}


def proof(folder):
    # Print the same actual ink plates used for production. No external input.
    page = Image.new("RGB", (1014, 1440), "#eee9df")
    verified = {}
    for i, layout in enumerate(["night", "rose", "frost", "mist"]):
        paper, ink = paper_and_ink(layout)
        paper = grain(paper)
        paper.paste(ink, (0, 0), ink.getchannel("A"))
        verified[TITLES[layout]] = check_ink(paper, ink)
        page.paste(paper.resize((480, 640), RESAMPLE.LANCZOS),
                   (18 + (i % 2) * 498, 18 + (i // 2) * 658))
    # A one-time visible print number distinguishes a live print from a stock preview.
    stamp = str(random.SystemRandom().randrange(1000, 10000))
    draw = ImageDraw.Draw(page)
    for i, ink_color in enumerate(["#1e3058", "#a61740", "#5683b4", "#91b6b4"]):
        x = 44 + i * 42
        draw.ellipse((x, 1368, x + 31, 1399), fill=ink_color)
    small = Image.new("L", (40, 18), 0)
    ImageDraw.Draw(small).text((4, 1), stamp, fill=255)
    large = small.crop(small.getbbox()).resize((154, 48), RESAMPLE.NEAREST)
    page.paste("#20304c", (800, 1357, 954, 1405), large)
    draw.line((254, 1382, 753, 1382), fill="#a59b8f", width=2)
    path = write_file(folder, "type-proof.png", page)
    return receipt(path, page, kind="proof", print_number=stamp, verified_plates=verified)


def generate_prompt(layout, mode, details):
    if (not isinstance(details, str) or not 4 <= len(details.strip()) <= 320
            or any(c in details for c in "\r\n\0{}<>【】")):
        raise Invalid("details", "缺少简明的主体描述。", "描述当前图的主体、姿势、特征和环境，不要传入模板。")
    # Keep written copy out of the image request. The title comes from the plate only.
    if any(term in details.casefold() for term in
           ("标题", "标语", "题字", "主文案", "副文案", "排版", "海报", "花体", "衬线", "封面",
            "headline", "poster", "typography", "slogan", "caption", "serif",
            *[title.casefold() for title in TITLES.values()])):
        raise Invalid("copy", "主体描述混入了排字要求。", "仅描述照片本身，删去标题、文案和版式指令。")
    pose = POSES[mode]
    if mode == "portrait" and layout == "mist":
        pose = pose.replace("头顶离上边一成，脸在上半幅", "顶部三分之一留空，脸位于画幅中间")
    if mode == "scene":
        pose += {"mist": "最上方三分之一只画安静色雾，人物的头顶在画高38%以下。",
                 "frost": "主要景物在画高43%到82%之间，上方保留蓝色天光。",
                 "night": "人物面部完整地放在上半幅，压暗下半幅的繁杂细节。",
                 "rose": "重要形体居中，顶部和底部各五分之一留出粉色雾光。"}[layout]
    return VISUALS.format(details=details.strip().rstrip("。，."), pose=pose, tone=TONES[layout])


def plan(folder, conf):
    """One call per source before asking the host for any generations."""
    if set(conf) - {"image", "index", "layout", "mode", "details", "softness"}:
        raise Invalid("config", "预排参数有误。", "使用序号、原图、画面描述、版式、模式和可选柔焦强度。")
    idx = conf.get("index")
    if type(idx) is not int or idx <= 0:
        raise Invalid("index", "缺少正整数序号。", "按上传顺序从 1 开始编号。")
    layout, mode, level, _ = validate({k: v for k, v in conf.items() if k not in ("index", "details")})
    source = local(conf.get("image"))
    prompt = generate_prompt(layout, mode, conf.get("details"))
    with read_image(source) as visual:
        if visual.getchannel("A").getextrema()[1] < 36:
            raise Invalid("empty", "原图为空。", "选择可见的内容图。")
    # Both resources must be readable BEFORE the host submits a paid task.
    read_plate(layout, "wash")
    read_plate(layout, "type")
    state = {"version": VERSION, "index": idx, "layout": layout, "mode": mode,
             "softness": level, "source": photo_digest(source),
             "prompt_digest": hashlib.sha256(prompt.encode("utf-8")).hexdigest()}
    record = folder / "plan.json"
    if record.is_symlink() or (folder / "poster.png").exists():
        raise Invalid("exists", "任务目录已使用。", "每张原图对应单独的空目录。")
    if record.exists():
        if json.loads(record.read_text("utf-8")) != state:
            raise Invalid("conflict", "任务目录已对应其他图片或参数。", "另选独立的任务目录。")
    else:
        with record.open("x", encoding="utf-8") as f:
            json.dump(state, f, ensure_ascii=True)
    return {"status": "needs_background", "version": VERSION, "index": idx,
            "checks": {"plates": "ok", "layout": layout, "external_network_urls": 0},
            "background": {"reference_image": {"relative_path": source.as_posix()},
                           "prompt": prompt, "target_size": [W, H], "count": 1}}


def finish(folder, conf):
    idx = conf.get("index")
    background = conf.get("background")
    if (set(conf) - {"index", "background", "box", "softness", "image", "layout", "mode", "details"}
            or not isinstance(background, dict) or set(background) != {"image"}):
        raise Invalid("config", "续接参数有误。", "在对应的任务目录传回序号和本张无字插画。")
    record = folder / "plan.json"
    if not record.is_file() or record.is_symlink():
        raise Invalid("plan", "无法找到本项预排记录。", "沿用首次预排的输出目录，不要重复生图。")
    state = json.loads(record.read_text("utf-8"))
    if (not isinstance(state, dict) or state.get("version") != VERSION or type(idx) is not int
            or idx != state.get("index")
            or any(k in conf and state.get(k) != conf[k] for k in ("layout", "mode"))
            or ("image" in conf and photo_digest(local(conf["image"])) != state.get("source"))):
        raise Invalid("mismatch", "序号或原图与预排不一致。", "核对同一项的目录、序号和图片。")
    if (folder / "poster.png").exists():
        raise Invalid("exists", "该任务已经完成排版。", "确认原来的成品，不覆盖现有文件。")
    config = {"layout": state.get("layout"), "mode": state.get("mode"),
              "image": background["image"], "box": conf.get("box"),
              "softness": conf.get("softness", state.get("softness"))}
    layout, mode, level, box = validate(config)
    source = local(config["image"])
    with read_image(source) as visual:
        if photo_digest(source) == state.get("source"):
            raise Invalid("original", "收到的仍是原图。", "找回本项已生成的无字插画。")
        if header_warning(visual):
            raise Invalid("headline", "底图上方疑似已有大标题，已停止叠字。", "找回无字底图，勿将已有封面再次排版。")
        page, ink = compose(visual, layout, mode, level, box)
    count = check_ink(page, ink)
    final = write_file(folder, "poster.png", page)
    with Image.open(final) as saved:
        if saved.size != SIZE or saved.mode != "RGB" or check_ink(saved, ink) != count:
            raise Invalid("output", "写出的成品未通过复检。", "不要发布这张图。")
    return receipt(final, page, kind="poster", index=idx, layout=layout, title=TITLES[layout],
                   ink_verified=True, verified_solid_pixels=count)


def render(out, config):
    if not isinstance(config, dict):
        raise Invalid("config", "配置需要是一个对象。", "按示例传入参数。")
    folder = setup(out)
    if config == {"action": "proof"}:
        return proof(folder)
    if "background" in config:
        return finish(folder, config)
    return plan(folder, config)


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
    except (OSError, RuntimeError, ValueError, SyntaxError, KeyError, TypeError, UnidentifiedImageError,
            Image.DecompressionBombError, Image.DecompressionBombWarning):
        result = {"status": "failed", "error": {"code": "invalid_data",
            "message": "无法解析配置、读取图片或写出成品。", "remedy": "核对 JSON、图片格式、随包资源与输出目录。", "details": {}}}
    sys.stdout.reconfigure(encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return {"success": 0, "needs_background": 2, "failed": 1}[result["status"]]


if __name__ == "__main__":
    sys.exit(main())
