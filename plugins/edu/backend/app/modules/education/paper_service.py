import hashlib
import random
from collections import defaultdict
from uuid import UUID

from app.auth.schemas import AuthenticatedUser
from app.core.exceptions import AppException
from app.framework.datetime_local import local_now
from app.framework.db.session import get_session_context
from .paper_models import EduPaperSecurityLog, EduPaperTask
from .paper_repository import paper_repository as repo
from .question_bank_service import QuestionBankService


class PaperService:
    @staticmethod
    def task_dict(row):
        return {
            "id": str(row.id), "code": row.task_no, "name": row.task_name,
            "config": row.config_json, "status": row.status_code,
            "papers": row.papers_json, "securityChecks": row.security_checks_json,
            "riskLevel": row.risk_level, "creatorId": str(row.creator_user_id),
            "creatorName": row.creator_name, "generationRound": row.generation_round,
            "createdAt": row.created_at.isoformat(), "generatedAt": row.generated_at.isoformat(),
            "sealedAt": row.sealed_at.isoformat() if row.sealed_at else "",
            "deliveredAt": row.delivered_at.isoformat() if row.delivered_at else "",
        }

    @staticmethod
    def log_dict(row, task_no=""):
        return {
            "id": str(row.id), "taskId": str(row.task_id), "taskCode": task_no,
            "paperVersion": row.paper_version or "", "action": row.action_code,
            "operatorId": str(row.operator_user_id), "operatorName": row.operator_name,
            "roleName": "", "operatedAt": row.created_at.isoformat(),
            "ip": row.ip_address or "", "result": row.result_code, "detail": row.detail,
        }

    async def generate(self, payload, user: AuthenticatedUser):
        async with get_session_context() as session, session.begin():
            course = await repo.course(session, payload.course_id, user)
            if not course: raise AppException("课程不存在或无权访问")
            rows = await repo.approved_questions(session, payload.course_id, payload.chapter_ids, user)
            pools = defaultdict(list)
            for row in rows: pools[row.question_type_code].append(row)
            errors = []
            for rule in payload.blueprint:
                required = rule.count * payload.paper_count
                if len(pools[rule.type]) < required:
                    errors.append(
                        f"{rule.type} 可用 {len(pools[rule.type])} 道，"
                        f"生成 {payload.paper_count} 份不重复试卷需要 {required} 道"
                    )
            if errors: raise AppException("；".join(errors))
            shuffled_pools = {}
            for question_type, candidates in pools.items():
                shuffled_pools[question_type] = list(candidates)
                random.shuffle(shuffled_pools[question_type])
            now = local_now()
            task_no = await repo.next_no(session, course.org_id, now.strftime("%Y%m%d"))
            papers = []
            for paper_index in range(payload.paper_count):
                selected = []
                for section_index, rule in enumerate(payload.blueprint):
                    start = paper_index * rule.count
                    chosen = shuffled_pools[rule.type][start:start + rule.count]
                    for row in chosen:
                        item = QuestionBankService.question_dict(row)
                        item["assignedScore"] = rule.score
                        item["order"] = len(selected) + 1
                        item["sectionOrder"] = section_index
                        selected.append(item)
                fingerprint = hashlib.sha256("|".join(item["id"] for item in selected).encode()).hexdigest()[:16]
                papers.append({
                    "id": f"{task_no}-{paper_index + 1}",
                    "version": chr(65 + paper_index), "code": f"{task_no}-{chr(65 + paper_index)}",
                    "title": payload.name, "questions": selected,
                    "totalScore": payload.total_score, "fingerprint": fingerprint,
                    "generatedAt": now.isoformat(),
                })
            config = payload.model_dump(mode="json")
            config.update({
                "course": course.course_name, "examType": config.pop("exam_type"),
                "targetMajor": config.pop("target_major"), "targetClasses": config.pop("target_classes"),
                "paperCount": config.pop("paper_count"), "totalScore": config.pop("total_score"),
                "difficultyRatio": config.pop("difficulty_ratio"), "excludeRecentCount": config.pop("exclude_recent_count"),
                "minAuthorCount": config.pop("min_author_count"), "similarityThreshold": config.pop("similarity_threshold"),
                "chapters": config.pop("chapter_ids"),
            })
            checks = [{"key": "pool", "name": "题库数量校验", "passed": True, "value": f"{len(rows)} 道", "detail": "所有题型数量满足蓝图"}]
            row = EduPaperTask(
                org_id=course.org_id, task_no=task_no, task_name=payload.name, course_id=payload.course_id,
                config_json=config, papers_json=papers, security_checks_json=checks,
                creator_user_id=user.user_id, creator_name=(user.display_name or "").strip() or "未命名用户",
                generated_at=now, created_by=user.user_id, updated_by=user.user_id,
            )
            session.add(row); await session.flush(); await session.refresh(row)
            await self._add_log(session, row, "generate", user, "智能组卷生成完成")
            return self.task_dict(row)

    async def list_tasks(self, keyword, status, user):
        async with get_session_context() as session:
            return [self.task_dict(row) for row in await repo.list_tasks(session, user, keyword, status)]

    async def change_status(self, task_id, payload, user):
        async with get_session_context() as session, session.begin():
            row = await repo.task(session, UUID(task_id), user, True)
            if not row: raise AppException("组卷任务不存在")
            allowed = {"pending_confirm": {"sealed", "voided"}, "sealed": {"delivered", "voided"}}
            if payload.status not in allowed.get(row.status_code, set()): raise AppException("当前状态不允许此操作")
            row.status_code = payload.status
            now = local_now()
            if payload.status == "sealed": row.sealed_at = now
            if payload.status == "delivered": row.delivered_at = now
            row.updated_by = user.user_id; session.add(row)
            action_map = {"sealed": "seal", "delivered": "deliver", "voided": "void"}
            detail_map = {"sealed": "密封确认", "delivered": "交付试卷", "voided": "作废试卷任务"}
            await self._add_log(session, row, action_map[payload.status], user, detail_map[payload.status])
            return self.task_dict(row)

    async def record_log(self, task_id, payload, user, ip=None):
        async with get_session_context() as session, session.begin():
            row = await repo.task(session, UUID(task_id), user)
            if not row: raise AppException("组卷任务不存在")
            log = await self._add_log(session, row, payload.action, user, payload.detail or "密卷敏感操作", payload.paper_version, ip)
            return self.log_dict(log, row.task_no)

    async def list_logs(self, user):
        async with get_session_context() as session:
            tasks = {row.id: row.task_no for row in await repo.list_tasks(session, user)}
            return [self.log_dict(row, tasks.get(row.task_id, "")) for row in await repo.logs(session, user)]

    async def _add_log(self, session, task, action, user, detail, version=None, ip=None):
        log = EduPaperSecurityLog(org_id=task.org_id, task_id=task.id, action_code=action,
            paper_version=version, operator_user_id=user.user_id,
            operator_name=(user.display_name or "").strip() or "未命名用户", detail=detail, ip_address=ip)
        session.add(log); await session.flush(); await session.refresh(log); return log


paper_service = PaperService()
