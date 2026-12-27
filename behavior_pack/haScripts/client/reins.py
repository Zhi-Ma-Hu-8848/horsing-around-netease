# -*- coding: utf-8 -*-
# 骑手的操作：方向取自引擎算好的移动向量（键盘、摇杆、手柄都一样，改过键位也认得），点按单独计数。
from math import atan2, degrees, sqrt

import mod.client.extraClientApi as clientApi

from ..common import const

F = clientApi.GetEngineCompFactory()
URGE, SPUR, REIN, JUMP = range(4)


class Reins(object):
    def __init__(self, client):
        self.client = client
        self.taps = [0, 0, 0, 0]
        self.mask, self.offset = 0, 0.0
        self.sent, self.since = None, 0
        self.forward = self.back = False
        self.hold = False           # 按着自己另设的收慢键

    def tap(self, what):
        self.taps[what] += 1

    def key(self, code, down):
        keys = self.client.keys
        if down and code == keys["faster"]:
            self.tap(SPUR)
        if code == keys["slower"]:
            self.hold = down and code != keys.usual("slower")       # 游戏自己的后退键已经算在移动向量里了

    def read(self):
        """每帧读一次，点按再快也不漏。"""
        left, up = F.CreateActorMotion(clientApi.GetLocalPlayerId()).GetInputVector() or (0.0, 0.0)
        if sqrt(left * left + up * up) < .2:
            left = up = 0.0
        angle = degrees(atan2(-left, up)) if left or up else 0.0
        back = abs(angle) > 112
        forward = bool(left or up) and not back
        if back:
            angle = 180 - angle if angle > 0 else -180 - angle
        if self.hold:
            forward, back = False, True
        if forward and not self.forward and abs(angle) < 70:
            self.tap(URGE)
        if back and not self.back:
            self.tap(REIN)
        self.forward, self.back, self.offset = forward, back, max(min(angle, 90.0), -90.0)

    def tick(self, look):
        """每 tick 一次：有变化就发，没变化每半秒报一次平安。"""
        state = (self.forward and 1 or 0) | (self.back and 2 or 0), round(self.offset, 1), round(look, 2), self.client.camera.sight()
        self.since += 1
        if state == self.sent and not any(self.taps) and self.since < 15:
            return
        self.client.NotifyToServer(const.REIN, {"m": state[0], "o": state[1], "y": state[2], "a": state[3], "t": self.taps})
        self.sent, self.since, self.taps = state, 0, [0, 0, 0, 0]

    def drop(self):
        self.taps, self.sent, self.forward, self.back, self.hold = [0, 0, 0, 0], None, True, True, False
