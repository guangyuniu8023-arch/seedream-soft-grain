# 固定脚本输入与运行契约（`scripts/render.py`）

第二阶段采用唯一固定脚本 `scripts/render.py`（100% 离线，仅依赖端内沙箱预装的 Python 3.10+ 标准库、`Pillow` 与 `NumPy`，零外链、零额外依赖安装），负责将 Seedream 5.5 产出的干净风格化排字海报，确定性地加工为统一质感的柔焦颗粒海报。

## 1. 唯一固定命令

工作目录固定为当前工作区（`.`），所有路径必须为相对工作区的真实路径（禁止绝对路径、`..`、素材代号或 URL）：

```text
python3 '<包路径>/scripts/render.py' --out '<本项独立输出目录>' --config-json '<JSON配置对象>'
```

- Bash 外层用单引号包裹路径与 JSON；JSON 字符串统一使用双引号；若 JSON 内出现英文单引号 `'`，在 Bash 单引号层写作 `'\''`。
- 每张图必须使用独立的输出子目录（如 `out/item-01`、`out/item-02`），且不能位于技能包内部或工作区根目录本身。

## 2. `--config-json` 字段说明

| 字段 | 必填 | 类型 | 默认值 | 说明 |
| :--- | :--- | :--- | :--- | :--- |
| `image` | 是 | `string` | — | 第一阶段 Seedream 5.5 生成并投放到工作区的相对路径（PNG / JPG / WEBP） |
| `preset` | 否 | `string` | `"mist"` | 预设名称，与第一阶段一致：`"mist"`、`"rose"`、`"night"`、`"frost"` |
| `index` | 否 | `int` | `1` | 原图顺序号（从 1 开始的正整数），用于批量结果核对 |
| `glow` | 否 | `string` | `"normal"` | 光学 Pro-Mist 柔光强度：`"light"` / `"normal"` / `"strong"` |
| `grain` | 否 | `string` | `"normal"` | 多尺度银盐胶片颗粒粗细：`"fine"` / `"normal"` / `"coarse"` |
| `softness` | 否 | `string` | `"normal"` | 笔画保护柔和微雾强度：`"light"` / `"normal"` / `"strong"` |
| `seed` | 否 | `int` | 自动确定性哈希 | 可选非负整数随机种子，省略时按预设与文件名自动确定性计算 |

## 3. 光学处理管线说明（全自动，零裁切、零变形）

1. **复古哑光纸面影调**：轻抬极暗部黑位、柔和收束高光肩部、微调中间调粉雾感，统一画面印刷底色。
2. **笔画保护微雾与三半径光学柔光（Pro-Mist Halation）**：
   - 自动检测高反差纤细文字笔画（含亮度与色度反差），大幅保护文字核心清晰度；
   - 基于局部对比度与亮度双门控提取受光边缘、星点高光与暗底亮字，叠加内/中/广三半径柔和光晕并通过光学 Screen 混合，既不会把浅色渐变底洗白，又能让高光、发丝逆光与发光圆体呈现自然柔和的漫反射光晕。
3. **尺度不变三层银盐胶片颗粒**：按固定 35mm 虚拟乳剂尺度合成细晶粒 + 中有机团簇 + 极淡棉纸肌理（95% 纯亮度单色颗粒，杜绝数码彩色杂点），按胶片 D-log-E 密度曲线分布并对纤细字形做适度保护，确保 1K/2K/4K 与多张批量成品颗粒质感完全一致。

## 4. `stdout` 单 JSON 状态与错误码

- **`status: "success"`（退出码 `0`）**：
  - `artifact.relative_path`：最终高清 PNG 路径（`<out>/poster.png`），**唯一允许正式发布的文件**；
  - `qa.compare_relative_path`：前后对比与 1:1 局部细节质检图（`<out>/work/qa_compare.jpg`），**仅供私下质检，严禁发布**；
  - `checks`：包含 `glyph_coverage: "ok"`、`external_network_urls: 0`、`optical_glow_applied: true`、`silver_grain_applied: true`。
- **`status: "failed"`（退出码 `1`）**：
  - 返回 `error.code`（`path`、`output`、`input`、`size`、`decode`、`config`、`preset`、`glow`、`grain`、`softness`、`seed`、`index`、`exists`、`arguments`、`render_error`）、`error.message` 与 `error.remedy`；
  - 仅按明确原因修正路径或 JSON 参数并更换全新输出目录重跑最多 1 次，不得重跑 Seedream 生图。
