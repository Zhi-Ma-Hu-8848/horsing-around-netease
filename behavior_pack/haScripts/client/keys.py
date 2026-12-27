# -*- coding: utf-8 -*-
# 快捷键：触屏上的五个按钮在键盘上各对应一个键，能在骑马设置里改。
# 环视、换肩、设置三个是自己加的键，也列在游戏的键鼠设置里；提速、收慢没改过时跟着游戏的疾跑键、后退键。
GROUP = "骑马"
OWN = {"look": ("骑马环视", 86), "swap": ("骑行镜头换肩", 79), "gear": ("骑马设置", 75)}
FOLLOW = {"faster": ("sprint", 17), "slower": ("back", 83)}
NAMES = ("faster", "slower", "look", "swap", "gear")
ESC = 27
CAPS = {8: "退格", 9: "Tab", 13: "回车", 16: "Shift", 17: "Ctrl", 18: "Alt", 20: "Caps", 32: "空格", 33: "PgUp", 34: "PgDn", 35: "End", 36: "Home",
        37: "←", 38: "↑", 39: "→", 40: "↓", 45: "Ins", 46: "Del", 106: "小键*", 107: "小键+", 109: "小键-", 110: "小键.", 111: "小键/",
        186: ";", 187: "=", 188: ",", 189: "-", 190: ".", 191: "/", 192: "`", 219: "[", 220: "\\", 221: "]", 222: "'"}


def caption(code):
    if 48 <= code <= 57 or 65 <= code <= 90:
        return chr(code)
    if 96 <= code <= 105:
        return "小键%d" % (code - 96)
    if 112 <= code <= 123:
        return "F%d" % (code - 111)
    return CAPS.get(code, "键%d" % code)


class Keys(object):
    def __init__(self, view, options):
        self.view, self.options = view, options
        self.layout = {}
        self.codes, self.listed = {}, {}        # 现在用的键码；游戏的键鼠设置里写着的键码
        self.load()

    def __getitem__(self, name):
        return self.codes[name]

    def load(self):
        self.layout = self.view.GetControllerLayout(0) or self.layout
        for name in NAMES:
            self.put(name, self.options.keys.get(name) or self.usual(name))

    def usual(self, name):
        if name in OWN:
            return OWN[name][1]
        word, code = FOLLOW[name]
        return self.layout.get(word) or code

    def put(self, name, code):
        self.codes[name] = code
        if name in OWN:                         # 引擎不记改过的键，每次进来都要重新登记
            self.view.RegisterCustomKeyMapping(OWN[name][0], code, GROUP)
            self.listed[name] = self.view.GetKeyMappings(OWN[name][0])

    def heed(self):
        """玩家在游戏的键鼠设置里改了键，这边跟上。"""
        self.layout = self.view.GetControllerLayout(0) or self.layout
        for name in FOLLOW:
            if name not in self.options.keys:
                self.codes[name] = self.usual(name)
        for name in OWN:
            now = self.view.GetKeyMappings(OWN[name][0])
            if now and now != self.listed[name]:
                self.listed[name] = now
                if now != self.codes[name]:
                    self.codes[name] = now
                    self.keep(name)

    def rebind(self, name, code):
        """换一个键。这个键原来管着另一个按钮，就和它互换，返回那个按钮的名字。"""
        other = next((n for n in NAMES if n != name and self.codes[n] == code), None)
        if other:
            self.put(other, self.codes[name])
        self.put(name, code)
        self.keep(name, *([other] if other else []))
        return other

    def keep(self, *names):
        for name in names:
            if self.codes[name] == self.usual(name):
                self.options.keys.pop(name, None)
            else:
                self.options.keys[name] = self.codes[name]
        self.options.save()

    def reset(self):
        self.options.keys = {}
        self.options.save()
        self.load()

    def shared(self, name):
        """游戏自己也在用这个键：两边会一起生效。"""
        return self.codes[name] != self.usual(name) and self.codes[name] in self.layout.values()
