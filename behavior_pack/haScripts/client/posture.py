# -*- coding: utf-8 -*-
# 一匹被骑着的马在画面上该是什么姿态：每 tick 推一次，每帧在前后两 tick 之间插值。
# 移植自 Horsing Around（GabePurc，LGPL-3.0-only）的 RideController.tickVisual 与 RideState。
# 角度单位是度，抬头、右倾为正；高度单位是格，up 是身体相对实体脚底画高了多少。
from math import atan2, cos, exp, floor, sin, sqrt, tan

from . import form as V
from ..common import tuning as T
from ..common.tuning import RAD, clamp, lerp

LOW = float("-inf")         # 往下找到底也没有地面
GROUND, SWIM, SPENT, LEAPT, CLIMB, BUMP, WET, LOCKED = 1, 2, 4, 8, 16, 32, 64, 128
STEP = T.RIDDEN_STEP_HEIGHT


class Posture(object):
    def __init__(self, world, x, y, z, yaw):
        self.world = world
        self.age = 0
        self.x = self.xo = x
        self.y = self.yo = y
        self.z = self.zo = z
        self.yaw = self.yawO = yaw
        self.fx, self.fz = -sin(yaw * RAD), cos(yaw * RAD)
        # 插值用的成对数值：后一 tick / 前一 tick
        self.lean = self.leanO = self.pitch = self.pitchO = self.sway = self.swayO = 0.0
        self.jump = self.jumpO = self.up = self.upO = 0.0
        self.seatLean = self.seatLeanO = V.FORWARD_LEAN_STILL
        self.seatRock = self.seatRockO = self.inertia = self.inertiaO = 0.0
        self.shield = self.shieldO = self.push = self.pushO = 0.0
        self.air = self.airO = self.rise = self.riseO = self.tail = self.tailO = 0.0
        self.pace = self.paceO = 0.0
        self.foreLeg = self.foreLegO = self.hindLeg = self.hindLegO = 0.0
        self.limb = self.limbO = self.stride = 0.0          # 步态动画的快慢与步程
        # 内部状态
        self.leanRate = self.swayRate = self.jumpRate = self.offsetRate = self.pitchTurn = 0.0
        self.tilt = self.seatLeanRate = self.seatRockRate = self.inertiaRate = self.pushRate = self.tailRate = 0.0
        self.riseEase = self.drawnRise = self.lastRise = 0.0
        self.fore = self.hind = self.foreGround = self.hindGround = self.foreRise = self.hindRise = y
        self.foreV = self.hindV = 0.0
        self.foreFoot = self.hindFoot = y
        self.chestRoom = 1e9
        self.flying = self.landing = self.inAir = self.leapLegs = False
        self.grounded = True
        self.clump = None
        self.shakeAt = -999
        self.flat = None            # 脚下一圈是平地时的高度

    # ---- 插值 ----
    def at(self, name, a):
        old = getattr(self, name + "O")
        return old + (getattr(self, name) - old) * a

    def head_shake(self, a):
        """力竭和拒跳时甩头：返回（偏转，侧倾），弧度。"""
        t = self.age + a - self.shakeAt
        if t < 0 or t > T.HEAD_SHAKE_TICKS:
            return 0.0, 0.0
        phase = t * T.HEAD_SHAKE_RATE
        k = sin(3.14159265 * t / T.HEAD_SHAKE_TICKS) ** 2
        return -sin(phase) * T.HEAD_SHAKE_YAW * k, cos(phase) * T.HEAD_SHAKE_ROLL * k

    # ---- 找地面 ----
    def surface(self, x, z, highest, lowest):
        """这一点的地面高度；LOW 是没有，None 是被挡住了。"""
        h, ok = self.world.floor_under(x, z, highest, lowest, T.WADE_DEPTH)
        return h if ok > 0 else LOW if ok == 0 else None

    def footing(self, along, joint):
        h = self.surface(self.x + self.fx * along, self.z + self.fz * along, joint, self.y - V.STEP_REACH - abs(along))
        return None if h == LOW else h

    def below(self, x, z, feet):
        h = self.surface(x, z, feet + STEP + .01, feet - 1.5)
        return feet if h is None else feet - 1.5 if h == LOW else h

    def support(self, reach):
        half = V.STEP_FOOTPRINT * .5
        climb = max(reach - V.FORE_HOOVES, 0.0)
        return (self.support_at(reach - half, climb) + self.support_at(reach + half, climb)) * .5

    def support_at(self, reach, climb):
        x, y, z, fx, fz = self.x, self.y, self.z, self.fx, self.fz
        drop = V.STEP_REACH if reach < 0 else V.STEP_REACH + reach + .5
        ground = self.surface(x + fx * reach, z + fz * reach, y + climb + STEP + .01, y - drop)
        if ground is None or ground < y - drop:
            return y
        top, near = ground, reach - 1.0
        while top > y + STEP + .01:         # 前面高出一步以上：中间得有台阶接得上才算数
            if near < -1.0:
                return y
            start, top = top, None
            for side in (0.0, T.RIDDEN_WIDTH * .5, -T.RIDDEN_WIDTH * .5):
                top = self.surface(x + fx * near - fz * side, z + fz * near + fx * side, start + .01, start - STEP - .01)
                if top is not None and top != LOW:
                    break
            if top is None or top == LOW:
                return y
            near -= 1.0
        return ground

    # ---- 每 tick ----
    def tick(self, x, y, z, yaw, state, eye=None):
        """state 是服务端发来的骑行状态，见 server/mount.py 的 tell；骑手已下马时传 None。"""
        self.age += 1
        flags = state[2] if state else GROUND
        per = state[13] if state else .5
        self.xo, self.yo, self.zo, self.yawO = self.x, self.y, self.z, self.yaw
        if abs(x - self.xo) + abs(y - self.yo) + abs(z - self.zo) > 8:      # 传送
            self.__init__(self.world, x, y, z, yaw)
            return
        self.x, self.y, self.z = x, y, z
        self.yaw = self.yawO + T.wrap(yaw - self.yawO)
        self.fx, self.fz = fx, fz = -sin(yaw * RAD), cos(yaw * RAD)
        dx, dy, dz = x - self.xo, y - self.yo, z - self.zo
        pace = sqrt(dx * dx + dz * dz)
        ground, leapt = bool(flags & GROUND), bool(flags & LEAPT)
        wet, bank = bool(flags & (SWIM | WET)), state[10] if state else 0
        self.stay_flat()

        # 转弯倾斜
        turn = state[6] if state else self.yaw - self.yawO
        self.leanO = self.lean
        self.leanRate = V.spring(self.leanRate, clamp(turn * pace * pace * V.LEAN_GAIN, -V.LEAN_MAX, V.LEAN_MAX) - self.lean, V.LEAN_FREQUENCY)
        self.lean += self.leanRate
        # 骑手的惯性
        surge = pace - self.pace
        self.paceO, self.pace = self.pace, pace
        self.inertiaO = self.inertia
        want = clamp(surge * V.INERTIA_GAIN, -V.INERTIA_MAX, V.INERTIA_MAX) if state else 0.0
        self.inertiaRate += (want - self.inertia) * V.INERTIA_STIFFNESS - self.inertiaRate * V.INERTIA_DAMPING
        self.inertia = clamp(self.inertia + self.inertiaRate, -V.INERTIA_MAX, V.INERTIA_MAX)
        # 坐姿
        self.seatLeanO, self.seatRockO = self.seatLean, self.seatRock
        run, gallop = paces(self.limb)
        lean = V.FORWARD_LEAN_STILL + (V.FORWARD_LEAN_MOVING - V.FORWARD_LEAN_STILL) * min(self.limb * 5, 1.0) \
            + (V.FORWARD_LEAN_GALLOP - V.FORWARD_LEAN_MOVING) * gallop
        self.seatLeanRate = V.spring(self.seatLeanRate, lean - self.seatLean, V.SEAT_FREQUENCY)
        self.seatLean += self.seatLeanRate
        self.seatRockRate = V.spring(self.seatRockRate, run * (1 - (1 - V.PELVIS_GALLOP_SHARE) * gallop) - self.seatRock, V.SEAT_FREQUENCY)
        self.seatRock += self.seatRockRate
        self.brush(min(pace / per, 1.0), eye)

        self.pitchO, self.jumpO, self.upO, self.foreLegO, self.hindLegO = self.pitch, self.jump, self.up, self.foreLeg, self.hindLeg
        if abs(self.up) > V.STEP_SNAP:
            self.up = self.sway = self.swayRate = 0.0
            self.flying = not ground
            self.carry(0.0)
            self.foreGround = self.hindGround = self.foreRise = self.hindRise = y
        was_flying = self.flying
        if bank > 0:
            progress = min((bank - 1) / max(state[11], 1.0), 1.0)
            self.pitch += (T.HEAVE_PITCH * sin(progress * 3.14159265) - self.pitch) * T.HEAVE_PITCH_EASE
            before = self.yo + self.up
            self.up = min(before + V.spring(self.drawnRise, y - before, V.WATER_HEIGHT_FREQUENCY), state[12] - T.BANK_CLEARANCE) - y
            self.flying = True
        elif wet and not ground:
            climb = atan2(dy, pace + 1e-3) / RAD * V.AIR_PITCH_SCALE
            self.pitch += (clamp(climb, -V.AIR_PITCH_MAX, V.AIR_PITCH_MAX) - self.pitch) * V.WATER_PITCH_EASE
            before = self.yo + self.up
            self.up = before + V.spring(self.drawnRise, y - before, V.WATER_HEIGHT_FREQUENCY) - y
            self.flying = True
        else:
            self.feet(pace, dy, ground, leapt, state, was_flying)
        if self.flying:
            self.landing = False
            self.carry(y + self.up - self.yo - self.upO)
            self.chestRoom = 1e9
            self.foreLeg *= .5
            self.hindLeg *= .5
        if not self.flying or ground or wet or bank > 0:
            self.jumpRate = V.spring(self.jumpRate, -self.jump, V.JUMP_PITCH_LAND)
            self.jump += self.jumpRate
            if abs(self.jump) < 1e-3 and abs(self.jumpRate) < 1e-3:
                self.jump = self.jumpRate = 0.0
        # 腾空时的腿
        self.inAir = self.flying and not ground and not wet and bank == 0
        self.airO, self.riseO = self.air, self.rise
        self.air += clamp((1.0 if self.inAir else 0.0) - self.air, -V.AIR_LEGS_OUT, V.AIR_LEGS_IN)
        self.riseEase += (clamp(dy / V.AIR_LEG_RISE, -1.0, 1.0) - self.riseEase) * V.AIR_LEG_PHASE_EASE
        self.rise += (self.riseEase - self.rise) * V.AIR_LEG_PHASE_EASE
        if leapt:
            self.leapLegs = True
        elif self.air <= 0:
            self.leapLegs = False
        self.swish(min(pace / per, 1.0))
        self.grounded = ground
        self.drawnRise = y + self.up - self.yo - self.upO
        self.offsetRate = self.up - self.upO
        self.rock()
        # 步态动画
        self.limbO = self.limb
        self.limb += ((0.0 if self.inAir and not ground else min(pace / per, 1.0)) - self.limb) * (V.AIR_STRIDE_STOP if self.inAir and not ground else .4)
        self.stride += self.limb

    def feet(self, pace, dy, ground, leapt, state, was_flying):
        """在地上：身体跟着前后蹄下的地面走；离地：按飞行方向抬头低头。"""
        drawn = self.yo + self.upO
        off = self.running_off(pace, drawn, leapt)
        if ground and not off:
            self.flying = False
        elif self.flying and not ground and dy < 0 and not leapt and self.fore_down(dy):
            self.flying = False
        elif not self.flying and (dy > 0 or leapt or off or self.below(self.x, self.z, drawn) < drawn - V.STEP_REACH and self.below(
                self.x - self.fx * V.HIND_HOOVES, self.z - self.fz * V.HIND_HOOVES, drawn) < drawn - V.STEP_REACH):
            self.flying = True
        if not self.flying:
            if was_flying:
                self.tilt = self.pitch
            self.steps(pace, max(-dy, 0.0) if was_flying else -1.0, state)
            return
        flight = atan2(dy, max(pace, V.JUMP_PITCH_PACE_MIN)) / RAD * V.JUMP_PITCH_SCALE
        self.jumpRate = V.spring(self.jumpRate, clamp(flight, -V.JUMP_PITCH_DOWN, V.JUMP_PITCH_UP) - self.jump, V.JUMP_PITCH_FREQUENCY)
        self.jump += self.jumpRate
        self.pitch -= clamp(self.pitch * V.PITCH_SMOOTHING, -V.AIR_PITCH_RELEASE, V.AIR_PITCH_RELEASE)
        self.offsetRate = V.spring(self.offsetRate if was_flying else self.drawnRise - dy if dy > 0 else 0.0, -self.up, V.AIR_OFFSET_FREQUENCY)
        if self.up * self.offsetRate < 0:
            self.offsetRate = clamp(self.offsetRate, -V.AIR_OFFSET_MAX_STEP, V.AIR_OFFSET_MAX_STEP)
        self.up += self.offsetRate

    def running_off(self, pace, drawn, leapt):
        if pace < V.RUN_OFF_SPEED or leapt or self.flat is not None:
            return False
        x, z, fx, fz, h = self.x, self.z, self.fx, self.fz, V.FORE_HOOVES
        return self.below(x + fx * h, z + fz * h, drawn) < drawn - V.STEP_REACH \
            and self.below(x + fx * h * .5, z + fz * h * .5, drawn) < drawn - V.STEP_REACH

    def fore_down(self, dy):
        if self.pitch > -V.FORE_DOWN_TILT and self.up > -V.FORE_DOWN_BELOW:
            return False
        fore = self.fore + dy
        foot = self.footing(V.FORE_HOOVES * cos(self.pitch * RAD), fore + STEP + .01)
        return foot is not None and fore <= foot

    def rock(self):
        """俯仰突然变向时，身体带一点余晃。"""
        turn = self.pitch + self.jump - self.pitchO - self.jumpO
        kink = turn - self.pitchTurn
        self.pitchTurn = turn
        self.swayO = self.sway
        rate = self.swayRate - (kink - clamp(kink, -V.PITCH_KINK_FREE, V.PITCH_KINK_FREE))
        if rate or self.sway:
            pull = rate + V.PITCH_SWAY_FREQUENCY * self.sway
            self.sway = (self.sway + pull) * V.PITCH_SWAY_DECAY
            self.swayRate = (rate - V.PITCH_SWAY_FREQUENCY * pull) * V.PITCH_SWAY_DECAY
            if abs(self.sway) < 1e-3 and abs(self.swayRate) < 1e-3:
                self.sway = self.swayRate = 0.0

    def brush(self, pace, eye):
        """脸和胸口蹭到树叶：抬臂挡一下，身子往后让。"""
        self.shieldO, self.pushO = self.shield, self.push
        face = chest = False
        if eye and pace > V.LEAF_BRUSH_MIN_PACE and self.world.leaves_open:
            top, low = int(floor(eye[1])), int(floor(eye[1] - V.LEAF_CHEST_BELOW_EYE))
            for ahead in (V.LEAF_LOOK_NEAR, V.LEAF_LOOK_FAR):
                x, z = int(floor(eye[0] + self.fx * ahead)), int(floor(eye[2] + self.fz * ahead))
                if not face and self.world.get(x, top, z).leaf:
                    face = True
                    if ahead == V.LEAF_LOOK_NEAR and (x, top, z) != self.clump:
                        self.clump = x, top, z
                        self.pushRate += V.LEAF_PUSH_KICK * pace
                chest = chest or self.world.get(x, low, z).leaf
        elif not self.shield and not self.push and not self.pushRate:
            return
        self.shield += clamp((1.0 if face else V.LEAF_SHIELD_CHEST if chest else 0.0) - self.shield, -V.LEAF_SHIELD_DOWN, V.LEAF_SHIELD_UP)
        push = V.LEAF_PUSH_MAX * pace if face or chest else 0.0
        self.pushRate += (push - self.push) * V.LEAF_PUSH_STIFFNESS - self.pushRate * V.LEAF_PUSH_DAMPING
        self.push = clamp(self.push + self.pushRate, -V.LEAF_PUSH_LIMIT * .25, V.LEAF_PUSH_LIMIT)

    def swish(self, pace):
        self.tailO = self.tail
        rise = self.y + self.up - self.yo - self.upO
        weightless = clamp(-(rise - self.lastRise) / T.GRAVITY, -1.0, 1.0)
        self.lastRise = rise
        want = clamp(V.TAIL_WEIGHT * weightless - V.TAIL_DRAG * rise + self.air * V.TAIL_STREAM * pace * pace, -V.TAIL_MAX_DOWN, V.TAIL_MAX_UP)
        self.tailRate += (want - self.tail) * V.TAIL_SPRING - self.tailRate * V.TAIL_DAMPING
        self.tail = clamp(self.tail + self.tailRate, -V.TAIL_MAX_DOWN, V.TAIL_MAX_UP)

    def stay_flat(self):
        """周围两格全是一般高的地面时记下高度，这时四蹄不用逐格去找地。"""
        get, y = self.world.get, self.y
        by = int(floor(y - .01))
        bx, bz = int(floor(self.x)), int(floor(self.z))
        top = None
        for x in xrange(bx - 2, bx + 3):
            for z in xrange(bz - 2, bz + 3):
                b = get(x, by, z)
                if not b.full or get(x, by + 1, z).boxes or get(x, by + 1, z).water:
                    self.flat = None
                    return
        self.flat = by + 1.0

    # ---- 走台阶和坡 ----
    def steps(self, pace, landing, state):
        y = self.y
        w = min(V.STEP_FREQUENCY + pace * V.STEP_FREQUENCY_PER_SPEED, V.STEP_FREQUENCY_MAX)
        ramp = pace * V.STEP_RAMP_PER_SPEED
        crouch, squat = (state[9], state[8]) if state else (0.0, 0.0)
        flat = self.flat
        if flat is not None:
            self.foreGround = self.hindGround = flat
        else:
            chest = V.CHEST_AHEAD * cos(self.tilt * RAD)
            above = V.BELLY_HEIGHT + (V.CHEST_AHEAD - V.FORE_HOOVES) * sin(self.tilt * RAD)
            lead = min(pace * (2.0 / w + 1.0 + ramp), V.STEP_LEAD_MAX)
            self.foreGround = max(self.support(V.FORE_HOOVES + lead), self.support(V.FORE_HOOVES), self.support(chest + lead) - above)
            self.hindGround = max(self.support(lead - V.HIND_HOOVES), self.support(-V.HIND_HOOVES))
        g, time = T.GRAVITY, 1.0
        if landing >= 0:
            fall = -min(self.foreV, 0.0)
            keep = min(fall * V.LAND_KEEP, V.LAND_SPEED_MAX)
            self.carry(-keep)
            if fall > 0:
                time = clamp(1.0 - landing / (fall + g), .05, 1.0)
                self.landing = True
                c = cos(self.tilt * RAD)
                foot = self.footing(V.FORE_HOOVES * c, self.fore + STEP + .01)
                if foot is not None:
                    if self.fore < foot:
                        self.fore = foot - (foot - self.fore) * keep / fall
                    elif self.fore - foot > fall:
                        self.foreV = -fall
                foot = self.footing(-V.HIND_HOOVES * c, self.hind + STEP + .01)
                if foot is not None:
                    if self.hind < foot:
                        self.hind = foot - (foot - self.hind) * keep / fall
                    elif self.hind - foot > fall:
                        self.hindV = -fall
        ease = 1.0 - exp(-1.0 / ramp) if ramp > .05 else 1.0
        self.foreRise = self.foreGround if self.foreGround <= self.foreRise else self.foreRise + (self.foreGround - self.foreRise) * ease
        self.hindRise = self.hindGround if self.hindGround <= self.hindRise else self.hindRise + (self.hindGround - self.hindRise) * ease
        k = (min(V.LAND_FREQUENCY, w) if self.landing and self.fore <= self.foreRise else w) * time
        self.foreV = max((self.foreV + k * k / time * (self.foreRise - self.fore)) / (1 + 2 * k + k * k), self.foreV - g * time)
        self.fore += self.foreV * time
        k = (min(V.LAND_FREQUENCY, w) if self.landing and self.hind <= self.hindRise else w) * time
        self.hindV = max((self.hindV + k * k / time * (self.hindRise - self.hind)) / (1 + 2 * k + k * k), self.hindV - g * time)
        self.hind += self.hindV * time
        self.landing = self.landing and (self.fore < self.foreRise and self.foreV < 0 or self.hind < self.hindRise and self.hindV < 0)
        if abs(self.foreGround - y) < 1e-3 and abs(self.hindGround - y) < 1e-3 and abs(self.tilt) < .5:
            self.foreFoot = self.hindFoot = y
        else:
            c = cos(self.tilt * RAD)
            self.foreFoot = self.footing(V.FORE_HOOVES * c, y + STEP + .01)
            self.hindFoot = self.footing(-V.HIND_HOOVES * c, y + STEP + .01)
        if self.foreFoot is not None and self.fore < self.foreFoot - V.LEG_GIVE:        # 腿缩到头了，身体得让
            push = min(self.foreFoot - V.LEG_GIVE - self.fore, V.LEG_PUSH)
            self.fore += push
            self.foreV = max(self.foreV, push)
        if self.hindFoot is not None and self.hind < self.hindFoot - V.LEG_GIVE:
            push = min(self.hindFoot - V.LEG_GIVE - self.hind, V.LEG_PUSH)
            self.hind += push
            self.hindV = max(self.hindV, push)
        tilt = clamp(atan2(self.fore - self.hind, V.FORE_HOOVES + V.HIND_HOOVES) / RAD * V.SLOPE_SHARE, -V.SLOPE_PITCH_MAX, V.SLOPE_PITCH_MAX)
        line = self.tilt = tilt + crouch * T.LEDGE_CROUCH_PITCH + squat * T.CUT_SQUAT_PITCH
        change = V.spring(self.jumpRate, -self.jump, V.JUMP_PITCH_LAND)
        self.pitch += clamp(line - self.pitch, min(-V.PITCH_RATE_MAX - change, 0.0), max(V.PITCH_RATE_MAX - change, 0.0))
        s = sin(line * RAD)
        tuck = V.LEG_HALF_DEPTH / 16 * abs(s)
        self.up = up = self.sits(line) - crouch * T.LEDGE_CROUCH - squat * T.CUT_SQUAT
        self.chestRoom = 1e9 if flat is not None and abs(line) < .5 else y + up + tuck + V.FORE_HOOVES * s - (
            self.support(V.CHEST_AHEAD * cos(line * RAD)) - V.BELLY_HEIGHT - (V.CHEST_AHEAD - V.FORE_HOOVES) * s)
        self.foreLeg = draw_up(self.foreLeg, self.foreFoot, y + V.FORE_HOOVES * s + up + tuck)
        self.hindLeg = draw_up(self.hindLeg, self.hindFoot, y - V.HIND_HOOVES * s + up + tuck)

    def carry(self, velocity):
        """离地时：前后蹄的高度跟着身体走。"""
        body = self.y + self.up
        span = V.FORE_HOOVES + V.HIND_HOOVES
        line = clamp(self.pitch / V.SLOPE_SHARE, -V.SLOPE_PITCH_MAX, V.SLOPE_PITCH_MAX)
        rise = span * tan(line * RAD)
        self.fore = body + rise * (V.FORE_HOOVES / span)
        self.hind = body - rise * (V.HIND_HOOVES / span)
        shift = self.up - self.sits(line * V.SLOPE_SHARE)
        self.fore += shift
        self.hind += shift
        self.foreV = self.hindV = velocity

    def sits(self, line):
        s = sin(line * RAD)
        fore, hind = self.fore - self.y - V.FORE_HOOVES * s, self.hind - self.y + V.HIND_HOOVES * s
        return max(min(fore, hind), max(fore, hind) - V.LEG_SIT) - V.LEG_HALF_DEPTH / 16 * abs(s)


