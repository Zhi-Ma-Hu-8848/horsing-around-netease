# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-only
"""生成 resource_pack/animations/ha.animation.json：骨骼照着脚本算好的 query.mod.ha_* 摆，权重 0 时完全不碰原版动作。

python anim.py
"""
import json
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "resource_pack" / "animations" / "ha.animation.json"
Q = "query.mod.ha_"
SX = 1              # 位移的 x 与模型坐标同向（向左为正），实机对过


def to(name, w=Q + "w", more=""):
    """盖住原来的角度。"""
    return "%s*(%s%s-this)" % (w, Q + name if name else "0", more)


def by(name, w=Q + "w", k=1):
    return "%s%s*%s%s" % ("-" if k < 0 else "", w, Q, name)


def bone(rot=None, pos=None, w=Q + "w"):
    out = {}
    if pos:
        out["position"] = [by(p, w, SX if i == 0 else 1) if p else 0.0 for i, p in enumerate(pos)]
    if rot:
        out["rotation"] = [to(r, w) for r in rot]
    return out


def both(rot, pos, w=Q + "w"):
    return bone(rot, pos, w)


neck = ("nx", "ny", "nz")
flat = {
    "Body": both(("bp", "", "bb"), ("bx", "by", "bz")),
    "TailA": {"rotation": [to("t", more="+30"), 0.0, 0.0]},
    "Neck": both(neck, ("npx", "npy", "npz")),
    "Mane": both(neck, ("npx", "npy", "npz")),
    "SaddleMouthLine": both(("rx", "ry", "rz"), ("npx", "npy", "npz")),
    "SaddleMouthLineR": both(("rx", "ry", "rz"), ("npx", "npy", "npz")),
    "Bag1": both(("g1a", "g1b", "g1c"), ("g1x", "g1y", "g1z")),
    "Bag2": both(("g2a", "g2b", "g2c"), ("g2x", "g2y", "g2z")),
}
tree = {
    "Body": flat["Body"],
    "Tail": {"rotation": [to("t", more="+30"), 0.0, 0.0]},
    "Neck": {"rotation": [to(n) for n in neck]},
}
for v2, v3, leg in (("Leg3A", "LegFL", "fl"), ("Leg4A", "LegFR", "fr"), ("Leg1A", "LegBL", "bl"), ("Leg2A", "LegBR", "br")):
    flat[v2] = both((leg + "r", "", "bb"), (leg + "x", leg + "y", leg + "z"))
    tree[v3] = both((leg + "r", "", ""), ("", leg + "y", leg + "z"))
chest = {k: flat.pop(k) for k in ("Bag1", "Bag2")}

R = Q + "rw"
D = "math.min_angle(%sry-query.body_y_rotation)" % Q
BLOW = "%sstrike*math.sin(variable.attack_time*180)" % Q
rider = {
    "root": {
        "position": ["%d*%s*(%ssx*math.cos(%s)+%ssz*math.sin(%s))" % (SX, R, Q, D, Q, D), by("sy", R),
                     "%s*(%ssz*math.cos(%s)-%ssx*math.sin(%s))" % (R, Q, D, Q, D)],
        "rotation": [to("", R), "%s*(%s-this)" % (R, D), to("", R)]},
    "waist": both(("wx", "", "wz"), ("wa", "wb", "wc"), R),
    "body": {"rotation": [to("tx", R), to("ty", R, "+%sstrike*variable.attack_body_rot_y*1.146" % Q), to("", R)]},
    "head": both(("hx", "hy", "hz"), None, R),
    "rightLeg": both(("rla", "rlb", "rlc"), ("rlx", "rly", "rlz"), R),
    "leftLeg": both(("lla", "llb", "llc"), ("llx", "lly", "llz"), R),
    # 挥手：在握缰的姿势上叠一下，不丢掉另一只手里的缰绳
    "rightArm": {"rotation": [
        to("rax", R + "*" + Q + "raw", "-%sstrike*math.sin((1-math.pow(1-variable.attack_time,4))*180)*68.75-%s*(40.1-%spitch)*0.75" % (Q, BLOW, Q)),
        to("ray", R + "*" + Q + "raw", "+%sstrike*variable.attack_body_rot_y*2.29" % Q),
        to("raz", R + "*" + Q + "raw", "-%s*22.9" % BLOW)]},
    "leftArm": both(("lax", "lay", "laz"), None, R + "*" + Q + "law"),
}
data = {"format_version": "1.8.0", "animations": {
    "animation.ha.flat": {"loop": True, "bones": flat},
    "animation.ha.chest": {"loop": True, "bones": chest},
    "animation.ha.tree": {"loop": True, "bones": tree},
    "animation.ha.rider": {"loop": True, "bones": rider},
    # 第一人称的手随步伐起伏
    "animation.ha.hand": {"loop": True, "bones": {b: {"position": [0.0, Q + "fy", 0.0], "rotation": [Q + "fr", 0.0, 0.0]} for b in ("rightArm", "leftArm")}},
}}
OUT.parent.mkdir(exist_ok=True)
OUT.write_text(json.dumps(data, indent=1), "utf-8", newline="\n")
print("ok", OUT, OUT.stat().st_size)
