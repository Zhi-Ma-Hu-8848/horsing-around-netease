# -*- coding: utf-8 -*-
# 客户端入口：收操作、收骑行状态，画附近每一匹被骑着的马，管镜头、界面和声音。
import time

import mod.client.extraClientApi as clientApi

from . import camera, effects, keys, options, reins, rider, steed
from ..common import const
from ..common.tuning import clamp, lerp

F = clientApi.GetEngineCompFactory()
Base = clientApi.GetClientSystemCls()
NEAR = 24.0             # 多近的马才逐蹄找地
WORN = "!variable.is_first_person && !variable.is_paperdoll && !variable.map_face_icon"
ANIMS = (("ha_flat", "animation.ha.flat", "query.mod.ha_w > 0 && query.mod.ha_tree < 0.5"),
         ("ha_tree", "animation.ha.tree", "query.mod.ha_w > 0 && query.mod.ha_tree > 0.5"))
CHEST = ("ha_chest", "animation.ha.chest", "query.mod.ha_w > 0 && query.mod.ha_tree < 0.5")
HAND = ("ha_hand", "animation.ha.hand", "variable.is_first_person")


class HaClient(Base):
    def __init__(self, namespace, name):
        Base.__init__(self, namespace, name)
        self.me = clientApi.GetLocalPlayerId()
        self.level = clientApi.GetLevelId()
        self.options = options.Options(F.CreateConfigClient(self.level))
        self.view = F.CreatePlayerView(self.level)
        self.keys = keys.Keys(self.view, self.options)
        self.reins = reins.Reins(self)
        self.look = camera.Freelook()
        self.camera = camera.Camera(self.options)
        self.state = None               # 我骑着的马的最新状态
        self.world = steed.ClientWorld()
        self.effects = effects.Effects(self.options, self.world)
        self.steeds = {}                # 马 -> Steed，下马后留到姿态淡出
        self.dressed = set()            # 挂过动画的马
        self.rules, self.owner = {}, False
        self.hud = self.panel = None
        self.beat, self.clock = 0, time.time()
        self.hand = steed.Pen(self.me)
        q = F.CreateQueryVariable(self.level)
        for v in steed.HORSE_VARS + rider.RIDER_VARS + ["fy", "fr"]:
            q.Register(steed.PRE + v, 0.0)
        engine = clientApi.GetEngineNamespace(), clientApi.GetEngineSystemName()
        for event, func in (("UiInitFinished", self.on_ui), ("GameRenderTickEvent", self.on_frame), ("OnScriptTickClient", self.on_tick),
                            ("OnKeyPressInGame", self.on_key), ("ClientJumpButtonPressDownEvent", self.on_jump),
                            ("RemoveEntityClientEvent", self.on_gone), ("PlaySoundClientEvent", self.on_sound)):
            self.ListenForEvent(engine[0], engine[1], event, self, func)
        self.ListenForEvent(const.MOD, const.SERVER, const.RIDE, self, self.on_ride)
        self.ListenForEvent(const.MOD, const.SERVER, const.RULE, self, self.on_rules)

    # ---- 界面、动画挂载 ----
    def on_ui(self, _=None):
        for kind in const.MANAGED:
            self.dress_horse(self.level, kind)
        self.dress_hand()
        clientApi.RegisterUI(const.MOD, "haHud", "haScripts.client.hud.Hud", "ha_hud.main")
        clientApi.RegisterUI(const.MOD, "haPanel", "haScripts.client.panel.Panel", "ha_panel.main")
        self.hud = clientApi.CreateUI(const.MOD, "haHud", {"isHud": 1})
        self.NotifyToServer(const.HELLO, {})

    def dress_horse(self, eid, kind):
        c = F.CreateActorRender(eid)
        for key, anim, when in ANIMS + ((CHEST,) if kind in ("minecraft:donkey", "minecraft:mule") else ()):
            c.AddActorAnimation(kind, key, anim)
            c.AddActorScriptAnimate(kind, key, when)
        c.RebuildActorRender(kind)

    def dress_rider(self, pid):
        """皮肤载入、换装会把挂上的动画冲掉，所以骑着的时候隔一会儿查一次，丢了就补。"""
        c = F.CreateActorRender(pid)
        if c.AddPlayerScriptAnimate("ha_rider", WORN):          # 已经挂着时返回 False
            c.AddPlayerAnimation("ha_rider", "animation.ha.rider")
            c.RebuildPlayerRender()

    def dress_hand(self):
        c = F.CreateActorRender(self.me)
        if c.AddPlayerScriptAnimate(HAND[0], HAND[2]):
            c.AddPlayerAnimation(HAND[0], HAND[1])
            c.RebuildPlayerRender()

    def open_panel(self):
        if not self.panel:
            self.panel = clientApi.PushScreen(const.MOD, "haPanel")

    # ---- 世界规则 ----
    def on_rules(self, args):
        self.rules, self.owner = args["rules"], args["owner"]
        self.world.leaves_open = self.rules.get("leaves", True)
        self.world.solid.clear()
        self.world.clear()
        if self.panel and self.panel.made:
            self.panel.refresh()

    def change_rule(self, name, value):
        self.NotifyToServer(const.RULE, {"name": name, "value": value})

    # ---- 骑行状态 ----
    def on_ride(self, args):
        s = args["s"]
        hid, pid = s[0], s[1]
        st = self.steeds.get(hid)
        if pid is None:
            if st:
                st.leave()
            if self.state and self.state[0] == hid:
                self.dismount()
            return
        if not st:
            if not F.CreatePos(hid).GetFootPos():
                return
            st = self.steeds[hid] = steed.Steed(hid, self.world)
            if hid not in self.dressed:
                self.dressed.add(hid)
                self.dress_horse(hid, st.kind)
            self.dress_rider(pid)
        st.take(s)
        if pid == self.me:
            if not self.state or self.state[0] != hid:
                self.reins.drop()
                self.look.drop()
                self.camera.mount()
            self.state = s
        elif self.state and self.state[0] == hid:
            self.dismount()
        for event in args["e"]:
            self.effects.hear(st, event)

    def dismount(self):
        self.state = None
        self.look.drop()
        self.camera.leave()
        self.sway(0.0, 0.0)

    def on_gone(self, args):
        self.steeds.pop(args["id"], None)
        self.dressed.discard(args["id"])
        if self.state and self.state[0] == args["id"]:
            self.dismount()

    # ---- 节拍 ----
    def on_frame(self, _=None):
        now = time.time()
        dt, self.clock = clamp(now - self.clock, 0.0, .1), now
        if self.state:
            self.reins.read()
            self.look.frame(dt)
        for hid, st in self.steeds.items():
            a = st.step()
            if a is None or not st.weight and not st.state:
                st.drop()
                del self.steeds[hid]
                continue
            if self.state and self.state[0] == hid:
                p, r = st.posture, self.reins
                self.look.neck(lerp(a, p.yawO, p.yaw), not r.forward and not r.back and abs(self.state[4]) <= .02, dt)
            st.frame(a)
            self.effects.tread(st)
            if self.state and self.state[0] == hid:
                self.camera.frame(st, a, dt, self.state[4])
                self.sway(self.camera.hand, self.camera.handTilt)

    def sway(self, lift, tilt):
        self.hand.put("fy", lift * 16)
        self.hand.put("fr", tilt)

    def on_tick(self, _=None):
        self.beat += 1
        if self.beat % 30 == 0:
            self.keys.heed()
            here = F.CreatePos(self.me).GetPos()
            for st in self.steeds.values():
                p = st.posture
                st.near = not here or abs(p.x - here[0]) + abs(p.z - here[2]) < NEAR
                if st.state and st.rider:
                    self.dress_rider(st.rider.id)
            if self.state:
                self.hand.last.clear()
                self.dress_hand()
        if self.state:
            self.reins.tick(self.look.yaw())

    def on_key(self, args):
        code, down = int(args["key"]), args["isDown"] == "1"
        if not down:                        # 按着时打开了别的界面，松手也要认
            if code == self.keys["look"]:
                self.look.held = False
            self.reins.key(code, False)
        if self.panel:
            self.panel.heard(code, down)
            return
        if not down or args["screenName"] != "hud_screen":
            return
        if code == self.keys["gear"]:
            self.open_panel()
        if not self.state:
            return
        self.reins.key(code, True)
        if code == self.keys["swap"]:
            self.options.swap_shoulder()
        if code == self.keys["look"]:
            if self.options["freelook"] == options.HOLD:
                self.look.held = True
            else:
                self.look.toggled = not self.look.toggled

    def on_sound(self, args):
        self.effects.hush(args, self.steeds.values())

    def on_jump(self, _=None):
        if self.state:
            self.reins.tap(reins.JUMP)

    def Destroy(self):
        self.camera.leave()
        self.UnListenAllEvents()
