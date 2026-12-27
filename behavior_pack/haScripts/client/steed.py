# -*- coding: utf-8 -*-
# 画面上的一匹坐骑和它背上的人：每 tick 推一次姿态，每帧算出骨骼该转多少，写进 query.mod.ha_*，
# 由资源包里的 animation.ha.* 盖住原版动作。算法移植自 Horsing Around 的 RidePoser.drawHorse 与 HorseModelPose。
from math import cos, floor, sin

import mod.client.extraClientApi as clientApi

from . import form as V
from .hooves import Frame, Hooves
from .posture import SWIM, WET, Posture, Saddle
from .rider import Rider
from ..common.tuning import RAD, clamp, lerp, wrap
from ..common.world import World

F = clientApi.GetEngineCompFactory()
PRE = "query.mod.ha_"
FADE_IN, FADE_OUT = .25, .12            # 每 tick 接过、放下姿态的速度
LEGS = ("fl", "fr", "bl", "br")
HORSE_VARS = ["w", "tree", "bp", "bb", "bx", "by", "bz", "nx", "ny", "nz", "npx", "npy", "npz", "rx", "ry", "rz", "t"] \
    + [leg + k for leg in LEGS for k in "rxyz"] + [bag + k for bag in ("g1", "g2") for k in "abcxyz"]


class ClientWorld(World):
    def __init__(self, leaves_open=True):
        World.__init__(self, leaves_open)
        self.info = F.CreateBlockInfo(clientApi.GetLevelId())

    def read(self, k):
        return self.info.GetBlock(k)

    def box(self, k):
        b = self.info.GetBlockCollision(k)
        return (b["min"], b["max"]) if b else (k, k)

    def liquid(self, k):
        return None             # 客户端读不到含水方块里的水，画面上当它没有


class Pen(object):
    """往一个实体上写动画变量，没变的不写。"""

    def __init__(self, eid):
        self.comp = F.CreateQueryVariable(eid)
        self.last = {}

    def put(self, name, value):
        old = self.last.get(name)
        if old is None or abs(old - value) > 2e-3:
            self.last[name] = value
            self.comp.Set(PRE + name, float(value))


