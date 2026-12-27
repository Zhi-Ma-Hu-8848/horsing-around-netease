# 真实的骑马 · Horsing Around 网易版

适用于网易《我的世界》手游版 ModSDK。骑上已驯服并装鞍的马，就能在慢步、小跑、跑步和疾驰之间切换。马匹会消耗体力、绕开障碍，在悬崖边减速。驴、骡、骷髅马和僵尸马也支持这套骑行操作。

这是 [GabePurc 的 Horsing Around 0.8.1](https://github.com/GabePurc/horsing-around/tree/ca51c4122d3666660ca18421a4e7eb957076495d) 的非官方移植版。网易版 **1.1.3** 的行为包和资源包对应中国版 3.10（基岩版 1.21.130）。

[下载 1.1.3 对应源码 ZIP](https://github.com/Zhi-Ma-Hu-8848/horsing-around-netease/archive/refs/tags/v1.1.3.zip) · [改动与署名](NOTICE.md) · [LGPL-3.0-only](LICENSE)

## 安装与操作

解压源码 ZIP，进入带有本文件的目录。在网易 ModSDK 开发环境中，将 [behavior_pack](behavior_pack) 作为行为包（BP）、[resource_pack](resource_pack) 作为资源包（RP）加载到同一个世界并同时启用。脚本依赖网易 ModSDK，国际版基岩版无法直接运行。

| 操作 | 键鼠默认键 |
| --- | --- |
| 前进、收慢、后退 | W 前进，S 收慢，长按 S 停下后倒退 |
| 提速 | 轻按 Ctrl，或双击 W 后松开保持步伐 |
| 环视、越肩换边 | 按住 V 环视，按 O 换肩 |
| 跳跃、骑马设置 | 空格跳跃，K 打开设置 |

触屏可用摇杆转向，骑行时可直接点提速、收慢、环视、换肩和设置。按钮位置和快捷键均可在设置里调整。

## 修改与重建

行为包使用网易 ModSDK 的 Python 2.7 运行时。骑行和避障逻辑位于 [server](behavior_pack/haScripts/server)，输入、镜头和姿态位于 [client](behavior_pack/haScripts/client)。资源包已包含生成结果，直接加载两个包无需安装构建工具。

修改动画、设置界面或粒子时，可在仓库根目录使用 Python 3.10 或更高版本运行下列命令。1.1.3 的重建验证使用了 Python 3.13 和 Pillow 12.3.0。

```sh
python -m pip install Pillow==12.3.0
python -B rp_source/anim.py
python -B rp_source/ui.py
```

[anim.py](rp_source/anim.py) 生成骑乘动画。[ui.py](rp_source/ui.py) 从 [options.py](behavior_pack/haScripts/client/options.py) 读取布局，用 [原始图标和底纹](rp_source/assets) 生成包图标、界面、贴图和粒子定义。重新生成会覆盖这些输出文件。

在仓库根目录运行 `python pack.py` 可将当前 BP、RP、许可和来源说明打包到 `dist/`。如要发布自己的修改版，请更新包版本、修改日期和对应源码地址，并让接收者能取得该版本的完整源码。

## 许可

本移植版按 **GNU Lesser General Public License v3.0 only** 发布。请一并阅读 [LGPL 第 3 版](LICENSE) 和 [GPL 第 3 版](licenses/COPYING)。键名表、改键互换与触屏布局中的部分代码沿用 [MIT 许可](licenses/Create-Octo-Arms-MIT.txt)。原作者、素材来源、修改日期及许可范围见 [NOTICE.md](NOTICE.md)。
