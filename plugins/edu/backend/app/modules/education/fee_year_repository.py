"""学年收费数据访问；范围由公开权限和当前租户限定。"""
from sqlalchemy import func
from sqlmodel import select
from app.auth.scope_filters import scoped_conditions
from app.modules.ar.models import ArBillLine,ArCharge
from .models import EduAcademicYear,EduClass,EduMajor,EduStudent
from .fee_treatment_models import EduFeeTreatmentGroup
from .fee_year_models import EduFeeYearTarget as Target,EduFeeYearVersion as Version,EduFeeYearScheme as Scheme,EduFeeYearProject as Project,EduFeeYearPrice as Price,EduFeeYearConcession as Concession
from .fee_management_models import EduFeePlan,EduFeeArrangement
from .fee_management_repository import repository as management

class YearFeeRepository:
    async def year(self,s,ident,org_id):
        return (await s.exec(select(EduAcademicYear).where(EduAcademicYear.id==ident,EduAcademicYear.org_id==org_id,EduAcademicYear.deleted_at.is_(None)))).first()

    async def schemes(self,s,user,org_id=None):
        q=select(Scheme,EduAcademicYear.academic_year_no).join(EduAcademicYear,EduAcademicYear.id==Scheme.academic_year_id).where(*scoped_conditions(Scheme,user,'education:fee:plan'))
        if org_id:q=q.where(Scheme.org_id==org_id)
        return list((await s.exec(q.order_by(EduAcademicYear.start_date.desc(),Scheme.created_at.desc()))).all())

    async def scheme(self,s,ident,user,lock=False):
        q=select(Scheme).where(Scheme.id==ident,*scoped_conditions(Scheme,user,'education:fee:plan'))
        return (await s.exec(q.with_for_update().execution_options(populate_existing=True) if lock else q)).first()

    async def projects(self,s,scheme_id):
        return list((await s.exec(select(Project).where(Project.scheme_id==scheme_id,Project.deleted_at.is_(None)).order_by(Project.is_supplement,Project.created_at,Project.id))).all())

    async def prices(self,s,ids):
        return list((await s.exec(select(Price).where(Price.project_id.in_(ids),Price.version_id.is_(None),Price.deleted_at.is_(None)).order_by(Price.created_at,Price.id))).all())

    async def concessions(self,s,ids):
        return list((await s.exec(select(Concession).where(Concession.project_id.in_(ids),Concession.version_id.is_(None),Concession.deleted_at.is_(None)).order_by(Concession.created_at,Concession.id))).all())

    async def versions(self,s,project_ids):
        return list((await s.exec(select(Version).where(Version.project_id.in_(project_ids),Version.deleted_at.is_(None))
            .order_by(Version.valid_from,Version.id))).all())

    async def version_prices(self,s,version_ids):
        # 已确认阶段拥有历史价，显式读取被草稿替换软删除的旧行；只读，不复活旧草稿。
        return list((await s.exec(select(Price).where(Price.version_id.in_(version_ids)).order_by(Price.id))).all())

    async def version_concessions(self,s,version_ids):
        return list((await s.exec(select(Concession).where(Concession.version_id.in_(version_ids)).order_by(Concession.id))).all())

    async def targets(self,s,project_ids):
        return list((await s.exec(select(Target).where(Target.project_id.in_(project_ids),Target.version_id.is_(None),Target.deleted_at.is_(None)).order_by(Target.created_at,Target.id))).all())

    async def version_targets(self,s,version_ids):
        return list((await s.exec(select(Target).where(Target.version_id.in_(version_ids)).order_by(Target.id))).all())

    async def validate_references(self,s,org_id,user,body):
        from app.core.exceptions import AppException
        for model,key in [(EduClass,'class_id'),(EduMajor,'major_id'),(EduStudent,'student_id'),(EduFeeTreatmentGroup,'treatment_group_id')]:
            ids={getattr(p,key,None) for p in [body,*body.prices,*body.concessions]}-{None}
            if key=="class_id":ids.update(body.class_ids)
            if key=="student_id":ids.update(body.student_ids)
            if not ids:continue
            found=(await s.exec(select(model.id).where(model.id.in_(ids),model.org_id==org_id,*scoped_conditions(model,user,'education:fee:plan')))).all()
            if set(found)!=ids:raise AppException('所选班级、专业、学生或待遇名单不存在或不在当前学校操作范围',403)

    async def plan(self,s,scheme_id):
        return (await s.exec(select(EduFeePlan).where(EduFeePlan.year_scheme_id==scheme_id,EduFeePlan.deleted_at.is_(None)).with_for_update())).first()

    async def pending_collections(self,s,line_ids):
        from .collection_models import EduFeeCollection as Batch,EduFeeCollectionLine as Line,EduFeeCollectionAllocation as Link
        return list((await s.exec(select(Line.student_id).join(Link,Link.line_id==Line.id).join(Batch,Batch.id==Line.collection_id).where(
            Link.bill_line_id.in_(line_ids),Batch.status_code=='submitted',Batch.deleted_at.is_(None)))).all())

    async def active_project_arrangements(self,s,plan_id,project_ids):
        return list((await s.exec(select(EduFeeArrangement).where(EduFeeArrangement.plan_id==plan_id,
            EduFeeArrangement.year_project_id.in_(project_ids),EduFeeArrangement.is_active.is_(True)).with_for_update())).all())

repository=YearFeeRepository()
