"""监测井批次封堵联：把多口井的封堵办理与井内在途地下水样本的处置绑在一张凭据上。

一次批量请求 = 一张批次封堵联（seal_batch）+ 每口井各一张封堵凭据（seal_credential）。
凭据记录该井的在途样本清单与处置结论，重投同一个批次请求不会给同一口井签发第二张凭据。
封堵生效后，井档案不再接收新的采样任务，但已签收/已确认送检的样本仍保留原井号与轮次。
"""
from __future__ import annotations

from typing import Any

from app.store import store

BATCH_MODULE = "seal_batch"
CREDENTIAL_MODULE = "seal_credential"

# 封堵生效后不允许再发采样任务的井状态。
SEALED_WELL_STATUSES = {"已封堵"}

# 井内在途样本：已安排采样、尚未签收的样本，需要随封堵联处置。
# 「已采样」即外业已取管、实验室尚未接收；封堵联会给每管一个待核对结论。
PENDING_SAMPLE_STATUSES = {"已采样"}
IMMEDIATE_HOLD_STATUSES = {"已采样"}


def _next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0)) for row in rows), default=0) + 1


def _active_credential(well_id: Any) -> dict[str, Any] | None:
    return next(
        (
            row
            for row in store.rows(CREDENTIAL_MODULE)
            if row.get("监测井id") == well_id and row.get("凭据状态") == "生效"
        ),
        None,
    )


def well_has_active_seal(well_id: Any) -> bool:
    return _active_credential(well_id) is not None


def well_is_sealed(well: dict[str, Any] | None) -> bool:
    return bool(well) and well.get("status") in SEALED_WELL_STATUSES


def in_transit_samples(well: dict[str, Any]) -> list[dict[str, Any]]:
    """井内尚未签收、仍压在手上需要随封堵处置的样本。"""
    well_label = well.get("井位编号")
    return [
        row
        for row in store.rows("groundwater_test")
        if (
            row.get("监测井id") == well.get("id")
            or (well_label and str(row.get("关联监测井")) == str(well_label))
        )
        and row.get("status") in IMMEDIATE_HOLD_STATUSES
    ]


def resolve_in_transit(well: dict[str, Any]) -> list[dict[str, Any]]:
    """封堵联落库时给每口井的在途样本一个明确处置结论。

    - 有在途样本：进入「待实验室核对」，实验室凭原凭据决定可以送检还是交回；
    - 无在途样本：直接「可以封堵」，井可独立完成封堵。
    """
    samples = in_transit_samples(well)
    if not samples:
        return []
    return [
        {
            "样本": row.get("检测项目"),
            "关联监测井": row.get("关联监测井"),
            "轮次": row.get("轮次") or "第1轮",
            "状态": "待核对",
            "处置": "待实验室核对原凭据",
            "样品编号": row.get("样品编号") or "",
            "采样人": row.get("采样人") or "",
            "采样日期": row.get("采样日期") or "",
        }
        for row in samples
    ]


def _well_id(well: dict[str, Any]) -> Any:
    return well.get("id")


def _find_well(value: str | int | None) -> dict[str, Any] | None:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    for row in store.rows("monitor_well"):
        if text in {str(row.get("id")), str(row.get("井位编号"))}:
            return row
    return None


def _register_attached_samples(
    wells: list[dict[str, Any]], samples: list[dict[str, Any]] | None
) -> bool:
    """把随封堵申请一起回传的取样信息登记为对应井的在途样本（同一事务内）。

    按 well_ref 匹配井；同一井同一管（样品编号）已存在则不重复登记。返回是否新增了样本。
    """
    if not samples:
        return False
    added = False
    for item in samples:
        ref = item.get("well_ref") or item.get("well")
        entry, _ = issue_sample(
            well_ref=ref,
            item=item.get("item") or item.get("检测项目") or "地下水常规监测",
            sampler=item.get("sampler"),
            sampled_at=item.get("sampled_at"),
            sample_no=item.get("sample_no"),
            remark=item.get("remark"),
        )
        if entry is not None and entry.get("status") == "已采样":
            added = True
    return added


