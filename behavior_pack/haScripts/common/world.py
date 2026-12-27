# -*- coding: utf-8 -*-
# 骑着的马眼里的方块：碰撞形状、水深、危险。服务端与客户端各有一份，按位置缓存，定期清空。
from math import floor

FULL = ((0.0, 0.0, 0.0, 1.0, 1.0, 1.0),)
SKIN = 2e-3         # 引擎给的坐标是单精度，离原点几千格时误差就到千分之一。贴着方块不算撞上，否则马会卡在水下的台阶前
DANGERS = ("fire", "soul_fire", "magma", "cactus", "sweet_berry_bush", "powder_snow", "wither_rose", "web")
SLIPPERY = {"ice": .98, "packed_ice": .98, "frosted_ice": .98, "blue_ice": .989, "slime": .8}
# 台阶上半截占哪一侧：朝东、西、南、北升高
STEPS = ((.5, 0.0, 1.0, 1.0), (0.0, 0.0, .5, 1.0), (0.0, .5, 1.0, 1.0), (0.0, 0.0, 1.0, .5))


class Block(object):
    __slots__ = ("name", "air", "boxes", "top", "low", "span", "full", "water", "lava", "leaf", "fence", "hazard", "friction")

    def __init__(self, name, boxes=(), water=0.0, lit=True):
        self.name = name
        self.air = name == "air"
        self.boxes = boxes
        self.top = max([b[4] for b in boxes]) if boxes else 0.0
        self.low = min([b[1] for b in boxes]) if boxes else 0.0
        # 碰撞箱在水平方向的外沿：最小 x、最大 x、最小 z、最大 z
        self.span = (min([b[0] for b in boxes]), max([b[3] for b in boxes]),
                     min([b[2] for b in boxes]), max([b[5] for b in boxes])) if boxes else (0.0, 1.0, 0.0, 1.0)
        self.full = boxes is FULL
        self.water = water
        self.lava = name in ("lava", "flowing_lava")
        self.leaf = "leaves" in name
        self.fence = name.endswith("_fence") or name.endswith("_wall") or name.endswith("fence_gate")
        self.hazard = name in DANGERS or (name.endswith("campfire") and lit)
        self.friction = SLIPPERY.get(name, .6)

    def surface(self, x, z):
        """这一列里（格内坐标）碰撞箱顶有多高；没有就是 None。"""
        if self.full:
            return 1.0
        best = None
        for b in self.boxes:
            if b[0] <= x <= b[3] and b[2] <= z <= b[5] and (best is None or b[4] > best):
                best = b[4]
        return best


AIR = Block("air")


def water_height(name, aux):
    """水面在这一格里有多高；不是水就是 0。"""
    if name not in ("water", "flowing_water"):
        return 0.0
    return 8 / 9.0 if aux == 0 or aux >= 8 else (8 - aux) / 9.0


