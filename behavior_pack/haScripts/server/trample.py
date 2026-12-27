# -*- coding: utf-8 -*-
# 飞奔时撞上小型生物。移植自 Horsing Around（GabePurc，LGPL-3.0-only）的 Trample。
from math import sqrt

import mod.server.extraServerApi as serverApi

from . import awareness as A
from ..common import tuning as T

F = serverApi.GetEngineCompFactory()
Enum = serverApi.GetMinecraftEnum()
WINDOW = 4


class Tread(object):
    def __init__(self):
        self.trail = []

    def tick(self, mount):
        r = mount.ride
        here = (r.x, r.z)
        trail = self.trail
        if trail and (here[0] - trail[-1][0]) ** 2 + (here[1] - trail[-1][1]) ** 2 > 4:
            trail[:] = []
        trail.append(here)
        if len(trail) < 2:
            return
        if len(trail) > WINDOW + 1:
            trail.pop(0)
        dx, dz = here[0] - trail[-2][0], here[1] - trail[-2][1]
        speed = sqrt((here[0] - trail[0][0]) ** 2 + (here[1] - trail[0][1]) ** 2) / (len(trail) - 1)
        strength = min((speed / r.per - T.TRAMPLE_MIN_SPEED) / (T.GAIT_SPEED[T.GALLOP] - T.TRAMPLE_MIN_SPEED), 1.0)
        damage = T.TRAMPLE_DAMAGE_MAX * strength
        if damage < .5:
            return
        b = A.expand(r.box, dx, 0.0, dz)
        found = F.CreateGame(serverApi.GetLevelId()).GetEntitiesInSquareArea(
            None, (b[0] - .1, b[1], b[2] - .1), (b[3] + .1, b[4], b[5] + .1), mount.dim) or []
        for eid in found:
            if eid not in mount.server.mounts and eid not in mount.server.narrow and self.small(eid, mount.rider):      # 骑着的马都收窄过，别当成小动物
                if F.CreateHurt(eid).Hurt(int(damage + .5), Enum.ActorDamageCause.EntityAttack, mount.id, None, False):
                    p = F.CreatePos(eid).GetFootPos()
                    x, z = p[0] - r.x, p[2] - r.z
                    far = max(sqrt(x * x + z * z), .01)
                    F.CreateAction(eid).SetMobKnockback(x / far, z / far, T.TRAMPLE_KNOCKBACK * strength, .3, .4)

    def small(self, eid, rider):
        """不踩玩家、不踩自己的宠物，只踩小家伙。"""
        kind = F.CreateEngineType(eid).GetEngineType()
        if not kind or not kind & Enum.EntityType.Mob or kind & 0xff == Enum.EntityType.Player & 0xff:
            return False
        size = F.CreateCollisionBox(eid).GetSize()
        if not size or size[0] > T.TRAMPLE_MAX_WIDTH or size[1] > T.TRAMPLE_MAX_HEIGHT:
            return False
        return F.CreateTame(eid).GetOwnerId() != rider
