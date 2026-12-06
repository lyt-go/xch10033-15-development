"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派；
批次封堵联等专用办理端点走独立路由，必须在通用资源路由之前注册。"""
from __future__ import annotations

from app.routers import resource, sealing

ROUTERS = [sealing, resource]
