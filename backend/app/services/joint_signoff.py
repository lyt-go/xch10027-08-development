"""联合签认领域服务：两站对交界水域污染来源证据分段签认、共同确认与辖区移交。

业务规则：
- 两站按每段实际勘验和有效授权签认，签字人、签字时点、授权窗口逐段留痕可查；
- 越出当次有效授权的签字不能办结、不能交给评价报告使用；
- 共同确认请求超时后才允许提交移交申请；
- 辖区更正办理时给原签认留不可变快照，更正后仍能查到两站当时的责任范围和取样点；
- 凭据办结只产生一份签认结论，并交付给关联评价报告。
"""
from __future__ import annotations

import copy
import re
from datetime import date, timedelta
from typing import Any

from app.services.base import BaseModuleService
from app.store import store

SIGNABLE_SEGMENT = ("待签认", "移交待签")
TRANSFER_STATES = ("待移交", "移交待签")
DATE_PATTERN = re.compile(r"\d{4}-\d{2}-\d{2}")


def _today() -> str:
    return date.today().isoformat()


def _parse_date(text: Any) -> str | None:
    """从备注文本里截取第一个 YYYY-MM-DD 日期。"""
    if not text:
        return None
    match = DATE_PATTERN.search(str(text).replace("/", "-"))
    return match.group(0) if match else None


