"""批次封堵联与在途样本办理接口：监测井批量封存、凭据查回、外业回传、实验室送检处置。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from app.schemas import ActionResult
from app.services import sealing

router = APIRouter(prefix="/api", tags=["监测井批次封堵"])


class AttachedSample(BaseModel):
    well_ref: str | int
    item: str = "地下水常规监测"
    sampler: str | None = None
    sampled_at: str | None = None
    sample_no: str | None = None
    remark: str | None = None


class SealBatchPayload(BaseModel):
    well_refs: list[str | int] = Field(default_factory=list)
    request_key: str | None = None
    operator: str | None = None
    reason: str | None = None
    batch_date: str | None = None
    samples: list[AttachedSample] = Field(default_factory=list)


class SamplePayload(BaseModel):
    well_ref: str | int
    item: str
    sampler: str | None = None
    sampled_at: str | None = None
    sample_no: str | None = None
    remark: str | None = None


class SubmitPayload(BaseModel):
    laboratory: str | None = None
    sample_no: str | None = None


class ReturnPayload(BaseModel):
    remark: str | None = None


@router.post("/monitor_well/seal-batch", response_model=ActionResult)
def create_seal_batch(payload: SealBatchPayload) -> ActionResult:
    """批选多口监测井启动封堵：签发一张批次封堵联，逐井签发封堵凭据。"""
    batch, message = sealing.seal_wells(
        payload.well_refs,
        request_key=payload.request_key,
        operator=payload.operator,
        reason=payload.reason,
        batch_date=payload.batch_date,
        samples=[item.model_dump() for item in payload.samples],
    )
    return ActionResult(ok=batch is not None, message=message, entry=batch)


@router.get("/monitor_well/seal-batches", response_model=dict)
def list_seal_batches() -> dict[str, Any]:
    batches = []
    for row in sealing.store.rows(sealing.BATCH_MODULE):
        row = dict(row)
        row["凭据"] = [
            cred
            for cred in sealing.store.rows(sealing.CREDENTIAL_MODULE)
            if cred.get("批次封堵联id") == row.get("id")
        ]
        batches.append(row)
    return {"items": batches, "total": len(batches), "snapshot": sealing.batch_snapshot()}


@router.get("/monitor_well/seal-batches/{batch_ref}", response_model=dict)
def get_seal_batch(batch_ref: str) -> dict[str, Any]:
    batch = sealing.find_batch(batch_ref)
    if batch is None:
        raise HTTPException(status_code=404, detail=f"批次封堵联 {batch_ref} 不存在")
    return batch


@router.get("/monitor_well/seal-credentials", response_model=dict)
def list_seal_credentials(well: str | None = Query(default=None)) -> dict[str, Any]:
    rows = (
        sealing.credentials_for_well(well)
        if well
        else sealing.store.rows(sealing.CREDENTIAL_MODULE)
    )
    return {"items": rows, "total": len(rows)}


@router.post("/groundwater_test/samples", response_model=ActionResult)
def issue_sample(payload: SamplePayload) -> ActionResult:
    """外业回传采样结果：封堵生效后的井不再接收新任务，重复回传沿用原记录。"""
    entry, message = sealing.issue_sample(
        well_ref=payload.well_ref,
        item=payload.item,
        sampler=payload.sampler,
        sampled_at=payload.sampled_at,
        sample_no=payload.sample_no,
        remark=payload.remark,
    )
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/groundwater_test/{entry_id}/submit", response_model=ActionResult)
def submit_sample(entry_id: int, payload: SubmitPayload) -> ActionResult:
    """实验室办理送检：核对与原采样关联的批次封堵联，给出可以送检或需要交回。"""
    entry, message = sealing.submit_sample(
        entry_id, laboratory=payload.laboratory, sample_no=payload.sample_no)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.post("/groundwater_test/{entry_id}/return", response_model=ActionResult)
def return_sample(entry_id: int, payload: ReturnPayload) -> ActionResult:
    """实验室判定交回：样本保留原井号与轮次，退回外业。"""
    entry, message = sealing.return_sample(entry_id, remark=payload.remark)
    return ActionResult(ok=entry is not None, message=message, entry=entry)
