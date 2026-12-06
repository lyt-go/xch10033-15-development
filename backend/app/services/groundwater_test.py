"""地下水检测领域服务：在通用动作之外，办理送检时核对批次封堵联与在途样本处置。

「采样完成」在封堵生效前按常规送检流程走；封堵生效后，已采样未送检的管必须
按实验室核对的原凭据结论处理：可以送检，或需要交回外业。
"""
from __future__ import annotations

from app.services import sealing
from app.services.base import BaseModuleService


class GroundwaterTestService(BaseModuleService):
    MODULE = "groundwater_test"
    ENTITY = "地下水数据"
    OPERATION_TERM = "安排采样"
    ACTION_HOLD = None
    LIST_FIELDS = ["关联监测井", "检测项目", "检出值", "地下水标准", "判定结论", "采样人", "采样日期", "备注说明"]
    REQUIRED_FIELDS = ["关联监测井", "检测项目", "检出值"]
    STATUS_ORDER = ["待采样", "已采样", "已检测", "达标", "超标"]
    ACTION_RULES = {"安排采样": "已采样", "采样完成": "已检测", "检测录入": "达标", "判定结论": "超标"}
    NEGATIVE_ACTIONS = []

    def _run_action(self, entry_id: int, action: str):
        if action in ("安排采样", "采样完成"):
            if action == "安排采样":
                return self._schedule_sample(entry_id)
            return self._submit_sample(entry_id)
        return super()._run_action(entry_id, action)

    def _schedule_sample(self, entry_id: int):
        """安排采样：向井发一条采样任务；封堵生效后的井不能再发新任务。"""
        row = self.get_entry(entry_id)
        if row is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        well_ref = row.get("监测井id") or row.get("关联监测井") or ""
        allowed, message = sealing.can_issue_sample(well_ref)
        if not allowed:
            return None, message
        row["status"] = "已采样"
        row["pending"] = True
        return row, f"已安排 {row.get('关联监测井')} 采样"

    def _submit_sample(self, entry_id: int):
        """办理送检：查回与原采样关联的批次封堵联，给出可以送检或需要交回。"""
        row = self.get_entry(entry_id)
        if row is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        entry, message = sealing.submit_sample(entry_id)
        return entry, message
