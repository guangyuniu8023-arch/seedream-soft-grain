# 柔焦颗粒海报 3.0

**从本仓库导入的是固定字版。** 端内 Agent 先检查随包素材，调用 Seedream 5.5 画无字插画，最后用透明字版叠印标题、小字和星芒。每张成品为 1776 × 2368 PNG。

[下载固定字版](https://github.com/guangyuniu8023-arch/seedream-soft-grain/releases/latest/download/seedream-soft-grain.zip) · [查看技能说明](SKILL.md) · [查看排版程序](scripts/render.py) · [MIT 许可](LICENSE)

## 第一次导入，先发“只验版”

用仓库或固定字版 ZIP 更新旧技能，在新任务里选中**柔焦颗粒海报 3.0 · 固定字版**，发这句话即可，不需要上传照片。

> 只验版，不要调用生图模型。

成功时会看到一张四格校样，左上 Blue Hour、右上 Sweet Heart、左下 DREAM IN BLUE、右下 Dear Muse。底边有四枚色点和本次四位编号。校样由程序在本地生成，不调用模型。它验证客户端能否运行程序并读取实际字版，不验证模型效果。

若出现生图确认卡、要求上传照片，或没有带编号的校样，请先取消这次生成，核对导入版本和客户端能否加载完整技能包并执行随包程序。仅复制一段说明无法完成字版合成。

## 正式制作

直接上传照片。多图时，Agent 先逐张判断主体、姿态、特征和环境，排版程序根据这些信息组装等量的无字插画提示词。端内支持为每项分别绑定图片和提示词时优先整批提交，否则独立提交。模型每项只画一张插画，按端内实际用量计费。各项按上传顺序交付。

| 夜景人像 · Blue Hour | 宠物与花束 · Sweet Heart |
| :---: | :---: |
| ![肩胸前的奶油白花体](references/night.jpg) | ![上下环抱的酒红花体](references/rose.jpg) |
| **车辆与蓝调场景 · DREAM IN BLUE** | **日光人像和街景 · Dear Muse** |
| ![冰蓝发光圆体](references/frost.jpg) | ![顶部错位朱红卷笔](references/mist.jpg) |

也可以明确说“宠物用 Sweet Heart，演唱会用 Blue Hour。先给我看这两张图的提示词，暂时不要生图”。初次生成前需要检查字版和底色。底图若已有大标题，或最终字版无法核对，固定字版流程会报告问题，不自动改用模型写字。

## 支持条件

固定字版需要端内可以运行随包固定程序，具备 Python 3.10+ 与 Pillow 9.1+，并能在交付前处理模型返回的图片。程序不联网，不调用模型，不使用密钥。源照片和生成任务由当前客户端处理，无需上传至 GitHub。

只能直接生图或要自定义文案与画幅的客户端，可单独选择[模型直出版](https://github.com/guangyuniu8023-arch/seedream-soft-grain/releases/latest/download/seedream-soft-grain-native.zip)。它有独立的技能名 `seedream-soft-grain-native`，完全无脚本。字体、拼写和位置取决于生成结果，不能执行固定字版验版。

## 验证范围

固定字版在读入时核对八份随包图像的像素。写出成品后，重新打开 PNG，检查字版中每个完全不透明的像素。顶端标题检查只识别部分排列规整的大字，不具备通用文字识别能力，仍需 Agent 复核内容、身份和遮挡。客户端对交付图的压缩、加标或重新裁切不在本程序内。

花体与衬线字的设计使用 Ballet、Imperial Script 和 Bodoni Moda，另绘制了圆头字与星芒。技能包不含字体文件、原视频、用户照片或凭据。
