# -*- coding: utf-8 -*-
# 把一匹马从引擎手里接过来：关掉原版操控、换窄碰撞箱、抬高步高；下马时原样还回去。
from math import floor

import mod.server.extraServerApi as serverApi

from . import awareness as A
from . import trample
from .ride import Ride
from ..common import const, tuning as T
from ..common.world import World

F = serverApi.GetEngineCompFactory()
Attr = serverApi.GetMinecraftEnum().AttrType
CONTROL = "minecraft:input_ground_controlled"       # can_power_jump 要留着：没有它，空格就成了下马键
STEP = "minecraft:variable_max_auto_step"
STEP_DATA = '{"base_value":%.4f,"controlled_value":%.4f,"jump_prevented_value":%.4f}' % ((T.RIDDEN_STEP_HEIGHT,) * 3)
STEP_BACK = '{"base_value":0.5625,"controlled_value":0.5625,"jump_prevented_value":0.5625}'
GHOST, SOLID = '{"has_collision":false,"has_gravity":false}', '{}'
SILENCE = 25                # 骑手掉线：客户端至少半秒报一次平安，这么多 tick 没声音就当松了手
MARK = "haRidden"           # 存在马身上：世界突然关闭时，下次载入据此还原


class ServerWorld(World):
    def __init__(self, dim, leaves_open):
        World.__init__(self, leaves_open)
        self.dim = dim
        self.info = F.CreateBlockInfo(serverApi.GetLevelId())

    def read(self, k):
        b = self.info.GetBlockNew(k, self.dim)
        return b and (b["name"], b["aux"])

    def box(self, k):
        b = self.info.GetBlockCollision(k, self.dim)
        return (b["min"], b["max"]) if b else (k, k)

    def liquid(self, k):
        b = self.info.GetLiquidBlock(k, self.dim)
        return b and (b["name"], b["aux"])


def take(hid):
    ev = F.CreateEntityEvent(hid)
    ev.RemoveActorComponent(CONTROL)
    ev.AddActorComponent(STEP, STEP_DATA)
    F.CreateCollisionBox(hid).SetSize((T.RIDDEN_WIDTH, T.HEIGHT))
    F.CreateExtraData(hid).SetExtraData(MARK, True)


def give_back(hid, wide=True):
    """还原引擎的操控。wide：地方够宽，碰撞箱也可以放宽了。"""
    ev = F.CreateEntityEvent(hid)
    ev.AddActorComponent("minecraft:physics", SOLID)
    ev.AddActorComponent(STEP, STEP_BACK)
    ev.AddActorComponent(CONTROL, "{}")
    if wide:
        widen(hid)


def widen(hid):
    F.CreateCollisionBox(hid).SetSize((T.WIDTH, T.HEIGHT))
    F.CreateExtraData(hid).CleanExtraData(MARK)


