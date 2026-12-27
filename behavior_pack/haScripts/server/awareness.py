# -*- coding: utf-8 -*-
# 马自己看路：避障走线、按弯道与坡崖限速、临崖停步、拒绝危险的跳跃，以及台地、栅栏、岸边的测量。
# 移植自 Horsing Around（GabePurc，LGPL-3.0-only）的 Awareness。h 是 ride.Ride。
# 与原作的差别：避障搜索改成可以分几 tick 做完的生成器（Python 比 Java 慢），候选路线也更少。
import math
import time
from math import floor, ceil, sin, cos, atan2, sqrt

from ..common import tuning as T
from ..common.tuning import clamp, wrap, lerp, NONE, RAD

GROUND, BLOCKED, DROP, HAZARD = range(4)
CLEAR, WALL, DANGER, OUT = range(4)
WAY_NONE, WAY_CLEAR, WAY_PARTIAL, WAY_BLOCKED = range(4)
STEP = .5
STEP_UP, BODY = T.RIDDEN_STEP_HEIGHT, 1.6
GUARD_RANGE, EDGE = 4.0, .4
EDGE_HOLD = .15, .1, .05, .02      # 崖边最好留第一档这么宽踩着
WIDE_OPEN = (0.0, 1.0, 0.0, 1.0)
# 候选路线：偏离多少度、保持多少 tick
ANGLES = (6.0, 13.0, 24.0, 40.0, 62.0, 80.0)
HOLDS = (5, 13, 28)
SEARCH_BUDGET = .0025       # 每 tick 最多花在避障搜索上的秒数


def move(b, dx, dy, dz):
    return (b[0] + dx, b[1] + dy, b[2] + dz, b[3] + dx, b[4] + dy, b[5] + dz)


def expand(b, dx, dy, dz):
    return (b[0] + min(dx, 0.0), b[1] + min(dy, 0.0), b[2] + min(dz, 0.0),
            b[3] + max(dx, 0.0), b[4] + max(dy, 0.0), b[5] + max(dz, 0.0))


# ---- 一列方块 ----
def merge_span(previous, span):
    if previous is None:
        return span
    return (min(previous[0], span[0]), max(previous[1], span[1]),
            min(previous[2], span[2]), max(previous[3], span[3]))


def column(h, x, z, ground, whole=False):
    """(种类, 地面高度, 是不是够得着的台地, 挡住的水平范围)。"""
    bx, bz = int(floor(x)), int(floor(z))
    key = (bx, bz, int(floor(ground * 16 + .5)), whole)
    got = h.columns.get(key)
    if got is not None:
        return got
    ceiling, ledge, spans, fixed = None, False, None, True
    get = h.world.get
    result = None
    for by in xrange(int(floor(ground + STEP_UP + BODY)), int(floor(ground - h.fall)) - 2, -1):
        b = get(bx, by, bz)
        if b.air:
            continue
        if b.lava:
            result = (HAZARD, 0.0, False, WIDE_OPEN)
            break
        if b.hazard and by <= ground + BODY:
            i = h.inside
            if not (i[0] <= bx <= i[3] and i[1] <= by <= i[4] and i[2] <= bz <= i[5]):
                result = (HAZARD, 0.0, False, b.span)
                break
            fixed = False
        solid = bool(b.boxes)
        if solid and not b.full and not whole:
            fixed = False
            s = b.span
            solid = s[0] - .2 <= x - bx <= s[1] + .2 and s[2] - .2 <= z - bz <= s[3] + .2
        if not solid:
            if b.water:
                result = (GROUND, min(by + b.water, ground), ledge, spans)
                break
            continue
        surface = by + b.top
        if surface <= ground + STEP_UP + .01 and (ceiling is None or ceiling - surface >= BODY):
            result = (DROP, surface, ledge, spans) if ground - surface > h.fall else (GROUND, surface, ledge, spans)
            break
        if ceiling is None:
            ledge = surface <= ground + T.LEDGE_HEIGHT + T.LEDGE_TOP_LAYER
        ceiling = by + b.low
        if whole:
            spans = merge_span(spans, b.span)
    if result is None:
        result = (DROP if ceiling is None else BLOCKED, 0.0, ledge, spans or WIDE_OPEN)
    if fixed:
        h.columns[key] = result
    return result


class Probe(object):
    """沿一个方向看出去：先遇到什么、有多远、一路上的地面高度。"""
    __slots__ = ("kind", "ahead", "ledge", "centre_blocked", "ground", "gap", "jumpable", "profile", "falls_away")


