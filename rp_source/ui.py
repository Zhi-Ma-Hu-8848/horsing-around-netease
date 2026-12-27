# -*- coding: utf-8 -*-
# SPDX-License-Identifier: LGPL-3.0-only
"""生成界面文件、皮革木板贴图和碎屑粒子。

python -B rp_source/ui.py

木板、皮革、皮带的底纹取自原作（LGPL-3.0-only），按钮和面板在这里拼好；一个贴图像素对应一个界面像素。
"""
import importlib.util
import json
import shutil
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
RP = ROOT / "resource_pack"
RES = Path(__file__).resolve().parent / "assets"
spec = importlib.util.spec_from_file_location("options", ROOT / "behavior_pack" / "haScripts" / "client" / "options.py")
options = importlib.util.module_from_spec(spec)
spec.loader.exec_module(options)

EDGE, WOOD_LIGHT, AMBER = "#120A07", "#5A3A2A", "#E7B463"
BRASS, BRASS_LIGHT, BRASS_DARK = "#C89A4A", "#EBC87A", "#7A5526"
W, H, BEAM, TABS, RAIL, FOOT = 340, 240, 26, 50, 4, 30        # 面板尺寸：横梁底、页签底、皮带厚、底栏高
WIDE, SMALL, GAP, ROW = options.WIDE, options.SMALL, options.GAP, 20
tiles = {n: Image.open(RES / "textures" / "gui" / "settings" / (n + ".png")).convert("RGBA") for n in ("wood", "deep", "hide", "hide_dark", "strap")}
OUT = RP / "textures" / "ha"
OUT.mkdir(parents=True, exist_ok=True)


# ---- 画图 ----
def tile(img, name, x, y, w, h):
    t = tiles[name]
    part = Image.new("RGBA", (w, h))
    for dy in range(0, h, t.height):
        for dx in range(0, w, t.width):
            part.paste(t, (dx, dy))
    img.paste(part, (x, y))


def fill(img, x0, y0, x1, y1, color):
    if x1 > x0 and y1 > y0:
        part = Image.new("RGBA", (x1 - x0, y1 - y0), color)
        img.alpha_composite(part, (x0, y0))


def frame(img, x, y, w, h, color):
    ImageDraw.Draw(img).rectangle((x, y, x + w - 1, y + h - 1), outline=color)


def stitch(img, x0, x1, y0, y1, color):
    for x in range(x0, x1, 4):
        for y in (y0, y1):
            fill(img, x, y, min(x + 2, x1), y + 1, color)
    for y in range(y0 + 1, y1, 4):
        for x in (x0 - 1, x1):
            fill(img, x, y, x + 1, min(y + 2, y1), color)


def patch(w, h, bright, lit, sewn=True, closed=True):
    """皮革按钮：皮面、凸边、描边、缝线。"""
    img = Image.new("RGBA", (w, h))
    up, low = ("#B98550", "#5C3A1E") if bright else ("#7A5433", "#2E1A0E")
    tile(img, "hide" if bright else "hide_dark", 0, 0, w, h)
    fill(img, 1, 1, w - 1, 2, up)
    fill(img, 1, 2, 2, h - 1, up)
    fill(img, w - 2, 2, w - 1, h - 1, low)
    if closed:
        fill(img, 2, h - 2, w - 2, h - 1, low)
    if sewn:
        stitch(img, 4, w - 4, 3, h - 4, (244, 224, 184, 176) if bright else (217, 185, 138, 96))
    frame(img, 0, 0, w, h, AMBER if lit else EDGE)
    return img


def strap(w, dark, lit):
    img = Image.new("RGBA", (w, ROW))
    if dark:                    # 盖在皮带上的深色半截，四边让出描边
        tile(img, "hide_dark", 1, 3, w - 1, ROW - 6)
        return img
    tile(img, "strap", 0, 2, w, ROW - 4)
    fill(img, 0, 2, w, ROW - 2, (0, 0, 0, 56))
    fill(img, 1, 3, w - 1, 4, (23, 13, 8, 112))
    fill(img, 1, ROW - 4, w - 1, ROW - 3, (84, 53, 31, 112))
    frame(img, 0, 2, w, ROW - 4, AMBER if lit else EDGE)
    return img


