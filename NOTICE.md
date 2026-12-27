# 真实的骑马 1.1.3 · 修改与许可说明

**SPDX-License-Identifier: LGPL-3.0-only**

This is a modified version of Horsing Around 0.8.1 by GabePurc (Blintzbug), ported to the NetEase Bedrock ModSDK by Zhi-Ma-Hu-8848. Modified on 2026-12-27. This port is distributed under the GNU Lesser General Public License, version 3 only, without any warranty, including the implied warranties of merchantability or fitness for a particular purpose.

- 原作 [Horsing Around](https://github.com/GabePurc/horsing-around) 由 GabePurc（Blintzbug）创作。移植依据的提交为 [ca51c4122d3666660ca18421a4e7eb957076495d](https://github.com/GabePurc/horsing-around/tree/ca51c4122d3666660ca18421a4e7eb957076495d)，[原作许可标识](https://github.com/GabePurc/horsing-around/blob/ca51c4122d3666660ca18421a4e7eb957076495d/src/main/resources/fabric.mod.json) 为 LGPL-3.0-only。
- 网易版由 [Zhi-Ma-Hu-8848](https://github.com/Zhi-Ma-Hu-8848) 移植。修改日期为 2026 年 12 月 27 日。对应源码包含行为包、资源包、原始贴图、生成脚本和打包脚本，可从 [v1.1.3 源码树](https://github.com/Zhi-Ma-Hu-8848/horsing-around-netease/tree/v1.1.3) 浏览或[直接下载 ZIP](https://github.com/Zhi-Ma-Hu-8848/horsing-around-netease/archive/refs/tags/v1.1.3.zip)。
- 本移植版采用 GNU 宽通用公共许可证第 3 版，仅限此版本。许可全文由 [LICENSE](LICENSE) 和其中引用的 [GPL 第 3 版](licenses/COPYING) 组成。本软件不提供任何担保。

## 移植改动

将原作 Java 骑行、体力、避障、镜头和姿态逻辑移植为网易 ModSDK 的 Python 脚本。骑行计算移至服务端，客户端通过基岩版骨骼动画表现马与骑手的动作。设置页改用基岩版 JSON UI，增加触屏操作、快捷键和按钮布局。适配网易脚本检查时调整了镜头状态初始化、地形跨度合并及路线选择代码。

## 素材与第三方代码

| 内容 | 来源与许可 |
| --- | --- |
| `rp_source/assets/icon.png` 与 `textures/gui/settings/` 下的 `wood.png`、`deep.png`、`hide.png`、`hide_dark.png`、`strap.png` | [GabePurc 的原始资源](https://github.com/GabePurc/horsing-around/tree/ca51c4122d3666660ca18421a4e7eb957076495d/src/main/resources/assets/horsingaround)，LGPL-3.0-only。图标沿用原图，底纹经裁切、拼接与绘制后生成面板及按钮。 |
| `behavior_pack/haScripts/client/keys.py` 和 `spots.py` 的部分实现 | 键名表、按键互换和拖动布局部分取自 Create: Octo Arms 网易版移植。原作 [Create: Octo Arms](https://github.com/SenDeliver/create-octo-arms) 由 SenDeliver 创作。Copyright (c) 2026 SenDeliver。相关代码保留 [MIT 许可全文](licenses/Create-Octo-Arms-MIT.txt)。 |
| 游戏自带的体力条、准星、方块贴图和声音 | 仅引用游戏内资源标识。仓库不包含游戏本体、ModSDK 或这些原版资源，其权利归各自权利人。 |
