"""教育插件向库存登记教师申领的前置审批分类，班主任优先。"""
from app.modules.inventory.warehouse.review_registry import (
    ApplicantReviewProvider, ApplicantReviewType, register_applicant_review_provider,
)
from .organization_rules import school_family_ids
from .requisition_review_repository import applicant_type

register_applicant_review_provider(ApplicantReviewProvider(
    plugin_key="edu",
    types=(ApplicantReviewType("edu_head_teacher", "学生科前置审批", reviewer_role_no="student_affairs"),
           ApplicantReviewType("edu_teacher", "教务科前置审批", reviewer_role_no="academic_office")),
    classify=applicant_type,
    reviewer_org_ids=school_family_ids,
))
