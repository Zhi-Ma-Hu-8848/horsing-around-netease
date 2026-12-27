# -*- coding: utf-8 -*-
# 骑行里的声音和碎屑：全用游戏自带的音效事件，音量与原作一致。
from math import cos, floor, sin
from random import random

import mod.client.extraClientApi as clientApi

from . import form as V
from .posture import SWIM, WET
from ..common import tuning as T
from ..common.tuning import RAD, lerp

F = clientApi.GetEngineCompFactory()
HOOVES = ("mob.horse.gallop", "mob.horse.wood", "mob.horse.soft")
HOOF = .44              # 引擎自己的蹄声是 .45，差这一点用来认出哪声是自己放的
CHESTED = ("minecraft:donkey", "minecraft:mule")
BREATH, HUFF_LOW, HUFF_HIGH, RUSTLE, REFUSE, CLIMB, SCUFF, JUMP = .45, .12, .3, .6, .5, .35, .6, .4
ANGRY = {"minecraft:horse": "mob.horse.angry", "minecraft:donkey": "mob.horse.donkey.angry",
         "minecraft:mule": "mob.horse.donkey.angry", "minecraft:zombie_horse": "mob.horse.zombie.angry"}
# 地面名字里带什么 → 脚步声、碎屑
GROUNDS = (("snow", "step.snow", "snow"), ("soul_sand", "step.soul_sand", "soul"), ("sand", "step.sand", "sand"), ("gravel", "step.gravel", "gravel"),
           ("path", "step.grass", "dirt"), ("grass", "step.grass", "dirt"), ("dirt", "step.gravel", "dirt"), ("podzol", "step.gravel", "dirt"),
           ("mycelium", "step.grass", "dirt"), ("moss", "step.moss", "leaf"), ("mud", "step.gravel", "dirt"), ("farmland", "step.gravel", "dirt"),
           ("clay", "step.gravel", "stone"), ("wool", "step.cloth", "snow"), ("carpet", "step.cloth", "snow"), ("planks", "step.wood", "wood"),
           ("log", "step.wood", "wood"), ("wood", "step.wood", "wood"), ("netherrack", "step.netherrack", "nether"), ("nylium", "step.nylium", "nether"))
LEAVES = {"cherry": (.95, .72, .84), "azalea": (.44, .6, .24), "birch": (.5, .65, .33), "spruce": (.38, .6, .38), "pale": (.62, .65, .6)}


class Effects(object):
    def __init__(self, options, world):
        self.options, self.world = options, world
        level = clientApi.GetLevelId()
        self.audio, self.motes = F.CreateCustomAudio(level), F.CreateParticleSystem(None)

    def sound(self, steed, name, volume, pitch, up=0.0, own=True):
        if own:
            volume *= self.options.share("sound")
        p = steed.posture
        if volume > 0 and name:
            self.audio.PlayCustomMusic(name, (p.x, p.y + up, p.z), volume, pitch, False, None)

    # ---- 马蹄声：慢的时候一步一响，跑起来换成疾驰声 ----
    def tread(self, steed):
        p = steed.posture
        if steed.trod == steed.clock or not steed.state:
            return
        steed.trod = steed.clock
        if not p.grounded or steed.state[2] & (SWIM | WET):
            return
        steed.moved += p.pace * .6
        if steed.moved < 1:
            return
        steed.moved %= 1
        name = "mob.horse.wood"
        if steed.kind in CHESTED:
            name = "mob.horse.soft"
        elif p.pace < steed.state[13] * T.GALLOP_SOUND_SPEED:
            steed.beats = 0
        else:
            steed.beats = max(steed.beats, 5) + 1
            if steed.beats % 3:
                return
            name = "mob.horse.gallop"
        self.audio.PlayCustomMusic(name, (p.x, p.y, p.z), HOOF, .95 + random() * .1, False, None)

    def hush(self, args, steeds):
        """引擎走几步就一律换成疾驰声。被骑着的马由上面自己放，引擎那份不要。"""
        if args["name"] not in HOOVES or abs(args["volume"] - HOOF) < .005:
            return
        x, y, z = args["pos"]
        for st in steeds:
            p = st.posture
            if st.state and abs(p.x - x) + abs(p.y - y) + abs(p.z - z) < 2:
                args["cancel"] = True
                return

    def hear(self, steed, event):
        what, p = event[0], steed.posture
        if what in ("spent", "refuse"):
            p.shakeAt = p.age
        if what == "spent":
            self.sound(steed, "mob.horse.breathe", BREATH, .95 + random() * .1, 1.5)
        elif what == "huff":
            self.sound(steed, "mob.horse.breathe", lerp(event[1], HUFF_LOW, HUFF_HIGH), .95 + random() * .1, 1.5)
        elif what == "refuse":
            self.sound(steed, ANGRY.get(steed.kind), REFUSE, .95 + random() * .1, 1.5)
        elif what == "jump":
            self.sound(steed, "mob.horse.jump", JUMP, 1.0, 0.0, False)
        elif what == "climb":
            self.sound(steed, "mob.horse.jump", CLIMB, .9 + random() * .2)
        elif what == "rustle":
            self.sound(steed, "mob.rabbit.hop", RUSTLE, ((random() - random()) * .2 + 1) * .8, 1.2)
            tint = [c for k, c in LEAVES.items() if k in event[1]] or [(.42, .66, .26)]
            for _ in range(4):
                self.fling("leaf", (p.x + (random() - .5) * 1.44, p.y + .8 + random() * 1.2, p.z + (random() - .5) * 1.44), (0, 0, 0), tint[0])
        elif what == "scuff":
            self.scuff(steed, event[1])

    def scuff(self, steed, side):
        p = steed.posture
        name = self.world.info.GetBlock((int(floor(p.x)), int(floor(p.y - .2)), int(floor(p.z))))[0]
        if name.endswith(":air"):
            return
        step, chips = "step.stone", "stone"
        for word, sound, kind in GROUNDS:
            if word in name:
                step, chips = sound, kind
                break
        self.sound(steed, step, SCUFF, .7 + random() * .1)
        ox, oz = cos(p.yaw * RAD) * side, sin(p.yaw * RAD) * side
        for _ in range(10):
            back, push = V.HIND_HOOVES + random() * .6 - .3, 3 + random() * 3
            self.fling(chips, (p.x - p.fx * back, p.y + .1, p.z - p.fz * back), (ox * push, 2 + random() * 3, oz * push))

    def fling(self, kind, pos, speed, tint=(1.0, 1.0, 1.0)):
        m = self.motes
        i = m.Create("ha:" + kind, pos, (0, 0, 0))
        if i:
            for name, v in zip(("vx", "vy", "vz", "cr", "cg", "cb"), tuple(speed) + tuple(tint)):
                m.SetVariable(i, "variable." + name, float(v))
            m.EmitManually(i)