def seal_wells(
    well_refs: list[str | int],
    *,
    request_key: str | None = None,
    operator: str | None = None,
    reason: str | None = None,
    batch_date: str | None = None,
    samples: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """批量封堵：一张批次封堵联 + 每口井一张封堵凭据，整组在同一事务内落盘。

    samples 是外业随封堵申请同时回传的取样信息（例如某口井超时重试后补报的采样结果），
    会在同一事务里先登记为该井的在途样本，再据此生成凭据，避免"申请到了、样本还没到"。
    返回 (批次封堵联, 提示语)。提示语在部分井被拒时说明原因，但整组仍按可办理的井落库。
    """
    if not well_refs:
        return None, "未选择要封堵的监测井"

    with store.transaction():
        # 在事务快照里重新取井，避免改到事务外的旧副本。
        wells = [found for found in (_find_well(ref) for ref in well_refs) if found is not None]
        missing = [ref for ref in well_refs if _find_well(ref) is None]
        if missing:
            return None, f"监测井不存在：{'、'.join(str(ref) for ref in missing)}"

        batches = store.rows(BATCH_MODULE)
        credentials = store.rows(CREDENTIAL_MODULE)
        key = (request_key or "").strip()

        # 原批次请求重提：命中既有封堵联，不再给同口井签发第二张凭据。
        if key:
            replay = next(
                (row for row in batches if row.get("请求编号") == key), None
            )
            if replay is not None:
                issued = [
                    row
                    for row in credentials
                    if row.get("批次封堵联id") == replay.get("id")
                    and row.get("凭据状态") == "生效"
                ]
                replay = dict(replay)
                replay["凭据"] = issued
                replay["重提"] = True
                _register_attached_samples(wells, samples)
                return replay, "该批次请求已办理，沿用原凭据，不再重复签发"

        _register_attached_samples(wells, samples)
        well_rows = store.rows("monitor_well")
        batch_id = _next_id(batches)
        batch = {
            "id": batch_id,
            "批次编号": f"SEAL-B-{batch_id:03d}",
            "请求编号": key or f"REQ-{batch_id:03d}",
            "办理人": operator or "吴刚",
            "办理日期": batch_date or "",
            "封堵原因": reason or "监测井退役封存",
            "井位": [],
            "凭据状态": "生效",
            "状态": "已办理",
        }
        skipped: list[str] = []
        credentials_for_batch: list[dict[str, Any]] = []
        next_credential_id = _next_id(credentials)

        for well in wells:
            well_pk = _well_id(well)
            well_label = well.get("井位编号") or str(well_pk)
            if well_label in batch["井位"]:
                continue
            if _active_credential(well_pk) is not None:
                skipped.append(f"{well_label}已有生效封堵")
                continue
            if well.get("status") in SEALED_WELL_STATUSES:
                skipped.append(f"{well_label}已封堵")
                continue

            samples = resolve_in_transit(well)
            credential = {
                "id": next_credential_id,
                "凭据编号": f"SEAL-C-{next_credential_id:03d}",
                "批次封堵联id": batch_id,
                "批次编号": batch["批次编号"],
                "请求编号": batch["请求编号"],
                "监测井id": well_pk,
                "井位编号": well_label,
                "关联地块": well.get("关联地块"),
                "在途样本": samples,
                "处置结论": "待实验室核对原凭据" if samples else "可以封堵",
                "实验室处置": "待核对" if samples else "无在途样本",
                "凭据状态": "生效",
                "封堵生效": True,
                "办理人": batch["办理人"],
                "办理日期": batch["办理日期"],
            }
            next_credential_id += 1
            credentials.append(credential)
            credentials_for_batch.append(credential)
            batch["井位"].append(well_label)

            well["status"] = "已封堵"
            well["pending"] = False
            well["封堵凭据"] = credential["凭据编号"]
            well["封堵日期"] = batch["办理日期"]

        if not credentials_for_batch:
            return None, "；".join(skipped) or "没有可封堵的监测井"

        batch["凭据"] = credentials_for_batch
        batches.append(batch)
        message = f"批次封堵联已签发 {len(credentials_for_batch)} 张封堵凭据"
        if skipped:
            message += f"；{'；'.join(skipped)}"
        return batch, message


def find_batch(batch_id_or_no: str | int) -> dict[str, Any] | None:
    text = str(batch_id_or_no).strip()
    for row in store.rows(BATCH_MODULE):
        if text in {str(row.get("id")), str(row.get("批次编号")), str(row.get("请求编号"))}:
            row = dict(row)
            row["凭据"] = [
                cred for cred in store.rows(CREDENTIAL_MODULE)
                if cred.get("批次封堵联id") == row.get("id")
            ]
            return row
    return None


def credentials_for_well(well_ref: str | int) -> list[dict[str, Any]]:
    """按井位编号或井档案 id 查回该井的全部封堵凭据（含历史与生效）。"""
    well = _find_well(well_ref)
    well_pk = _well_id(well) if well else None
    return [
        row
        for row in store.rows(CREDENTIAL_MODULE)
        if (well_pk is not None and row.get("监测井id") == well_pk)
        or str(row.get("井位编号")) == str(well_ref)
    ]


def latest_credential_for_well(well_ref: str | int) -> dict[str, Any] | None:
    rows = credentials_for_well(well_ref)
    return rows[-1] if rows else None


def can_issue_sample(well_ref: str | int) -> tuple[bool, str]:
    """判断这口井此刻还能不能发新的采样任务（供地下水检测页面的安排采样使用）。"""
    if not str(well_ref).strip():
        return False, "缺少监测井，无法发采样任务"
    well = _find_well(well_ref)
    if well is None:
        return False, f"监测井不存在：{well_ref}"
    if well_is_sealed(well) or well_has_active_seal(_well_id(well)):
        return False, f"{well.get('井位编号')} 已封堵，不能再发新的采样任务"
    return True, ""


def issue_sample(
    *,
    well_ref: str | int,
    item: str,
    sampler: str | None = None,
    sampled_at: str | None = None,
    sample_no: str | None = None,
    remark: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """给井发采样任务。

    - 封堵生效后：拒绝全新任务；同一管重试回传沿用原记录（外业超时补录）。
    - 封堵生效前：同一管重试沿用原记录；井上仍有未送检的管时沿用该轮，不新开轮次。
    """
    if not str(well_ref).strip():
        return None, "缺少监测井，无法发采样任务"
    with store.transaction():
        # 在事务快照里重新取井，避免读到事务外的旧状态。
        well = _find_well(well_ref)
        if well is None:
            return None, f"监测井不存在：{well_ref}"
        rows = store.rows("groundwater_test")
        sealed = well_is_sealed(well) or well_has_active_seal(_well_id(well))
        prior_rounds = [
            row for row in rows if row.get("监测井id") == _well_id(well)
        ]        # 同一管的重复回传（例如外业重试）沿用原记录，不复制样本。
        if sample_no:
            existing = next(
                (row for row in prior_rounds if row.get("样品编号") == sample_no), None
            )
            if existing is not None:
                return existing, f"{sample_no} 已回传，沿用原采样记录"
        elif sealed:
            return None, f"{well.get('井位编号')} 已封堵，不能再发新的采样任务"
        else:
            pending = next(
                (row for row in prior_rounds if row.get("status") in PENDING_SAMPLE_STATUSES),
                None,
            )
            if pending is not None:
                return pending, (
                    f"{well.get('井位编号')} 已有未送检样本，沿用第{pending.get('轮次')}，不新开轮次"
                )

        # 只有全新任务才受封堵生效限制：已封堵的井不再接新一轮采样。
        if sealed:
            return None, f"{well.get('井位编号')} 已封堵，不能再发新的采样任务"

        round_no = max(
            (int(str(row.get("轮次", "第0轮")).removeprefix("第").removesuffix("轮") or 0)
             for row in prior_rounds),
            default=0,
        ) + 1
        entry = {
            "id": _next_id(rows),
            "status": "已采样",
            "pending": True,
            "abnormal": False,
            "关联监测井": well.get("井位编号"),
            "监测井id": _well_id(well),
            "检测项目": item,
            "检出值": "",
            "地下水标准": "",
            "判定结论": "待测",
            "轮次": f"第{round_no}轮",
            "送检凭据": "",
            "样品编号": sample_no or f"GW-{_well_id(well)}-{round_no}",
            "采样人": sampler or "郑海峰",
            "采样日期": sampled_at or "",
            "备注说明": remark or "外业采样回传",
        }
        rows.append(entry)
        return entry, f"已为 {well.get('井位编号')} 发第{round_no}轮采样任务"


def submit_sample(
    entry_id: int,
    *,
    laboratory: str | None = None,
    sample_no: str | None = None,
) -> tuple[dict[str, Any] | None, str]:
    """地下水检测页面办理送检：先核对该样本与原采样关联的批次封堵联，再给结论。

    - 井上没有生效封堵：按常规送检流程处理；
    - 有生效封堵、样本在凭据的在途清单里：以实验室核对为准，可以送检或交回；
    - 有生效封堵但样本不在清单里（例如封堵前已签收）：保留原井号轮次，照常送检。
    """
    with store.transaction():
        sample = store.find("groundwater_test", entry_id)
        if sample is None:
            return None, f"地下水样本 {entry_id} 不存在"
        if sample.get("status") != "已采样":
            return None, f"{sample.get('样品编号') or entry_id} 当前状态不是已采样，不能办理送检"

        well_pk = sample.get("监测井id")
        credential = _active_credential(well_pk) if well_pk is not None else None
        if credential is None:
            credential = latest_credential_for_well(sample.get("关联监测井") or "")

        if credential is None:
            sample["status"] = "已检测"
            sample["送检凭据"] = "常规送检"
            return sample, "未关联批次封堵联，按常规送检接收入库"

        listed = next(
            (
                item
                for item in credential.get("在途样本", [])
                if str(item.get("样本")) == str(sample.get("检测项目"))
                or (
                    sample.get("样品编号")
                    and str(item.get("样品编号")) == str(sample.get("样品编号"))
                )
            ),
            None,
        )
        sample["批次封堵联"] = credential.get("批次编号")
        sample["封堵凭据"] = credential.get("凭据编号")
        if listed is None:
            sample["status"] = "已检测"
            sample["送检凭据"] = credential.get("凭据编号")
            return sample, (
                f"样本已在封堵前签收，保留原井号 {sample.get('关联监测井')}"
                f" / {sample.get('轮次')}，按凭据 {credential.get('凭据编号')} 送检"
            )

        if sample_no:
            sample["样品编号"] = sample_no

        listed["状态"] = "已核对"
        listed["处置"] = "可以送检"
        listed["实验室"] = laboratory or "省环境监测中心站"
        credential["实验室处置"] = "可以送检"
        credential["处置结论"] = "可以送检"
        sample["status"] = "已检测"
        sample["送检凭据"] = credential.get("凭据编号")
        sample["接收实验室"] = laboratory or "省环境监测中心站"
        return sample, (
            f"查回外业原凭据 {credential.get('凭据编号')}（批次 {credential.get('批次编号')}），"
            f"实验室可以接收 {sample.get('关联监测井')} / {sample.get('轮次')} 的管送检"
        )


def return_sample(entry_id: int, *, remark: str | None = None) -> tuple[dict[str, Any] | None, str]:
    """实验室判定样本必须交回外业：凭据保留，样本退回原井轮次，不再继续送检。"""
    with store.transaction():
        sample = store.find("groundwater_test", entry_id)
        if sample is None:
            return None, f"地下水样本 {entry_id} 不存在"
        credential = _active_credential(sample.get("监测井id")) if sample.get("监测井id") is not None else None
        if credential is None:
            return None, "该样本没有关联生效封堵凭据，不适用交回处置"
        for listed in credential.get("在途样本", []):
            if str(listed.get("样本")) == str(sample.get("检测项目")) or (
                sample.get("样品编号") and str(listed.get("样品编号")) == str(sample.get("样品编号"))
            ):
                listed["状态"] = "已核对"
                listed["处置"] = "需要交回"
        credential["实验室处置"] = "需要交回"
        credential["处置结论"] = "需要交回"
        sample["status"] = "已采样"
        sample["送检凭据"] = ""
        sample["备注说明"] = remark or sample.get("备注说明") or "实验室核对后要求交回外业"
        return sample, f"凭据 {credential.get('凭据编号')} 判定需要交回，样本保留原井号与轮次"


def batch_snapshot() -> dict[str, Any]:
    batches = store.rows(BATCH_MODULE)
    credentials = store.rows(CREDENTIAL_MODULE)
    return {
        "module": BATCH_MODULE,
        "entity": "批次封堵联",
        "artifact": "监测井批次封堵凭据",
        "count": len(batches),
        "credentials": len(credentials),
        "pending_lab": sum(
            1 for row in credentials if row.get("实验室处置") == "待核对"
        ),
        "sealed_wells": sum(1 for row in credentials if row.get("凭据状态") == "生效"),
    }
