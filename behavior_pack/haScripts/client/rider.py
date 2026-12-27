# -*- coding: utf-8 -*-
# 马背上的人：坐在鞍上随步态起伏，踩镫、握缰、前倾后仰，拉弓时侧过身，穿树叶时抬臂挡脸。
# 移植自 Horsing Around（GabePurc，LGPL-3.0-only）的 RidePoser.drawSeat 与 RiderPose。
from math import acos, atan2, cos, exp, pi, sin, sqrt

import mod.client.extraClientApi as clientApi

from . import form as V
from ..common.tuning import RAD, clamp, lerp, smoothstep, wrap

F = clientApi.GetEngineCompFactory()
PX = 16 / .9375                 # 玩家模型：每格多少像素
CORE = -V.RIDER_SEAT_HEIGHT * PX
RIDER_VARS = ["rw", "ry", "sx", "sy", "sz", "hx", "hy", "hz", "tx", "ty", "wx", "wz", "wa", "wb", "wc", "pitch", "raw", "law", "strike"] \
    + [leg + k for leg in ("rl", "ll") for k in "abcxyz"] + [arm + k for arm in ("ra", "la") for k in "xyz"]
WEAPON = "query.equipped_item_any_tag('slot.weapon.mainhand', 'minecraft:is_tool', 'minecraft:is_sword', 'minecraft:is_axe', " \
         "'minecraft:is_pickaxe', 'minecraft:is_shovel', 'minecraft:is_hoe', 'minecraft:is_trident', 'minecraft:is_spear', 'minecraft:is_mace')"
HOLDING = "query.get_equipped_item_name('main_hand') == '%s'"


