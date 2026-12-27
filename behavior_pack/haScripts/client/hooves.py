# -*- coding: utf-8 -*-
# 四条腿逐帧落地：蹄子踩在脚下真实的方块上，迈步时提前让过台阶沿，腾空时收腿伸腿。
# 移植自 Horsing Around（GabePurc，LGPL-3.0-only）的 GroundLegs、AirLegs、HorseModelPose。
# 腿的顺序：左前、右前、左后、右后。模型坐标 x 向左、y 向下、z 向后，单位是格；腿的偏移最后换成像素。
from math import atan2, ceil, cos, exp, floor, sin, sqrt

from . import form as V
from .posture import LOW, Posture
from ..common.tuning import clamp, lerp, smoothstep

HIPS = ((3 / 16.0, -9 / 16.0), (-3 / 16.0, -9 / 16.0), (3 / 16.0, 9 / 16.0), (-3 / 16.0, 9 / 16.0))
HIP, SOLE, HALF = -11 / 16.0, 11 / 16.0, 2 / 16.0         # 髋的高度、髋到蹄底、蹄子前后半长
SWING = (.8, -.8, -.5, .5)
NONE = None


class Frame(object):
    """这一帧身体画在哪：旋转、平移、世界坐标与朝向。"""

    def __init__(self, x, y, z, fx, fz, body, tx, ty, tz):
        self.x, self.y, self.z, self.fx, self.fz = x, y, z, fx, fz
        self.body, self.tx, self.ty, self.tz = body, tx, ty, tz
        # 模型里的“正下方”在身体坐标里朝哪：腿往上提要顺着它提
        self.down = atan2(body[5], body[4])

    def world(self, x, y, z):
        m = self.body
        a = m[0] * x + m[1] * y + m[2] * z + self.tx
        b = m[3] * x + m[4] * y + m[5] * z + self.ty
        c = m[6] * x + m[7] * y + m[8] * z + self.tz
        return self.x - self.fx * c + self.fz * a, self.y - b, self.z - self.fz * c - self.fx * a


def ease(value, rate, i, goal, dt, time):
    w = 1.0 / time
    off = value - goal
    c = rate[i] + w * off
    k = exp(-w * dt)
    rate[i] = (rate[i] - w * c * dt) * k
    return goal + (off + c * dt) * k


