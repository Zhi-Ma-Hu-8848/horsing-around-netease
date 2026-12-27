# -*- coding: utf-8 -*-
# 一匹被玩家骑着的马：步态、惯性、转向、体力、跳跃、跨栏、攀台、涉水、游泳和上岸。
# 移植自 Horsing Around（GabePurc，LGPL-3.0-only）的 RideController、RideState、Footing 与 AbstractHorseMixin。
# 每 tick 一次：observe 读回引擎走完的结果，drive 算出这一 tick 的速度与朝向，交给 server.py 写回引擎。
from math import floor, ceil, sin, cos, sqrt

from . import awareness as A
from ..common import tuning as T
from ..common.tuning import clamp, wrap, lerp, NONE, RAD, STOP, WALK, TROT, CANTER, GALLOP


class Order(object):
    """骑手这一 tick 的意思。offset：想走的方向相对视线偏多少度。"""

    def __init__(self):
        self.forward = self.back = False
        self.offset = self.look = 0.0
        self.urges = self.spurs = self.reins = self.jumps = 0

    def spend(self):
        self.urges = self.spurs = self.reins = self.jumps = 0


class Ride(object):
    width = T.RIDDEN_WIDTH

    def __init__(self, world, attr, jump, floats=True):
        self.world, self.attr, self.jumpAttr, self.floats = world, attr, jump, floats
        self.per = max(attr * T.TERMINAL_VELOCITY_FACTOR, 1e-3)     # 步速 1 时每 tick 走几格
        self.half = T.RIDDEN_WIDTH * .5
        self.side = max(self.half - .01, .2)
        self.fall = self.harmless = T.longest_fall(T.HORSE_SAFE_FALL, T.HORSE_FALL_DAMAGE, 0)
        self.columns = {}
        self.events = []
        self.order = Order()
        self.stamina, self.exhausted = 1.0, False
        self.age = 0
        self.lastRefusal = -999
        self.lastStride = 0
        self.stride = 0.0
        self.strideSpeed = 0.0
        self.refusals = self.guardStops = self.slips = 0
        self.x = self.y = self.z = self.yaw = 0.0
        self.mx = self.my = self.mz = 0.0
        self.ground, self.blocked, self.bumped, self.headed = True, 0.0, False, False
        self.command = None         # 上一 tick 交给引擎的位移与起点
        self.slip = None
        self.reset()

    def reset(self):
        self.gait, self.runLocked, self.sinceTap = STOP, False, 999
        self.speed = self.yawVelocity = self.turnIntent = self.headLead = self.sidestep = self.bankRate = 0.0
        self.heading = self.yaw
        self.lastPush = 0.0
        self.jumpBuffer = self.jumpRecovery = 0
        self.pendingJump = self.jumpLift = self.hurdleForward = self.hurdleYaw = 0.0
        self.swimming, self.depth = False, 0.0
        self.bankTicks = self.bankLook = 0
        self.bankDuration, self.bankFrom, self.bankTop, self.bankYaw = 1.0, 0.0, 0.0, 0.0
        self.cut, self.cutSquat, self.scuffReady = 0.0, 0.0, True
        self.wasGrounded, self.jumpedOff, self.leapt = True, False, False
        self.avoidOffset = self.avoidTarget = 0.0
        self.avoidReplan, self.search, self.searched = 0, None, 0
        self.way, self.wayPace, self.wayRoom, self.wayDanger, self.wayAngle, self.wayHold = 0, NONE, 0.0, False, 0.0, 0
        self.lineOffset, self.lineYaw, self.lineViewYaw, self.lineSettle, self.lineLast = 0.0, 0.0, 0.0, 0, None
        self.ledgeOnLine = self.hurdleOnLine = False
        self.dangerAhead = self.gapAhead = self.wallAhead = NONE
        self.dangerJumpable = False
        self.riderYaw = self.yaw
        self.leaves, self.rustle = None, 0
        self.end_ledge()

    def end_ledge(self):
        self.ledgeTicks, self.ledgeAir, self.ledgeAsked = 0, False, False
        self.ledgeCrouch = self.ledgeLift = 0.0
        self.ledgeReach, self.ledgeYaw, self.ledgeForward, self.ledgeAirTicks = 0.0, 0.0, 0.0, 0
        self.ledgeMiss = None

    def emit(self, what, *data):
        self.events.append((what,) + data)

    # ---- 引擎走完一 tick 之后 ----
    def observe(self, pos, motion, yaw):
        self.age += 1
        x, y, z = pos
        last = self.command
        self.mx, self.my, self.mz = motion
        self.last = (self.x, self.y, self.z) if last else pos
        self.x, self.y, self.z, self.yaw = x, y, z, yaw
        self.headed = False
        if last:
            wx, wy, wz, decay = last[3], last[4], last[5], last[6]
            dx, dy, dz = x - last[0], y - last[1], z - last[2]
            self.ground = wy < 0 and dy > wy + 1e-3
            self.headed = wy > 0 and dy < wy - 1e-3
            offx, offz = abs(dx - wx) > 2e-3, abs(dz - wz) > 2e-3
            if abs(dx) + abs(dy) + abs(dz) > 6:
                self.ground, offx, offz = True, False, False        # 被传送走了
            elif decay:
                # 引擎在这种情形下的衰减与原作不同，用自己的
                self.mx, self.mz = 0.0 if offx else wx * decay, 0.0 if offz else wz * decay
                self.my = ((0.0 if self.ground or self.headed else wy) - T.GRAVITY) * .98
            self.bumped = offx or offz
            self.after_move(dx, dz, wx, wz)
        r = self.half
        self.box = (x - r, y, z - r, x + r, y + T.HEIGHT, z + r)
        self.inside = (int(floor(x - r)), int(floor(y)), int(floor(z - r)), int(floor(x + r - 1e-7)), int(floor(y + T.HEIGHT)), int(floor(z + r - 1e-7)))
        self.friction = self.world.get(int(floor(x)), int(floor(y - .5000001)), int(floor(z))).friction

    def after_move(self, dx, dz, wx, wz):
        """撞墙挡掉了多少；只蹭到墙角就往旁边让一点。"""
        wanted = wx * wx + wz * wz
        if self.slip:
            self.mx, self.mz = self.slip
            self.slip, self.blocked, self.bumped = None, 0.0, False
            return
        if not self.bumped or wanted < 1e-6:
            self.blocked = 0.0
            return
        blocked = clamp(1 - (dx * wx + dz * wz) / wanted, 0.0, 1.0)
        if (blocked > T.CORNER_SLIP_BLOCKED and self.blocked <= T.CORNER_SLIP_BLOCKED
                and wanted > T.CORNER_SLIP_MIN_SPEED * T.CORNER_SLIP_MIN_SPEED):
            side = self.corner(wx, wz, sqrt(wanted))
            if side:
                self.nudge = side
                self.slip = (wx * .546, wz * .546)
                self.blocked = 0.0
                self.slips += 1
                return
        self.blocked = blocked

    def corner(self, wx, wz, length):
        r = self.half
        b = (self.x - r, self.y, self.z - r, self.x + r, self.y + T.HEIGHT, self.z + r)
        for i in (1, 2, 3):
            for s in (-1, 1):
                sx, sz = -wz / length * i * T.CORNER_SLIP_STEP * s, wx / length * i * T.CORNER_SLIP_STEP * s
                if self.world.free(*A.expand(A.move(b, sx, 0.0, sz), wx, 0.0, wz)):
                    return sx, sz
        return None

    # ---- 一 tick 的决定 ----
    def drive(self):
        """算完以后返回 (vx, vy, vz, yaw, 自管的水平衰减或 None)。"""
        self.steer()
        jumped = False
        if self.pendingJump > 0:
            if self.ground:
                self.launch(self.pendingJump)
                jumped = True
            self.pendingJump = 0.0
        vx, vy, vz = self.mx, self.my, self.mz
        grounded = self.ground and not jumped
        push = self.attr * abs(self.speed)
        self.lastPush = push
        if abs(self.speed) > 1e-3:
            sn, cs = sin(self.heading * RAD), cos(self.heading * RAD)
            aside = -self.sidestep if self.speed > 0 and abs(self.sidestep) > .01 else 0.0
            ahead = 1.0 if self.speed > 0 else -1.0
            length = sqrt(aside * aside + 1)
            push *= .216 / self.friction ** 3 if grounded else T.AIR_CONTROL
            aside, ahead = aside / length * push, ahead / length * push
            vx += aside * cs - ahead * sn
            vz += ahead * cs + aside * sn
        nudge = self.slip and self.nudge
        if nudge:
            vx, vz = nudge
        decay = .546 if grounded else .91
        self.command = (self.x, self.y, self.z, vx, vy, vz, decay if jumped or self.depth > 0 or not grounded else None)
        return vx, vy, vz, self.heading

    def steer(self):
        o = self.order
        jumps, reins = o.jumps, o.reins
        spurs = o.spurs + (1 if self.run_tap(o) else 0)
        o.spend()
        across = o.forward and abs(o.offset) > 70
        forward, back = o.forward or self.runLocked and not o.back, o.back
        if self.ground:
            self.leapt = False
        self.keep_speed_through_drops()
        # 步态 → 目标速度与加速度
        if forward:
            if self.gait == STOP:
                self.gait = GALLOP
                while self.gait > WALK and T.GAIT_SPEED[self.gait] > self.speed + .05:
                    self.gait -= 1
            if reins > 0:
                self.gait = max(self.gait - reins, WALK)
            elif spurs > 0:
                self.gait = min(self.gait + spurs, CANTER if self.exhausted else GALLOP)
            target = T.GAIT_SPEED[self.gait] * (1 - T.TURN_SPEED_LOSS * abs(self.turnIntent) * T.gallop_fraction(self.speed))
            rate = T.GAIT_ACCEL[self.gait] if self.speed < target else T.DECEL_REIN
        else:
            self.gait = STOP
            if back and self.speed <= .01:
                target, rate = T.REVERSE_SPEED, T.REVERSE_ACCEL
            else:
                target = 0.0
                rate = T.DECEL_BRAKE if back else T.REVERSE_ACCEL if self.speed < 0 else T.DECEL_COAST
        # 水
        b = self.box
        depth = self.world.water_depth(b[0], b[1], b[2], b[3], b[4], b[5]) if self.floats else 0.0
        self.depth = depth
        self.swimming = not self.ground and (self.bankTicks > 0 or depth > (T.SWIM_KEEP_DEPTH if self.swimming else T.WADE_DEPTH))
        if self.swimming:
            target, rate = min(target, T.SWIM_SPEED), max(rate, T.SWIM_DECEL)
        elif depth > 0 and target > 0:
            target *= 1 - T.WADE_DRAG * min(depth / T.WADE_DEPTH, 1.0) ** T.WADE_DRAG_CURVE
        # 树叶
        self.leaves = self.leaves_in()
        if self.leaves:
            target *= T.LEAVES_SPEED_FACTOR
            self.rustle -= 1
            if abs(self.speed) >= .05 and self.rustle <= 0:
                self.rustle = 3 + int((1 - T.gallop_fraction(self.speed)) * 6)
                self.emit("rustle", self.leaves)
        # 方向：避障、限速
        want = o.look + o.offset
        self.riderYaw = want
        if self.ground and not self.swimming and not self.ledgeTicks and not self.bankTicks and (forward or self.speed > .02):
            limit = A.look(self, want, forward)
            target = min(target, limit)
            if self.speed > limit:
                rate = max(rate, T.DECEL_BRAKE)
        else:
            A.rest(self)
        want += self.avoidOffset
        turn = abs(wrap(want - self.yaw))
        # 急切转
        footing = self.ground and not self.swimming and not self.ledgeTicks and forward
        ask = T.smoothstep((min(turn, abs(wrap(self.riderYaw - self.yaw))) - T.CUT_START) / (T.CUT_FULL - T.CUT_START)) if footing else 0.0
        self.cut = ask if ask >= self.cut else max(ask, self.cut - T.CUT_RELEASE)
        if self.cut > 0 and self.speed > 0:
            wanted = min(turn / T.CUT_TURN_TICKS, T.TURN_RATE_STILL * lerp(self.cut, 1.0, T.CUT_RATE_SCALE)) * RAD * 20
            target = min(target, T.LATERAL_GRIP * lerp(self.cut, 1.0, T.CUT_GRIP) / max(wanted, 1e-3) / (self.per * 20))
            if self.speed > target:
                rate = max(rate, lerp(self.cut, T.DECEL_REIN, T.CUT_DECEL))
        if self.cut > .5 and self.scuffReady:
            self.scuffReady = False
            if self.speed >= T.GAIT_SPEED[TROT] * T.SCUFF_MIN_TROT:
                self.emit("scuff", 1 if wrap(want - self.yaw) > 0 else -1)
        elif self.cut < .2:
            self.scuffReady = True
        self.cutSquat += ((self.cut if forward else 0.0) - self.cutSquat) * T.CUT_SQUAT_EASE
        # 惯性
        self.speed = min(self.speed + rate, target) if self.speed < target else max(self.speed - rate, target)
        if self.speed > T.CRASH_SPEED and self.blocked > T.CRASH_BLOCKED and depth <= 0:
            self.speed *= T.CRASH_KEEP
            self.gait = min(self.gait, TROT)
        # 体力
        was = self.exhausted
        if self.swimming:
            self.spend(T.STAMINA_DRAIN_SWIM)
        elif self.gait == GALLOP and self.speed > T.GAIT_SPEED[CANTER]:
            self.spend(T.STAMINA_DRAIN_GALLOP)
        else:
            self.regenerate(self.gait)
        self.tiredness(was)
        # 水里
        if self.swimming:
            if self.bankTicks > 0 or (forward or jumps) and self.look_for_bank(False):
                self.heave()
            else:
                self.my = clamp((depth - T.SWIM_FLOAT_DEPTH) * T.SWIM_BUOYANCY, -T.SWIM_SINK_MAX, T.SWIM_RISE_MAX)
        elif self.bankTicks > 0:
            self.bankTicks = 0
        elif depth > 0 and (forward or jumps) and self.look_for_bank(True):
            self.heave()
        self.jumping(forward, jumps)
        self.turning(want, forward or back or o.offset != 0 or abs(self.speed) > .02)
        if not self.swimming and not self.ledgeTicks and not self.bankTicks and (self.ground or not self.leapt):
            A.guard(self)

    def turning(self, want, active):
        """转向：先挪重心，再转身；快的时候转得慢，慢的时候会侧步。"""
        cut, frac = self.cut, T.gallop_fraction(self.speed)
        most = T.max_turn_rate(abs(self.speed) * self.per * 20, cut)
        wish = clamp(wrap(want - self.yaw) * lerp(cut, T.TURN_GAIN, T.CUT_TURN_GAIN) / most, -1.0, 1.0) if active else 0.0
        self.headLead += (wish * lerp(frac, T.HEAD_LEAD_STILL, T.HEAD_LEAD_GALLOP) - self.headLead) * T.HEAD_LEAD_RESPONSE
        shift = lerp(cut, lerp(frac, T.WEIGHT_SHIFT_STILL, T.WEIGHT_SHIFT_GALLOP), T.CUT_WEIGHT_SHIFT)
        self.turnIntent += clamp(wish - self.turnIntent, -shift, shift)
        accel = most * lerp(cut, T.TURN_ACCEL, T.CUT_TURN_ACCEL)
        self.yawVelocity += clamp(most * self.turnIntent * abs(self.turnIntent) - self.yawVelocity, -accel, accel)
        self.heading = wrap(self.yaw + self.yawVelocity)
        self.bankRate = self.turnIntent * most
        self.sidestep = (self.turnIntent - self.yawVelocity / most) * T.SIDESTEP * (1 - min(frac * T.SIDESTEP_FADE, 1.0))

    # ---- 跳跃 ----
    def jumping(self, forward, jumps):
        asked = (jumps > 0 or self.jumpBuffer > 0) and self.jumpRecovery == 0
        reach = T.LEDGE_ASKED_REACH if asked and forward and self.speed >= T.GAIT_SPEED[WALK] * .5 else T.LEDGE_REACH
        here = (self.x, self.y, self.z, self.yaw)
        if self.ledgeTicks > 0:
            self.ledge_jump(forward)
        elif (self.ground and not self.swimming and self.depth <= 0 and not self.bankTicks
                and (asked or forward and 0 < self.speed <= T.GAIT_SPEED[TROT] + .05)
                and (asked or here != self.ledgeMiss) and A.ledge_ahead(self, reach)):
            got = A.ledge(self, self.yaw, reach)
            if got is None:
                self.ledgeMiss = here
            else:
                self.ledgeTicks, self.ledgeAir, self.ledgeAsked, self.ledgeReach = 1, False, asked, reach
                self.ledgeYaw = got[2]
                self.jumpBuffer = 0
                self.ledge_jump(forward)
        if jumps > 0 and not self.swimming and not self.ledgeTicks and not self.bankTicks:
            self.jumpBuffer = T.JUMP_BUFFER_TICKS
        if self.ground and not self.bankTicks:
            if self.jumpRecovery > 0:
                self.jumpRecovery -= 1
            elif self.jumpBuffer > 0:
                self.take_off()
        if self.jumpBuffer > 0:
            self.jumpBuffer -= 1
        if self.hurdleForward > 0:
            if self.swimming or self.ground and not self.leapt and not A.on_hurdle(self):
                self.hurdleForward = 0.0
            else:
                over = max(self.hurdleForward - self.attr * max(self.speed, 0.0) * T.AIR_CONTROL, 0.0)
                self.mx, self.mz = -sin(self.hurdleYaw * RAD) * over, cos(self.hurdleYaw * RAD) * over

    def take_off(self):
        power = T.JUMP_POWER_STILL + (T.JUMP_POWER_RUNNING - T.JUMP_POWER_STILL) * min(max(self.speed, 0.0) / T.GAIT_SPEED[CANTER], 1.0)
        if self.exhausted:
            power *= T.JUMP_POWER_EXHAUSTED
        jump = A.hurdle(self, self.yaw, T.HURDLE_REACH)
        if jump:
            top, face, clear = jump
            height = top - self.y
            lift = launch_speed(height + T.HURDLE_CLEARANCE)
            over, up = ticks_above(lift, height), ticks_to_climb(lift, height)
            r = self.yaw * RAD
            pace = self.mx * -sin(r) + self.mz * cos(r) + self.attr * max(self.speed, 0.0)
            needed = max((clear + T.HURDLE_MARGIN) / max(over, 1), (clear - face + T.HURDLE_MARGIN) / max(over - up, 1))
            self.jumpLift = lift
            self.hurdleForward, self.hurdleYaw = max(pace, min(needed, T.HURDLE_MAX_FORWARD)), self.yaw
        elif jump is False or A.refuses_jump(self, power):
            self.jumpBuffer = 0
            A.refuse(self)
            power = 0.0
        if power > 0:
            self.pendingJump = power
            self.leapt = True
            self.jumpBuffer, self.jumpRecovery = 0, T.JUMP_RECOVERY_TICKS
            self.exert(T.JUMP_STAMINA_COST)

    def launch(self, power):
        """真正离地的那一刻。"""
        if self.hurdleForward > 0:
            r = self.hurdleYaw * RAD
            ahead = max(self.hurdleForward - self.lastPush * T.AIR_CONTROL, 0.0)
            self.mx, self.mz = -sin(r) * ahead, cos(r) * ahead
        elif self.speed > 1e-3:
            r = self.heading * RAD
            ahead = self.lastPush * (1 - T.AIR_CONTROL) + T.JUMP_FORWARD_BOOST * power
            self.mx -= sin(r) * ahead
            self.mz += cos(r) * ahead
        self.my = max(self.jumpAttr * power, T.JUMP_MIN_VELOCITY, self.jumpLift)
        self.jumpLift = 0.0
        self.jumpedOff = True
        self.emit("jump")

    def ledge_jump(self, forward):
        """两格高的台地：蹲身，蹬起，攀上去。"""
        self.ledgeTicks += 1
        fx, fz = -sin(self.ledgeYaw * RAD), cos(self.ledgeYaw * RAD)
        air_push = self.attr * max(self.speed, 0.0) * T.AIR_CONTROL
        lighter = T.GRAVITY * T.LEDGE_LIFT_GRAVITY
        if self.ledgeAir:
            if self.ground or self.ledgeTicks > T.LEDGE_APPROACH_TICKS + T.LEDGE_AIR_TICKS:
                self.end_ledge()
                self.jumpRecovery, self.jumpBuffer = T.LEDGE_SETTLE_TICKS, 0
                return
            if self.ledgeLift > 0:
                self.ledgeAirTicks += 1
                rise = climb_speed(self.ledgeLift, self.ledgeAirTicks, lighter)
                if rise <= 0 or self.headed:
                    self.ledgeLift = 0.0
                else:
                    self.my = rise
            ahead = max(self.ledgeForward - air_push, 0.0)
            self.mx, self.mz = fx * ahead, fz * ahead
            return
        got = A.ledge(self, self.ledgeYaw, max(self.ledgeReach, T.LEDGE_REACH))
        if (not (forward or self.ledgeAsked) or not self.ground or got is None or self.ledgeTicks > T.LEDGE_APPROACH_TICKS
                or not self.ledgeAsked and abs(wrap(self.riderYaw - self.ledgeYaw)) > T.LEDGE_FACE_ANGLE + T.LEDGE_LOOK_AWAY_SLACK):
            self.end_ledge()
            return
        top, face = got[0], got[1]
        self.speed = min(self.speed, T.GAIT_SPEED[TROT])
        pace = max(self.mx * fx + self.mz * fz + self.attr * self.speed, T.LEDGE_MIN_FORWARD)
        height = top - self.y
        lift = lift_for(height + T.LEDGE_CLEARANCE, lighter)
        rise = ticks_to_lift(lift, height + .05, lighter)
        bound = min(max(pace, T.LEDGE_BOUND), T.LEDGE_MAX_FORWARD)
        start = bound * ticks_to_lift(lift, height + T.LEDGE_CLEARANCE * T.LEDGE_CROSS_HEIGHT, lighter)
        there = self.ledgeAsked and self.speed < T.GAIT_SPEED[WALK] * .5 or face <= start + pace * .5 or self.bumped
        crouch = 1.0 if there else clamp(1 - (face - start) / (pace * T.LEDGE_CROUCH_TICKS), 0.0, 1.0)
        self.ledgeCrouch = min(crouch, self.ledgeCrouch + 1 / T.LEDGE_CROUCH_TICKS)
        if not there or self.ledgeCrouch < .999:
            return
        self.ledgeAir = self.leapt = self.jumpedOff = True
        self.ledgeCrouch, self.ledgeLift, self.ledgeAirTicks = 0.0, lift, 0
        self.ledgeForward = clamp(min(bound, face / (rise + 1.0)), T.LEDGE_MIN_FORWARD, T.LEDGE_MAX_FORWARD)
        self.exert(T.LEDGE_STAMINA_COST)
        self.emit("climb")
        ahead = max(self.ledgeForward - air_push, 0.0)
        self.mx, self.my, self.mz = fx * ahead, climb_speed(lift, 0, lighter), fz * ahead
        self.ground = False

    # ---- 上岸 ----
    def look_for_bank(self, wading):
        self.bankLook -= 1
        if self.bankLook > 0 or not (self.bumped or A.bank_ahead(self)):
            return False
        self.bankLook = T.BANK_LOOK_TICKS
        top = A.bank(self, self.yaw, self.depth)
        if top is None or wading and top - self.y <= T.RIDDEN_STEP_HEIGHT:
            return False
        self.bankTicks = 1
        self.bankFrom, self.bankTop, self.bankYaw = self.y, top + T.BANK_CLEARANCE, self.yaw
        self.bankDuration = T.BANK_HEAVE_TICKS + T.BANK_HEAVE_TICKS_PER_BLOCK * (self.bankTop - self.bankFrom)
        self.jumpBuffer = 0
        self.emit("heave")
        return True

    def heave(self):
        t = float(self.bankTicks)
        self.bankTicks += 1
        if t >= self.bankDuration + T.BANK_OVER_TICKS:
            self.bankTicks = 0
            return
        self.my = -T.GRAVITY
        if t < self.bankDuration:
            span = self.bankTop - self.bankFrom
            now = T.smoothstep(t / self.bankDuration)
            self.my = span * (T.smoothstep((t + 1) / self.bankDuration) - now) + clamp(self.bankFrom + span * now - self.y, -.05, .05)
        self.mx, self.mz = -sin(self.bankYaw * RAD) * T.BANK_FORWARD, cos(self.bankYaw * RAD) * T.BANK_FORWARD
        self.ground = False

    def keep_speed_through_drops(self):
        """离地与落地时的推力不同，补上差额，免得走下台阶忽快忽慢。"""
        if self.ground == self.wasGrounded:
            return
        self.wasGrounded = self.ground
        hopped, self.jumpedOff = not self.ground and self.jumpedOff, False
        if hopped:
            return
        x, y, z = (self.x, self.y, self.z) if self.ground else self.last
        grip = .216 / self.world.get(int(floor(x)), int(floor(y - .5000001)), int(floor(z))).friction ** 3
        way = T.sign(self.speed)
        push = self.lastPush * max(grip - T.AIR_CONTROL, 0.0) * way
        if push == 0:
            return
        fx, fz = -sin(self.yaw * RAD), cos(self.yaw * RAD)
        if self.ground:
            push = -min(abs(push), max((self.mx * fx + self.mz * fz) * way, 0.0)) * way
        self.mx += fx * push
        self.mz += fz * push

    def leaves_in(self):
        i = self.inside
        for x in xrange(i[0], i[3] + 1):
            for z in xrange(i[2], i[5] + 1):
                for y in xrange(i[1], i[4] + 1):
                    b = self.world.get(x, y, z)
                    if b.leaf:
                        return b.name
        return None

    # ---- 体力 ----
    def exert(self, amount):
        was = self.exhausted
        self.spend(amount)
        self.tiredness(was)

    def spend(self, amount):
        self.stamina -= amount
        if self.stamina <= 0:
            self.stamina, self.exhausted = 0.0, True
            self.gait = min(self.gait, CANTER)

    def regenerate(self, gait):
        self.stamina = min(self.stamina + T.STAMINA_REGEN[gait], 1.0)
        if self.exhausted and self.stamina >= T.STAMINA_RECOVERED:
            self.exhausted = False

    def tiredness(self, was):
        if self.exhausted and not was:
            self.emit("spent")
        stride = int(floor(self.stride * (.6662 / 6.2831853) - T.HUFF_STRIDE_PHASE))
        if stride == self.lastStride:
            return
        self.lastStride = stride
        if (self.stamina < T.HUFF_STAMINA or self.exhausted) and self.speed >= T.GAIT_SPEED[TROT] and stride % T.HUFF_EVERY_STRIDES == 0:
            self.emit("huff", 1.0 if self.exhausted else 1 - self.stamina / T.HUFF_STAMINA)

    def walk(self):
        """步幅的相位，喘息要踩着步点。与 Java 的 WalkAnimationState 相同。"""
        dx, dz = self.x - self.last[0], self.z - self.last[2]
        pace = min(sqrt(dx * dx + dz * dz) / self.per, 1.0)
        self.strideSpeed += (pace - self.strideSpeed) * .4
        self.stride += self.strideSpeed

    def run_tap(self, o):
        """连点两下前进：提一档，并锁定往前跑。"""
        self.sinceTap = min(self.sinceTap + 1, 999)
        doubled = False
        if o.urges > 0:
            doubled = o.urges > 1 or self.sinceTap <= T.RUN_TAP_TICKS
            self.sinceTap = 999 if doubled else 0
        if o.reins > 0 or o.back:
            self.runLocked = False
            return False
        if doubled:
            self.runLocked = True
        return doubled