class Steed(object):
    def __init__(self, hid, world):
        self.id, self.world = hid, world
        self.pos, self.rot, self.query = F.CreatePos(hid), F.CreateRot(hid), F.CreateQueryVariable(hid)
        x, y, z = self.pos.GetFootPos()
        self.posture = Posture(world, x, y, z, self.rot.GetBodyRot())
        self.hooves = Hooves(self.posture)
        self.pen = Pen(hid)
        self.tree = None                # True：骨骼是一棵树（v3 模型）；False：平铺（v2 模型）
        self.kind = F.CreateEngineType(hid).GetEngineTypeStr()
        self.state = None
        self.rider = None
        self.clock = None
        self.weight = self.weightO = 0.0
        self.saddle = None
        self.up = 0.0                   # 这一帧鞍座比实体脚底高多少，镜头要用
        self.near = True
        self.trod, self.moved, self.beats = None, 0.0, 0         # 马蹄声的节拍

    # ---- 状态与节拍 ----
    def take(self, state):
        self.state = state
        pid = state[1]
        if pid and (not self.rider or self.rider.id != pid):
            self.rider = Rider(pid)

    def leave(self):
        self.state = None

    def life(self):
        """实体自己的时钟：整数部分是第几 tick，小数部分是两 tick 之间走到哪。"""
        return (self.query.GetMolangValue("query.life_time") or 0.0) * 20

    def step(self):
        """到了新的 tick 就推一次姿态。返回这一帧的插值位置；画面上已经没它的事时返回 None。"""
        now = self.life()
        beat = int(floor(now + 1e-3))
        if beat != self.clock:
            spot = self.pos.GetFootPos()
            if not spot:
                return None
            self.clock = beat
            self.weightO = self.weight
            self.weight = min(self.weight + FADE_IN, 1.0) if self.state else max(self.weight - FADE_OUT, 0.0)
            eye = self.rider.look_around(self.posture) if self.rider and self.state else None
            self.posture.tick(spot[0], spot[1], spot[2], self.rot.GetBodyRot(), self.state, eye)
            if beat % 10 == 0:
                self.world.clear()
                self.pen.last.clear()           # 重建渲染、换皮肤会把变量清零，隔一会儿全写一遍
                if self.rider:
                    self.rider.pen.last.clear()
        return clamp(now - beat, 0.0, 1.0)

    # ---- 每帧 ----
    def frame(self, a):
        p, put = self.posture, self.pen.put
        w = lerp(a, self.weightO, self.weight)
        if self.tree is None:
            self.tree = bool(F.CreateModel(self.id).GetBonePositionFromMinecraftObject("LegBL"))
            put("tree", 1.0 if self.tree else 0.0)
        wet = bool(self.state and self.state[2] & (SWIM | WET))
        saddle = self.saddle = Saddle(p, a, wet)
        slope = (lerp(a, p.pitchO, p.pitch) + lerp(a, p.swayO, p.sway)) * RAD
        jump = lerp(a, p.jumpO, p.jump) * RAD
        bank = lerp(a, p.leanO, p.lean) * RAD
        pitch, tilt = slope + jump, slope + saddle.pitch * RAD
        body = tilt + jump
        # 身体绕前后蹄转：抬头跳起时绕后蹄，其余绕前蹄
        pivot = -V.HIND_HOOVES if jump > 0 else V.FORE_HOOVES
        ahead, high = V.LEG_LENGTH * sin(tilt) - pivot, V.LEG_LENGTH * (1 - cos(tilt))
        forward = ahead * cos(jump) - high * sin(jump) + pivot
        rise = ahead * sin(jump) + high * cos(jump)
        lift = lerp(a, p.upO, p.up) + self.hooves.fit
        self.up = lift
        lift += saddle.lift + rise * cos(bank)
        m = V.turn(-body, 0.0, -bank)
        tx, ty, tz = -rise * sin(bank), -lift, -forward
        yaw = lerp(a, p.yawO, p.yaw) * RAD
        f = Frame(lerp(a, p.xo, p.x), lerp(a, p.yo, p.y), lerp(a, p.zo, p.z), -sin(yaw), cos(yaw), m, tx, ty, tz)
        legs = self.hooves.pose(f, saddle.limb, saddle.phase, slope, a, not self.near)

        put("w", w)
        put("bp", -body * V.DEG)
        put("bb", -bank * V.DEG)
        self.spot("b", m, tx, ty, tz, 0.0, -13.0, 9.0, 0.0, 0.0)
        for i in xrange(4):
            r, y, z = legs[i]
            if self.tree:
                put(LEGS[i] + "r", r * V.DEG)
                put(LEGS[i] + "y", -y)
                put(LEGS[i] + "z", z)
            else:
                put(LEGS[i] + "r", (r - body) * V.DEG)
                self.spot(LEGS[i], m, tx, ty, tz, 3.0 if i % 2 == 0 else -3.0, -11.0, -9.0 if i < 2 else 9.0, y, z)
        # 颈：低头抬头抵消身子的俯仰，快转弯时先扭过去
        shake, roll = p.head_shake(a)
        reach = self.rider.neckReach if self.rider else 0.0
        nx = .5235988 + V.neck_counter(pitch) + reach
        if saddle.limb > .2:
            nx += cos((p.stride - p.limb * (1 - a)) * .8) * .15 * saddle.limb
        ny = clamp(self.state[7] if self.state else 0.0, -20.0, 20.0) * RAD + shake
        if self.tree:
            put("nx", nx * V.DEG)
            put("ny", ny * V.DEG)
            put("nz", roll * V.DEG)
        else:
            self.angle("n", V.times(m, V.turn(nx, ny, roll)), "xyz")
            self.angle("r", V.times(m, V.turn(nx - .5235988, ny, roll)), "xyz")
            self.spot("np", m, tx, ty, tz, 0.0, -17.0, -8.0, 0.0, 0.0)
            if self.kind in ("minecraft:donkey", "minecraft:mule"):
                flap = cos(saddle.phase + 3.14159265) * saddle.limb * .16
                for name, side, sway in (("g1", -5.0, flap), ("g2", 5.0, -flap)):
                    self.angle(name, V.times(m, V.turn(sway, 1.5707963 if side > 0 else -1.5707963, 0.0)), "abc")
                    self.spot(name, m, tx, ty, tz, side, -21.0, 11.0, 0.0, 0.0)
        put("t", (saddle.limb * .75 + lerp(a, p.tailO, p.tail)) * V.DEG)
        if self.rider:
            self.rider.frame(self, a, w, f, m, tx, ty, tz, pitch, bank, body, jump, saddle)

    def spot(self, name, m, tx, ty, tz, x, y, z, dy, dz):
        """平铺模型：骨骼的转轴跟着身体转过去之后，离原处多远（像素）。"""
        a, b, c = V.apply(m, x, y + dy, z + dz)
        put = self.pen.put
        put(name + "x", a + tx * 16 - x)
        put(name + "y", y - b - ty * 16)
        put(name + "z", c + tz * 16 - z)

    def angle(self, name, m, keys):
        for k, v in zip(keys, V.angles(m)):
            self.pen.put(name + k, v * V.DEG)

    def drop(self):
        self.pen.put("w", 0.0)
        if self.rider:
            self.rider.drop()