class World(object):
    """leaves_open：骑着的马可以从树叶里穿过去。"""

    def __init__(self, leaves_open=True):
        self.cells = {}
        self.solid = {}         # 整格方块、空气：同名同值处处相同
        self.leaves_open = leaves_open

    # 子类提供：read(pos) -> (名字, 附加值) 或 None；box(pos) -> (最小点, 最大点)；liquid(pos) -> (名字, 附加值) 或 None
    def clear(self):
        self.cells.clear()

    def get(self, x, y, z):
        k = (x, y, z)
        b = self.cells.get(k)
        if b is None:
            b = self.cells[k] = self._load(k)
        return b

    def _load(self, k):
        got = self.read(k)
        if got is None or got[0] == "minecraft:air":
            return AIR
        b = self.solid.get(got)
        if b is not None:
            return b
        name, aux = got
        name = name.split(":")[-1]
        height = water_height(name, aux)
        if height or name in ("lava", "flowing_lava"):
            b = self.solid[got] = Block(name, (), height)
            return b
        if self.leaves_open and "leaves" in name:
            b = self.solid[got] = Block(name)
            return b
        lo, hi = self.box(k)
        box = (lo[0] - k[0], lo[1] - k[1], lo[2] - k[2], hi[0] - k[0], hi[1] - k[1], hi[2] - k[2])
        if hi[0] - lo[0] <= 0 or hi[1] - lo[1] <= 0:
            boxes = ()
        elif name.endswith("stairs"):
            s = STEPS[aux & 3]
            down = .5 if aux & 4 else 0.0
            boxes = ((0.0, down, 0.0, 1.0, down + .5, 1.0), (s[0], .5 - down, s[1], s[2], 1.0 - down, s[3]))
        elif min(box[3:]) > .999 and max(box[:3]) < .001 and box[4] < 1.001:
            b = Block(name, FULL)
            if name != "chest" and "door" not in name and "shulker" not in name:
                self.solid[got] = b
            return b
        else:
            boxes = (box,)
        wet = self.liquid(k)
        return Block(name, boxes, water_height(wet[0].split(":")[-1], wet[1]) if wet else 0.0, not aux & 4)

    # ---- 查询 ----
    def free(self, x0, y0, z0, x1, y1, z1):
        """这个盒子里没有任何碰撞箱。"""
        get = self.get
        e = SKIN
        ya, yb = int(floor(y0)) - 1, int(floor(y1 - e))
        for x in range(int(floor(x0 + e)), int(floor(x1 - e)) + 1):
            for z in range(int(floor(z0 + e)), int(floor(z1 - e)) + 1):
                for y in range(ya, yb + 1):
                    b = get(x, y, z)
                    if not b.boxes:
                        continue
                    if b.full:
                        if y >= y0 - 1 + e:
                            return False
                        continue
                    for c in b.boxes:
                        if (x + c[0] < x1 - e and x + c[3] > x0 + e and y + c[1] < y1 - e and y + c[4] > y0 + e
                                and z + c[2] < z1 - e and z + c[5] > z0 + e):
                            return False
        return True

    def slide(self, box, axis, distance):
        """盒子沿 x（0）或 z（2）轴移动，被挡住前能走多远。"""
        if abs(distance) < 1e-7:
            return 0.0
        e = SKIN
        lo, hi = list(box[:3]), list(box[3:])
        if distance > 0:
            hi[axis] += distance
        else:
            lo[axis] += distance
        for x in range(int(floor(lo[0])), int(floor(hi[0] - e)) + 1):
            for z in range(int(floor(lo[2])), int(floor(hi[2] - e)) + 1):
                for y in range(int(floor(lo[1])) - 1, int(floor(hi[1] - e)) + 1):
                    for c in self.get(x, y, z).boxes:
                        at = (x, y, z)
                        inside = True
                        for i in (0, 1, 2):
                            if i != axis and not (at[i] + c[i] < box[i + 3] - e and at[i] + c[i + 3] > box[i] + e):
                                inside = False
                                break
                        if not inside:
                            continue
                        if distance > 0:
                            gap = at[axis] + c[axis] - box[axis + 3]
                            if gap >= -e:
                                distance = min(distance, max(gap, 0.0))
                        else:
                            gap = at[axis] + c[axis + 3] - box[axis]
                            if gap <= e:
                                distance = max(distance, min(gap, 0.0))
        return distance

    def water_depth(self, x0, y0, z0, x1, y1, z1):
        """水面高出盒底多少。"""
        deep = 0.0
        get = self.get
        for x in range(int(floor(x0)), int(floor(x1 - 1e-7)) + 1):
            for z in range(int(floor(z0)), int(floor(z1 - 1e-7)) + 1):
                for y in range(int(floor(y0)), int(floor(y1)) + 1):
                    w = get(x, y, z).water
                    if w:
                        top = y + (1.0 if get(x, y + 1, z).water else w)
                        if top - y0 > deep:
                            deep = top - y0
        return deep

    def floor_under(self, x, z, highest, lowest, wade):
        """从 highest 往下找这一点的地面。水当作离水面 wade 深的软底。返回 (高度, 状态)：
        状态 1 找到，0 到底都没有，-1 上面被方块占着。"""
        bx, bz = int(floor(x)), int(floor(z))
        soft = None
        get = self.get
        for y in range(int(floor(highest)), int(floor(lowest)) - 1, -1):
            b = get(bx, y, bz)
            if b.air or b.leaf and not b.boxes:
                continue
            if soft is None and b.water:
                soft = y + b.water - wade
            h = b.surface(x - bx, z - bz) if b.boxes else None
            if h is None:
                if soft is not None and y <= soft:
                    return soft, 1
                continue
            at = y + h
            if soft is not None and soft > at:
                at = soft
            return (at, 1) if at <= highest else (at, -1)
        return (soft, 1) if soft is not None else (None, 0)
