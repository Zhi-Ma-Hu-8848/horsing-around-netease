# -*- coding: utf-8 -*-
# 设置项：缺省值、显示方式和设置界面的版面。开发工具/ui.py 也读这份版面来生成界面文件，所以这里只放数据。
# 每项：种类, 缺省, 名称, 取值, 说明。flip 开关，cycle 依次换，slide 拖动（最小, 最大, 写法），rule 房主的世界规则，key 快捷键，go 打开另一页。
SHOULDERS = (1.0, -1.0, 0.0)
HOLD, TOGGLE = 0, 1
ITEMS = {
    "third": ("flip", 1, "上马时切到第三人称", None, "上马换到身后的骑行镜头，下马换回第一人称。"),
    "shoulder": ("cycle", 0, "越肩视角", ("右肩", "左肩", "关（正后方）"), "第三人称骑行时镜头靠在哪边肩后。骑马时用“换肩”键可以随时换。"),
    "distance": ("slide", 100, "镜头距离", (50, 150, "percent"), "骑行镜头离你多远。跑得越快，镜头还会再拉远一点。"),
    "height": ("slide", 20, "镜头高度", (-50, 150, "blocks"), "骑行镜头比眼睛高多少格。调低就更贴近马背。"),
    "freelook": ("cycle", 0, "环视键", ("按住", "切换"), "骑马时四处看而马不跟着转，左右最多各 90 度，攻击和射箭都朝你看的方向。松开后视角转回马前方。"),
    "zoom": ("slide", 100, "速度变焦", (0, 100, "percent"), "跑步和疾驰时视野放宽多少。画面太快不舒服就调低。"),
    "bob": ("slide", 100, "马背起伏", (0, 100, "percent"), "第一人称的视线随步伐起伏多少。游戏的“视野晃动”关掉时也不起伏。"),
    "hand": ("slide", 100, "手部起伏", (0, 100, "percent"), "第一人称的手和手里的东西随步伐动多少。"),
    "sound": ("slide", 100, "喘息和用力声", (0, 100, "percent"), "累了的喘气、打响鼻、急转弯蹄子刮地、穿树叶的声音。"),
    "touch": ("cycle", 0, "触屏按钮", ("自动", "显示", "隐藏"), "自动：用触屏时才显示。隐藏：触屏时只留“设置”，用键鼠时全都不显示。"),
    "spots": ("go", None, "拖动按钮位置", None, "把触屏按钮拖到顺手的地方。"),
    "faster": ("key", None, "提速", None, "点一下再按新键。没改过时跟着游戏的疾跑键；双击前进也能提速。"),
    "slower": ("key", None, "收慢", None, "点一下再按新键。没改过时跟着游戏的后退键，改了以后后退键照样能用。"),
    "look": ("key", None, "环视", None, "点一下再按新键。骑马时四处看，马不跟着转。"),
    "swap": ("key", None, "换肩", None, "点一下再按新键。镜头换到另一边肩后。"),
    "gear": ("key", None, "设置", None, "点一下再按新键。打开、关上这个界面。"),
    "hints": ("flip", 1, "按钮上写键名", None, "在触屏按钮的右下角写上对应的快捷键。"),
    "leaves": ("rule", 1, "骑马穿过树叶", None, "马能从树叶里挤过去，会慢一些。只有房主能改。"),
    "trample": ("rule", 1, "跑马撞开小动物", None, "跑起来会撞伤、撞开挡路的小型生物，自己的宠物除外。只有房主能改。"),
}
WIDE, SMALL, GAP = 310, 153, 4          # 独占一行、两个一行时的宽度，中间的空
PAGES = (
    ("镜头", (("上马和环视", ("third", "freelook")), ("镜头位置", ("shoulder",), ("distance", "height")))),
    ("舒适", (("画面", ("zoom",), ("bob", "hand")), ("声音", ("sound",)))),
    ("按键", (("触屏按钮", ("touch", "spots")), ("快捷键", ("faster", "slower"), ("look", "swap"), ("gear", "hints")))),
    ("世界规则", (("这个世界里的马", ("leaves",), ("trample",)),)),
)
SIDE = 36                               # 触屏按钮边长。缺省挨着原版的跳跃键、下马键，在它们左边；数字是离画面右下角多远
HOME = {"faster": (-58, -145), "slower": (-58, -90), "look": (-98, -145), "swap": (-98, -90), "gear": (-58, -50)}


def show(name, value):
    kind, _, title, how, _ = ITEMS[name]
    if kind == "go":
        return title
    if kind == "key":
        text = value
    elif kind in ("flip", "rule"):
        text = "开" if value else "关"
    elif kind == "cycle":
        text = how[value]
    elif how[2] == "blocks":
        text = ("%.2f" % (value / 100.0)).rstrip("0").rstrip(".") + " 格"
    else:
        text = "%d%%%%" % value if value else "关"         # 界面文字里的百分号要写两个
    return "%s：%s" % (title, text)


class Options(object):
    FILE = "horsing_around_options"

    def __init__(self, config):
        self.config = config
        self.values = dict((k, v[1]) for k, v in ITEMS.items() if v[0] in ("flip", "cycle", "slide"))
        saved = config.GetConfigData(self.FILE, True) or {}
        for k in self.values:
            if k in saved:
                self.put(k, saved[k])
        self.keys = dict(saved.get("keys") or {})           # 改过的键：按钮名 -> 键码。引擎不记，自己存
        self.spots = dict((k, v) for k, v in (saved.get("spots") or {}).items() if k in HOME and len(v) == 2)   # 拖动过的按钮：横竖各占几成

    def __getitem__(self, name):
        return self.values[name]

    def put(self, name, value):
        kind, _, _, how, _ = ITEMS[name]
        try:
            value = int(value)
        except (TypeError, ValueError):
            return
        low, high = (0, 1) if kind == "flip" else (0, len(how) - 1) if kind == "cycle" else how[:2]
        self.values[name] = max(low, min(high, value))

    def turn(self, name):
        """开关翻一下，或换到下一个取值。"""
        kind, _, _, how, _ = ITEMS[name]
        self.values[name] = (self.values[name] + 1) % (2 if kind == "flip" else len(how))

    def swap_shoulder(self):
        self.values["shoulder"] = 1 if self.values["shoulder"] == 0 else 0
        self.save()

    def reset(self, names):
        for k in names:
            if k in self.values:
                self.values[k] = ITEMS[k][1]
        self.save()

    def save(self):
        self.config.SetConfigData(self.FILE, dict(self.values, keys=self.keys, spots=self.spots), True)

    # ---- 换算好的数值 ----
    @property
    def side(self):
        return SHOULDERS[self.values["shoulder"]]

    def share(self, name):
        return self.values[name] / 100.0