def buckle():
    img = Image.new("RGBA", (10, ROW))
    frame(img, 0, 0, 10, ROW, EDGE)
    frame(img, 1, 1, 8, ROW - 2, BRASS)
    frame(img, 2, 2, 6, ROW - 4, BRASS)
    fill(img, 1, 1, 9, 2, BRASS_LIGHT)
    fill(img, 1, 2, 2, ROW - 1, BRASS_LIGHT)
    fill(img, 8, 2, 9, ROW - 1, BRASS_DARK)
    fill(img, 2, ROW - 2, 8, ROW - 1, BRASS_DARK)
    return img


def stud(img, x, y, s=4):
    fill(img, x, y, x + s, y + s, BRASS)
    fill(img, x, y, x + s, y + 1, BRASS_LIGHT)
    fill(img, x, y + 1, x + 1, y + s, BRASS_LIGHT)
    fill(img, x + s - 1, y + 1, x + s, y + s, BRASS_DARK)
    fill(img, x + 1, y + s - 1, x + s - 1, y + s, BRASS_DARK)


def board(open_):
    """面板底：横梁、木板、挂页签的皮带、底栏。open_：中间镂空，露出世界。"""
    img = Image.new("RGBA", (W, H))
    foot = H - FOOT
    tile(img, "deep", 0, BEAM, W, (TABS if open_ else foot) - BEAM)
    if open_:
        for x in (0, W - 5):
            tile(img, "wood", x, TABS, 5, foot - TABS)
            fill(img, x, TABS, x + 1, foot, EDGE)
            fill(img, x + 4, TABS, x + 5, foot, EDGE)
    tile(img, "wood", 0, 0, W, BEAM)
    fill(img, 0, 1, W, 2, WOOD_LIGHT)
    fill(img, 0, BEAM - 1, W, BEAM, EDGE)
    tile(img, "wood", 0, foot, W, FOOT)
    fill(img, 0, foot, W, foot + 1, EDGE)
    fill(img, 0, foot + 1, W, foot + 2, WOOD_LIGHT)
    tile(img, "hide", 0, TABS, W, RAIL - 1)
    fill(img, 0, TABS + RAIL - 2, W, TABS + RAIL - 1, "#5C3A1E")
    fill(img, 0, TABS + RAIL - 1, W, TABS + RAIL, EDGE)
    stud(img, 6, 11)
    stud(img, W - 10, 11)
    if open_:
        frame(img, 0, 0, W, TABS + RAIL, EDGE)
        frame(img, 0, foot, W, FOOT, EDGE)
    else:
        frame(img, 0, 0, W, H, EDGE)
    return img


def save(name, img):
    img.save(OUT / (name + ".png"))
    return "textures/ha/" + name


# ---- 界面 ----
def image(tex, size=("100%", "100%"), layer=1, **more):
    return dict({"type": "image", "texture": tex, "size": list(size), "layer": layer, "keep_ratio": False}, **more)


def label(text, layer=5, color=(.957, .91, .847), **more):
    return dict({"type": "label", "text": text, "layer": layer, "color": list(color), "shadow": True, "size": ["default", "default"],
                 "anchor_from": "center", "anchor_to": "center"}, **more)


def at(x, y, w, h, **more):
    return dict({"size": [w, h], "offset": [x, y], "anchor_from": "top_left", "anchor_to": "top_left"}, **more)


def button(normal, hover, pressed, text, box, more=()):
    return dict({"type": "button", "layer": 3, "sound_name": "random.click", "sound_volume": 1.0, "sound_pitch": 1.0,
                 "default_control": "default", "hover_control": "hover", "pressed_control": "pressed", "button_mappings": [],
                 "is_handle_button_move_event": True, "focus_enabled": False,
                 "controls": [{"default": image(normal)}, {"hover": image(hover)}, {"pressed": image(pressed)}, {"text": label(text)}] + list(more)}, **box)


