# -*- coding: utf-8 -*-
# 骑行镜头：越肩、随速度拉远、高度平滑、俯仰回正、疾驰视野，以及自由视角。
# 移植自 Horsing Around（GabePurc，LGPL-3.0-only）的 RideCamera 与 Freelook。
from math import exp, sqrt

import mod.client.extraClientApi as clientApi

from . import form as V
from ..common import tuning as T
from ..common.tuning import clamp, lerp, wrap

F = clientApi.GetEngineCompFactory()
FIRST, BACK = 0, 1
AIMING = ("bow", "crossbow", "trident", "spyglass")     # 名字里带这些的拿在手里用时算瞄准，另有各种矛


class Freelook(object):
    """自由视角：玩家照常转头，马只认定下的那个方向；松开后视线摆回马前方。"""

    def __init__(self):
        self.rot = F.CreateRot(clientApi.GetLocalPlayerId())
        self.held = self.toggled = False
        self.off, self.reach = 0.0, None        # 视线偏离马头多少；现在允许偏多少，None 是不限制
        self.release()

    def release(self):
        self.heading, self.returning, self.speed, self.left = None, False, 0.0, 0.0

    def drop(self):
        self.held = self.toggled = False
        self.release()

    def yaw(self):
        return self.rot.GetRot()[1] if self.heading is None else self.heading

    def frame(self, dt):
        if self.held or self.toggled:
            if self.heading is None:
                self.heading = self.rot.GetRot()[1]
            self.returning = False
            return
        if self.heading is None:
            return
        pitch, yaw = self.rot.GetRot()
        if not self.returning:
            self.returning, self.speed, self.left = True, 0.0, yaw
        self.heading += wrap(yaw - self.left)           # 摆回途中玩家又转头，目标跟着挪
        off, rate = wrap(yaw - self.heading), V.FREELOOK_RETURN_RATE
        decay = exp(-rate * dt)
        push = (self.speed + rate * off) * dt
        rest = (off + push) * decay
        self.speed = (self.speed - rate * push) * decay
        if abs(rest) < V.FREELOOK_RETURN_DONE:
            rest = 0.0
        self.left = self.heading + rest
        self.rot.SetRot((pitch, self.left))
        if not rest:
            self.release()

    def neck(self, ahead, still, dt):
        """脖子转不了一整圈：环视时、马停着时，视线最多偏离马头左右各 90 度。
        骑着走时视线就是方向盘，横走、急掉头都要偏出去，不拦。ahead：马头朝向。"""
        if not (self.held or self.toggled or still):
            self.reach = None
            return
        pitch, yaw = self.rot.GetRot()
        if self.reach is None:
            self.off = wrap(yaw - ahead)
            self.reach = abs(self.off)
        off = self.off + wrap(yaw - ahead - self.off)           # 接着上一帧数，甩过背后也认得是从哪边过去的
        reach = max(V.LOOK_LIMIT, self.reach - V.LOOK_EASE * dt)
        self.reach = reach
        self.off = clamp(off, -reach, reach)
        if self.off != off:
            self.rot.SetRot((pitch, wrap(ahead + self.off)))