def draw_up(current, ground, body):
    want = 0.0 if ground is None else clamp(ground - body, 0.0, V.LEG_DRAW_MAX)
    return current + clamp(want - current, -V.LEG_LIFT_RATE, V.LEG_LIFT_RATE)


def paces(limb):
    """步态动画有多接近跑步、疾驰。"""
    run = clamp((limb - V.RUN_ANIMATION_SPEED + .05) * 10, 0.0, 1.0)
    return run, run * clamp((limb - V.GALLOP_ANIMATION_SPEED + .03) * 20, 0.0, 1.0)


class Saddle(object):
    """鞍随步态的起伏与俯仰（原作对原版模型的合成步态）。"""

    def __init__(self, p, a, wet):
        limb = self.limb = lerp(a, p.limbO, p.limb)
        run, gallop = paces(limb)
        canter = run - gallop
        trot = clamp((limb - V.TROT_ANIMATION_SPEED + .02) * 10, 0.0, 1.0) * (1 - run)
        walk = (1 - trot - run) * min(limb * 5, 1.0)
        self.phase = phase = (p.stride - p.limb * (1 - a)) * V.STRIDE * (.2 if wet else 1.0)
        air = lerp(a, p.airO, p.air)
        stance = 1 - air * air * (3 - 2 * air)
        self.lift = stance * ((V.SADDLE_LIFT_WALK * walk + V.SADDLE_LIFT_TROT * trot) * cos(phase * 2)
                              + (V.SADDLE_LIFT_CANTER * canter + V.SADDLE_LIFT_GALLOP * gallop) * cos(phase - 1.04719755))
        self.pitch = stance * ((V.SADDLE_PITCH_WALK * walk + V.SADDLE_PITCH_TROT * trot) * sin(phase * 2)
                               + (V.SADDLE_PITCH_CANTER * canter + V.SADDLE_PITCH_GALLOP * gallop) * sin(phase))