def probe(h, yaw, reach, flank):
    p = Probe()
    p.kind, p.ahead, p.ledge, p.centre_blocked = CLEAR, reach, False, False
    p.gap, p.jumpable, p.falls_away = NONE, False, False
    prof = p.profile = []
    fx, fz = -sin(yaw * RAD), cos(yaw * RAD)
    x0, z0 = h.x, h.z
    spread = flank * (abs(fx) + abs(fz))
    sx, sz = fz * spread, -fx * spread
    centre = left = right = h.y
    d = STEP
    while d <= reach:
        x, z = x0 + fx * d, z0 + fz * d
        c = column(h, x, z, centre)
        l = column(h, x - sx, z - sz, left)
        r = column(h, x + sx, z + sz, right)
        ck, lk, rk = c[0], l[0], r[0]
        if ck == BLOCKED or lk == BLOCKED or rk == BLOCKED:
            p.kind, p.ahead, p.centre_blocked = WALL, d, ck == BLOCKED
            p.ledge = (ck != BLOCKED or c[2]) and (lk != BLOCKED or l[2]) and (rk != BLOCKED or r[2])
            break
        if ck == HAZARD or lk == HAZARD or rk == HAZARD:
            p.kind, p.ahead = DANGER, d
            p.jumpable = landing(h, x0, z0, fx, fz, d, centre)[0] >= 0
            break
        if ck == DROP and lk == DROP and rk == DROP:
            at, ground = landing(h, x0, z0, fx, fz, d, centre)
            if at < 0:
                p.kind, p.ahead, p.falls_away = DANGER, d, True
                break
            if p.gap == NONE:
                p.gap = d
            centre = left = right = ground
            while (len(prof) + 1) * STEP < at - .01:
                prof.append(None)
            prof.append(ground)
            d = at + STEP
            continue
        support = -NONE
        if ck == GROUND:
            centre = support = c[1]
        if lk == GROUND:
            left = l[1]
            support = max(support, left)
        if rk == GROUND:
            right = r[1]
            support = max(support, right)
        prof.append(support)
        d += STEP
    p.ground = centre
    return p


def landing(h, x0, z0, fx, fz, start, edge):
    """缺口对面最近的落脚处：(距离, 高度)，没有就是 (-1, 0)。"""
    d = start + STEP
    while d <= start + T.GAP_REACH:
        c = column(h, x0 + fx * d, z0 + fz * d, edge)
        if c[0] == GROUND and c[1] >= edge - 1.5:
            return d, c[1]
        d += STEP
    return -1.0, 0.0


# ---- 每 tick 看路 ----
def look(h, target_yaw, forward):
    """返回限速（步速单位），同时更新 h.avoidOffset。"""
    per = h.per
    reach = clamp(abs(h.speed) * per * T.LOOK_AHEAD_TICKS + h.half + STEP, T.LOOK_AHEAD_MIN, T.LOOK_AHEAD_MAX)
    follow_line(h, target_yaw)
    h.wayRoom -= max(h.speed, 0.0) * per
    if not forward or h.gait < T.TROT:
        h.avoidTarget = 0.0
        h.ledgeOnLine = h.hurdleOnLine = False
        h.way = WAY_NONE
        h.search = None
    else:
        if h.search is None:
            h.avoidReplan -= 1
            if h.avoidReplan <= 0:
                h.search = plan(h, target_yaw, reach)
                h.searched = 0
        if h.search is not None:
            until = time.clock() + SEARCH_BUDGET
            h.searched += 1
            for done in h.search:
                if done is not None:
                    h.avoidTarget = done
                    h.avoidReplan = T.AVOID_REPLAN_TICKS
                    h.search = None
                    break
                if time.clock() > until:
                    break
    h.avoidOffset += clamp(h.avoidTarget - h.avoidOffset, -T.AVOID_RATE, T.AVOID_RATE)
    planned = h.way == WAY_CLEAR or h.way == WAY_PARTIAL
    limit = _limit(h, reach, not planned)
    if h.way == WAY_CLEAR:
        limit = min(limit, h.wayPace)
    elif h.way == WAY_PARTIAL:
        stop = brake_to(h.wayRoom - T.PATH_CHECK - T.STOP_MARGIN, 0.0, T.DECEL_BRAKE * per * T.BRAKE_PLAN) / per
        limit = min(limit, stop if h.wayDanger else max(stop, T.GAIT_SPEED[T.WALK]))
    return limit


def rest(h):
    h.avoidTarget = 0.0
    h.ledgeOnLine = h.hurdleOnLine = False
    h.way = WAY_NONE
    h.search = None
    h.lineOffset, h.lineLast = 0.0, None
    h.avoidOffset += clamp(-h.avoidOffset, -T.AVOID_RATE, T.AVOID_RATE)
    h.dangerAhead = h.gapAhead = h.wallAhead = NONE


def follow_line(h, target_yaw):
    """玩家想走的那条直线：绕开障碍以后还要回到它上面。"""
    if abs(wrap(target_yaw - h.lineViewYaw)) > T.LINE_VIEW_STEP:
        h.lineSettle = 0
    elif h.lineSettle < T.LINE_SETTLE_TICKS:
        h.lineSettle += 1
    elif (h.lineSettle == T.LINE_SETTLE_TICKS and abs(wrap(h.yaw - target_yaw - h.avoidOffset)) < T.LINE_SETTLE_ANGLE
            and abs(h.yawVelocity) < T.LINE_SETTLE_TURN):
        h.lineSettle += 1
    h.lineViewYaw = target_yaw
    on = h.way != WAY_NONE and h.lineLast is not None and abs(wrap(target_yaw - h.lineYaw)) <= T.LINE_FORGET_ANGLE
    if on and h.lineSettle > T.LINE_SETTLE_TICKS:
        r = target_yaw * RAD
        h.lineOffset -= (h.x - h.lineLast[0]) * cos(r) + (h.z - h.lineLast[1]) * sin(r)
        if abs(h.lineOffset) > T.PATH_REACH:
            h.lineOffset, h.lineYaw = 0.0, target_yaw
    else:
        if not on and h.way != WAY_NONE:
            h.way, h.avoidTarget, h.search = WAY_NONE, 0.0, None
        h.lineOffset, h.lineYaw = 0.0, target_yaw
    h.lineLast = (h.x, h.z)