class Rider(object):
    def __init__(self, pid):
        from .steed import Pen
        self.id = pid
        self.pos, self.rot, self.query = F.CreatePos(pid), F.CreateRot(pid), F.CreateQueryVariable(pid)
        self.pen = Pen(pid)
        self.neckReach = self.neckRate = self.sitBack = self.sitRate = 0.0
        self.roomAt = None
        self.rel = (0.0, .7, -.2)
        self.weapon = self.bow = self.crossbow = False
        self.beat = 0
        self.pull, self.loosed = 0.0, None

    def ask(self, molang):
        return (self.query.EvalMolangExpression(molang) or {}).get("value") or 0.0

    def look_around(self, p):
        """每 tick：坐在马背上的什么位置、手里拿着什么。返回眼睛的位置。"""
        eye, foot = self.pos.GetPos(), self.pos.GetFootPos()
        if not eye or not foot:
            return None
        dx, dy, dz = foot[0] - p.x, foot[1] - p.y, foot[2] - p.z
        if abs(dx) + abs(dy) + abs(dz) < 3:
            ahead, right = dx * p.fx + dz * p.fz, -dx * p.fz + dz * p.fx
            old = self.rel
            self.rel = old[0] + (right - old[0]) * .3, old[1] + (dy - old[1]) * .3, old[2] + (ahead - old[2]) * .3
        self.beat += 1
        if self.beat % 5 == 1:
            self.weapon = bool(self.ask(WEAPON))
            self.bow = bool(self.ask(HOLDING % "bow"))
            self.crossbow = bool(self.ask(HOLDING % "crossbow"))
            self.weapon = self.weapon or self.bow or self.crossbow
        return eye

    # ---- 每帧 ----
    def frame(self, steed, a, w, f, m, tx, ty, tz, pitch, bank, body, jump, saddle):
        p, put = steed.posture, self.pen.put
        air = lerp(a, p.airO, p.air)
        lean = bank * V.RIDER_BANK_FOLLOW
        fold = air * air * (3 - 2 * air) * V.RIDER_JUMP_FOLD * RAD + max(jump, 0.0) * (V.RIDER_JUMP_FOLLOW - V.RIDER_UPHILL_LEAN)
        tip = -max(pitch, 0.0) * V.RIDER_UPHILL_LEAN - fold + (
            saddle.pitch * V.RIDER_SADDLE_PITCH_FOLLOW - lerp(a, p.seatLeanO, p.seatLean) + lerp(a, p.inertiaO, p.inertia) + lerp(a, p.pushO, p.push)) * RAD
        # 鞍座转到哪了（模型坐标，格）
        sx, sy, sz = V.apply(m, 0.0, -V.SEAT_UP - V.RIDER_SEAT_HEIGHT, -V.SEAT_FORWARD)
        sx, sy, sz = sx + tx, sy + ty + V.RIDER_SEAT_HEIGHT, sz + tz
        tip += self.make_room(p.age + a, m, tx, ty, tz, sx, sy, sz, pitch, tip, lean)
        r = V.turn(-tip, 0.0, -lean)

        yaw = lerp(a, p.yawO, p.yaw)
        look = self.rot.GetRot() or (0.0, yaw)          # 骑手刚退出游戏时，人先没了
        put("rw", w)
        put("ry", yaw)
        put("sx", (sx + self.rel[0]) * PX)              # 减去引擎本来放的位置
        put("sy", (-sy - self.rel[1]) * PX)
        put("sz", (sz + self.rel[2]) * PX)
        put("wx", -tip * V.DEG)
        put("wz", -lean * V.DEG)
        self.around("wa", "wb", "wc", r, 0.0, -12.0, 0.0, 0.0, 0.0)

        # 腿跟着马肚子走，不跟着上身仰俯
        back, roll = tip - body, lean - bank
        pelvis = -lerp(a, p.seatRockO, p.seatRock) * saddle.lift * V.PELVIS_SLIDE
        drop, slide = 12 * (cos(pelvis) - 1), 12 * sin(pelvis)
        for name, s in (("rl", 1.0), ("ll", -1.0)):
            leg = V.times(r, V.turn(-V.STIRRUP_LEG_FORWARD + back, s * V.STIRRUP_TOE_OUT, s * V.STIRRUP_LEG_SPLAY + roll))
            for k, v in zip("abc", V.angles(leg)):
                put(name + k, v * V.DEG)
            self.around(name + "x", name + "y", name + "z", r, -1.9 * s, -12.0, 0.0, drop, slide)

        # 头朝着看的方向，身子只跟一部分
        facing = clamp(wrap(look[1] - yaw), -V.LOOK_LIMIT, V.LOOK_LIMIT)
        down = look[0] * RAD
        twist = clamp(facing * V.TORSO_TWIST, -V.TORSO_TWIST_MAX, V.TORSO_TWIST_MAX) * RAD
        head = facing * RAD
        bob = -saddle.lift * (.5 + .5 * saddle.limb) * V.HAND_BOB
        hands = [self.rest(1.0, True, twist, bob), self.rest(-1.0, False, twist, bob)]        # 右、左
        weights = [1.0, 1.0]
        using = self.ask("query.main_hand_item_use_duration") > 0
        drawn = self.bow and using
        release = 0.0 if drawn else self.let_go(p.age + a)
        nod = turned = 0.0
        if drawn or release > 0:
            twist, hands = self.archery(head, down, twist, hands, release)
        elif self.crossbow:
            twist, weights = clamp(head, -V.BOW_TWIST_MAX, V.BOW_TWIST_MAX), [0.0, 0.0]
        else:
            if using:
                weights[0] = 0.0
            shield = lerp(a, p.shieldO, p.shield)
            if shield > 0:
                x, y, z = hands[1]
                hands[1] = lerp(shield, x, -V.SHIELD_ARM_RAISE + bob * .5), lerp(shield, y, V.SHIELD_ARM_INWARD + twist), lerp(shield, z, 0.0)
                nod, turned = V.SHIELD_HEAD_TUCK * shield, -V.SHIELD_HEAD_TURN * shield
        put("tx", pelvis * V.DEG)
        put("ty", twist * V.DEG)
        inside = V.flip(V.turn(pelvis, twist, 0.0))         # 头和手挂在身子上：先抵消身子的转动
        for name, x, y, z in (("h", down + nod, head + turned, 0.0), ("ra",) + tuple(hands[0]), ("la",) + tuple(hands[1])):
            for k, v in zip("xyz", V.angles(V.times(inside, V.turn(x, y, z)))):
                put(name + k, v * V.DEG)
        put("raw", weights[0])
        put("law", weights[1])
        put("strike", 0.0 if drawn or release > 0 or using else 1.0)
        put("pitch", down * V.DEG)

    def around(self, nx, ny, nz, r, x, y, z, dy, dz):
        """绕鞍座转过去以后，这个转轴离原处多远（像素）。"""
        a, b, c = V.apply(r, x, y + dy - CORE, z + dz)
        self.pen.put(nx, a - x)
        self.pen.put(ny, y - b - CORE)
        self.pen.put(nz, c - z)

    def rest(self, side, main, twist, bob):
        """握缰；主手拿着家伙时垂在身侧，随时能用。side：右 1，左 -1。"""
        if main and self.weapon:
            return -V.READY_ARM_FORWARD + bob, side * V.READY_ARM_YAW + twist, side * V.READY_ARM_OUT
        return -V.REINS_ARM_FORWARD + bob, -side * V.REINS_ARM_INWARD + twist * .5, 0.0

    # ---- 弓 ----
    def let_go(self, now):
        """松弦之后那半秒：返回还剩多少。"""
        if self.pull <= 0:
            return 0.0
        if self.loosed is None:
            self.loosed = now
        left = 1 - (now - self.loosed) / V.BOW_RELEASE_TICKS
        if left <= 0:
            self.pull = 0.0
            return 0.0
        return left

    def archery(self, head, down, twist, hands, release):
        if release > 0:
            pull, since = self.pull, 1 - release
            flick, up = min(since / V.BOW_FLICK_SHARE, 1.0), 1 - smoothstep((since - V.BOW_HOLD_SHARE) / (1 - V.BOW_HOLD_SHARE))
        else:
            drawn = max(self.ask("query.main_hand_item_max_duration - (query.main_hand_item_use_duration - query.frame_alpha + 1.0)"), 0.0)
            t = drawn / V.BOW_FULL_DRAW_TICKS
            self.pull = pull = min((t * t + 2 * t) / 3, 1.0)
            self.loosed = None
            flick, up = 0.0, smoothstep(drawn / V.BOW_RAISE_TICKS)
        yaw = lerp(up, twist, clamp(head - V.BOW_SIDE_ON, -V.BOW_TWIST_MAX, V.BOW_TWIST_MAX))
        bow = -5 * cos(yaw), 2.0, 5 * sin(yaw)                  # 右肩、左肩（像素）
        string = 5 * cos(yaw), 2.0, -5 * sin(yaw)
        bx, by = -pi / 2 + down, head - V.BOW_ARM_IN
        reach = 10 - V.BOW_NOCK
        hx = sin(bx) * sin(by) * reach + bow[0]
        hy = cos(bx) * reach + bow[1]
        hz = sin(bx) * cos(by) * reach + bow[2]
        ax, ay, az = V.apply(V.turn(down, head, 0.0), -V.BOW_ANCHOR[0], V.BOW_ANCHOR[1], V.BOW_ANCHOR[2])
        far = sqrt((ax - hx) ** 2 + (ay - hy) ** 2 + (az - hz) ** 2)
        back = V.BOW_FLICK * flick * pull / far if far > 1e-3 else 0.0
        x = lerp(pull, hx, ax) + (ax - hx) * back - string[0]
        y = lerp(pull, hy, ay) + (ay - hy) * back - string[1]
        z = lerp(pull, hz, az) + (az - hz) * back - string[2]
        span = max(sqrt(x * x + y * y + z * z), 1e-3)
        aim = (bx, by, 0.0), (-acos(clamp(y / span, -1.0, 1.0)), atan2(-x, -z), 0.0)
        return yaw, [tuple(lerp(up, c, d) for c, d in zip(hands[i], aim[i])) for i in (0, 1)]

    # ---- 别让马头撞上脸 ----
    def make_room(self, now, m, tx, ty, tz, sx, sy, sz, pitch, tip, lean):
        dt = 1.0 if self.roomAt is None else clamp((now - self.roomAt) * .05, 0.0, .1)
        self.roomAt = now
        neck = V.neck_counter(pitch)

        def room(bend, sit):
            c, s = cos(bend), sin(bend)
            ahead = V.NECK_BASE_FORWARD + V.HEAD_FORWARD * c + V.HEAD_UP * s
            high = V.NECK_BASE_UP - V.HEAD_FORWARD * s + V.HEAD_UP * c
            hx, hy, hz = V.apply(m, 0.0, -high, -ahead)
            hx, hy, hz = hx + tx, hy + ty, hz + tz
            r = V.turn(-(tip + sit), 0.0, -lean)
            base = sy - V.RIDER_SEAT_HEIGHT
            gaps = []
            for up in (V.RIDER_HEAD_ABOVE_SEAT, V.RIDER_CHEST_ABOVE_SEAT):
                x, y, z = V.apply(r, 0.0, -up, 0.0)
                gaps.append(sqrt((x + sx - hx) ** 2 + (y + base - hy) ** 2 + (z + sz - hz) ** 2))
            return min(gaps[0] - V.HEAD_ROOM, gaps[1] - V.CHEST_ROOM)

        def least(most, test):
            tight = 0.0
            for k in xrange(V.ROOM_STEPS + 1):
                got = test(most * k / V.ROOM_STEPS)
                if got >= 0:
                    return 0.0 if k == 0 else most * (k - 1 + tight / (tight - got)) / V.ROOM_STEPS
                tight = got
            return most

        def ease(rate, value, want):
            w = 1.0 / (V.ROOM_IN_SECONDS if want > value else V.ROOM_OUT_SECONDS)
            rate = (rate + w * w * dt * (want - value)) / (1 + 2 * w * dt + w * w * dt * dt)
            return rate, max(value + rate * dt, 0.0)

        reach = least(V.NECK_REACH_MAX * RAD, lambda n: room(neck + n, 0.0))
        self.neckRate, self.neckReach = ease(self.neckRate, self.neckReach, reach)
        sit = least(V.SIT_BACK_MAX * RAD, lambda n: room(neck + reach, n)) if reach > 0 else 0.0
        self.sitRate, self.sitBack = ease(self.sitRate, self.sitBack, sit)
        return self.sitBack

    def drop(self):
        self.pen.put("rw", 0.0)
