"""通用接口契约；模块字段由领域服务持有，不再为每个模块复制一份模型类。"""
from __future__ import annotations

from typing import Any, Generic, TypeVar

from pydantic import BaseModel, Field

T = TypeVar("T")


class PageResult(BaseModel, Generic[T]):
    items: list[T]
    total: int
    page: int = 1
    size: int = 20


class ActionResult(BaseModel):
    ok: bool
    message: str
    entry: dict[str, Any] | None = None


class EntryPayload(BaseModel):
    values: dict[str, Any] = Field(default_factory=dict)
    remark: str | None = None


class ActionPayload(BaseModel):
    action: str
    remark: str | None = None


class BatchReviewPayload(BaseModel):
    """批量复核：同一探方同一壁面层组的多条地层联合成一张层序复核单。"""
    trench_code: str
    wall_group: str
    layer_ids: list[int]
    survey_set: str
    reviewer: str
    review_date: str = ""


class DepthCorrectionPayload(BaseModel):
    """测深更正：补测读数另有来源，不覆盖原测深与人员。"""
    trench_code: str
    layer_id: int
    corrected_depth: str
    source: str
    surveyor: str
    corrector: str = ""
    verifier: str = ""
    affects_shared_line: bool = False
    shared_line: str = ""
    correction_date: str = ""


class VerifyCorrectionPayload(BaseModel):
    verifier: str
    verify_date: str = ""


class AcceptanceSignPayload(BaseModel):
    """完挖验收签署：scope=segment 签一个壁面层组，scope=whole 整张送签。"""
    trench_code: str
    scope: str
    signer: str
    wall_group: str = ""
    sign_date: str = ""
