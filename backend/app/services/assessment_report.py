"""评价报告领域服务：整合多样性评估和污染数据，生成环境质量评价报告。

提交报告时若报告关联了联合签认凭据，先核验凭据是否办结可用；
凭据当前不能用的，从报告关联信息里指出可续办的共同签认对象和待办。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.cross_module import CrossModule
from app.services.joint_signoff import JointSignoffService
from app.store import store


def _find_credential(credential_no: str) -> dict[str, Any] | None:
    for row in store.rows("joint_signoff"):
        if row.get("凭据编号") == credential_no:
            return row
    return None


class AssessmentReportService(BaseModuleService):
    MODULE = "assessment_report"
    ENTITY = "报告档案"
    OPERATION_TERM = "提交报告"
    ACTION_HOLD = None
    LIST_FIELDS = ["报告标题", "监测周期", "评价海域", "环境等级", "主要结论", "编制人", "报告状态", "备注说明"]
    REQUIRED_FIELDS = ["报告标题", "监测周期", "评价海域"]
    STATUS_ORDER = ["编写中", "已提交", "已审定", "已发布"]
    ACTION_RULES = {"提交报告": "已提交", "审定通过": "已审定", "发布报告": "已发布"}
    NEGATIVE_ACTIONS = []

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(filters=filters, keyword=keyword, status=status, page=page, size=size)
        credentials = store.rows("joint_signoff")
        for item in items:
            area = item.get("评价海域", "")
            biodiversity = CrossModule.biodiversity_for_area(store, area)
            pollution = CrossModule.pollution_for_area(store, area)
            chain = CrossModule.chain_bio_to_assessment(store, area)
            item["_link_biodiversity"] = len(biodiversity)
            item["_link_pollution"] = len(pollution)
            item["_bio_health"] = chain.get("health", "未知")
            item["_avg_shannon"] = chain.get("avg_shannon", 0)
            linked = [
                c for c in credentials
                if self._credential_matches_report(c, item)
            ]
            item["_link_signoff"] = len(linked)
            if linked:
                item["_signoff_status"] = "、".join(
                    f"{c.get('凭据编号')}({c.get('status')})" for c in linked)
        return items, total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        if entry is not None:
            verdict = self._verify_for_report(entry)
            if verdict is not None:
                entry["_joint_signoff"] = verdict
        return entry

    @staticmethod
    def _credential_matches_report(credential: dict, report: dict) -> bool:
        report_no = (credential.get("关联报告") or "").strip()
        if not report_no:
            return False
        return (
            report.get("报告编号") == report_no
            or report_no in str(report.get("备注说明", ""))
            or report_no in str(report.get("报告标题", ""))
        )

    def _verify_for_report(self, report: dict) -> dict[str, Any] | None:
        """从报告关联信息里找到共同签认对象并核验，供详情页和提交闸门使用。"""
        credential_no = (report.get("联合签认凭据") or "").strip()
        credential = _find_credential(credential_no) if credential_no else None
        if credential is None:
            for row in store.rows("joint_signoff"):
                if self._credential_matches_report(row, report):
                    credential = row
                    break
        if credential is None:
            return None
        return JointSignoffService.verify_credential(credential)

    def _run_action(self, entry_id: int, action: str, remark: str | None = None):
        if action == "提交报告":
            entry = store.find(self.MODULE, entry_id)
            if entry is None:
                return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
            verdict = self._verify_for_report(entry)
            if verdict is not None:
                credential_no = verdict.get("凭据编号")
                if not verdict["可用于报告"]:
                    todos = "、".join(verdict["待办"]) or "凭据未办结"
                    return None, (
                        f"联合签认凭据{credential_no}当前不能用于报告（{verdict.get('凭据状态')}）："
                        f"{todos}；可续办对象：{verdict.get('可续办对象') or credential_no}"
                    )
                credential = _find_credential(credential_no)
                if credential and credential.get("签认结论"):
                    entry["主要结论"] = credential["签认结论"]
                updated, message = super()._run_action(entry_id, action, remark=remark)
                if updated is not None:
                    return updated, f"{self.ENTITY}已{action}，联合签认凭据{credential_no}核验通过"
                return updated, message
        return super()._run_action(entry_id, action, remark=remark)

    def _on_status_change(self, entry_id: int, action: str, target: str) -> None:
        if target == "已审定":
            entry = store.find(self.MODULE, entry_id)
            if entry:
                area = entry.get("评价海域", "")
                for r in store.rows("station_register"):
                    if area in r.get("所属海域", "") and r.get("status") == "运行中":
                        r["备注说明"] = f"已关联报告{entry_id}"
