# -*- coding: utf-8 -*-
# 设置界面：镜头、舒适、按键、世界规则四页。版面由 开发工具/ui.py 按 options.PAGES 生成。拖动触屏按钮的那一页在 spots.py。
import mod.client.extraClientApi as clientApi

from ..common import const
from . import options as O
from . import spots
from .keys import ESC, caption

F = clientApi.GetEngineCompFactory()
Screen = clientApi.GetScreenNodeCls()
Binder = clientApi.GetViewBinderCls()
E = clientApi.GetMinecraftEnum()
BUCKLE = 10.0
WHITE, AMBER = (.957, .91, .847), (.98, .8, .45)
NOTE = "上马后：W 前进，再点一下 W 或按 %s 提速，%s 收慢，空格跳。%s 环视，%s 换肩，%s 打开这里。"
TOUCH_NOTE = "上马后：推摇杆前进，点“提速”“收慢”换快慢，跳跃键跳。点“环视”可以四处看而马不转，再点一次回正。"


class Panel(Screen):
    def __init__(self, namespace, name, param):
        Screen.__init__(self, namespace, name, param)
        self.client = clientApi.GetSystem(const.MOD, const.CLIENT)
        self.mouse = F.CreateActorMotion(clientApi.GetLocalPlayerId())
        self.page, self.drag = 0, None
        self.wait = self.fresh = None       # 正在给哪个按钮等新键；刚认下、还没松开的键
        self.layout = None
        self.made = False
        self.wide = {}          # 每一项多宽

    def Create(self):
        root = self.root = self.GetBaseUIControl("/root/box")
        self.rows, self.tabs, self.pages = {}, [], []
        for i, (_, sections) in enumerate(O.PAGES):
            self.pages.append(root.GetChildByPath("/page%d" % i))
            self.tabs.append((root.GetChildByPath("/tab%d" % i), root.GetChildByPath("/tab%d_on" % i)))
            self.wire("/tab%d" % i, self.on_tab)
            for section in sections:
                for line in section[1:]:
                    for name in line:
                        path = "/page%d/%s" % (i, name)
                        self.wide[name] = float(O.WIDE if len(line) == 1 else O.SMALL)
                        self.rows[name] = root.GetChildByPath(path)
                        self.wire(path, self.on_press if O.ITEMS[name][0] != "go" else self.on_arrange, True)
        self.wire("/reset", self.on_reset)
        self.wire("/done", self.on_done)
        self.tip = root.GetChildByPath("/tip").asLabel()
        if clientApi.GetPlatform() != 0:        # 手机上没有键盘，不列快捷键
            for name, (kind, _, _, _, _) in O.ITEMS.items():
                if kind == "key" or name == "hints":
                    self.rows[name].SetVisible(False)
            for part in ("back1", "head1"):
                self.pages[2].GetChildByPath("/" + part).SetVisible(False)
        self.layout = spots.Layout(self)
        self.made = True
        self.turn_to(0)
        self.refresh()

    def wire(self, path, func, hover=False):
        b = self.root.GetChildByPath(path).asButton()
        b.AddTouchEventParams({"isSwallow": True, "name": path.split("/")[-1]})
        if func == self.on_press:
            b.SetButtonTouchDownCallback(self.on_press)
            b.SetButtonTouchMoveCallback(self.on_move)
            b.SetButtonTouchUpCallback(self.on_lift)
            b.SetButtonTouchCancelCallback(self.on_lift)
            b.SetButtonScreenExitCallback(self.on_lift)
        else:
            b.SetButtonTouchUpCallback(func)
        if hover:
            b.AddHoverEventParams()
            b.SetButtonHoverInCallback(self.on_hover)

    # ---- 显示 ----
    def turn_to(self, page):
        self.page = page
        self.listen(None)
        for i, p in enumerate(self.pages):
            p.SetVisible(i == page)
            self.tabs[i][0].SetVisible(i != page)
            self.tabs[i][1].SetVisible(i == page)
        live = page == 0 and bool(self.client.state)        # 骑着马调镜头：中间露出画面，边调边看
        self.root.GetChildByPath("/open").SetVisible(live)
        self.root.GetChildByPath("/shut").SetVisible(not live)
        self.tip.SetText(TOUCH_NOTE if self.touching() else self.note())

    def note(self):
        """按键写玩家现在用的键位。"""
        return NOTE % tuple(caption(self.client.keys[k]) for k in ("faster", "slower", "look", "swap", "gear"))

    def touching(self):
        return self.client.view.GetToggleOption(E.OptionId.INPUT_MODE) == E.InputMode.Touch

    def value(self, name):
        kind = O.ITEMS[name][0]
        if kind == "rule":
            return self.client.rules.get(name, True)
        if kind == "key":
            return "按新键…" if name == self.wait else caption(self.client.keys[name])
        return None if kind == "go" else self.client.options[name]

    def refresh(self, only=None):
        for name in [only] if only else list(self.rows):
            row, value = self.rows[name], self.value(name)
            kind, _, _, how, _ = O.ITEMS[name]
            text = row.GetChildByPath("/text").asLabel()
            text.SetText(O.show(name, value))
            if kind == "key":
                text.SetTextColor(AMBER if name == self.wait else WHITE)
            if kind == "rule":
                row.GetChildByPath("/dim").SetVisible(not self.client.owner)
            if kind == "slide":
                t = (value - how[0]) / float(how[1] - how[0])
                wide = self.wide[name]
                at = t * (wide - BUCKLE)
                row.GetChildByPath("/fill").asImage().SetSpriteClipRatio(1 - (at + BUCKLE * .5) / wide)
                row.GetChildByPath("/buckle").SetPosition((at, 0))

    # ---- 操作 ----
    def named(self, args):
        return (args.get("AddTouchEventParams") or {}).get("name") or args["ButtonPath"].split("/")[-1]

    def on_tab(self, args):
        self.turn_to(int(self.named(args)[3:4]))

    def on_hover(self, args):
        name = args["ButtonPath"].split("/")[-1]
        if name in O.ITEMS and not self.drag and not self.wait:
            self.tip.SetText(O.ITEMS[name][4])

    def on_press(self, args):
        name = self.named(args)
        kind = O.ITEMS[name][0]
        self.tip.SetText(O.ITEMS[name][4])
        if kind == "key":
            self.listen(None if self.wait == name else name)
            return
        self.listen(None)
        if kind == "slide":
            self.drag = name
            self.slide_to(args["TouchPosX"])
        elif kind == "rule":
            if self.client.owner:
                self.client.change_rule(name, not self.value(name))
        else:
            self.client.options.turn(name)
            self.refresh(name)

    def on_move(self, args):
        if self.drag:
            self.slide_to(args["TouchPosX"])

    def on_lift(self, _=None):
        if self.drag:
            self.drag = None
            self.client.options.save()

    def slide_to(self, x):
        name = self.drag
        low, high = O.ITEMS[name][3][:2]
        row = self.rows[name]
        t = (x - row.GetGlobalPosition()[0] - BUCKLE * .5) / (self.wide[name] - BUCKLE)
        self.client.options.put(name, round(low + max(0.0, min(1.0, t)) * (high - low)))
        self.refresh(name)

    def Update(self):
        if self.drag and not self.touching():       # 鼠标拖动没有移动回调，自己跟着指针走
            at = self.mouse.GetMousePosition()
            if at:
                self.slide_to(at[0])

        if self.layout:
            self.layout.frame()
            if self.layout.drag and not self.touching():
                at = self.mouse.GetMousePosition()
                if at:
                    self.layout.follow({"TouchPosX": at[0], "TouchPosY": at[1]})

    def on_reset(self, _):
        """只管眼前这一页。按钮位置在拖动页里另外恢复。"""
        self.listen(None)
        names = [n for section in O.PAGES[self.page][1] for line in section[1:] for n in line]
        self.client.options.reset(names)
        if "faster" in names:
            self.client.keys.reset()
        for name in names:
            if O.ITEMS[name][0] == "rule" and self.client.owner and not self.value(name):
                self.client.change_rule(name, True)
        self.turn_to(self.page)
        self.refresh()

    # ---- 快捷键 ----
    def listen(self, name):
        """等玩家给这个按钮按新键；None 就是不等了。"""
        old, self.wait = self.wait, name
        for k in (old, name):
            if k:
                self.refresh(k)
        if name:
            self.tip.SetText("给“%s”按一个新键，ESC 取消。" % O.ITEMS[name][2])

    def heard(self, code, down):
        """界面开着时的键盘。"""
        if code == self.fresh:                  # 新键还按着：等松开，免得马上又当成快捷键
            if not down:
                self.fresh = None
        elif not down or not self.made:
            return
        elif self.wait:
            if code != ESC:                     # ESC 由 on_escape 处理
                self.fresh = code
                self.learn(code)
        elif code == self.client.keys["gear"]:
            self.on_done()

    def learn(self, code):
        name, self.wait = self.wait, None
        keys = self.client.keys
        other = keys.rebind(name, code)
        title, key = O.ITEMS[name][2], caption(code)
        if other:
            tip = "%s 原来是“%s”，两个键换过来了。" % (key, O.ITEMS[other][2])
        elif keys.shared(name):
            tip = "“%s”改成了 %s。游戏自己也用这个键，两边会一起生效。" % (title, key)
        else:
            tip = "“%s”改成了 %s。" % (title, key)
        self.refresh()
        self.tip.SetText(tip)

    # ---- 拖动页 ----
    def on_arrange(self, _=None):
        self.listen(None)
        self.root.SetVisible(False)
        self.layout.show(True)

    def leave_layout(self, _=None):
        self.layout.show(False)
        self.root.SetVisible(True)

    # ---- 离开 ----
    def on_done(self, _=None):
        self.on_lift()
        self.layout.drop()
        self.client.options.save()
        clientApi.PopScreen()

    @Binder.binding(Binder.BF_ButtonClickUp, "#ha_panel_close")
    def on_escape(self, args):
        """ESC、手机返回键：先取消改键，再退出拖动页，最后才关掉。"""
        if self.wait:
            self.listen(None)
            self.tip.SetText("没有改。")
        elif self.layout.open:
            self.leave_layout()
        else:
            self.on_done()

    def Destroy(self):
        self.client.panel = None