class JointSignoffService(BaseModuleService):
    MODULE = "joint_signoff"
    ENTITY = "签认凭据"
    OPERATION_TERM = "提交分段签认"
    LIST_FIELDS = ["凭据编号", "污染事件", "交界水域", "关联报告", "签认结论", "经办人", "备注说明"]
    REQUIRED_FIELDS = ["凭据编号", "污染事件", "交界水域"]
    STATUS_ORDER = ["待签认", "签认中", "共同确认中", "待移交", "已办结"]
    ACTION_RULES: dict[str, str] = {}
    NEGATIVE_ACTIONS: list[str] = []

    # ── 查询 ──────────────────────────────────────────────

    def list_entries(self, *, filters=None, keyword=None, status=None, page=1, size=20):
        items, total = super().list_entries(
            filters=filters, keyword=keyword, status=status, page=page, size=size)
        for item in items:
            verdict = self.verify_credential(item)
            item["_核验"] = verdict
            item["_待办"] = verdict["待办"]
            item["_actions"] = self._available_actions(item)
            area = item.get("关联排查", "")
            item["_link_pollution"] = len([
                r for r in store.rows("pollution_source")
                if area and area in r.get("排查区域", "")
            ])
            item["_link_report"] = 1 if item.get("关联报告") else 0
        return items, total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        entry = super().get_entry(entry_id)
        if entry is not None:
            entry["_核验"] = self.verify_credential(entry)
            entry["_actions"] = self._available_actions(entry)
        return entry

    def cross_module_snapshot(self) -> dict:
        rows = store.rows(self.MODULE)
        return {
            "credentials": len(rows),
            "finalized": len([r for r in rows if r.get("status") == "已办结"]),
            "pending_transfer": len([r for r in rows if r.get("status") == "待移交"]),
            "linked_reports": len([r for r in rows if r.get("关联报告")]),
        }

    # ── 登记 ──────────────────────────────────────────────

    def _create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super()._create_entry(values)
        if entry is not None:
            entry["关联排查"] = values.get("关联排查", "")
            entry["分段签认"] = copy.deepcopy(values.get("分段签认") or [])
            entry["共同确认请求时点"] = None
            entry["共同确认截止"] = values.get("共同确认截止")
            entry["改辖区申请"] = copy.deepcopy(values.get("改辖区申请"))
            entry["辖区更正"] = None
            entry["原签认快照"] = None
            entry["办结时点"] = None
        return entry, missing

    # ── 动作 ──────────────────────────────────────────────

    def run_action(self, entry_id: int, action: str, remark: str | None = None):
        entry, message = super().run_action(entry_id, action, remark=remark)
        name, _ = self._split_action(action)
        if entry is not None and name == "办结签认" and entry.get("status") == "已办结":
            # 办结后把唯一签认结论交付关联评价报告（独立事务写报告模块）。
            if self._deliver_to_report(entry):
                message += f"；签认结论已交付报告{entry.get('关联报告')}"
        if entry is not None:
            entry["_核验"] = self.verify_credential(entry)
            entry["_actions"] = self._available_actions(entry)
        return entry, message

    def _run_action(self, entry_id: int, action: str, remark: str | None = None):
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        name, param = self._split_action(action)
        if name == "提交分段签认":
            return self._sign_segment(entry, param, remark)
        if name == "请求共同确认":
            return self._request_joint_confirm(entry, remark)
        if name == "辖区更正":
            return self._apply_correction(entry)
        if name == "申请移交":
            return self._apply_transfer(entry, param, remark)
        if name == "办结签认":
            return self._finalize(entry)
        if name == "核验凭据":
            verdict = self.verify_credential(entry)
            todos = "、".join(verdict["待办"]) or "无"
            return entry, f"核验完成：{verdict['结论摘要']}。待办：{todos}"
        return None, f"动作「{action}」不属于{self.MODULE}可执行范围"

    @staticmethod
    def _split_action(action: str) -> tuple[str, str]:
        text = (action or "").strip()
        for sep in ("：", ":"):
            if sep in text:
                name, param = text.split(sep, 1)
                return name.strip(), param.strip()
        return text, ""

    @staticmethod
    def _find_segment(entry: dict, code: str) -> dict | None:
        for seg in entry.get("分段签认") or []:
            if seg.get("分段编号") == code:
                return seg
        return None

    def _other_station(self, entry: dict, station: str) -> str:
        stations: list[str] = []
        for seg in entry.get("分段签认") or []:
            for key in ("责任站", "移交至"):
                value = seg.get(key)
                if value and value not in stations:
                    stations.append(value)
        for candidate in stations:
            if candidate != station:
                return candidate
        return "乙站" if station != "乙站" else "甲站"

    def _station_signer(self, entry: dict, station: str, exclude: str | None = None) -> str:
        for seg in entry.get("分段签认") or []:
            if exclude and seg.get("分段编号") == exclude:
                continue
            if seg.get("责任站") == station and seg.get("签字人"):
                return seg["签字人"]
        return f"{station}签认人"

    def _sign_segment(self, entry: dict, code: str, remark: str | None):
        if entry.get("status") == "已办结":
            return None, f"{self.ENTITY}{entry.get('凭据编号')}已办结，不能再签认"
        if not code and remark and not _parse_date(remark):
            code = str(remark).strip()
        seg = self._find_segment(entry, code)
        if seg is None:
            return None, f"凭据{entry.get('凭据编号')}中没有分段「{code or '未指定'}」"
        if seg.get("状态") not in SIGNABLE_SEGMENT + ("已签认",):
            return None, f"分段{code}当前状态为{seg.get('状态')}，不能签认"
        signed_at = _parse_date(remark) or _today()
        if seg.get("签字时点"):
            seg.setdefault("签认历史", []).append({
                "签字人": seg.get("签字人"), "签字站": seg.get("签字站"),
                "签字时点": seg.get("签字时点"),
                "授权起": seg.get("授权起"), "授权止": seg.get("授权止"),
                "授权核验": seg.get("授权核验"),
            })
        auth_start, auth_end = seg.get("授权起"), seg.get("授权止")
        in_auth = bool(auth_start and auth_end) and auth_start <= signed_at <= auth_end
        seg["签字时点"] = signed_at
        seg["签字站"] = seg.get("责任站")
        seg["授权核验"] = "授权内" if in_auth else "越出授权"
        seg["状态"] = "已签认"
        if entry.get("status") == "待签认":
            entry["status"] = "签认中"
        entry["pending"] = True
        entry["abnormal"] = any(
            s.get("授权核验") == "越出授权" for s in entry.get("分段签认") or [])
        note = "授权内" if in_auth else "越出当次有效授权，不能用于报告"
        return entry, f"分段{code}已由{seg.get('责任站')}签认（签字人{seg.get('签字人')}，{note}）"

    def _request_joint_confirm(self, entry: dict, remark: str | None):
        if entry.get("status") not in ("待签认", "签认中"):
            return None, f"凭据当前状态为{entry.get('status')}，不能重复发起共同确认"
        deadline = _parse_date(remark) or (date.today() + timedelta(days=7)).isoformat()
        entry["共同确认请求时点"] = _today()
        entry["共同确认截止"] = deadline
        entry["status"] = "共同确认中"
        entry["pending"] = True
        return entry, f"已发起共同确认，对方应在{deadline}前确认"

    def _snapshot_original(self, entry: dict) -> None:
        """辖区更正前给原签认留痕，之后仍能查到两站当时的责任范围和取样点。"""
        if not entry.get("原签认快照"):
            entry["原签认快照"] = {
                "时点": _today(),
                "说明": "辖区更正前原签认的责任范围与取样点",
                "分段": copy.deepcopy(entry.get("分段签认") or []),
            }

    def _apply_correction(self, entry: dict):
        application = entry.get("改辖区申请") or {}
        if application.get("状态") != "待办理":
            return None, "没有待办理的改辖区申请"
        self._snapshot_original(entry)
        moved = []
        for code in application.get("移交分段") or []:
            seg = self._find_segment(entry, code)
            if seg is None:
                continue
            seg["移交至"] = self._other_station(entry, seg.get("责任站"))
            seg["状态"] = "待移交"
            moved.append(f"{code}→{seg['移交至']}")
        application["状态"] = "已办理"
        entry["辖区更正"] = {
            "时点": _today(),
            "申请编号": application.get("申请编号"),
            "移交分段": list(application.get("移交分段") or []),
            "说明": application.get("说明"),
        }
        entry["status"] = "待移交"
        entry["pending"] = True
        detail = "、".join(moved) or "无分段移交"
        return entry, f"辖区更正已办理（{detail}），原签认已留痕快照"

    def _apply_transfer(self, entry: dict, code: str, remark: str | None):
        if not code and remark and not _parse_date(remark):
            code = str(remark).strip()
        deadline = entry.get("共同确认截止")
        if not deadline:
            return None, "尚未发起共同确认，不能申请移交"
        if deadline >= _today():
            return None, f"共同确认请求尚未超时（截止{deadline}），暂不能申请移交"
        application = entry.get("改辖区申请") or {}
        if application.get("状态") == "待办理":
            if code not in (application.get("移交分段") or []):
                return None, f"分段{code}不在改辖区申请{application.get('申请编号')}的移交范围内"
            self._apply_correction(entry)
        seg = self._find_segment(entry, code)
        if seg is None:
            return None, f"凭据{entry.get('凭据编号')}中没有分段「{code or '未指定'}」"
        if seg.get("状态") != "待移交":
            return None, f"分段{code}当前状态为{seg.get('状态')}，不在待移交范围"
        target = seg.get("移交至") or self._other_station(entry, seg.get("责任站"))
        signer = self._station_signer(entry, target, exclude=seg.get("分段编号"))
        if seg.get("签字时点"):
            seg.setdefault("签认历史", []).append({
                "签字人": seg.get("签字人"), "签字站": seg.get("签字站"),
                "签字时点": seg.get("签字时点"),
                "授权起": seg.get("授权起"), "授权止": seg.get("授权止"),
                "授权核验": seg.get("授权核验"),
            })
        seg["责任站"] = target
        seg["签字人"] = signer
        seg["授权起"] = _today()
        seg["授权止"] = (date.today() + timedelta(days=30)).isoformat()
        seg["签字时点"] = None
        seg["签字站"] = None
        seg["授权核验"] = None
        seg["状态"] = "移交待签"
        entry["status"] = "待移交"
        entry["pending"] = True
        return entry, f"分段{code}已移交{target}，待{target}在当次有效授权内续签"

    def _finalize(self, entry: dict):
        if entry.get("status") == "已办结":
            return None, f"{self.ENTITY}{entry.get('凭据编号')}已办结，请勿重复办结"
        verdict = self.verify_credential(entry)
        if not verdict["当前可办结"]:
            todos = "、".join(verdict["待办"]) or "分段签认未完成"
            return None, f"暂不能办结：{todos}"
        entry["status"] = "已办结"
        entry["pending"] = False
        entry["abnormal"] = False
        entry["办结时点"] = _today()
        if not entry.get("签认结论"):
            entry["签认结论"] = self._build_conclusion(entry)
        return entry, f"{self.ENTITY}{entry.get('凭据编号')}已办结"

    def _build_conclusion(self, entry: dict) -> str:
        source = ""
        area = entry.get("关联排查", "")
        for row in store.rows("pollution_source"):
            if area and area in row.get("排查区域", ""):
                source = row.get("疑似来源", "")
                break
        codes = "、".join(seg.get("分段编号", "") for seg in entry.get("分段签认") or [])
        basis = f"{entry.get('交界水域', '')}{entry.get('污染事件', '')}"
        body = source or "确有依据的污染来源"
        return f"{basis}污染来源为{body}（分段{codes}经两站有效授权签认）"

    def _deliver_to_report(self, entry: dict) -> bool:
        report_no = (entry.get("关联报告") or "").strip()
        if not report_no:
            return False
        delivered = False
        with store.edit("assessment_report"):
            for row in store.rows("assessment_report"):
                if row.get("报告编号") == report_no or report_no in str(row.get("备注说明", "")):
                    row["主要结论"] = entry.get("签认结论")
                    row["联合签认凭据"] = entry.get("凭据编号")
                    delivered = True
        return delivered

    # ── 核验 ──────────────────────────────────────────────

    @staticmethod
    def verify_credential(row: dict) -> dict[str, Any]:
        """逐段核对签字与授权窗口，回答：能否办结、各段签认是否仍有效、后续由谁签。"""
        segments = row.get("分段签认") or []
        application = row.get("改辖区申请") or {}
        checks: list[dict[str, Any]] = []
        todos: list[str] = []
        ready = bool(segments)
        if not segments:
            todos.append("尚未登记签认分段")
        for seg in segments:
            code = seg.get("分段编号", "?")
            station = seg.get("责任站", "")
            check: dict[str, Any] = {
                "分段编号": code,
                "责任站": station,
                "状态": seg.get("状态"),
                "取样点": seg.get("取样点"),
                "签字人": seg.get("签字人"),
                "签字时点": seg.get("签字时点"),
                "授权窗口": f"{seg.get('授权起') or '?'}至{seg.get('授权止') or '?'}",
            }
            history = seg.get("签认历史") or []
            if history:
                last = history[-1]
                check["原签认"] = {
                    "签字人": last.get("签字人"),
                    "签字站": last.get("签字站"),
                    "签字时点": last.get("签字时点"),
                    "授权窗口": f"{last.get('授权起')}至{last.get('授权止')}",
                    "授权核验": last.get("授权核验"),
                }
            status = seg.get("状态")
            if status in TRANSFER_STATES:
                ready = False
                target = seg.get("移交至") or station
                check["结论"] = "待办理移交" if status == "待移交" else f"待{target}续签"
                check["后续签认方"] = target
                check["仍有效"] = False
                todos.append(f"{code}待提交移交申请" if status == "待移交" else f"{code}待{target}续签")
            elif status != "已签认":
                ready = False
                check["结论"] = "尚未签认"
                check["后续签认方"] = station
                check["仍有效"] = False
                todos.append(f"{code}待{station}签认")
            elif seg.get("签字站") != station:
                ready = False
                check["结论"] = "签字站与当前责任站不符，需重新签认"
                check["后续签认方"] = station
                check["仍有效"] = False
                todos.append(f"{code}需{station}重新签认")
            elif seg.get("授权核验") != "授权内":
                ready = False
                check["结论"] = "签字越出当次有效授权，不能用于报告"
                check["后续签认方"] = station
                check["仍有效"] = False
                todos.append(f"{code}签字越出有效授权，需{station}重新签认")
            else:
                check["结论"] = "签认有效"
                check["仍有效"] = True
            checks.append(check)
        if application.get("状态") == "待办理":
            ready = False
            todos.append(f"改辖区申请{application.get('申请编号')}待办理")
        correction_pending = application.get("状态") == "待办理"
        correction_applied = bool(row.get("辖区更正"))
        original_ok = (
            bool(segments)
            and not correction_pending
            and not correction_applied
            and all(
                seg.get("状态") == "已签认"
                and seg.get("授权核验") == "授权内"
                and seg.get("签字站") == seg.get("责任站")
                for seg in segments
            )
        )
        can_finalize = ready
        usable = (
            row.get("status") == "已办结"
            and bool(row.get("签认结论"))
            and can_finalize
        )
        valid_codes = [c["分段编号"] for c in checks if c.get("仍有效")]
        followups = [
            f"{c['分段编号']}{c['结论']}"
            for c in checks if not c.get("仍有效")
        ]
        parts = ["原签认可整体办结" if original_ok else "原签认不能整体办结"]
        if valid_codes:
            parts.append("、".join(valid_codes) + "签认仍有效")
        if followups:
            parts.append("、".join(followups))
        return {
            "凭据编号": row.get("凭据编号"),
            "凭据状态": row.get("status"),
            "可用于报告": usable,
            "当前可办结": can_finalize,
            "原签认可办结": original_ok,
            "分段核验": checks,
            "待办": todos,
            "可续办对象": row.get("凭据编号") if not usable else None,
            "结论摘要": "；".join(parts),
        }

    def _available_actions(self, entry: dict) -> list[str]:
        if entry.get("status") == "已办结":
            return ["核验凭据"]
        actions: list[str] = []
        for seg in entry.get("分段签认") or []:
            status = seg.get("状态")
            if status in SIGNABLE_SEGMENT:
                actions.append(f"提交分段签认：{seg.get('分段编号')}")
            elif status == "已签认" and seg.get("授权核验") == "越出授权":
                actions.append(f"提交分段签认：{seg.get('分段编号')}")
            elif status == "待移交":
                actions.append(f"申请移交：{seg.get('分段编号')}")
        application = entry.get("改辖区申请") or {}
        if application.get("状态") == "待办理":
            actions.append("辖区更正")
            for code in application.get("移交分段") or []:
                seg = self._find_segment(entry, code)
                if seg is not None and seg.get("状态") != "待移交":
                    actions.append(f"申请移交：{code}")
        if entry.get("status") in ("待签认", "签认中"):
            actions.append("请求共同确认")
        if entry.get("status") in ("签认中", "共同确认中", "待移交"):
            actions.append("办结签认")
        actions.append("核验凭据")
        seen: set[str] = set()
        unique: list[str] = []
        for item in actions:
            if item not in seen:
                seen.add(item)
                unique.append(item)
        return unique