# ---- 弹道 ----
def launch_speed(height):
    v = .3
    while v < 1.5:
        y, vy = 0.0, v
        while vy > 0:
            y += vy
            vy = (vy - T.GRAVITY) * .98
        if y >= height:
            return v
        v += .01
    return 1.5


def ticks_to_climb(v, height):
    y, n = 0.0, 0
    while n < 60 and v > 0 and y < height:
        y += v
        v = (v - T.GRAVITY) * .98
        n += 1
    return n


def ticks_above(v, height):
    y, n = 0.0, 0
    while n < 60 and (v > 0 or y >= height):
        y += v
        v = (v - T.GRAVITY) * .98
        n += 1
    return n


def climb_speed(lift, tick, lighter):
    n = T.LEDGE_THRUST_TICKS
    return lift * (tick + 1.0) / n if tick < n else lift - (tick - n + 1) * lighter


def climb_height(lift, lighter):
    n = int(ceil(lift / lighter)) - 1
    return lift * (T.LEDGE_THRUST_TICKS + 1) * .5 + n * (lift - lighter * (n + 1) * .5)


def lift_for(height, lighter):
    lo, hi = 0.0, 1.5
    for _ in range(16):
        mid = (lo + hi) * .5
        if climb_height(mid, lighter) >= height:
            hi = mid
        else:
            lo = mid
    return hi


def ticks_to_lift(lift, height, lighter):
    y, n = 0.0, 0
    v = climb_speed(lift, 0, lighter)
    while v > 0 and n < 60:
        y += v
        n += 1
        if y >= height:
            break
        v = climb_speed(lift, n, lighter)
    return n