class Way(object):
    """一次搜索的起点快照与最优结果。"""

    def __init__(self, h, target_yaw, horizon):
        r = target_yaw * RAD
        self.fx, self.fz = fx, fz = -sin(r), cos(r)
        self.x, self.z, self.y = h.x + fz * h.lineOffset, h.z - fx * h.lineOffset, h.y
        self.heading = wrap(h.yaw - target_yaw)
        self.offset, self.avoid = h.lineOffset, h.avoidOffset
        self.intent, self.turning = h.turnIntent, h.yawVelocity
        self.grip = h.friction * .91
        self.vu = h.mx * fx + h.mz * fz
        self.vv = -h.mx * fz + h.mz * fx
        self.horizon, self.per = horizon, h.per
        self.unit = max(h.speed, T.GAIT_SPEED[T.WALK])
        self.target = h.avoidTarget
        self.best = NONE            # 代价
        self.found = None           # (角度, 保持, 减速比, 全程畅通, 余地, 遇到什么)
        self.furthest = None        # (走多远, 角度, 保持, 余地, 遇到什么)
        self.line_reach = 0.0


def partial_way(furthest, line_reach):
    if furthest and furthest[0] > line_reach + T.PATH_PARTIAL_GAIN:
        return (furthest[1], furthest[2], 1.0, False, furthest[3], furthest[4])
    return None


def plan(h, target_yaw, reach):
    """生成器：中途 yield None 让出时间，最后 yield 目标偏角。"""
    going = h.way != WAY_NONE
    horizon = clamp(reach * T.PATH_AHEAD_FACTOR, T.PATH_AHEAD_MIN, T.PATH_AHEAD_MAX)
    p = probe(h, target_yaw, horizon, h.side + T.PATH_MARGIN if going else h.side)
    h.ledgeOnLine = h.hurdleOnLine = False
    if p.kind == WALL and p.ledge:
        ahead, centred = p.ahead, p.centre_blocked
        ground = p.ground
        if not centred:
            c = probe(h, target_yaw, min(p.ahead + T.LEDGE_REACH, horizon), 0.0)
            if c.kind == WALL and c.ledge:
                ahead, centred, ground = c.ahead, True, c.ground
        r = target_yaw * RAD
        fx, fz = -sin(r), cos(r)
        start = max(ahead - STEP - h.half - 1.0, 0.0)
        if ledge(h, target_yaw, 2.0, move(h.box, fx * start, ground - h.y, fz * start), centred) is not None:
            h.ledgeOnLine = True
        else:
            start = max(p.ahead - STEP - h.half - 1.0, 0.0)
            box = move(h.box, fx * start, p.ground - h.y, fz * start)
            jump = hurdle(h, target_yaw, 2.0, box)
            if jump and squareness(h, box, fx, fz, jump[1] + .05)[0] >= cos(T.HURDLE_LINE_ANGLE * RAD):
                h.hurdleOnLine = True
        if h.ledgeOnLine or h.hurdleOnLine:
            h.way = WAY_NONE
            yield 0.0
            return
    if p.kind == CLEAR and abs(h.lineOffset) < T.LINE_SNAP and (not going or abs(wrap(h.yaw - target_yaw)) < T.LINE_SNAP_ANGLE):
        h.way = WAY_NONE
        yield 0.0
        return
    yield None
    per = h.per
    w = Way(h, target_yaw, horizon)
    speed = w.unit * per
    if p.kind == CLEAR:
        if rollout(h, w, 0.0, 0, 1.0, NONE)[1]:
            h.way, h.wayAngle, h.wayHold, h.wayPace = WAY_CLEAR, 0.0, 0, NONE
            yield back(h.lineOffset, speed)
            return
    want = h.avoidTarget or h.turnIntent or -h.lineOffset or 1.0
    prefer = 1.0 if want > 0 else -1.0
    decel = T.DECEL_BRAKE * per * T.BRAKE_PLAN
    stopping = speed * T.BRAKE_LAG_TICKS + speed * speed / (2 * decel)
    keep = (h.wayAngle, h.wayHold) if h.way in (WAY_CLEAR, WAY_PARTIAL) else None
    for _ in search(h, w, 1.0, prefer, stopping + T.PATH_COMMIT, keep):
        yield None
    if w.found is None or not w.found[3] and w.found[4] < stopping * T.PATH_SLOW_ROOM:
        full, w.best, w.found = w.found, NONE, None
        for scale in T.PATH_SLOWER:
            for _ in search(h, w, scale, prefer, stopping + T.PATH_COMMIT, None):
                yield None
        if full and not (w.found and w.found[3]):
            w.found = full
    if w.found is None:
        w.found = partial_way(w.furthest, w.line_reach)
    if w.found is None:
        h.way = WAY_BLOCKED
        yield 0.0
        return
    angle, hold, scale, clear, room, kind = w.found
    spent = max(h.searched - 1, 0)          # 搜索用掉的 tick 已经按旧路线走过去了
    h.way = WAY_CLEAR if clear else WAY_PARTIAL
    h.wayPace = w.unit * scale if scale < 1 else NONE
    h.wayRoom, h.wayDanger = room - spent * speed, kind == DANGER
    h.wayAngle, h.wayHold = angle, max(hold - spent, 0)
    yield angle if h.wayHold > 0 else back(h.lineOffset, w.unit * scale * per)


def back(offset, speed):
    return math.degrees(atan2(-offset, clamp(speed * T.PATH_BACK_TICKS, T.PATH_BACK_MIN, T.PATH_BACK_MAX)))


