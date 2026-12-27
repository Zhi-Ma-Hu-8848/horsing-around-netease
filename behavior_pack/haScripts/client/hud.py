# -*- coding: utf-8 -*-
# 骑马时的界面：体力条、越肩准星、触屏按钮。
import mod.client.extraClientApi as clientApi

from ..common import const
from . import options, reins, spots

F = clientApi.GetEngineCompFactory()
Screen = clientApi.GetScreenNodeCls()
E = clientApi.GetMinecraftEnum()
TOUCH = E.InputMode.Touch
BUTTONS = tuple(options.HOME)
AUTO, SHOW, HIDE = range(3)                             # 设置里“触屏按钮”的三个取值
FRESH, TIRED = (1.0, 1.0, 1.0), (1.0, .478, .431)       # 力竭时整条泛红


class Hud(Screen):
    def __init__(self, namespace, name, param):
        Screen.__init__(self, namespace, name, param)
        self.client = clientApi.GetSystem(const.MOD, const.CLIENT)
        self.view = F.CreatePlayerView(clientApi.GetLevelId())
        self.made = False
        self.shown = {}

    def Create(self):
        root = self.GetBaseUIControl("/root")
        self.parts = dict((k, root.GetChildByPath("/" + k)) for k in ("bar", "aim", "pad"))
        self.parts.update((k, root.GetChildByPath("/pad/" + k)) for k in BUTTONS)
        self.tiles = spots.Tiles(self.client, self.parts["pad"])
        self.back = root.GetChildByPath("/bar/back").asImage()
        self.fill = root.GetChildByPath("/bar/fill").asImage()
        self.lamp = root.GetChildByPath("/pad/look/on")
        for name in BUTTONS:
            b = root.GetChildByPath("/pad/" + name).asButton()
            b.AddTouchEventParams({"isSwallow": True})
            # 设置要等抬手才开：按下就换界面的话，按钮收不到抬手，会一直亮着
            (b.SetButtonTouchUpCallback if name == "gear" else b.SetButtonTouchDownCallback)(getattr(self, "on_" + name))
        self.made = True
        for k in self.parts:
            self.shown[k] = True
            self.show(k, False)
        self.show("lamp", False)

    def show(self, what, on):
        if self.shown.get(what) != on:
            self.shown[what] = on
            (self.lamp if what == "lamp" else self.parts[what]).SetVisible(on)

    def Update(self):
        """每秒 30 次。"""
        if not self.made:
            return
        c = self.client
        state = c.state
        touch = bool(state) and self.view.GetToggleOption(E.OptionId.INPUT_MODE) == TOUCH
        self.show("bar", bool(state))
        self.show("aim", bool(state) and c.camera.over)
        want = c.options["touch"]
        self.show("pad", bool(state) and (touch or want == SHOW) and not c.panel)
        if not state:
            return
        if self.shown.get("touch") != touch:            # 触屏的物品栏多一格
            self.shown["touch"] = touch
            self.parts["bar"].SetSize((202 if touch else 182, 5), True)
        spent = bool(state[2] & 4)
        if self.shown.get("spent") != spent:
            self.shown["spent"] = spent
            self.fill.SetSpriteColor(TIRED if spent else FRESH)
            self.back.SetSpriteColor((.62, .62, .62) if spent else FRESH)
        fill = round(state[5], 3)
        if self.shown.get("fill") != fill:
            self.shown["fill"] = fill
            self.fill.SetSpriteClipRatio(1 - fill)
        if self.shown["pad"]:
            self.show("lamp", c.look.toggled)
            for name in BUTTONS:                        # 触屏只能从“设置”这个按钮进设置，藏起来也得留着它
                self.show(name, want != HIDE or name == "gear")
            self.tiles.lay(tuple(self.parts["pad"].GetSize()))

    # ---- 触屏按钮 ----
    def on_faster(self, _):
        self.client.reins.tap(reins.SPUR)

    def on_slower(self, _):
        self.client.reins.tap(reins.REIN)

    def on_look(self, _):
        self.client.look.toggled = not self.client.look.toggled

    def on_swap(self, _):
        self.client.options.swap_shoulder()

    def on_gear(self, _):
        self.client.open_panel()