class Mount(object):
    def __init__(self, server, hid, pid, name, stamina):
        self.server, self.id, self.rider, self.name = server, hid, pid, name
        self.dim = F.CreateDimension(hid).GetEntityDimensionId()
        self.world = ServerWorld(self.dim, server.rules["leaves"])
        self.pos, self.motion, self.rot = F.CreatePos(hid), F.CreateActorMotion(hid), F.CreateRot(hid)
        self.attr, self.rider_attr = F.CreateAttr(hid), F.CreateAttr(pid)
        # 骷髅马不会浮起来，在水底走
        r = self.ride = Ride(self.world, self.attr.GetAttrValue(Attr.SPEED), self.attr.GetAttrValue(Attr.JUMP_STRENGTH) or .7,
                             name != "minecraft:skeleton_horse")
        r.stamina = stamina
        r.x, r.y, r.z = self.pos.GetFootPos()
        r.yaw = r.heading = r.riderYaw = self.rot.GetRot()[1]
        r.order.look = r.yaw
        r.last = (r.x, r.y, r.z)
        self.ghost, self.clear = False, 0
        self.tread = trample.Tread()
        self.sent, self.quiet, self.silent = None, 0, 0
        self.watchers = []
        self.sight = None           # 骑手的准星比眼睛偏右、偏高多少
        self.health()
        take(hid)

    def health(self):
        a, b, h = self.attr, self.rider_attr, Attr.HEALTH
        r = self.ride
        r.fall = A.acceptable_fall((a.GetAttrValue(h), a.GetAttrMaxValue(h)), (b.GetAttrValue(h), b.GetAttrMaxValue(h)))
        r.attr = a.GetAttrValue(Attr.SPEED) or r.attr
        r.per = max(r.attr * T.TERMINAL_VELOCITY_FACTOR, 1e-3)

    def tick(self):
        r = self.ride
        foot, motion = self.pos.GetFootPos(), self.motion.GetMotion()
        if not foot or not motion:
            return
        if r.age % 10 == 0:
            self.world.clear()
            r.columns.clear()
            self.health()
        self.silent += 1
        if self.silent > SILENCE:
            r.order.forward = r.order.back = r.runLocked = False
        r.observe(foot, motion, self.rot.GetRot()[1])
        r.walk()
        vx, vy, vz, yaw = r.drive()
        vx, vy, vz = self.through_leaves(vx, vy, vz)
        self.rot.SetRot((0.0, yaw))
        self.motion.SetMotion((vx, vy, vz))
        if self.server.rules["trample"]:
            self.tread.tick(self)
        self.tell()

    # ---- 穿树叶：引擎里的树叶是实心的，只好关掉碰撞自己走 ----
    def through_leaves(self, vx, vy, vz):
        r = self.ride
        near = False
        if self.world.leaves_open:
            b = A.expand(r.box, vx * 3, vy * 2, vz * 3)
            for x in xrange(int(floor(b[0] - .1)), int(floor(b[3] + .1)) + 1):
                for z in xrange(int(floor(b[2] - .1)), int(floor(b[5] + .1)) + 1):
                    for y in xrange(int(floor(b[1] - .1)), int(floor(b[4])) + 1):
                        if self.world.get(x, y, z).leaf:
                            near = True
        self.clear = 0 if near else self.clear + 1
        ghost = near or self.ghost and self.clear < 4
        if ghost != self.ghost:
            self.ghost = ghost
            F.CreateEntityEvent(self.id).AddActorComponent("minecraft:physics", GHOST if ghost else SOLID)
        if not ghost:
            return vx, vy, vz
        c = r.command
        r.command = c[:6] + (c[6] or (.546 if r.ground else .91),)
        return self.walk_through(vx, vy, vz)

    def walk_through(self, vx, vy, vz):
        w, box = self.world, self.ride.box
        dy = w.slide(box, 1, vy)
        low = A.move(box, 0.0, dy, 0.0)
        flat = A.sweep(self.ride, low, vx, vz)
        dx, dz = flat[0] - box[0], flat[2] - box[2]
        if (abs(dx - vx) > 1e-4 or abs(dz - vz) > 1e-4) and (self.ride.ground or dy > vy + 1e-4) and self.ride.hurdleForward <= 0:
            up = w.slide(box, 1, T.RIDDEN_STEP_HEIGHT)
            high = A.sweep(self.ride, A.move(box, 0.0, up, 0.0), vx, vz)
            sx, sz = high[0] - box[0], high[2] - box[2]
            if sx * sx + sz * sz > dx * dx + dz * dz + 1e-6:
                return sx, up + w.slide(high, 1, -up), sz
        return dx, dy, dz

    # ---- 告诉附近的客户端 ----
    def tell(self):
        r = self.ride
        if r.age % 20 == 1:
            self.watchers = self.server.near(self.id, self.dim)
        flags = (r.ground and 1 or 0) | (r.swimming and 2 or 0) | (r.exhausted and 4 or 0) | (r.leapt and 8 or 0) \
            | (r.ledgeAir and 16 or 0) | (r.bumped and 32 or 0) | (r.depth > 0 and 64 or 0) | (r.runLocked and 128 or 0)
        state = [self.id, self.rider, flags, r.gait, round(r.speed, 3), round(r.stamina, 3), round(r.bankRate, 2), round(r.headLead, 1),
                 round(r.cutSquat, 2), round(r.ledgeCrouch, 2), r.bankTicks, round(r.bankDuration, 1), round(r.bankTop, 2), round(r.per, 4)]
        events, r.events = r.events, []
        self.quiet += 1
        if state == self.sent and not events and self.quiet < 10:
            return
        self.sent, self.quiet = state, 0
        if self.watchers:
            self.server.NotifyToMultiClients(self.watchers, const.RIDE, {"s": state, "e": events})

    def fits_wide(self):
        r = self.ride
        g = T.WIDTH * .5
        return self.world.free(r.x - g, r.y + .01, r.z - g, r.x + g, r.y + T.HEIGHT, r.z + g)
