# -*- coding: utf-8 -*-
# 触屏的五个按钮：摆在哪、右下角写哪个键；还有设置里拖动它们的那一页。
import mod.client.extraClientApi as clientApi

from . import options as O
from .keys import caption

F = clientApi.GetEngineCompFactory()
SLACK = 4.0                 # 点偏这么多也算点中


def shift(control, axis, value):
    control.SetFullPosition(axis, {"absoluteValue": value, "followType": "none", "relativeValue": 0.0})


def place(spots, name, room):
    """按钮左上角在画面里的位置。拖动过的记的是横竖各占几成，画面大小变了也还在原来那一带，不会跑出去。"""
    at = spots.get(name)
    if at:
        return tuple(round(k * (size - O.SIDE), 1) for k, size in zip(at, room))
    return tuple(size + off - O.SIDE for size, off in zip(room, O.HOME[name]))


class Tiles(object):
    """五个按钮的位置和键名，骑行界面和拖动页共用。变了才写。"""

    def __init__(self, client, parent):
        self.client = client
        self.board = clientApi.GetPlatform() == 0           # 电脑才有键盘，手机上不写键名
        self.parts = dict((n, parent.GetChildByPath("/" + n)) for n in O.HOME)
        self.at, self.tags = {}, {}

    def lay(self, room):
        for name, tile in self.parts.items():
            at = place(self.client.options.spots, name, room)
            if self.at.get(name) != at:
                self.at[name] = at
                shift(tile, "x", at[0])
                shift(tile, "y", at[1])
            tag = caption(self.client.keys[name]) if self.board and self.client.options["hints"] else ""
            if self.tags.get(name) != tag:
                self.tags[name] = tag
                tile.GetChildByPath("/key").asLabel().SetText(tag)
                shift(tile.GetChildByPath("/text"), "y", -4 if tag else 0)      # 给键名让点地方


class Layout(object):
    """拖动页。整页铺一块看不见的按钮接收点按，点中哪个由这里判断：让能动的按钮自己接，移快了会丢掉按着的状态。"""

    def __init__(self, panel):
        self.panel, self.client = panel, panel.client
        self.root = panel.GetBaseUIControl("/root/layout")
        self.tiles = Tiles(panel.client, self.root)
        self.open, self.drag, self.room = False, None, (0.0, 0.0)       # drag：正在拖的按钮，手指离它左上角多远
        pad = self.root.GetChildByPath("/pad").asButton()
        pad.AddTouchEventParams({"isSwallow": True})
        pad.SetButtonTouchDownCallback(self.pick)
        pad.SetButtonTouchMoveCallback(self.move)
        pad.SetButtonTouchUpCallback(self.lift)
        pad.SetButtonTouchCancelCallback(self.drop)
        pad.SetButtonScreenExitCallback(self.drop)
        for name, func in (("reset", self.reset), ("done", panel.leave_layout)):
            b = self.root.GetChildByPath("/note/" + name).asButton()
            b.AddTouchEventParams({"isSwallow": True})
            b.SetButtonTouchUpCallback(func)

    def show(self, on):
        self.drop()
        self.open = on
        self.root.SetVisible(on)
        self.frame()

    def frame(self):
        if self.open:
            self.room = tuple(self.root.GetSize() or self.room)
            self.tiles.lay(self.room)

    def light(self, name, on):
        self.tiles.parts[name].GetChildByPath("/lit").SetVisible(on)

    def point(self, args):
        left, top = self.root.GetGlobalPosition()
        return args["TouchPosX"] - left, args["TouchPosY"] - top

    def pick(self, args):
        x, y = self.point(args)
        near, found = O.SIDE / 2.0 + SLACK, None            # 几个都沾边时取最近的
        for name in O.HOME:
            left, top = place(self.client.options.spots, name, self.room)
            off = max(abs(x - left - O.SIDE / 2.0), abs(y - top - O.SIDE / 2.0))
            if off < near:
                near, found = off, (name, x - left, y - top)
        self.drop()
        self.drag = found
        if found:
            self.light(found[0], True)

    def follow(self, args):
        name, dx, dy = self.drag
        x, y = self.point(args)
        spot = [round(min(1.0, max(0.0, v / max(1.0, size - O.SIDE))), 4) for v, size in zip((x - dx, y - dy), self.room)]
        if self.client.options.spots.get(name) != spot:
            self.client.options.spots[name] = spot
            self.tiles.lay(self.room)

    def move(self, args):
        if self.drag:
            self.follow(args)

    def lift(self, args):
        if self.drag and (args["TouchPosX"] or args["TouchPosY"]):      # 有的设备只在松手时报位置
            self.follow(args)
        self.drop()

    def drop(self, _=None):
        if self.drag:
            self.light(self.drag[0], False)
            self.drag = None
            self.client.options.save()

    def reset(self, _=None):
        self.drop()
        self.client.options.spots.clear()
        self.client.options.save()
        self.tiles.lay(self.room)
