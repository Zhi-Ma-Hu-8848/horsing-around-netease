# -*- coding: utf-8 -*-
MOD = "HorsingAround"
VERSION = "1.1.3"
SERVER, CLIENT = "haServer", "haClient"
SERVER_PATH = "haScripts.server.server.HaServer"
CLIENT_PATH = "haScripts.client.client.HaClient"
# 客户端 → 服务端：操作、改规则、报到；服务端 → 客户端：骑行状态、规则
REIN, RULE, HELLO, RIDE = "haRein", "haRule", "haHello", "haRide"
MANAGED = ("minecraft:horse", "minecraft:donkey", "minecraft:mule", "minecraft:skeleton_horse", "minecraft:zombie_horse")
BAREBACK = ("minecraft:skeleton_horse",)        # 基岩版里骷髅马不上鞍也能骑