class Hooves(object):
    def __init__(self, posture):
        self.p = posture
        self.rise, self.riseV = [0.0] * 4, [0.0] * 4
        self.back, self.backV = [0.0] * 4, [0.0] * 4
        self.sole, self.soleV = [None] * 4, [(0.0, 0.0)] * 4
        self.fit = self.fitV = 0.0          # 身体为了让蹄子够得着地，再抬高或放低一点
        self.at = None
        self.shape, self.shapeAt = 0.0, None
        self.dt = 0.0

    # ---- 总入口 ----
    def pose(self, f, limb, phase, slope, a, still=False):
        """返回四条腿的 (前后摆角, y 偏移, z 偏移)，偏移单位是像素。still：远处的马只摆腿，不逐蹄找地。"""
        p = self.p
        now = p.age + a
        self.dt = 0.0 if self.at is None else clamp((now - self.at) / 20.0, 0.0, .1)
        self.at = now
        air = lerp(a, p.airO, p.air)
        beat = cos(phase + 3.14159265) * limb
        legs = [[k * beat, 0.0, 0.0] for k in SWING]
        found = self.ground(f, legs, slope, a, air < V.AIR_GROUNDED or not p.leapLegs, still)
        footing = air <= 0 or found and not p.leapLegs
        k = 1.0 if self.shapeAt is None else 1 - exp(-clamp((now - self.shapeAt) / 20.0, 0.0, .1) / (V.AIR_SHAPE_OUT_TIME if footing else V.AIR_SHAPE_IN_TIME))
        self.shapeAt = now
        self.shape += ((0.0 if footing else 1.0) - self.shape) * k
        shaped = air * self.shape
        if shaped > 1e-3:
            self.airborne(legs, shaped, lerp(a, p.riseO, p.rise))
            if not still:
                self.keep_out(f, legs)
        return legs

    # ---- 着地 ----
    def ground(self, f, legs, tilt, a, grounded, still):
        p, dt = self.p, self.dt
        stride = 1 - (1 - V.STRIDE_STEEP) * clamp(abs(tilt) / V.STRIDE_STEEP_TILT, 0.0, 1.0)
        tuck = V.LEG_HALF_DEPTH * abs(sin(tilt))
        moving = clamp(lerp(a, p.paceO, p.pace) / V.SLIDE_SPEED, 0.0, 1.0)
        heave = p.pitch > 1.0 and p.flying and not p.inAir
        up_y, up_z = cos(f.down), sin(f.down)
        missing, hanging, landing, found = LOW, 1e9, LOW, False
        for i in xrange(4):
            leg = legs[i]
            lift = SOLE * (1 - cos(leg[0]))             # 原本的步态把蹄子抬了多高
            angle = leg[0] = leg[0] * stride + tilt
            leg[1], leg[2] = -tuck * cos(angle), -tuck * sin(angle)
            if still:
                draw = (lerp(a, p.foreLegO, p.foreLeg) if i < 2 else lerp(a, p.hindLegO, p.hindLeg)) * 16
                leg[1] -= draw * up_y
                leg[2] -= draw * up_z
                continue
            swing = clamp(lift / V.PACK_LIFT, 0.0, 1.0)
            x, y, z = self.foot(f, i, leg, 0.0)
            now, shift, ahead, close = self.under(f, i, leg, x, y, z, swing > 0 or moving > 0)
            nothing = now is NONE or now == LOW
            free = 0.0 if nothing else clamp((y - now) / V.HOOF_FREE, 0.0, 1.0) * moving
            target = now
            if not nothing:
                self.track(i, x, z, dt)
                target = max(now + (ahead - now) * max(swing, free) if ahead > now else now,
                             now + (close - now) * moving if close > now else now,
                             self.coming(i, x, z, y, V.HOOF_LOOK * (V.HOOF_LOOK_PLANTED + (1 - V.HOOF_LOOK_PLANTED) * swing)))
            else:
                self.sole[i] = None
            # 半个蹄子踩空时，整条腿往有地的一边挪
            want = atan2(shift, SOLE) if shift else 0.0
            back = self.back[i]
            if dt > 0:
                back = ease(back, self.backV, i, want, dt, V.HOOF_SET_TIME)
                if not want and abs(back) < 1e-4 and abs(self.backV[i]) < 1e-2:
                    back = self.backV[i] = 0.0
            self.back[i] = back
            if back:
                leg[0] = angle + back
                extra = V.LEG_HALF_DEPTH * max(abs(sin(tilt + back)) - abs(sin(tilt)), 0.0)
                leg[1] -= extra * cos(leg[0])
                leg[2] -= extra * sin(leg[0])
                x, y, z = self.foot(f, i, leg, 0.0)
            most = V.LEG_RISE_MAX if grounded else V.LEG_DRAW_MAX
            draw = clamp(V.LEG_DRAW_MAX if target is NONE else 0.0 if target == LOW else target - y, 0.0, most)
            if dt > 0:
                lowest = min(y, self.foot(f, i, leg, -HALF)[1], self.foot(f, i, leg, HALF)[1])
                under = 0.0 if nothing or heave and i < 2 else clamp(now - lowest, 0.0, most)
                goal = max(draw, under)
                draw = ease(self.rise[i], self.riseV, i, goal, dt, V.HOOF_SET_TIME if goal < self.rise[i] else V.HOOF_TIME)
                least = max(under - V.HOOF_SINK, 0.0)
                if draw < least or draw > most:
                    draw, self.riseV[i] = clamp(draw, least, most), 0.0
            else:
                draw = self.rise[i]
            self.rise[i] = draw
            if not nothing:
                found = True
                if target > now and not heave:
                    landing = max(landing, target - y - V.LEG_DRAW_MAX)
                if not heave or i >= 2:
                    missing = max(missing, now - y - V.LEG_DRAW_MAX)
                if lift < V.PACK_LIFT and now - y > -V.HANG_REACH:
                    hanging = min(hanging, y - now)
            if draw > 0:
                leg[1] -= draw * 16 * up_y
                leg[2] -= draw * 16 * up_z
        if not still:
            self.settle(missing, hanging, landing, grounded)
        return grounded and found

    def settle(self, missing, hanging, landing, grounded):
        fit, dt = self.fit, self.dt
        least = -V.FIT_DOWN_MAX if missing == LOW else min(fit + missing, V.FIT_UP_MAX)
        want = 0.0
        if grounded:
            if hanging < 1e8:
                want = max(min(0.0, fit - hanging), -self.p.chestRoom)
            if landing > 0:
                want = max(want, fit + landing)
            want = max(want, least)
        want = clamp(want, -V.FIT_DOWN_MAX, V.FIT_UP_MAX)
        if dt > 0:
            w = 1.0 / V.FIT_TIME
            v = (self.fitV + w * w * (want - fit) * dt) / (1 + 2 * w * dt + w * w * dt * dt)
            self.fitV = max(v, self.fitV - V.FIT_GRAVITY * dt)
            fit += self.fitV * dt
        hard = least - (V.LEG_RISE_MAX - V.LEG_DRAW_MAX)
        if grounded and fit < hard:
            fit, self.fitV = hard, max(self.fitV, 0.0)
        if abs(fit) < 1e-3 and not want and abs(self.fitV) < 1e-2:
            fit = self.fitV = 0.0
        self.fit = fit

    def foot(self, f, i, leg, along):
        """蹄底中线上一点的世界坐标，along 往后为正。"""
        x, z = HIPS[i]
        s, c = sin(leg[0]), cos(leg[0])
        return f.world(x, HIP + leg[1] / 16 + SOLE * c - along * s, z + leg[2] / 16 + SOLE * s + along * c)

    def surface(self, x, z, highest, lowest):
        flat = self.p.flat
        if flat is not None:
            return NONE if flat > highest else LOW if flat < lowest else flat
        h, ok = self.p.world.floor_under(x, z, highest, lowest, 1e9)
        return NONE if ok < 0 else LOW if ok == 0 or h < -1e6 else h

    def under(self, f, i, leg, x, y, z, look):
        """蹄底下的地面高度、要往后挪多少（格）、前面坡上来的高度（缓、陡两种）。"""
        if self.p.flat is not None:
            return self.p.flat, 0.0, LOW, LOW
        ax, _, az = self.foot(f, i, leg, -HALF)
        bx, _, bz = self.foot(f, i, leg, HALF)
        length = sqrt((bx - ax) ** 2 + (bz - az) ** 2)
        cuts = []
        for a, b in ((ax * 2, bx * 2), (az * 2, bz * 2)):       # 半格一条线，线两边的地面可能不一样高
            m = floor(min(a, b)) + 1
            while m < max(a, b) and len(cuts) < 6:
                cuts.append((m - a) / (b - a))
                m += 1
        cuts.sort()
        cuts.append(1.0)
        tops, start = [], 0.0
        for end in cuts:
            k = (start + end) * .5
            h = self.surface(ax + (bx - ax) * k, az + (bz - az) * k, y + 1, y - 1)
            tops.append(NONE if h is NONE or h - y > V.LEG_RISE_MAX else h)
            start = end
        front = back = 0.0
        for k, h in enumerate(tops):
            if h is not NONE:
                break
            front = cuts[k]
        for k in xrange(len(tops) - 1, -1, -1):
            if tops[k] is not NONE:
                break
            back = 1 - (cuts[k - 1] if k else 0.0)
        shift = 0.0
        if front >= 1 or back >= 1 or front > 0 and back > 0:   # 整个蹄子都抵在立面里：往后找落脚处
            ground = NONE
            for k in xrange(1, V.LEG_FACE_SEARCH + 1):
                sx, sy, sz = self.foot(f, i, leg, (1 + k) * HALF)
                h = self.surface(sx, sz, sy + 1, sy - 1)
                if h is not NONE and h - sy <= V.LEG_RISE_MAX:
                    shift, ground = (2 + k) * HALF, LOW if h == LOW else y + h - sy
                    break
            if ground is NONE:
                return NONE, 0.0, LOW, LOW
        else:
            shift = (front - back) * 2 * HALF
            low = min([y - 1 if h == LOW else h for h in tops if h is not NONE])
            ground, start = low, 0.0
            for k, h in enumerate(tops):
                over = (min(cuts[k], 1 - back) - max(start, front)) * length
                if over > 0 and h is not NONE and h != LOW:
                    ground = max(ground, low + (h - low) * min(over / V.EDGE_BLEND, 1.0))
                start = cuts[k]
            if ground <= y - 1 and all([h is NONE or h == LOW for h in tops]):
                ground = LOW
        if not look or ground == LOW:
            return ground, shift, LOW, LOW
        sx, _, sz = self.foot(f, i, leg, shift - HALF)
        if length < 1e-6:
            return ground, shift, LOW, LOW
        ahead, close = self.ramp(sx, sz, (ax - bx) / length, (az - bz) / length, y)
        return ground, shift, ahead, close

    def ramp(self, x, z, dx, dz, y):
        best = close = LOW
        for t in edges(x, z, dx, dz, V.RAMP_REACH, 10):
            h = self.surface(x + dx * (t + 1e-3), z + dz * (t + 1e-3), y + V.RAMP_HIGHEST, y - 1)
            if h is not NONE and h != LOW:
                best, close = max(best, h - V.RAMP_SLOPE * t), max(close, h - V.SLIDE_RAMP_SLOPE * t)
        return best, close

    def track(self, i, x, z, dt):
        old = self.sole[i]
        if dt > 0:
            if old and (x - old[0]) ** 2 + (z - old[1]) ** 2 < 1:
                k = 1 - exp(-dt / V.HOOF_VELOCITY_TIME)
                vx, vz = self.soleV[i]
                self.soleV[i] = vx + ((x - old[0]) / dt - vx) * k, vz + ((z - old[1]) / dt - vz) * k
            else:
                self.soleV[i] = 0.0, 0.0
        self.sole[i] = x, z

    def coming(self, i, x, z, y, look):
        """蹄子正朝哪儿去，那里的地面有多高。"""
        if self.p.flat is not None:
            return self.p.flat
        vx, vz = self.soleV[i]
        speed = sqrt(vx * vx + vz * vz)
        if speed < 1e-2:
            return LOW
        dx, dz = vx / speed, vz / speed
        x, z = x + dx * HALF, z + dz * HALF
        best = self.surface(x, z, y + V.LEG_RISE_MAX, y - 1)
        best = LOW if best is NONE else best
        for t in edges(x, z, dx, dz, min(speed * look, V.HOOF_LOOK_MAX), 6):
            h = self.surface(x + dx * (t + 1e-3), z + dz * (t + 1e-3), y + V.LEG_RISE_MAX, y - 1)
            if h is not NONE and h > best:
                best = h
        return best

    # ---- 腾空 ----
    def airborne(self, legs, air, rise):
        k = smoothstep(air)
        tuck = smoothstep((rise + .5) / 1.1)
        fore = -lerp(tuck, V.FORE_AIR_REACH, V.FORE_AIR_TUCK)
        hind = lerp(smoothstep(rise + .1), -V.HIND_AIR_TUCK, V.HIND_AIR_PUSH)
        a, b, lift = V.FORE_AIR_STAGGER * .5, V.HIND_AIR_STAGGER * .5, V.FORE_AIR_LIFT * tuck
        for leg, angle, up, forward in ((legs[0], fore - a, lift, V.FORE_AIR_FORWARD), (legs[1], fore + a, lift, V.FORE_AIR_FORWARD),
                                        (legs[2], hind - b, 0.0, V.HIND_AIR_FORWARD), (legs[3], hind + b, 0.0, V.HIND_AIR_FORWARD)):
            leg[0] = lerp(k, leg[0], angle)
            leg[1] -= (up + V.AIR_LEG_HALF_DEPTH * abs(sin(angle))) * k
            leg[2] -= forward * k

    def keep_out(self, f, legs):
        """伸出去的蹄子别插进地里。"""
        up_y, up_z = cos(f.down), sin(f.down)
        for i in xrange(4):
            leg = legs[i]
            x, y, z = min(self.foot(f, i, leg, -HALF), self.foot(f, i, leg, HALF), key=lambda q: q[1])
            h = self.surface(x, z, y + 1, y - 1)
            if h is not NONE and h > y:
                draw = min(h - y, V.LEG_RISE_MAX) * 16
                leg[1] -= draw * up_y
                leg[2] -= draw * up_z


def edges(x, z, dx, dz, reach, most):
    """从 (x, z) 沿 (dx, dz) 走，依次在多远处跨过半格线。"""
    out = []
    gx, gz = x * 2, z * 2
    tx = (floor(gx) + 1 - gx) / (2 * dx) if dx > 1e-6 else (ceil(gx) - 1 - gx) / (2 * dx) if dx < -1e-6 else 1e9
    tz = (floor(gz) + 1 - gz) / (2 * dz) if dz > 1e-6 else (ceil(gz) - 1 - gz) / (2 * dz) if dz < -1e-6 else 1e9
    sx, sz = .5 / max(abs(dx), 1e-6), .5 / max(abs(dz), 1e-6)
    while len(out) < most:
        t = min(tx, tz)
        if t > reach:
            break
        out.append(t)
        if tx <= tz:
            tx += sx
        else:
            tz += sz
    return out
