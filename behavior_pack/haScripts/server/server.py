# -*- coding: utf-8 -*-
# 服务端：谁骑着哪匹马，每 tick 替它走一步，收玩家的操作，把状态告诉附近的客户端。
import time
from math import cos, sin

import mod.server.extraServerApi as serverApi

from . import mount as M
from ..common import const, tuning as T

F = serverApi.GetEngineCompFactory()
Base = serverApi.GetServerSystemCls()
RULES = {"leaves": True, "trample": True}
SIGHT = 80.0            # 多远以内的玩家要看见动作


class HaServer(Base):
    def __init__(self, namespace, name):
        Base.__init__(self, namespace, name)
        self.mounts = {}        # 马 -> Mount
        self.riding = {}        # 玩家 -> 马
        self.rested = {}        # 马 -> (体力, 下马时刻)
        self.known = set()      # 查过还原标记的马
        self.narrow = {}        # 下马时地方太窄、碰撞箱还没放宽的马 -> Mount
        self.beat = 0
        level = F.CreateExtraData(serverApi.GetLevelId())
        self.rules = dict(RULES, **(level.GetExtraData("haRules") or {}))
        for kind in const.MANAGED:
            serverApi.AddEntityTickEventWhiteList(kind)
        engine = serverApi.GetEngineNamespace(), serverApi.GetEngineSystemName()
        for event, func in (("EntityTickServerEvent", self.on_entity_tick), ("OnScriptTickServer", self.on_script_tick),
                            ("PlayerIntendLeaveServerEvent", self.on_leave), ("EntityRemoveEvent", self.on_remove),
                            ("AddEntityServerEvent", self.on_shot)):
            self.ListenForEvent(engine[0], engine[1], event, self, func)
        for event, func in ((const.REIN, self.on_rein), (const.RULE, self.on_rule), (const.HELLO, self.on_hello)):
            self.ListenForEvent(const.MOD, const.CLIENT, event, self, func)

    # ---- 上马、下马 ----
    def on_script_tick(self, _=None):
        """每个玩家看一眼骑着谁。用轮询不用事件：途中上鞍、卸鞍、传送、马死掉都落在这里。"""
        self.beat += 1
        for pid in serverApi.GetPlayerList():
            hid = F.CreateRide(pid).GetEntityRider()
            hid = hid if hid and hid != "-1" and self.rideable(hid) else None
            old = self.riding.get(pid)
            if old == hid:
                continue
            if old:
                self.release(old)
            if hid and hid not in self.mounts:
                self.take(hid, pid)

    def rideable(self, hid):
        if hid in self.mounts and self.beat % 10:
            return True
        name = F.CreateEngineType(hid).GetEngineTypeStr()
        if name not in const.MANAGED or F.CreateEntityDefinitions(hid).IsBaby():
            return False
        return name in const.BAREBACK or bool(F.CreateEntityDefinitions(hid).HasSaddle())

    def take(self, hid, pid):
        stamina = 1.0
        if hid in self.rested:
            left, at = self.rested.pop(hid)
            stamina = min(left + (time.time() - at) * 20 * T.STAMINA_REGEN[0], 1.0)
        self.narrow.pop(hid, None)
        self.known.add(hid)
        self.riding[pid] = hid
        self.mounts[hid] = M.Mount(self, hid, pid, F.CreateEngineType(hid).GetEngineTypeStr(), stamina)

    def release(self, hid, alive=True):
        m = self.mounts.pop(hid, None)
        if not m:
            return
        self.riding.pop(m.rider, None)
        self.rested[hid] = (m.ride.stamina, time.time())
        if alive:
            wide = m.fits_wide() if m.ride.age else True
            M.give_back(hid, wide)
            if not wide:
                self.narrow[hid] = m
        self.BroadcastToAllClient(const.RIDE, {"s": [hid, None], "e": []})

    def on_leave(self, args):
        hid = self.riding.get(args["playerId"])
        if hid:
            self.release(hid)

    def on_remove(self, args):
        if args["id"] in self.mounts:
            self.release(args["id"], False)
        self.rested.pop(args["id"], None)
        self.narrow.pop(args["id"], None)
        self.known.discard(args["id"])

    # ---- 每 tick ----
    def on_entity_tick(self, args):
        hid = args["entityId"]
        m = self.mounts.get(hid)
        if m:
            m.tick()
        elif hid not in self.known:
            self.known.add(hid)
            if F.CreateExtraData(hid).GetExtraData(M.MARK):
                M.give_back(hid)            # 上次世界关闭时还骑着，没来得及还原
        elif hid in self.narrow:
            m = self.narrow[hid]
            m.ride.age += 1
            if m.ride.age % 10 == 0:
                m.world.clear()
                m.ride.x, m.ride.y, m.ride.z = m.pos.GetFootPos() or (0, 0, 0)
                if m.fits_wide():
                    del self.narrow[hid]
                    M.widen(hid)

    def on_rein(self, args):
        m = self.mounts.get(self.riding.get(args["__id__"]))
        if not m:
            return
        m.sight, m.silent = args.get("a"), 0
        o = m.ride.order
        o.forward, o.back = bool(args["m"] & 1), bool(args["m"] & 2)
        o.offset, o.look = args["o"], args["y"]
        o.urges += args["t"][0]
        o.spurs += args["t"][1]
        o.reins += args["t"][2]
        o.jumps += args["t"][3]

    def on_shot(self, args):
        """越肩骑射：箭从眼睛挪到准星那条线上再飞出去，准星指哪就打哪。"""
        if not self.riding or args["engineTypeStr"] == "minecraft:item":
            return
        shooter = F.CreateBulletAttributes(args["id"]).GetSourceEntityId()
        m = self.mounts.get(self.riding.get(shooter))
        if not m or not m.sight:
            return
        side, high = m.sight
        yaw = F.CreateRot(shooter).GetRot()[1] * T.RAD
        dx, dz = -cos(yaw) * side, -sin(yaw) * side
        pos = F.CreatePos(args["id"])
        x, y, z = pos.GetFootPos()
        if m.world.free(min(x, x + dx) - .1, min(y, y + high) - .1, min(z, z + dz) - .1, max(x, x + dx) + .1, max(y, y + high) + .1, max(z, z + dz) + .1):
            pos.SetFootPos((x + dx, y + high, z + dz))

    def near(self, hid, dim):
        x, y, z = F.CreatePos(hid).GetFootPos()
        out = []
        for pid in serverApi.GetPlayerList():
            p = F.CreatePos(pid).GetFootPos()
            if p and F.CreateDimension(pid).GetEntityDimensionId() == dim and abs(p[0] - x) < SIGHT and abs(p[2] - z) < SIGHT:
                out.append(pid)
        return out

    # ---- 世界规则：只有房主能改 ----
    def on_hello(self, args):
        self.tell_rules(args["__id__"])

    def tell_rules(self, pid):
        self.NotifyToClient(pid, const.RULE, {"rules": self.rules, "owner": self.owns(pid)})

    def owns(self, pid):
        return pid == serverApi.GetHostPlayerId() or bool(F.CreatePlayer(pid).GetPlayerOperation() == 2)

    def on_rule(self, args):
        if not self.owns(args["__id__"]) or args.get("name") not in RULES:
            return
        self.rules[args["name"]] = bool(args["value"])
        F.CreateExtraData(serverApi.GetLevelId()).SetExtraData("haRules", dict(self.rules))
        for m in self.mounts.values():
            m.world.leaves_open = self.rules["leaves"]
            m.world.solid.clear()
            m.world.clear()
        for pid in serverApi.GetPlayerList():
            self.tell_rules(pid)

    def Destroy(self):
        for hid in list(self.mounts):
            self.release(hid)
        self.UnListenAllEvents()