class Camera(object):
    def __init__(self, options):
        level, me = clientApi.GetLevelId(), clientApi.GetLocalPlayerId()
        self.options = options
        self.view, self.cam = F.CreatePlayerView(level), F.CreateCamera(level)
        self.pos, self.rot, self.item, self.query = F.CreatePos(me), F.CreateRot(me), F.CreateItem(me), F.CreateQueryVariable(me)
        self.bobbing = clientApi.GetMinecraftEnum().OptionId.VIEW_BOBBING
        self.riding = self.switched = self.placed = False
        self.over = False               # 正用着越肩镜头：界面要画准星
        self.hand = self.handTilt = 0.0
        self.fov = 1.0
        self.lift = self.pitch = 0.0
        self.beat = None
        self.eye = self.eyeO = self.eyeEase = 0.0
        self.real = self.realO = 0.0
        self.busy = self.aiming = False
        self.player, self.picked = F.CreatePlayer(me), 0.0

    def sight(self):
        """准星比眼睛偏右、偏高多少：服务端据此给射出去的东西找正。没用越肩镜头时为 None。"""
        o = self.options
        return (round(o.side * V.SHOULDER_SIDE, 2), round(V.SHOULDER_RAISE + o.share("height"), 2)) if self.riding and self.over else None

    def pick(self, side):
        """引擎从玩家眼睛往前找方块和生物，这里挪到准星上。上下偏移镜头锚点已经带着了。"""
        if side != self.picked and (abs(side - self.picked) > .01 or not side):
            self.picked = side
            self.player.SetPickCenterOffset((-side, 0.0, 0.0))
    # ---- 上马、下马 ----
    def mount(self):
        self.riding, self.beat = True, None
        self.distance = self.distanceO = V.CAMERA_DISTANCE_STILL
        self.side = self.options.side * V.SHOULDER_SIDE
        self.raise_ = V.SHOULDER_RAISE if self.side else 0.0
        self.aim = 0.0
        self.idle, self.look = 0, self.rot.GetRot()[0]
        if self.options["third"] and self.view.GetPerspective() == FIRST:
            self.view.SetPerspective(BACK)
            self.switched = True

    def leave(self):
        if not self.riding:
            return
        self.riding = self.over = False
        if self.switched and self.view.GetPerspective() == BACK:
            self.view.SetPerspective(FIRST)
        self.switched = False
        self.lift = self.pitch = self.hand = self.handTilt = 0.0
        self.widen(1.0)
        self.put_back()

    def put_back(self):
        if self.placed:
            self.placed = False
            self.cam.SetCameraOffset((0.0, 0.0, 0.0))
            self.cam.SetCameraAnchor((0.0, 0.0, 0.0))
            self.pick(0.0)

    def widen(self, scale):
        if abs(scale - self.fov) > 5e-4 or scale == 1.0 and self.fov != 1.0:
            self.fov = scale
            self.view.SetPlayerFovScale(scale)

    # ---- 每 tick ----
    def tick(self, steed, speed):
        self.distanceO = self.distance
        want = lerp(T.gallop_fraction(speed), V.CAMERA_DISTANCE_STILL, V.CAMERA_DISTANCE_GALLOP)
        self.distance += (want - self.distance) * V.CAMERA_DISTANCE_SMOOTHING
        real = self.pos.GetPos()[1]
        eye = real + steed.up
        if self.beat is None or abs(eye - self.eye) > V.CAMERA_HEIGHT_SNAP:
            self.eye = self.eyeO = self.eyeEase = eye
            self.realO = real
        else:
            self.eyeO, self.realO = self.eye, self.real
        self.real = real
        self.eyeEase += (eye - self.eyeEase) * V.CAMERA_HEIGHT_SMOOTHING
        self.eye += (self.eyeEase - self.eye) * V.CAMERA_HEIGHT_SMOOTHING
        self.beat = steed.clock
        self.watch_hands()
        self.idle += 1

    def watch_hands(self):
        """手里是不是正在用东西、是不是在瞄准。"""
        busy = (self.query.EvalMolangExpression("query.main_hand_item_use_duration") or {}).get("value") or 0.0
        item = self.item.GetCarriedItem() or {}
        name = (item.get("newItemName") or "").split(":")[-1]
        self.busy = busy > 0
        self.aiming = self.busy and (name in AIMING or name.endswith("spear"))
        if name == "crossbow" and not self.aiming:
            self.aiming = bool((self.query.EvalMolangExpression("query.item_is_charged") or {}).get("value"))

    # ---- 每帧 ----
    def frame(self, steed, a, dt, speed):
        if not self.riding or not steed.saddle:
            return
        if self.beat != steed.clock:
            self.tick(steed, speed)
        view = self.view.GetPerspective()
        saddle, o = steed.saddle, self.options
        k = 1 - exp(-dt / V.FP_SMOOTHING_SECONDS)
        moves = self.view.GetToggleOption(self.bobbing) != 0
        self.lift += ((saddle.lift if moves else 0.0) - self.lift) * k
        self.pitch += ((saddle.pitch if moves else 0.0) - self.pitch) * k
        t = (speed - T.GAIT_SPEED[T.TROT]) / (T.GAIT_SPEED[T.GALLOP] - T.GAIT_SPEED[T.TROT])
        self.widen(1 + V.FOV_GALLOP_BOOST * clamp(t, 0.0, 1.0) * o.share("zoom"))
        k = 1 - exp(-V.SHOULDER_EASE_RATE * dt)
        side = o.side * V.SHOULDER_SIDE
        self.side += (side - self.side) * k
        self.raise_ += ((V.SHOULDER_RAISE if side else 0.0) - self.raise_) * k
        self.aim += ((1.0 if side and self.aiming else 0.0) - self.aim) * k
        self.over = bool(side) and view == BACK
        self.hand = self.handTilt = 0.0
        if view == BACK:
            self.behind(steed, a)
            self.level(dt, speed)
        elif view == FIRST:
            bob = self.lift * V.FP_HAND_BOB * o.share("hand") * (.4 + .6 * saddle.limb)
            self.hand, self.handTilt = bob, bob * 30
            self.placed = True
            self.cam.SetCameraOffset((0.0, 0.0, 0.0))
            self.cam.SetCameraAnchor((0.0, steed.up + self.lift * V.FP_BOUNCE_SCALE * o.share("bob"), 0.0))
        else:
            self.put_back()

    def behind(self, steed, a):
        o = self.options
        back = lerp(self.aim, lerp(a, self.distanceO, self.distance), V.SHOULDER_AIM_DISTANCE) * o.share("distance")
        real = lerp(a, self.realO, self.real)
        high = lerp(a, self.eyeO, self.eye) - real + o.share("height") + self.raise_ + self.lift * V.THIRD_PERSON_BOUNCE_SCALE
        length = sqrt(self.side * self.side + back * back)
        self.placed = True
        # 引擎把相机放在 normalize(偏移 + (0,0,4)) 方向、|4+z| 远处
        self.cam.SetCameraOffset((self.side * length / back, 0.0, length - 4.0))
        self.cam.SetCameraAnchor((0.0, self.under_roof(steed, real, high), 0.0))
        self.pick(self.side if self.over else 0.0)

    def under_roof(self, steed, real, high):
        """头顶有东西挡着就别把镜头中心抬进去。"""
        if high <= .1:
            return high
        x, _, z = self.pos.GetPos()
        roof = steed.world.slide((x - .1, real - .1, z - .1, x + .1, real + .1, z + .1), 1, high + .15)
        return min(high, max(roof - .15, 0.0))

    def level(self, dt, speed):
        """一会儿没动视线、又在跑着：俯仰慢慢回到适合骑马的角度。"""
        pitch, yaw = self.rot.GetRot()
        if abs(pitch - self.look) > .01 or speed < T.GAIT_SPEED[T.TROT] or self.busy or self.aiming:
            self.idle = 0
        elif self.idle > V.PITCH_RECENTER_DELAY and abs(pitch - V.PITCH_DEFAULT) > .02:
            pitch += (V.PITCH_DEFAULT - pitch) * (1 - (1 - V.PITCH_RECENTER_RATE) ** (dt * 20))
            self.rot.SetRot((pitch, yaw))
            pitch = self.rot.GetRot()[0]
        self.look = pitch
