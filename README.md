# 柔焦颗粒海报

把一张照片做成带大幅英文花体或冰蓝手绘字的复古喷绘海报。**Seedream 5.5 负责重绘，精排版用透明字版固定每一笔、每一行和星芒的位置。** 默认一张照片对应一张 3:4 竖版海报。

[下载精排版](https://github.com/guangyuniu8023-arch/seedream-soft-grain/releases/latest/download/seedream-soft-grain.zip) · [下载纯指令版](https://github.com/guangyuniu8023-arch/seedream-soft-grain/releases/latest/download/seedream-soft-grain-native.zip) · [查看技能说明](SKILL.md) · [MIT 许可](LICENSE)

## 选一个版本导入

两个包使用相同的技能名 `seedream-soft-grain`。已有旧版时，请用所选 ZIP 更新原技能，再开一个新任务。支持从 GitHub 仓库导入的客户端可直接导入本仓库，默认是精排版。

| 版本 | 适合的客户端 | 标题如何完成 |
| --- | --- | --- |
| **精排版** | 能把生成图交给随包固定程序、支持 Python 3.10+ 和 Pillow 9.1+ 的端内 Agent | 先生成无字插画，按主体位置叠印预制字版，输出 1776 × 2368 PNG。默认四套标题的字形和拼写固定。 |
| **纯指令版** | 只能调用端内生图工具的 Agent | 无脚本。直接让 Seedream 5.5 参照母版生成整张海报。只能传一张图时使用详细排版描述。字形、拼写与位置可能有变化。 |

两个包都不含模型调用脚本，也不需要配置外部接口。生成由客户端提供模型权限和额度。精排版中的 [本地排版程序](scripts/render.py) 只处理已经生成的图片，不联网。无法在交付前排字时，精排版也能走直接生图流程。

## 四套母版

下图是印有标题和装饰的版式预览。生成时会把照片主体放进留白区。点击可查看大图。

| 晴天街景、日光人像 | 花束、宠物、礼物 |
| :---: | :---: |
| ![Dear Muse，朱红花体双行错落排列](references/mist.jpg) | ![Sweet Heart，酒红花体环抱主体](references/rose.jpg) |
| **Dear Muse** · 青蓝和奶黄，顶部双行大花体 | **Sweet Heart** · 玫瑰粉雾，上下双弧 |
| ![Blue Hour，奶油白花体置于下半幅](references/night.jpg) | ![DREAM IN BLUE，发光圆体和放射星](references/frost.jpg) |
| **Blue Hour** · 近景和夜景人像，标题落在肩胸下方 | **DREAM IN BLUE** · 车辆和雪景，手绘冰蓝字 |

## 直接这样说

选中技能后发图即可。多张照片按顺序分别处理。下列说法可以指定构图和文案。

- “把这张花束做成 Sweet Heart，酒红花体上下环抱，花束在正中间。”
- “这张演唱会照片用 Blue Hour，脸留在上半幅，奶油白大字排在黑外套上。”
- “照片分别做成海报，第一张用 Dear Muse，第二张用 DREAM IN BLUE。”
- “自定义标题为 Summer Wind，保留大写字母的长卷笔。”
- “只要无字的柔焦颗粒插画。”

精排版的四套字版是固定设计。自定文案、单独修改小字、改变画幅或要求无字时，交给 Seedream 5.5 直接绘制。若看不到大标题，先确认导入的版本和端内是否支持合成，再检查提交的图片是否为排好字的最终成品。

## 文件和授权

随包包含原创版式、渐变底色和预制字形。花体与衬线字的设计使用了 Ballet、Imperial Script 和 Bodoni Moda，另绘制了圆头字与星芒。包中没有字体程序、用户照片、原视频或凭据。请只把照片发给使用中的 Agent，无需公开到仓库。
