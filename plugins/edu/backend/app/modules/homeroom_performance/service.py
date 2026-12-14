from decimal import Decimal
from app.framework.db.session import get_session_context
from app.framework.datetime_local import local_now
from app.modules.homeroom_ledger.repository import item as ledger_item
from . import repository as repo
from .schemas import month_start
from .calculation import calculate,item_scores

class PerformanceService:
    async def options(self,user,action):
        async with get_session_context() as session:
            await repo.actor(session,user)
            return await repo.options(session,user,action)

    async def rules(self,user,org_id,action,category_code="full_time_first"):
        async with get_session_context() as session:
            await repo.actor(session,user)
            return await repo.read_rule(session,user,org_id,action,category_code)

    async def save_rules(self,user,body):
        async with get_session_context() as session, session.begin():
            await repo.actor(session,user)
            return await repo.save_rule(session,user,body)

    async def generate(self,user,body):
        async with get_session_context() as session, session.begin():
            await repo.actor(session,user)
            result=await repo.generate(session,user,body.org_id,month_start(body.month))
            return result

    async def listing(self,user,params):
        async with get_session_context() as session, session.begin():
            await repo.snapshot(session)
            await repo.actor(session,user)
            start=month_start(params.month)
            visible=await repo.visible_rows(session,user,"list",start,params.org_id)
            cohort,parts=await repo.cohort(session,start,{r.org_id for r in visible})
            scores=calculate(cohort,parts,await repo.grade_quotas(session,{r.org_id for r in cohort}))
            data=[repo.item(r,scores) for r in visible]
            # 先按完整组织、月份及类别计算排名，再筛选、分页。
            for key in ("class_id","category","grade"):
                value=getattr(params,key)
                if value is not None:data=[r for r in data if r[key]==str(value)]
            keyword=params.keyword.strip()
            if keyword:data=[r for r in data if keyword.casefold() in (r["class_name"]+r["teacher"]).casefold()]
            data.sort(key=lambda r:(r["org_id"],r["category"],r["rank"]))
            offset=(params.page-1)*params.page_size
            return {"items":data[offset:offset+params.page_size],"total":len(data),"page":params.page,"page_size":params.page_size,"calculated_at":local_now().isoformat()}

    async def detail(self,user,rid):
        async with get_session_context() as session:
            await repo.snapshot(session)
            await repo.actor(session,user)
            row=await repo.require_record(session,user,rid,"detail")
            # 单条详情以同一次账本读取构造本班项目与依据，确保二者一致。
            cohort,parts=await repo.cohort(session,row.month,{row.org_id})
            quotas=await repo.grade_quotas(session,{r.org_id for r in cohort})
            records=await repo.sources(session,row)
            own={}
            for r in records:own[(r.bucket,r.item_key)]=own.get((r.bucket,r.item_key),Decimal(0))+r.score
            parts[(row.org_id,row.class_id)]=own
            scores=calculate(cohort,parts,quotas)
            return {**repo.item(row,scores),"items":item_scores(own),"sources":[ledger_item(r) for r in records],"calculated_at":local_now().isoformat()}

    async def update(self,user,rid,body):
        async with get_session_context() as session, session.begin():
            await repo.actor(session,user)
            row=await repo.require_record(session,user,rid,"update",lock=True)
            await repo.update(session,row,user,body)
            return {"id":str(row.id),"version":row.version}

service=PerformanceService()
