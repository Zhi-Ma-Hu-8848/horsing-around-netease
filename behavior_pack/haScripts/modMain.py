# -*- coding: utf-8 -*-
# 真实的骑马：Horsing Around（GabePurc，LGPL-3.0-only）的网易版移植。
from mod.common.mod import Mod
import mod.client.extraClientApi as clientApi
import mod.server.extraServerApi as serverApi
from haScripts.common import const


@Mod.Binding(name=const.MOD, version=const.VERSION)
class HorsingAround(object):
    @Mod.InitServer()
    def init_server(self):
        serverApi.RegisterSystem(const.MOD, const.SERVER, const.SERVER_PATH)

    @Mod.InitClient()
    def init_client(self):
        clientApi.RegisterSystem(const.MOD, const.CLIENT, const.CLIENT_PATH)
