"""教材档案入参及旧库存 API 的兼容载荷；旧库存动作固定返回 410。"""

from __future__ import annotations

from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

RequisitionAction = Literal["approve", "reject", "issue"]


class _Payload(BaseModel):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)


class MaterialSavePayload(_Payload):
    """教材 / 物品建档与编辑（写入 md_item + edu_res_textbook 同一事务）。"""

    id: UUID | None = None
    code: str = Field(..., min_length=1, max_length=64, description="物品编码（写入 md_item.item_no，唯一）")
    name: str = Field(..., min_length=1, max_length=128)
    category: str = Field(default="其他", max_length=128, description="分类名，对应 md_item_category")
    specification: str | None = Field(default=None, max_length=128)
    identifier: str | None = Field(default=None, max_length=32, description="ISBN / 物品条码")
    unit: str = Field(..., min_length=1, max_length=64, description="单位：字典 md_unit 的取值或中文名")
    location: str | None = Field(default=None, max_length=64, description="存放位置文本提示")
    status: Literal["enabled", "disabled"] = "enabled"
    # 教材扩展（非教材物品可留空）
    publisher: str | None = Field(default=None, max_length=128)
    edition: str | None = Field(default=None, max_length=64)
    pub_year: int | None = Field(default=None, ge=1900, le=2200)
    applicable_major_id: UUID | None = None
    applicable_course_id: UUID | None = None
    cohort: str | None = Field(default=None, max_length=16)
    remark: str | None = Field(default=None, max_length=500)


class MaterialTogglePayload(_Payload):
    id: UUID
    status: Literal["enabled", "disabled"]


class InboundCreatePayload(_Payload):
    """简化入库：教务只登记「物品 + 数量 + 来源」，仓库与单据类型由服务端补。"""

    material_id: UUID
    quantity: Decimal = Field(..., gt=0, max_digits=18, decimal_places=3)
    source: str = Field(..., min_length=1, max_length=128)
    remark: str | None = Field(default=None, max_length=500)


class RequisitionCreatePayload(_Payload):
    """教材领用申请：单条明细 + 可选的班级 / 课程 / 学期归属。"""

    material_id: UUID
    quantity: Decimal = Field(..., gt=0, max_digits=18, decimal_places=3)
    purpose: str = Field(..., min_length=1, max_length=1000)
    class_id: UUID | None = None
    course_id: UUID | None = None
    term_id: UUID | None = None
    student_count: int | None = Field(default=None, ge=0, le=100000)
    receiver_name: str | None = Field(default=None, max_length=64)


class RequisitionReviewPayload(_Payload):
    """审核 / 驳回 / 发放。`version_no` 不传时取当前版本（教务页面不做乐观锁交互）。"""

    id: UUID
    action: RequisitionAction
    opinion: str | None = Field(default=None, max_length=500)
    version_no: int | None = Field(default=None, ge=1)