def small(text):
    """触屏按钮面上的字：中间是名字，右下角是快捷键（脚本来填）。"""
    return [{"text": label(text)},
            {"key": label("", 6, (.98, .8, .45), size=[30, 6], offset=[-4, -4], anchor_from="bottom_right", anchor_to="bottom_right",
                          text_alignment="right", font_scale_factor=.6)}]


SIDE = options.SIDE
TAB = (WIDE + 4) // len(options.PAGES) - 2          # 页签宽
tex = {}
for w in (WIDE, SMALL, 102, SIDE):
    for bright in (0, 1):
        for lit in (0, 1):
            tex[w, bright, lit] = save("patch_%d_%d%d" % (w, bright, lit), patch(w, SIDE if w == SIDE else ROW, bright, lit))
for w in (WIDE, SMALL):
    tex["strap", w, 0], tex["strap", w, 1] = save("strap_%d" % w, strap(w, False, False)), save("strap_%d_on" % w, strap(w, False, True))
    tex["fill", w] = save("fill_%d" % w, strap(w, True, False))
tex["buckle"], tex["open"], tex["shut"] = save("buckle", buckle()), save("open", board(True)), save("shut", board(False))
for k, (bright, lit, h) in {"tab": (0, 0, 18), "tab_hover": (0, 1, 18), "tab_on": (1, 0, 20)}.items():
    img = patch(TAB, h, bright, lit, True, False)
    if bright:
        tile(img, "hide", 1, h - 1, TAB - 2, 1)
    tex[k] = save(k, img)
tex["note"] = save("note", patch(232, 68, 0, 0))
save("shade", Image.new("RGBA", (4, 4), (255, 255, 255, 255)))
for n in ("behavior_pack", "resource_pack"):
    shutil.copyfile(RES / "icon.png", ROOT / n / "pack_icon.png")
shutil.copyfile(RES / "icon.png", OUT / "icon.png")

box = [{"open": image(tex["open"], (W, H), 1, visible=False)}, {"shut": image(tex["shut"], (W, H), 1)},
       {"icon": image("textures/ha/icon", (16, 16), 3, offset=[-25, 5], anchor_from="top_middle", anchor_to="top_middle")},
       {"title": label("真实的骑马", 3, (1, .965, .902), offset=[10, 9], anchor_from="top_middle", anchor_to="top_middle")}]
