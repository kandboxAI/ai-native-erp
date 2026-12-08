"""学年收费编排：草稿→覆盖核对→确认个人安排→按明确期间出账。"""
import json
from hashlib import sha256
from datetime import date,timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import UUID
from app.core.exceptions import AppException
from app.auth.scope_filters import resolve_write_org_id
from app.framework.db.models import utc_now
from app.framework.db.session import get_session_context
from app.modules.ar.models import ArFeeStandard
from app.modules.ar.service import service as ar
from .fee_management_service import service as management,require,dump
from .fee_management_repository import repository as mr
from .fee_management_models import EduFeePlan,EduFeeArrangement
from .fee_management_schemas import IssuePeriod
from .fee_management_rules import money,plan_waiver,waiver_matches,periods,add_months
from .fee_service import service as fees
from .fee_year_models import EduFeeYearTarget as Target,EduFeeYearVersion as Version,EduFeeYearScheme as Scheme,EduFeeYearProject as Project,EduFeeYearPrice as Price,EduFeeYearConcession as Concession
from .fee_year_repository import repository as repo
from .fee_year_rules import choose_price,targeted,pricing_grade,segments

class YearFeeService:
    async def _scheme(self,s,ident,user,write=False):
        scheme=await repo.scheme(s,ident,user,lock=write)
        if scheme is None:raise AppException('学年收费安排不存在',404)
        require(user,'education:fee:plan',scheme.org_id)
        if write:require(user,'ar_fee_standard:manage',scheme.org_id)
        year=await repo.year(s,scheme.academic_year_id,scheme.org_id)
        if year is None:raise AppException('所属学年已不存在，请先核对学年与学期',409)
        return scheme,year

    def _revision(self,scheme,expected):
        if scheme.revision!=expected:raise AppException('收费安排已被其他操作修改，请刷新后重新核对',409)

    async def options(self,user,org_id=None,keyword='',selected_ids=None):
        async with get_session_context() as s:
            result=await mr.options(s,user,'education:fee:plan',org_id,keyword,include_standards=False)
            result.pop('standards',None);result.pop('fee_items',None)
            if selected_ids:
                selected=await mr.plan_students(s,selected_ids,user)
                if set(selected_ids)!={student.id for student,_ in selected} or any(student.org_id!=org_id for student,_ in selected):raise AppException('部分指定学生不可用或不在本校操作范围',403)
                existing={row['value'] for row in result['students']}
                result['students'].extend(dict(value=str(student.id),label=f"{student.student_no} {name or ''}") for student,name in selected if str(student.id) not in existing)
            terms=await mr.terms(s,org_id) if org_id in {UUID(o['value']) for o in result['orgs']} else []
            result['terms']=[dict(value=str(t.id),label=t.term_name,academic_year_id=str(t.academic_year_id),term_no=t.term_no,start_date=t.start_date,end_date=t.end_date) for t in terms]
            return result

    async def price_template(self,ident,scope,user):
        from .fee_year_template import price_template
        async with get_session_context() as s:
            scheme,_=await self._scheme(s,ident,user,write=True)
            options=await mr.options(s,user,'education:fee:plan',scheme.org_id,include_standards=False)
            return price_template(scope,options)

    async def list(self,user,org_id=None):
        async with get_session_context() as s:
            return dict(items=[dict(**dump(row),academic_year_no=name) for row,name in await repo.schemes(s,user,org_id)])

    async def detail(self,ident,user):
        async with get_session_context() as s:
            scheme,year=await self._scheme(s,ident,user)
            projects=await repo.projects(s,scheme.id)
            prices=await repo.prices(s,[p.id for p in projects]); concessions=await repo.concessions(s,[p.id for p in projects])
            plan=await repo.plan(s,scheme.id)
            targets=await repo.targets(s,[p.id for p in projects])
            stages=await repo.versions(s,[p.id for p in projects])
            stage_prices=await repo.version_prices(s,[v.id for v in stages])
            return dict(scheme=dump(scheme),academic_year=dump(year),plan_id=str(plan.id) if plan else None,
                confirmed_stages=[dict(**dump(v),prices=[dump(r) for r in stage_prices if r.version_id==v.id]) for v in stages],
                projects=[dict(**dump(p),**self._target_values(p,targets),prices=[dump(r) for r in prices if r.project_id==p.id],concessions=[dump(r) for r in concessions if r.project_id==p.id]) for p in projects])

    def _target_values(self,project,targets):
        rows=[r for r in targets if r.project_id==project.id]
        return dict(grade_levels=[r.grade_level for r in rows if r.grade_level is not None],
            class_ids=[str(r.class_id) for r in rows if r.class_id] or ([str(project.class_id)] if project.class_id else []),
            student_ids=[str(r.student_id) for r in rows if r.student_id] or ([str(project.student_id)] if project.student_id else []))

    async def create(self,body,user):
        async with get_session_context() as s,s.begin():
            org_id=resolve_write_org_id(user,body.org_id,'education:fee:plan')
            require(user,'ar_fee_standard:manage',org_id)
            year=await repo.year(s,body.academic_year_id,org_id)
            if year is None:raise AppException('请选择本校已维护的学年',403)
            if any(row.academic_year_id==year.id for row,_ in await repo.schemes(s,user,org_id)):
                raise AppException('本学年已有收费安排，请直接打开维护',409)
            scheme=await mr.add(s,Scheme(org_id=org_id,academic_year_id=year.id,scheme_name=body.scheme_name.strip(),created_by=user.user_id,updated_by=user.user_id))
            if body.copy_from_id:
                previous,_=await self._scheme(s,body.copy_from_id,user)
                if previous.org_id!=org_id:raise AppException('只能复制本校的收费安排',409)
                projects=[p for p in await repo.projects(s,previous.id) if not p.is_supplement and p.is_active]
                prices=await repo.prices(s,[p.id for p in projects]); concessions=await repo.concessions(s,[p.id for p in projects])
                targets=await repo.targets(s,[p.id for p in projects])
                for old in projects:
                    values=old.model_dump(exclude={'id','scheme_id','created_at','updated_at','created_by','updated_by','deleted_at','deleted_by','revision','confirmed_revision','confirmed_from'})
                    new=await mr.add(s,Project(**values,scheme_id=scheme.id,created_by=user.user_id,updated_by=user.user_id))
                    for model,rows in [(Price,prices),(Concession,concessions),(Target,targets)]:
                        for row in rows:
                            if row.project_id!=old.id:continue
                            values=row.model_dump(exclude={'id','version_id','project_id','created_at','updated_at','created_by','updated_by','deleted_at','deleted_by'})
                            await mr.add(s,model(**values,project_id=new.id,created_by=user.user_id,updated_by=user.user_id))
            return dump(scheme)

    async def save_project(self,ident,body,user,project_id=None):
        async with get_session_context() as s,s.begin():
            scheme,year=await self._scheme(s,ident,user,write=True)
            self._revision(scheme,body.expected_revision)
            await repo.validate_references(s,scheme.org_id,user,body)
            projects=await repo.projects(s,scheme.id)
            if any(p.id!=project_id and p.project_name==body.project_name.strip() for p in projects):raise AppException('本学年已有同名项目，请在该项目中维护不同范围的价格',409)
            project=next((p for p in projects if p.id==project_id),None) if project_id else Project(org_id=scheme.org_id,scheme_id=scheme.id,created_by=user.user_id)
            if project is None:raise AppException('收费项目不属于当前学年',404)
            if project_id and (project.item_type_code!=body.item_type_code or project.project_name!=body.project_name.strip() or project.is_refundable!=body.is_refundable):project.fee_item_id=None
            for key,value in body.model_dump(exclude={'expected_revision','prices','concessions','grade_levels','class_ids','student_ids'}).items():setattr(project,key,value.strip() if isinstance(value,str) else value)
            project.revision=(project.revision+1) if project_id else 1
            project.updated_by=user.user_id;project.updated_at=utc_now()
            await mr.save(s,project)
            for rows in [await repo.prices(s,[project.id]),await repo.concessions(s,[project.id]),await repo.targets(s,[project.id])]:
                for old in rows:
                    old.deleted_at=utc_now();old.deleted_by=user.user_id
                    await mr.save(s,old)
            for key,values in [('grade_level',body.grade_levels),('class_id',body.class_ids),('student_id',body.student_ids)]:
                for value in values:await mr.add(s,Target(org_id=scheme.org_id,project_id=project.id,created_by=user.user_id,updated_by=user.user_id,**{key:value}))
            for model,rows in [(Price,body.prices),(Concession,body.concessions)]:
                for row in rows:await mr.add(s,model(**row.model_dump(),org_id=scheme.org_id,project_id=project.id,created_by=user.user_id,updated_by=user.user_id))
            scheme.revision+=1;scheme.updated_by=user.user_id;scheme.updated_at=utc_now();await mr.save(s,scheme)
            return dict(id=str(project.id),revision=scheme.revision)

    async def remove_project(self,ident,project_id,revision,user):
        async with get_session_context() as s,s.begin():
            scheme,_=await self._scheme(s,ident,user,write=True);self._revision(scheme,revision)
            project=next((p for p in await repo.projects(s,scheme.id) if p.id==project_id),None)
            if project is None:raise AppException('收费项目不存在',404)
            if project.confirmed_revision:
                project.is_active=False;project.revision+=1
            else:
                project.deleted_at=utc_now();project.deleted_by=user.user_id
            project.updated_by=user.user_id;await mr.save(s,project)
            scheme.revision+=1;scheme.updated_by=user.user_id;await mr.save(s,scheme)
            return dict(revision=scheme.revision,needs_confirm=bool(project.confirmed_revision))

    async def delete(self,ident,revision,user):
        async with get_session_context() as s,s.begin():
            scheme,_=await self._scheme(s,ident,user,write=True);self._revision(scheme,revision)
            plan=await repo.plan(s,scheme.id)
            if plan:
                _,rows=await management._plan_context(s,plan.id,user)
                history=await mr.occurrences(s,[a.id for a,_,_ in rows],include_withdrawn=True)
                if any(o.bill_line_id or o.charge_id for o in history):raise AppException('本学年已有账单历史，不能删除；请处理出错批次或停止后续收费',409)
                plan.is_active=False;plan.deleted_at=utc_now();plan.deleted_by=user.user_id;plan.updated_by=user.user_id;await mr.save(s,plan)
            scheme.deleted_at=utc_now();scheme.deleted_by=user.user_id;scheme.updated_by=user.user_id;await mr.save(s,scheme)
            return dict(deleted=True)

    def cutoff(self,key,year,terms):
        if not key:return year.start_date
        if key.startswith('term:'):
            term=next((t for t in terms if str(t.id)==key[5:] and t.academic_year_id==year.id),None)
            if term:return term.start_date
        if key.startswith('month:'):
            try:
                value=date.fromisoformat(key[6:]+'-01')
                if value<=year.end_date and add_months(value,1)>year.start_date:return max(value,year.start_date)
            except ValueError:pass
        raise AppException('请选择本学年有效的学期或月份',409)

    async def _prepare(self,s,scheme,year,projects,user,*,prices_override=None,concessions_override=None,targets_override=None,skip_pairs=frozenset()):
        prices=await repo.prices(s,[p.id for p in projects]) if prices_override is None else prices_override
        concessions=await repo.concessions(s,[p.id for p in projects]) if concessions_override is None else concessions_override
        targets=await repo.targets(s,[p.id for p in projects]) if targets_override is None else targets_override
        terms=await mr.terms(s,scheme.org_id)
        rows=await mr.planning_students(s,NS(org_id=scheme.org_id,student_ids=[],class_ids=[],grade_level=None,cohort=None),user)
        ids=[student.id for student,*_ in rows]
        residences=await mr.student_residences(s,scheme.org_id,ids)
        group_ids={getattr(r,'treatment_group_id',None) for r in [*projects,*prices,*concessions]}-{None}
        groups=await mr.waiver_groups(s,user,scheme.org_id,group_ids)
        if set(groups)!=group_ids:raise AppException('部分待遇名单已不存在或不在操作范围，请重新选择',403)
        memberships={ident:value['students'] for ident,value in groups.items()}
        entries,errors,coverage,excluded=[],[],[],[]
        students=[]
        for student,person,cls,registration,_ in rows:
            grade=pricing_grade(year,registration,cls)
            limit=getattr(registration,'study_years',None) or 3
            if grade is not None and (grade<1 or grade>limit):
                excluded.append(dict(student_no=student.student_no,student_name=person.full_name if person else student.student_no,reason='按入学年份和学制不属于本学年在读范围'))
                continue
            students.append((student,person,cls,registration,grade))
        for project in projects:
            if not project.is_active:continue
            project_errors=0;expected=0;covered=0;free=0
            class_counts={}
            rules=[r for r in prices if r.project_id==project.id]
            grants=[r for r in concessions if r.project_id==project.id]
            for student,person,cls,registration,grade in students:
                if (project.id,student.id) in skip_pairs:continue
                if project.item_type_code=='accommodation' and residences.get(student.id)=='day':continue
                if not targeted(project,student,cls,residences,memberships,grade,targets):continue
                expected+=1
                class_label=cls.class_name if cls else '未分班'
                class_count=class_counts.setdefault(class_label,dict(class_name=class_label,expected_count=0,covered_count=0))
                class_count['expected_count']+=1
                identity=dict(student_id=str(student.id),student_no=student.student_no,student_name=person.full_name if person else student.student_no,
                    class_name=cls.class_name if cls else '未分班',project_name=project.project_name)
                if grade is None:
                    errors.append(dict(**identity,reason='缺少入学年份，无法核定本学年年级，请补充学籍或班级资料'));project_errors+=1;continue
                try:price=choose_price(rules,student,cls,registration,grade,memberships)
                except AppException as exc:
                    errors.append(dict(**identity,reason=str(exc)));project_errors+=1;continue
                if price is None:
                    errors.append(dict(**identity,reason='未匹配价格，请补默认金额或该专业、年级等范围的价格'));project_errors+=1;continue
                try:schedule=segments(project,price,year,terms)
                except AppException as exc:
                    errors.append(dict(**identity,reason=str(exc)));project_errors+=1;continue
                matched=[r for r in grants if waiver_matches(r,student,residences,groups)]
                if len(matched)>1:
                    errors.append(dict(**identity,reason='命中多条减免，请调整待遇名单或减免对象'));project_errors+=1;continue
                grant=matched[0] if matched else None
                if grant:require(user,'ar_adjustment:manage',scheme.org_id)
                covered+=1
                class_count['covered_count']+=1
                split_total=plan_waiver(price.amount,grant) if project.collection_method_key=='split' else None
                split_first=money(split_total*price.first_installment/price.amount) if split_total is not None and price.amount else money(0)
                for index,(start,end,cycle,amount,term_id) in enumerate(schedule):
                    waived=(split_first if index==0 else split_total-split_first) if split_total is not None else plan_waiver(amount,grant)
                    if amount-waived==0:free+=1
                    entries.append(dict(**identity,student=student,project=project,price=price,grade_level=grade,start=start,end=end,cycle=cycle,
                        amount=amount,waiver_amount=waived,payable_amount=money(amount-waived),scheduled_term_id=term_id,
                        reason=grant.reason if grant else ('原价为0，明确不收费' if amount==0 else None)))
            coverage.append(dict(project_id=str(project.id),project_name=project.project_name,expected_count=expected,covered_count=covered,error_count=project_errors,free_period_count=free,classes=list(class_counts.values())))
        return entries,errors,coverage,excluded,terms

    async def _prepare_new_students(self,s,scheme,year,projects,user,cutoff,known):
        versions=await repo.versions(s,[p.id for p in projects])
        targets=await repo.version_targets(s,[v.id for v in versions])
        prices=await repo.version_prices(s,[v.id for v in versions])
        grants=await repo.version_concessions(s,[v.id for v in versions])
        entries,errors,coverage,excluded=[],[],[],[]
        terms=await mr.terms(s,scheme.org_id)
        for version in versions:
            if not version.is_active or version.valid_to<=cutoff:continue
            project=NS(**(version.model_dump() | {'id':version.project_id}))
            prepared,problems,counts,skipped,_=await self._prepare(s,scheme,year,[project],user,
                prices_override=[p for p in prices if p.version_id==version.id],
                concessions_override=[g for g in grants if g.version_id==version.id],targets_override=[t for t in targets if t.version_id==version.id],skip_pairs=known)
            errors.extend(problems);coverage.extend(counts);excluded.extend(skipped)
            for entry in prepared:
                start,end=entry['start'],entry['end']
                if entry['cycle']=='month':
                    entry['start']=max(start,version.valid_from,cutoff)
                    entry['end']=min(end,version.valid_to)
                    if entry['start']>=entry['end']:continue
                else:
                    # 固定学期/学年费保持完整期间及金额；由该期开始或新生补收时生效的版本承接。
                    effective=max(start,cutoff)
                    if end<=cutoff or not version.valid_from<=effective<version.valid_to:continue
                    if project.collection_method_key=='academic_year' and cutoff>start:
                        current=next((t for t in terms if t.academic_year_id==year.id and t.end_date>=cutoff),None)
                        if current:entry['scheduled_term_id']=current.id
                entry['source_version_id']=str(version.id)
                entries.append(entry)
        return entries,errors,coverage,excluded,terms

    async def confirm(self,ident,body,user):
        async with get_session_context() as s,s.begin():
            scheme,year=await self._scheme(s,ident,user,write=True)
            self._revision(scheme,body.expected_revision)
            all_projects=await repo.projects(s,scheme.id)
            projects=[p for p in all_projects if p.id==body.project_id] if body.project_id else [p for p in all_projects if not p.is_supplement]
            if not projects:raise AppException('请先添加本次要确认的收费项目',409)
            if body.project_id and not projects[0].is_supplement:raise AppException('常规收费请整体核对覆盖，不能跳过其他常规项目',409)
            if body.only_new_students and any(p.revision!=p.confirmed_revision for p in projects):raise AppException('还有未确认的项目修改，请先核对确认，再补齐新增学生',409)
            terms=await mr.terms(s,scheme.org_id)
            cutoff=self.cutoff(body.apply_period_key,year,terms)
            plan=await repo.plan(s,scheme.id)
            affected=[p for p in projects if p.revision!=p.confirmed_revision or body.only_new_students]
            roster_refresh=[]
            existing=await mr.arrangements(s,plan_id=plan.id,lock=True) if plan else []
            old=[a for a,_,_ in existing if a.year_project_id in {p.id for p in affected} and a.is_active]
            if body.only_new_students:
                known={(a.year_project_id,a.student_id) for a,_,_ in existing if a.is_active}
                entries,errors,coverage,excluded,terms=await self._prepare_new_students(s,scheme,year,projects,user,cutoff,known)
                old=[]
            else:
                entries,errors,coverage,excluded,terms=await self._prepare(s,scheme,year,projects,user)
                # 名单可在项目草稿未修改时变化；覆盖预览与实际保存必须使用同一批对象。
                for project in projects:
                    if project in affected or not project.is_active:continue
                    desired={e['student'].id for e in entries if e['project'].id==project.id and e['end']>cutoff}
                    current={a.student_id for a,_,_ in existing if a.year_project_id==project.id and a.is_active and a.valid_to>cutoff}
                    if desired!=current:roster_refresh.append(project)
                affected.extend(roster_refresh)
                old=[a for a,_,_ in existing if a.year_project_id in {p.id for p in affected} and a.is_active]
                entries=[e for e in entries if e['project'].id in {p.id for p in affected}]
            updated=[]
            for e in entries:
                if e['end']<=cutoff:continue
                if e['start']<cutoff and e['cycle']!='month' and not body.only_new_students:
                    errors.append(dict(student_name=e['student_name'],class_name=e['class_name'],project_name=e['project_name'],reason='该费用覆盖整个学年或学期，请从期间开始调整，或使用补充收费'));continue
                if not body.only_new_students:e['start']=max(e['start'],cutoff)
                updated.append(e)
            entries=updated
            occurrences=await mr.occurrences(s,[a.id for a in old])
            disabled={p.id for p in affected if not p.is_active}
            protected={a.id for a in old if a.year_project_id not in disabled}
            if any(o.arrangement_id in protected and o.period_end>cutoff for o in occurrences):
                errors.append(dict(project_name='已出账保护',reason='所选起点之后已有账单，请先核对并撤回相关批次；已收费用请通过减免或退费处理'))
            closure={a.id:max([cutoff]+[o.period_end for o in occurrences if o.arrangement_id==a.id]) if a.year_project_id in disabled else cutoff for a in old}
            for a in old:
                if a.year_project_id in disabled and a.billing_cycle_code!='month':
                    closure[a.id]=max([a.valid_from]+[o.period_end for o in occurrences if o.arrangement_id==a.id])
            visible=[{k:v for k,v in e.items() if k not in {'student','project','price'}} for e in entries]
            result=dict(items=visible[:200],preview_total=len(visible),errors=errors[:200],error_count=len(errors),coverage=coverage,excluded_students=excluded,student_count=len({e['student'].id for e in entries}),arrangement_count=len(entries),can_confirm=not errors,revision=scheme.revision)
            digest=sha256(json.dumps(dict(revision=scheme.revision,cutoff=cutoff,only_new=body.only_new_students,entries=visible,errors=errors),ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
            result['preview_hash']=digest
            if body.is_preview:return result
            if body.preview_hash!=digest:raise AppException('学生、价格或账单数据已变化，请重新核对后确认，本次未作变更',409)
            if errors:raise AppException(f'有{len(errors)}项收费问题，请先核对补齐，本次未确认',409)
            if not affected:return dict(**result,plan_id=str(plan.id) if plan else None)
            if roster_refresh:
                scheme.revision+=1
                for project in roster_refresh:project.revision+=1
                result['revision']=scheme.revision
            if plan is None:
                plan=await mr.add(s,EduFeePlan(org_id=scheme.org_id,year_scheme_id=scheme.id,plan_name=scheme.scheme_name,valid_from=year.start_date,
                    valid_to=year.end_date+timedelta(days=1),created_by=user.user_id,updated_by=user.user_id))
            for a in old:
                closing=closure[a.id]
                if a.valid_to<=closing:continue
                if a.valid_from<closing:a.valid_to=closing
                else:a.is_active=False
                a.updated_by=user.user_id;await mr.save(s,a)
            item_map={}
            for project in affected:
                if body.only_new_students:continue
                if not project.is_active:continue
                if project.fee_item_id is None:
                    item=await ar.create_fee_item_in_session(s,org_id=scheme.org_id,item_name=project.project_name,item_type_code=project.item_type_code,is_refundable=project.is_refundable,created_by=user.user_id)
                else:
                    from app.modules.ar.repository import repository as ar_repo
                    item=await ar_repo.fee_item(s,project.fee_item_id)
                    if item is None or item.org_id!=scheme.org_id:raise AppException('收费项目已不可用，请重新核对',409)
                project.fee_item_id=item.id;item_map[project.id]=item.id
            if not body.only_new_students:
                for previous in await repo.versions(s,[p.id for p in affected]):
                    if previous.valid_from>=cutoff:
                        previous.deleted_at=utc_now();previous.deleted_by=user.user_id
                    elif previous.valid_to>cutoff:previous.valid_to=cutoff
                    await mr.save(s,previous)
                for project in affected:
                    fields={key:getattr(project,key) for key in Version.model_fields if key in Project.model_fields and key not in {
                        'id','org_id','created_at','created_by','updated_at','updated_by','deleted_at','deleted_by','flex_form','revision'}}
                    version=await mr.add(s,Version(**fields,org_id=scheme.org_id,project_id=project.id,revision=project.revision,
                        valid_from=cutoff,valid_to=year.end_date+timedelta(days=1),created_by=user.user_id,updated_by=user.user_id))
                    for rule in [*await repo.prices(s,[project.id]),*await repo.concessions(s,[project.id]),*await repo.targets(s,[project.id])]:
                        values=rule.model_dump(exclude={'id','version_id','created_at','updated_at','created_by','updated_by','deleted_at','deleted_by'})
                        await mr.add(s,type(rule)(**values,version_id=version.id,created_by=user.user_id,updated_by=user.user_id))
            standards={}
            for e in entries:
                project=e['project'];key=(project.id,e['price'].id,e['start'],e['end'],e['amount'])
                fee_item_id=project.fee_item_id if body.only_new_students else item_map[project.id]
                if key not in standards:
                    standard=ArFeeStandard(org_id=scheme.org_id,fee_item_id=fee_item_id,standard_name=f'{year.academic_year_no} {project.project_name}',
                        price_model_code='flat',unit_price=e['amount'],currency_code='CNY',billing_cycle_code=e['cycle'],valid_from=e['start'],valid_to=e['end'],created_by=user.user_id,updated_by=user.user_id)
                    standards[key]=await ar.save_fee_standard_in_session(s,standard,is_new=True)
                standard=standards[key]
                await mr.add(s,EduFeeArrangement(org_id=scheme.org_id,plan_id=plan.id,year_project_id=project.id,scheduled_term_id=e['scheduled_term_id'],student_id=e['student'].id,
                    fee_item_id=fee_item_id,fee_standard_id=standard.id,standard_name_snapshot=standard.standard_name,billing_cycle_code=e['cycle'],amount_snapshot=e['amount'],
                    waiver_amount=e['waiver_amount'],reason=e['reason'],valid_from=e['start'],valid_to=e['end'],is_work_study=bool(e['student'].is_work_study),created_by=user.user_id,updated_by=user.user_id))
            for project in affected:
                if body.only_new_students:continue
                project.confirmed_revision=project.revision;project.confirmed_from=cutoff;project.updated_by=user.user_id;await mr.save(s,project)
            if all(p.confirmed_revision==p.revision for p in all_projects):scheme.confirmed_revision=scheme.revision
            scheme.confirmed_at=utc_now();scheme.confirmed_by=user.user_id;await mr.save(s,scheme)
            return dict(**result,plan_id=str(plan.id))

    async def issue(self,ident,body,user):
        async with get_session_context() as s,s.begin():
            scheme,year=await self._scheme(s,ident,user,write=True)
            plan=await repo.plan(s,scheme.id)
            if plan is None:raise AppException('请先核对并确认学年收费安排，确认不会自动出账',409)
            projects=await repo.projects(s,scheme.id)
            terms=await mr.terms(s,scheme.org_id)
            key=body.period_key;month=None;label=scheme.scheme_name
            if key.startswith('month:'):
                on_date=self.cutoff(key,year,terms);month=on_date
                label=f'{year.academic_year_no}学年 · {on_date.year}年{on_date.month}月'
                selected={p.id for p in projects if p.collection_method_key=='month'}
            elif key.startswith('term:'):
                on_date=self.cutoff(key,year,terms)
                label=next(t.term_name for t in terms if str(t.id)==key[5:])
                selected={p.id for p in projects if not p.is_supplement and p.collection_method_key!='month'}
            elif key.startswith('supplement:'):
                project=next((p for p in projects if str(p.id)==key[11:] and p.is_supplement),None)
                if project is None:raise AppException('补充收费事项不存在',404)
                term=next((t for t in terms if t.academic_year_id==year.id and t.term_no==project.collect_term_no),None)
                if term is None:raise AppException('请先维护对应学期',409)
                on_date=term.start_date;selected={project.id};label=f'{year.academic_year_no}学年 · {project.project_name}'
            else:raise AppException('请选择学期、收费月份或补充收费事项',422)
            selected_projects=[p for p in projects if p.id in selected and p.is_active]
            if any(p.revision!=p.confirmed_revision for p in selected_projects):raise AppException('本期收费项目还有未确认修改，请先核对并确认后出账',409)
            rows=await mr.arrangements(s,plan_id=plan.id)
            ids=[a.id for a,_,_ in rows if a.year_project_id in {p.id for p in selected_projects} and a.is_active and
                (month is not None or key.startswith('supplement:') or str(a.scheduled_term_id)==key[5:])]
            if not ids:return dict(items=[],count=0,skipped_count=0,total_amount=money(0),batch_id=None)
            request=IssuePeriod(plan_id=plan.id,arrangement_ids=ids,service_month=month,on_date=on_date,period_label=label,
                bill_date=body.bill_date,due_date=body.due_date,deferrals=body.deferrals,is_preview=True)
            preview=await management.issue_in_session(s,request,user)
            digest=sha256(json.dumps(dict(period=body.period_key,bill_date=body.bill_date,due_date=body.due_date,deferrals=[r.model_dump() for r in body.deferrals],result=preview),sort_keys=True,default=str).encode()).hexdigest()
            if body.is_preview:return dict(**preview,preview_hash=digest)
            if body.preview_hash!=digest:raise AppException('本期账单或金额已变化，请重新预览后出账，本次未作变更',409)
            return await management.issue_in_session(s,request.model_copy(update={'is_preview':False}),user)

service=YearFeeService()