def search(h, w, scale, prefer, commit, keep):
    attempt(h, w, 0.0, 0, scale, commit, False)
    yield None
    if keep:
        attempt(h, w, keep[0], max(keep[1] - T.AVOID_REPLAN_TICKS, 0), scale, commit, True)
        yield None
        if w.found and w.found[3]:
            # 正走着的路线仍然畅通，只在附近微调，不重新搜一遍
            for a, t in ((keep[0] * .75, keep[1]), (keep[0] * 1.25, keep[1]), (keep[0], keep[1] // 2)):
                attempt(h, w, a, t, scale, commit, False)
                yield None
            return
    for a in ANGLES:
        for side in (prefer, -prefer):
            for hold in HOLDS:
                attempt(h, w, a * side, hold, scale, commit, False)
                yield None
        if w.found and w.found[3] and a > abs(w.found[0]) + 30:
            break                           # 已经有小得多的偏角能过去
    if w.found and w.found[2] == scale and w.found[1] > 0:
        a, t = w.found[0], w.found[1]
        for na, nt in ((a * .8, t), (a * 1.2, t), (a, max(int(t * .7 + .5), 1)), (a, int(t * 1.4 + .5))):
            attempt(h, w, na, nt, scale, commit, False)
            yield None


def attempt(h, w, angle, hold, scale, commit, keeping):
    extra = ((1 - scale) * T.PATH_COST_PACE
             + (T.PATH_COST_SWITCH * clamp(abs(w.offset), .5, 1.0) if w.target * angle < 0 else 0.0)
             - (T.PATH_COST_KEEP if keeping else 0.0))
    cost, clear, reach, room, kind = rollout(h, w, angle, hold, scale, w.best - extra)
    if cost == NONE:
        return
    if scale == 1.0:
        if hold == 0:
            w.line_reach = reach
        if w.furthest is None or reach > w.furthest[0]:
            w.furthest = (reach, angle, hold, room, kind)
    if not clear:
        if room < commit or kind == OUT or kind == DANGER and reach < w.line_reach + T.PATH_PARTIAL_GAIN:
            return
        cost += T.PATH_COST_MEET + (w.horizon - reach) * T.PATH_COST_SHORT
    if cost + extra < w.best:
        w.best = cost + extra
        w.found = (angle, hold, scale, clear, room, kind)


def rollout(h, w, angle, hold, scale, bound):
    """照真实的转向与惯性往前推演一条路线：(代价, 畅通, 走了多远, 路程, 遇到什么)。"""
    unit = w.unit * scale
    speed = unit * w.per
    frac = T.gallop_fraction(unit)
    most = T.max_turn_rate(speed * 20)
    accel = most * T.TURN_ACCEL
    shift = lerp(frac, T.WEIGHT_SHIFT_STILL, T.WEIGHT_SHIFT_GALLOP)
    look_back = clamp(speed * T.PATH_BACK_TICKS, T.PATH_BACK_MIN, T.PATH_BACK_MAX)
    side = T.SIDESTEP * (1 - min(frac * 1.4, 1.0))
    keep, push = w.grip, speed * (1 - w.grip)
    gain = T.TURN_GAIN / most
    vu, vv, head, avoid, intent, turning = w.vu, w.vv, w.heading, w.avoid, w.intent, w.turning
    u, v, ground = 0.0, w.offset, w.y
    gone = checked = cost = 0.0
    horizon, longest = w.horizon, w.horizon * T.PATH_LONGEST + 2
    wx, wz, fx, fz = w.x, w.z, w.fx, w.fz
    rate = T.AVOID_RATE
    kind = OUT
    t = 0
    while gone < longest and t < 300:
        c = (angle if t < hold else math.degrees(atan2(-v, look_back))) - avoid
        avoid += rate if c > rate else -rate if c < -rate else c
        c = (avoid - head) * gain
        c = (1.0 if c > 1 else -1.0 if c < -1 else c) - intent
        intent += shift if c > shift else -shift if c < -shift else c
        c = most * intent * abs(intent) - turning
        turning += accel if c > accel else -accel if c < -accel else c
        head += turning
        aside = (intent - turning / most) * side
        on = push / sqrt(1 + aside * aside)
        cs, sn = cos(head * RAD), sin(head * RAD)
        vu += on * (cs - aside * sn)
        vv += on * (sn + aside * cs)
        u += vu
        v += vv
        gone += sqrt(vu * vu + vv * vv)
        vu *= keep
        vv *= keep
        far = abs(v)
        cost += speed * ((far if far < T.PATH_OFF_LINE_CAP else T.PATH_OFF_LINE_CAP) * T.PATH_COST_OFF_LINE + abs(intent) * T.PATH_COST_TURN)
        if far > T.PATH_REACH or abs(head) > 120:
            break
        end = u >= horizon
        if gone - checked >= T.PATH_CHECK or end:
            checked = gone
            what, ground, tight = footprint(h, wx + fx * u - fz * v, wz + fz * u + fx * v, ground,
                                            T.PATH_CLEAR * clamp((gone - 1) / T.PATH_CLEAR_GROW, 0.0, 1.0))
            if what != CLEAR:
                kind = what
                break
            if tight:
                cost += T.PATH_COST_TIGHT
        if cost > bound:
            return NONE, False, u, gone, OUT
        if end:
            return cost + min(far, T.PATH_OFF_LINE_CAP) * T.PATH_COST_END + abs(wrap(head)) * T.PATH_COST_END_TURN, True, u, gone, CLEAR
        t += 1
    return cost + min(abs(v), T.PATH_OFF_LINE_CAP) * T.PATH_COST_END, False, u, gone, kind


def footprint(h, x, z, ground, clear):
    """马站在这里行不行：(结果, 脚下高度, 旁边挤不挤)。"""
    body, margin = h.half + clear, h.half + T.PATH_MARGIN
    x0, x1, z0, z1 = x - body, x + body, z - body, z + body
    cells = drops = 0
    top, tight = -NONE, False
    get = h.columns.get
    ref = int(floor(ground * 16 + .5))
    for bx in xrange(int(floor(x - margin)), int(floor(x + margin)) + 1):
        for bz in xrange(int(floor(z - margin)), int(floor(z + margin)) + 1):
            c = get((bx, bz, ref, True)) or column(h, bx + .5, bz + .5, ground, True)
            k = c[0]
            if k == BLOCKED or k == HAZARD:
                s = c[3]
                if bx + s[1] > x0 and bx + s[0] < x1 and bz + s[3] > z0 and bz + s[2] < z1:
                    return (WALL if k == BLOCKED else DANGER), ground, tight
                if bx + s[1] > x - margin and bx + s[0] < x + margin and bz + s[3] > z - margin and bz + s[2] < z + margin:
                    tight = True
            elif bx + 1 > x0 and bx < x1 and bz + 1 > z0 and bz < z1:
                cells += 1
                if k == DROP:
                    drops += 1
                elif c[1] > top:
                    top = c[1]
    if drops == cells:
        return DANGER, ground, tight
    return CLEAR, top, tight


# ---- 限速 ----
def brake_to(room, end, decel):
    """还有 room 米时最快能是多少，才来得及减到 end。"""
    if room <= 0:
        return end
    lag = T.BRAKE_LAG_TICKS
    return decel * (-lag + sqrt(lag * lag + 2 * room / decel + end * end / (decel * decel)))


def _limit(h, reach, obstacles):
    per = h.per
    p = h.probe = probe(h, h.yaw, reach, h.side)
    h.dangerAhead = p.ahead if p.kind == DANGER else NONE
    h.dangerJumpable = p.kind == DANGER and p.jumpable
    h.wallAhead = p.ahead if p.kind == WALL else NONE
    h.gapAhead = p.gap
    decel = T.DECEL_BRAKE * per * T.BRAKE_PLAN
    limit, first = descent(h, p, min(h.fall, h.harmless), decel)
    if p.kind == CLEAR or not obstacles and p.kind == WALL:
        return limit
    room = p.ahead - STEP - h.half
    if p.kind == WALL and p.ledge and abs(wrap(h.yaw - h.riderYaw)) < T.LEDGE_LINE_ANGLE:
        trot = T.GAIT_SPEED[T.TROT] * per
        if h.ledgeOnLine:
            return min(limit, brake_to(room - T.LEDGE_REACH, trot, decel) / per)
        if h.hurdleOnLine:
            if room < T.STOP_MARGIN + .25 and h.gait != T.STOP and h.jumpBuffer == 0:
                refuse(h)
            return min(limit, brake_to(room - T.HURDLE_REACH, trot, decel) / per, brake_to(room - T.STOP_MARGIN, 0.0, decel) / per)
    stop = brake_to(min(room - T.STOP_MARGIN, first), 0.0, decel) / per
    if p.kind == WALL:
        return min(limit, max(stop, T.GAIT_SPEED[T.WALK]))
    if h.speed >= T.GAIT_SPEED[T.TROT] and stop < h.speed:
        refuse(h)
    return min(limit, stop)


def descent(h, p, fall, decel):
    """前面有落差时，多快冲出去还不会摔得太深。返回 (限速, 第一道边沿的距离)。"""
    speed = max(h.speed, 0.0) * h.per
    limit, first = NONE, NONE
    previous = h.y
    for i, ground in enumerate(p.profile):
        if previous is not None and ground is not None and previous - ground > EDGE:
            edge = i * STEP + STEP * .5
            first = min(first, edge)
            allowed = max(fall - T.FALL_MARGIN, previous - ground)
            if flight(h, p, edge + h.half, previous, speed, 0.0) > allowed:
                safe, unsafe = 0.0, speed
                for _ in range(6):
                    mid = (safe + unsafe) * .5
                    if flight(h, p, edge + h.half, previous, mid, 0.0) > allowed:
                        unsafe = mid
                    else:
                        safe = mid
                limit = min(limit, brake_to(min(edge, first), safe, decel) / h.per)
        previous = ground
    return limit, first


def flight(h, p, start, top, speed, vy):
    """从 top 高处以这个速度飞出去，会从最高点摔下多深。"""
    x, y, peak = start, top, top
    for _ in xrange(80):
        x += speed
        y += vy
        vy = (vy - T.GRAVITY) * .98
        peak = max(peak, y)
        ground = ground_under(h, p, x)
        if y <= ground:
            return peak - ground
    return peak - y


def ground_under(h, p, x):
    prof = p.profile
    reach = max(h.half - .25, .1)
    if x - reach > len(prof) * STEP:
        return -NONE if p.falls_away else prof[-1] if prof and prof[-1] is not None else h.y
    ground = h.y if x - reach <= 0 else -NONE
    for i in xrange(max(int(ceil((x - reach) / STEP)) - 1, 0), min(int(floor((x + reach) / STEP)) - 1, len(prof) - 1) + 1):
        if prof[i] is not None and prof[i] > ground:
            ground = prof[i]
    return ground


# ---- 最后一道防线：这一 tick 会不会踩进危险或掉下去 ----
def guard(h):
    if h.pendingJump > 0 or h.speed == 0 and h.mx * h.mx + h.mz * h.mz < 1e-6:
        return
    sn, cs = sin(h.heading * RAD), cos(h.heading * RAD)
    aside = -h.sidestep if h.speed > 0 else 0.0
    push = h.attr * h.speed / sqrt(aside * aside + 1)
    dx = h.mx + (aside * cs - sn) * push
    dz = h.mz + (cs + aside * sn) * push
    into = enters_hazard(h, h.box, dx, dz)
    if not into and not (h.ground and over_edge(h, dx, dz)):
        return
    h.guardStops += 1
    if h.speed >= T.GAIT_SPEED[T.TROT]:
        refuse(h)
    h.speed = h.sidestep = 0.0
    if into and not enters_hazard(h, h.box, dx, 0.0):
        h.mx, h.mz = dx, 0.0
    elif into and not enters_hazard(h, h.box, 0.0, dz):
        h.mx, h.mz = 0.0, dz
    else:
        h.mx = h.mz = 0.0


def enters_hazard(h, b, dx, dz):
    get = h.world.get
    e = 1e-7
    feet = int(floor(b[1]))
    on = get(int(floor((b[0] + b[3]) * .5)), int(floor(b[1] - 1e-3)), int(floor((b[2] + b[5]) * .5))).hazard
    nx0, nx1, nz0, nz1 = int(floor(b[0])), int(floor(b[3] - e)), int(floor(b[2])), int(floor(b[5] - e))
    for x in xrange(int(floor(b[0] + dx)), int(floor(b[3] + dx - e)) + 1):
        for z in xrange(int(floor(b[2] + dz)), int(floor(b[5] + dz - e)) + 1):
            now = nx0 <= x <= nx1 and nz0 <= z <= nz1
            for y in xrange(feet - 1, feet + 2):
                if now and y >= feet:
                    continue
                c = get(x, y, z)
                if (c.hazard and not (on and y < feet) or c.lava) and not covered(h, x, y, z, b[1]):
                    return True
    return False


def covered(h, x, y, z, feet):
    above = h.world.get(x, y + 1, z)
    return bool(above.boxes) and y + 1 + above.top <= feet + STEP_UP + .01 and above.span == WIDE_OPEN


def over_edge(h, dx, dz):
    """比原作严：原作只在正前方看见断崖时才查，而且下面十格内有一点突出就算能落脚，沿着不齐的崖边走会滑下去。"""
    after = held(h, dx, dz)
    if after == EDGE_HOLD[0]:
        return False
    if held(h, dx * 2, dz * 2) or held(h, dx * 3, dz * 3) or not deep(h, dx, dz):       # 几 tick 就能跨过的窄缝，或者跳下去也没事
        return False
    return not after or after < held(h, 0.0, 0.0)       # 已经贴着边时只许往里走


def held(h, dx, dz):
    """脚下一步高以内还有多宽踩着，按 EDGE_HOLD 分级，悬空是 0。"""
    b = h.box
    for e in EDGE_HOLD:
        if not h.world.free(b[0] + dx + e, b[1] - STEP_UP - .1, b[2] + dz + e, b[3] + dx - e, b[1], b[5] + dz - e):
            return e
    return 0


def deep(h, dx, dz):
    """从这里下去，身子底下和往前漂的一段里，有没有摔得太深的地方。"""
    n = max(sqrt(dx * dx + dz * dz), 1e-6)
    fx, fz, b = dx / n, dz / n, h.box
    t, reach = 0.0, min(.5 + 12 * n, 3.0)
    while t <= reach:
        x, z = dx + fx * t, dz + fz * t
        for bx in xrange(int(floor(b[0] + x + .1)), int(floor(b[3] + x - .1)) + 1):
            for bz in xrange(int(floor(b[2] + z + .1)), int(floor(b[5] + z - .1)) + 1):
                kind = column(h, bx + .5, bz + .5, h.y, True)[0]
                if kind == DROP or kind == HAZARD:
                    return True
                if kind == BLOCKED:
                    reach = t
        t += STEP
    return False


def refuse(h):
    """不肯过去：甩头、喷鼻。"""
    if h.age - h.lastRefusal < T.REFUSAL_COOLDOWN_TICKS:
        return
    h.lastRefusal = h.age
    h.refusals += 1
    h.emit("refuse")


def refuses_jump(h, power):
    if h.dangerAhead <= T.GAP_REACH and not h.dangerJumpable:
        return True
    speed = max(h.speed, 0.0) * h.per
    p = probe(h, h.yaw, T.LOOK_AHEAD_MAX, h.side)
    return flight(h, p, 0.0, h.y, speed + T.JUMP_FORWARD_BOOST * power if speed > 0 else 0.0,
                  max(h.jumpAttr * power, T.JUMP_MIN_VELOCITY)) > h.fall


# ---- 两格高的台地 ----
def ledge_ahead(h, reach):
    fx, fz = -sin(h.yaw * RAD), cos(h.yaw * RAD)
    d = h.half + .25
    while d <= h.half + reach:
        x, z = int(floor(h.x + fx * d)), int(floor(h.z + fz * d))
        for y in xrange(int(floor(h.y + STEP_UP + .05)), int(floor(h.y + T.LEDGE_HEIGHT - .05)) + 1):
            if h.world.get(x, y, z).boxes:
                return True
        d += .5
    return False


def ledge(h, yaw, reach, box=None, wide=True):
    """前面有没有能攀上去的台地：(顶面高度, 离立面多远, 攀登朝向) 或 None。"""
    box = box or h.box
    free = h.world.free
    fx, fz = -sin(yaw * RAD), cos(yaw * RAD)
    face = find_face(h, box, fx, fz, reach)
    if face < 0 or free(*move(box, fx * (face + .05), STEP_UP + .05, fz * (face + .05))):
        return None
    square, along_x = squareness(h, box, fx, fz, face + .05)
    if square < cos(T.LEDGE_FACE_ANGLE * RAD):
        return None
    got, final = climb(h, box, yaw, face, (0.0, .3, -.3, .6, -.6, 1.0, -1.0) if wide else (0.0,))
    if got or not wide or final:
        return got
    normal = (-90.0 if fx > 0 else 90.0) if along_x else (0.0 if fz > 0 else 180.0)
    if abs(wrap(normal - yaw)) < 5:
        return None
    face = find_face(h, box, -sin(normal * RAD), cos(normal * RAD), reach)
    return climb(h, box, normal, face, (0.0, .3, -.3, .6, -.6, 1.0, -1.0))[0] if face >= 0 else None


def squareness(h, box, fx, fz, m):
    """正对着立面的程度，以及立面是不是挡 x 方向。"""
    stops_x = not h.world.free(*move(box, fx * m, 0.0, 0.0))
    stops_z = not h.world.free(*move(box, 0.0, 0.0, fz * m))
    if stops_x != stops_z:
        return (abs(fx) if stops_x else abs(fz)), stops_x
    return max(abs(fx), abs(fz)), abs(fx) >= abs(fz)


def find_face(h, box, fx, fz, reach):
    free = h.world.free
    face, m = -1.0, 0.0
    while m <= reach + 1e-3:
        if not free(*move(box, fx * (m + .05), 0.0, fz * (m + .05))):
            face = m
            break
        m += .25
    clear = max(face - .25, -.05)
    if face > 0:
        for _ in range(3):
            mid = (clear + face) * .5
            if free(*move(box, fx * (mid + .05), 0.0, fz * (mid + .05))):
                clear = mid
            else:
                face = mid
    return face


def climb(h, box, yaw, face, sides):
    """返回 (结果, 是否不必再试别的朝向)。"""
    free = h.world.free
    fx, fz = -sin(yaw * RAD), cos(yaw * RAD)
    highest = box[1] + T.LEDGE_HEIGHT + T.LEDGE_TOP_LAYER
    cx, cz = (box[0] + box[3]) * .5, (box[2] + box[5]) * .5
    checked = False
    for side in sides:
        ox, oz = -fz * side, fx * side
        top = top_of(h, move(box, fx * (face + .05) + ox, 0.0, fz * (face + .05) + oz), box[1] + .5, highest)
        if top is None:
            return None, True               # 栅栏之类，不是台地
        if top <= box[1] + STEP_UP:
            continue
        if not checked:
            checked = True
            if not free(*expand(box, 0.0, top - box[1] + T.LEDGE_CLEARANCE + .05, 0.0)):
                return None, True           # 头顶没空间
        lifted = move(box, 0.0, top - box[1] + .01, 0.0)
        for into in (1.0, .6, 1.4):
            land = sweep(h, lifted, fx * (face + into) + ox, fz * (face + into) + oz)
            if (support(h, land, top, STEP_UP) >= T.LEDGE_SUPPORT
                    and support(h, expand(land, fx, 0.0, fz), top, T.LEDGE_HEIGHT + T.LEDGE_TOP_LAYER) >= T.LEDGE_SUPPORT):
                return (top, face, math.degrees(atan2(-((land[0] + land[3]) * .5 - cx), (land[2] + land[5]) * .5 - cz))), True
    return None, False


def sweep(h, box, dx, dz):
    for axis in ((0, 2) if abs(dx) >= abs(dz) else (2, 0)):
        d = h.world.slide(box, axis, dz if axis else dx)
        box = move(box, 0.0, 0.0, d) if axis else move(box, d, 0.0, 0.0)
    return box


def top_of(h, at, start, highest):
    """这块地方的顶面；有栅栏或高过一格的方块就是 None。"""
    top = -NONE
    for x in xrange(int(floor(at[0])), int(floor(at[3] - 1e-7)) + 1):
        for z in xrange(int(floor(at[2])), int(floor(at[5] - 1e-7)) + 1):
            for y in xrange(int(floor(start)), int(floor(highest)) + 1):
                b = h.world.get(x, y, z)
                if b.fence or b.top > 1.0:
                    return None
                if b.boxes and y + b.top <= highest:
                    top = max(top, y + b.top)
    return top


def support(h, box, top, rise=0.0):
    """box 底下有多大比例是撑得住的。"""
    area = 0.0
    y0, y1 = int(floor(top - .01)), int(floor(top + rise))
    for x in xrange(int(floor(box[0])), int(floor(box[3] - 1e-7)) + 1):
        for z in xrange(int(floor(box[2])), int(floor(box[5] - 1e-7)) + 1):
            surface = -NONE
            for y in xrange(y0, y1 + 1):
                b = h.world.get(x, y, z)
                if b.boxes:
                    surface = max(surface, y + b.top)
                elif surface > -NONE and y >= surface:
                    break
            if top - .05 <= surface <= top + rise + .01:
                area += (min(box[3], x + 1) - max(box[0], x)) * (min(box[5], z + 1) - max(box[2], z))
    return area / ((box[3] - box[0]) * (box[5] - box[2]))


# ---- 栅栏 ----
def on_hurdle(h):
    b = h.box
    y = int(floor(b[1] - .6))
    for x in xrange(int(floor(b[0])), int(floor(b[3] - 1e-7)) + 1):
        for z in xrange(int(floor(b[2])), int(floor(b[5] - 1e-7)) + 1):
            if h.world.get(x, y, z).fence:
                return True
    return False


def hurdle(h, yaw, reach, box=None):
    """能跳过去的栅栏：(顶高, 离它多远, 过去要多远)；没有是 None；对面不安全是 False。"""
    box = box or h.box
    free = h.world.free
    fx, fz = -sin(yaw * RAD), cos(yaw * RAD)
    face, m = None, 0.0
    while m <= reach + 1e-3:
        if not free(*move(box, fx * (m + .02), 0.0, fz * (m + .02))):
            face = m
            break
        m += .125
    if face is None:
        return None
    at = move(box, fx * (face + .05), 0.0, fz * (face + .05))
    if free(*move(at, 0.0, T.HURDLE_LOW, 0.0)) or not free(*move(at, 0.0, T.HURDLE_HEIGHT + .01, 0.0)):
        return None
    low, high = T.HURDLE_LOW, T.HURDLE_HEIGHT + .01
    for _ in range(6):
        mid = (low + high) * .5
        if free(*move(at, 0.0, mid, 0.0)):
            high = mid
        else:
            low = mid
    clear, m = None, face + .125
    while m <= face + T.HURDLE_DEPTH + 2 * h.half + 1e-3:
        if free(*move(box, fx * m, 0.0, fz * m)):
            clear = m
            break
        m += .125
    if clear is None or not free(*expand(move(box, fx * face, high + T.HURDLE_CLEARANCE, fz * face),
                                         fx * (clear - face), 0.0, fz * (clear - face))):
        return None
    if free(*expand(move(box, fx * clear, 0.0, fz * clear), 0.0, -h.fall, 0.0)) or enters_hazard(h, box, fx * clear, fz * clear):
        return False
    return box[1] + high, face, clear


# ---- 上岸 ----
def bank_ahead(h):
    fx, fz = -sin(h.yaw * RAD), cos(h.yaw * RAD)
    d = h.half + .1
    while d <= h.half + T.BANK_REACH + 1e-3:
        x, z = int(floor(h.x + fx * d)), int(floor(h.z + fz * d))
        for y in xrange(int(floor(h.y + .5)), int(floor(h.y + 1.5)) + 1):
            if h.world.get(x, y, z).boxes:
                return True
        d += .25
    return False


def bank(h, yaw, depth):
    """能爬上去的岸有多高，没有就是 None。"""
    box, free = h.box, h.world.free
    fx, fz = -sin(yaw * RAD), cos(yaw * RAD)
    face, m = None, 0.0
    while m <= T.BANK_REACH + 1e-3:
        if not free(*move(box, fx * (m + .05), 0.0, fz * (m + .05))):
            face = m
            break
        m += .2
    if face is None:
        return None
    highest = ceil(h.y + depth - 1e-4) + T.BANK_MAX_ABOVE_WATER
    at = move(box, fx * (face + .05), 0.0, fz * (face + .05))
    top = -NONE
    for x in xrange(int(floor(at[0])), int(floor(at[3] - 1e-7)) + 1):
        for z in xrange(int(floor(at[2])), int(floor(at[5] - 1e-7)) + 1):
            for y in xrange(int(floor(box[1])), int(floor(highest + 1)) + 1):
                b = h.world.get(x, y, z)
                if b.fence:
                    return None
                if b.boxes:
                    top = max(top, y + b.top)
    if top <= box[1] + .1 or top > highest + .01:
        return None
    land = move(box, fx * (face + .6), top - box[1] + .01, fz * (face + .6))
    if not free(*land) or not free(*expand(box, 0.0, top - box[1] + T.BANK_CLEARANCE + .05, 0.0)) or support(h, land, top) < .3:
        return None
    return top


# ---- 肯摔多深 ----
def allowance(health, most):
    return T.FALL_HURT_ALLOWANCE * clamp((health / max(most, 1.0) - T.CAUTIOUS_HEALTH) / (T.CONFIDENT_HEALTH - T.CAUTIOUS_HEALTH), 0.0, 1.0)


def acceptable_fall(horse_health, rider_health):
    """血越多越敢跳：按马和骑手各自能承受的摔伤算出最大落差。"""
    mine = allowance(*horse_health)
    yours = allowance(*rider_health) * T.RIDER_FALL_HURT_ALLOWANCE / T.FALL_HURT_ALLOWANCE
    fall = min(T.longest_fall(T.HORSE_SAFE_FALL, T.HORSE_FALL_DAMAGE, 0), T.longest_fall(T.RIDER_SAFE_FALL, 1.0, int(yours)))
    for hurt in range(1, int(mine) + 1):
        candidate = T.longest_fall(T.HORSE_SAFE_FALL, T.HORSE_FALL_DAMAGE, hurt)
        if floor(max(candidate - T.RIDER_SAFE_FALL, 0.0)) > yours:
            break
        fall = candidate
    return fall