step = TAB + 2
for i, (title, sections) in enumerate(options.PAGES):
    x = (W - WIDE) // 2 + i * step
    box.append({"tab%d" % i: button(tex["tab"], tex["tab_hover"], tex["tab_on"], title, at(x, TABS - 18, TAB, 18))})
    box.append({"tab%d_on" % i: image(tex["tab_on"], (TAB, 20), 3, offset=[x, TABS - 20], anchor_from="top_left", anchor_to="top_left",
                                      controls=[{"text": label(title)}])})
    y, page = TABS + RAIL + 5, []
    for n, section in enumerate(sections):
        page.append({"back%d" % n: image("textures/ha/shade", (WIDE, 12), 2, color=[.05, .03, .02], alpha=.55, **{k: v for k, v in at((W - WIDE) // 2, y, WIDE, 12).items() if k != "size"})})
        page.append({"head%d" % n: label(section[0], 3, (.906, .706, .388), offset=[(W - WIDE) // 2 + 2, y + 1], anchor_from="top_left", anchor_to="top_left")})
        y += 13
        for line in section[1:]:
            w = WIDE if len(line) == 1 else SMALL
            for c, name in enumerate(line):
                where = at((W - WIDE) // 2 + c * (SMALL + GAP), y, w, ROW)
                kind = options.ITEMS[name][0]
                if kind == "slide":
                    page.append({name: button(tex["strap", w, 0], tex["strap", w, 1], tex["strap", w, 1], name, where, [
                        {"fill": image(tex["fill", w], layer=2, clip_direction="left", clip_pixelperfect=False, clip_ratio=0.0)},
                        {"buckle": image(tex["buckle"], (10, ROW), 3, anchor_from="top_left", anchor_to="top_left")}])})
                else:
                    more = [{"dim": image("textures/ha/shade", layer=6, color=[.05, .03, .02], alpha=.5, visible=False)}] if kind == "rule" else []
                    page.append({name: button(tex[w, 0, 0], tex[w, 0, 1], tex[w, 1, 1], name, where, more)})
            y += ROW + 4
        y += 3
    box.append({"page%d" % i: {"type": "panel", "size": [W, H], "layer": 2, "visible": i == 0, "controls": page}})
box.append({"tipback": image("textures/ha/shade", (WIDE, 27), 2, color=[.05, .03, .02], alpha=.55, offset=[0, -(FOOT + 3)],
                             anchor_from="bottom_middle", anchor_to="bottom_middle")})
box.append({"tip": label("", 4, (.85, .77, .68), size=[WIDE - 10, 24], offset=[0, -(FOOT + 5)], anchor_from="bottom_middle", anchor_to="bottom_middle",
                         text_alignment="left", line_padding=1)})
box.append({"reset": button(tex[SMALL, 0, 0], tex[SMALL, 0, 1], tex[SMALL, 1, 1], "恢复默认", at((W - WIDE) // 2, H - 25, SMALL, ROW))})
box.append({"done": button(tex[SMALL, 1, 0], tex[SMALL, 1, 1], tex[SMALL, 0, 1], "完成", at((W - WIDE) // 2 + SMALL + GAP, H - 25, SMALL, ROW))})

# 拖动触屏按钮的那一页：底下整块接收点按，五个按钮只是画面，由脚本跟着手指挪
clear = {"type": "panel", "size": ["100%", "100%"]}
drag = [{"pad": {"type": "button", "size": ["100%", "100%"], "layer": 1, "focus_enabled": False, "is_handle_button_move_event": True, "button_mappings": [],
                 "default_control": "default", "hover_control": "hover", "pressed_control": "pressed", "controls": [{k: clear} for k in ("default", "hover", "pressed")]}},
        {"note": image(tex["note"], (232, 68), 4, offset=[0, 18], anchor_from="top_middle", anchor_to="top_middle", controls=[
            {"title": label("拖动按钮位置", 2, (.906, .706, .388), offset=[0, 8], anchor_from="top_middle", anchor_to="top_middle")},
            {"how": label("按住按钮拖到顺手的地方，松手就保存", 2, (.85, .77, .68), offset=[0, 22], anchor_from="top_middle", anchor_to="top_middle")},
            {"reset": button(tex[102, 0, 0], tex[102, 0, 1], tex[102, 1, 1], "恢复默认", at(12, 40, 102, ROW))},
            {"done": button(tex[102, 1, 0], tex[102, 1, 1], tex[102, 0, 1], "返回", at(118, 40, 102, ROW))}])}]
drag += [{name: {"type": "panel", "size": [SIDE, SIDE], "layer": 20, "anchor_from": "top_left", "anchor_to": "top_left", "controls": [
    {"back": image(tex[SIDE, 0, 0])}, {"lit": image(tex[SIDE, 1, 1], layer=2, visible=False)}] + small(options.ITEMS[name][2])}} for name in options.HOME]

SCREEN = {"type": "screen", "render_game_behind": True, "force_render_below": True, "render_only_when_topmost": False}
panel = {"namespace": "ha_panel", "main": dict(SCREEN, absorbs_input=True, always_accepts_input=False, is_showing_menu=True, should_steal_mouse=False, button_mappings=[
    {"from_button_id": "button.menu_cancel", "to_button_id": "#ha_panel_close", "mapping_type": "global"}],     # 物品栏键不用来关：改快捷键时会按到它
    controls=[{"root": {"type": "panel", "size": ["100%", "100%"], "controls": [
        {"box": {"type": "panel", "size": [W, H], "controls": box}}, {"layout": {"type": "panel", "size": ["100%", "100%"], "visible": False, "controls": drag}}]}}])}

# 触屏按钮：位置由脚本按 options.HOME 或玩家拖动的结果摆
pad = []
for name in options.HOME:
    b = button(tex[SIDE, 0, 0], tex[SIDE, 0, 0], tex[SIDE, 1, 1], "", at(0, 0, SIDE, SIDE, alpha=.85))
    b["controls"][3:] = small(options.ITEMS[name][2]) + ([{"on": image(tex[SIDE, 1, 1], layer=2, visible=False)}] if name == "look" else [])
    pad.append({name: b})
hud = {"namespace": "ha_hud", "main": dict(SCREEN, absorbs_input=False, always_accepts_input=True, is_showing_menu=False, should_steal_mouse=False, controls=[
    {"root": {"type": "panel", "size": ["100%", "100%"], "controls": [
        {"bar": {"type": "panel", "size": [182, 5], "offset": [0, -26], "anchor_from": "bottom_middle", "anchor_to": "bottom_middle", "layer": 20, "controls": [
            {"back": image("textures/ui/horse_jump_empty", layer=1)},
            {"fill": image("textures/ui/horse_jump_full", layer=2, clip_direction="left", clip_pixelperfect=False, clip_ratio=0.0)}]}},
        {"aim": image("textures/ui/cross_hair", (16, 16), 2)},
        {"pad": {"type": "panel", "size": ["100%", "100%"], "layer": 10, "controls": pad}}]}}])}
ui = RP / "ui"
ui.mkdir(exist_ok=True)
for name, data in (("ha_hud", hud), ("ha_panel", panel), ("_ui_defs", {"ui_defs": ["ui/ha_hud.json", "ui/ha_panel.json"]})):
    (ui / (name + ".json")).write_text(json.dumps(data, ensure_ascii=False, indent=1), "utf-8", newline="\n")

# ---- 碎屑粒子：从方块贴图上随机抠一小块，和原版踩碎方块一样 ----
CHIPS = {"dirt": "dirt", "sand": "sand", "gravel": "gravel", "stone": "stone", "snow": "snow", "wood": "planks_oak", "soul": "soul_sand", "nether": "netherrack",
         "leaf": "leaves_oak_opaque"}
parts = RP / "particles"
parts.mkdir(exist_ok=True)
for name, block in CHIPS.items():
    leaf = name == "leaf"
    data = {"format_version": "1.10.0", "particle_effect": {
        "description": {"identifier": "ha:" + name, "basic_render_parameters": {"material": "particles_alpha", "texture": "textures/blocks/" + block}},
        "components": {
            "minecraft:emitter_initialization": {"creation_expression": "v.vx=0;v.vy=0;v.vz=0;v.cr=1;v.cg=1;v.cb=1;"},
            "minecraft:emitter_rate_manual": {"max_particles": 4},
            "minecraft:emitter_lifetime_once": {"active_time": 1.5},
            "minecraft:emitter_shape_point": {"direction": ["v.vx+math.random(-0.6,0.6)", "v.vy+math.random(-0.2,0.6)", "v.vz+math.random(-0.6,0.6)"]},
            "minecraft:particle_initialization": {"per_update_expression": "v.keep=1;"},
            "minecraft:particle_initial_speed": 1.0 if leaf else "math.sqrt(v.vx*v.vx+v.vy*v.vy+v.vz*v.vz)",
            "minecraft:particle_lifetime_expression": {"max_lifetime": "math.random(0.4,1.1)" if leaf else "math.random(0.3,0.9)"},
            "minecraft:particle_motion_dynamic": {"linear_acceleration": [0, -6 if leaf else -16, 0], "linear_drag_coefficient": 1.2 if leaf else .6},
            "minecraft:particle_motion_collision": {"collision_radius": .05, "collision_drag": 6, "coefficient_of_restitution": 0},
            "minecraft:particle_appearance_billboard": {
                "size": ["0.05+v.particle_random_1*0.05", "0.05+v.particle_random_1*0.05"], "facing_camera_mode": "rotate_xyz",
                "uv": {"texture_width": 16, "texture_height": 16, "uv": ["math.floor(v.particle_random_2*13)", "math.floor(v.particle_random_3*13)"], "uv_size": [4, 4]}},
            "minecraft:particle_appearance_tinting": {"color": ["v.cr*0.8", "v.cg*0.8", "v.cb*0.8", 1]},
            "minecraft:particle_appearance_lighting": {}}}}
    (parts / ("ha_%s.json" % name)).write_text(json.dumps(data, indent=1), "utf-8", newline="\n")
print("ok", len(list(OUT.iterdir())), "textures")
