"""监测井管理领域服务：字段、状态和动作来自业务配置，数据处理骨架由基类复用。

单口封堵仍走「封堵登记」，但每口井只能有一项生效封堵；多口井批量封存走批次封堵联
（见 app/services/sealing.py），井档案状态与凭据在同一事务里落库。
"""
from __future__ import annotations

from app.services import sealing
from app.services.base import BaseModuleService


class MonitorWellService(BaseModuleService):
    MODULE = "monitor_well"
    ENTITY = "监测井档案"
    OPERATION_TERM = "建井登记"
    ACTION_HOLD = None
    LIST_FIELDS = ["井位编号", "关联地块", "井深", "成井日期", "洗井记录", "水位", "管理人", "备注说明"]
    REQUIRED_FIELDS = ["井位编号", "关联地块", "井深"]
    STATUS_ORDER = ["待建井", "已建井", "运行中", "已废弃", "已封堵"]
    ACTION_RULES = {"建井登记": "已建井", "投入运行": "运行中", "废弃登记": "已废弃", "封堵登记": "已封堵"}
    NEGATIVE_ACTIONS = []

    def _run_action(self, entry_id: int, action: str):
        from app.store import store

        if action != "封堵登记":
            return super()._run_action(entry_id, action)
        # 井档案状态与封堵凭据要一起核验：在同一事务里判定「是否已有生效封堵」。
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        if entry.get("status") == "已封堵" or sealing.well_has_active_seal(entry_id):
            return None, f"{entry.get('井位编号') or entry_id} 已有一项生效封堵，不重复签发"
        entry["status"] = "已封堵"
        entry["pending"] = False
        entry["abnormal"] = False
        return entry, f"{self.ENTITY}已封堵登记"