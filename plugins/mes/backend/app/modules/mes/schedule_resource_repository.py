"""MES资源维护查询；人员名称仅供授权人员维护，不发布联系方式或AI上下文。"""
from sqlalchemy import and_, func, or_, select
from app.auth.scope_filters import scoped_conditions
from app.modules.masterdata.models import MdParty, MdPerson
from .archive_models import MesEquipment, MesProcess
from .calendar_models import MesResourceCalendar, MesResourceCalendarPeriod, MesResourceCalendarException
from .workforce_query import worker_user_id
from .workforce_models import MesProductionPerson, MesPersonProcess


class ResourceRepository:
    async def login_links(self, session, *, person_ids=None, user_ids=None, org_id=None):
        """列表只传入已授权人员；查重只返回同组织账号占用关系。"""
        person = MesProductionPerson
        stmt = (select(person.id, worker_user_id()).join(MdPerson, MdPerson.party_id == person.party_id)
                .where(person.deleted_at.is_(None), MdPerson.deleted_at.is_(None)))
        if person_ids is not None:
            stmt = stmt.where(person.id.in_(person_ids))
        else:
            stmt = stmt.where(person.org_id == org_id, worker_user_id().in_(user_ids))
        return dict((await session.execute(stmt)).all())

    async def account_person(self, session, user_id):
        return (await session.execute(select(MdPerson).join(MdParty, MdParty.id == MdPerson.party_id)
            .where(MdPerson.user_id == user_id, MdPerson.deleted_at.is_(None),
                   MdParty.deleted_at.is_(None), MdParty.is_active.is_(True)))).scalar_one_or_none()

    async def has_open_execution(self, session, person, user_id):
        from .models import MesOperationExecution as Execution
        return (await session.execute(select(Execution.id).where(
            Execution.org_id == person.org_id, Execution.status_code.in_(["in_progress", "paused"]),
            or_(Execution.production_person_id == person.id,
                Execution.worker_user_id == user_id if user_id else False),
        ).limit(1))).first() is not None

    async def person_no_taken(self, session, org_id, person_no, exclude):
        model = MesProductionPerson
        statement = select(model.id).where(
            model.org_id == org_id, model.person_no == person_no, model.deleted_at.is_(None),
        )
        if exclude:
            statement = statement.where(model.id != exclude)
        return (await session.execute(statement)).first() is not None

    async def get(self, session, model, identifier, user, permission, lock=False):
        statement = select(model).where(model.id == identifier, *scoped_conditions(model, user, permission))
        if lock: statement = statement.with_for_update()
        return (await session.execute(statement)).scalars().first()

    async def page(self, session, model, query, user, permission):
        conditions = scoped_conditions(model, user, permission)
        if query.org_id: conditions.append(model.org_id == query.org_id)
        if query.is_active is not None: conditions.append(model.is_active == query.is_active)
        statement = select(model)
        if model is MesProductionPerson:
            statement = statement.add_columns(MdParty.display_name).join(MdPerson, MdPerson.party_id == model.party_id).join(MdParty, MdParty.id == model.party_id)
            conditions.extend([MdPerson.deleted_at.is_(None), MdParty.deleted_at.is_(None)])
            if query.keyword:
                conditions.append(or_(model.person_no.ilike(f"%{query.keyword}%"), MdParty.display_name.ilike(f"%{query.keyword}%")))
            if query.process_id:
                conditions.append(select(MesPersonProcess.id).where(MesPersonProcess.production_person_id == model.id,
                    MesPersonProcess.process_id == query.process_id, MesPersonProcess.is_active.is_(True),
                    MesPersonProcess.deleted_at.is_(None), MesPersonProcess.valid_from <= func.now(),
                    or_(MesPersonProcess.valid_to.is_(None), MesPersonProcess.valid_to > func.now())).exists())
        elif query.keyword:
            conditions.append(model.calendar_name.ilike(f"%{query.keyword}%"))
        statement = statement.where(*conditions)
        count = (await session.execute(select(func.count()).select_from(statement.subquery()))).scalar_one()
        result = await session.execute(statement.order_by(model.updated_at.desc(), model.id).offset((query.page - 1) * query.page_size).limit(query.page_size))
        return (result.all() if model is MesProductionPerson else result.scalars().all()), count

    async def calendar_page(self, session, query, user, permission):
        calendar = MesResourceCalendar
        if query.resource_kind == "person":
            resource, resource_id = MesProductionPerson, calendar.production_person_id
            name, number = MdPerson.full_name, resource.person_no
        else:
            resource, resource_id = MesEquipment, calendar.equipment_id
            name, number = resource.equipment_name, resource.equipment_no

        statement = select(calendar, name, number).select_from(calendar).outerjoin(resource, and_(
            resource.id == resource_id, resource.org_id == calendar.org_id,
            *scoped_conditions(resource, user, permission),
        ))
        if query.resource_kind == "person":
            statement = statement.outerjoin(MdParty, and_(MdParty.id == resource.party_id, MdParty.deleted_at.is_(None)))
            statement = statement.outerjoin(MdPerson, and_(MdPerson.party_id == MdParty.id, MdPerson.deleted_at.is_(None)))

        conditions = [resource_id.is_not(None), *scoped_conditions(calendar, user, permission)]
        if query.org_id:
            conditions.append(calendar.org_id == query.org_id)
        if keyword := (query.keyword or "").strip():
            conditions.append(calendar.calendar_name.icontains(keyword, autoescape=True))
        if keyword := (query.resource_keyword or "").strip():
            conditions.append(or_(name.icontains(keyword, autoescape=True), number.icontains(keyword, autoescape=True)))
        statement = statement.where(*conditions)
        count = (await session.execute(select(func.count()).select_from(statement.subquery()))).scalar_one()
        rows = (await session.execute(statement.order_by(calendar.updated_at.desc(), calendar.id)
            .offset((query.page - 1) * query.page_size).limit(query.page_size))).all()
        return rows, count

    async def qualifications(self, session, person, user, permission):
        return (await session.execute(select(MesPersonProcess, MesProcess.process_name).join(MesProcess,
            (MesProcess.id == MesPersonProcess.process_id) & (MesProcess.org_id == person.org_id))
            .where(MesPersonProcess.production_person_id == person.id,
                *scoped_conditions(MesPersonProcess, user, permission), MesProcess.deleted_at.is_(None))
            .order_by(MesProcess.process_name, MesPersonProcess.valid_from.desc()))).all()

    async def qualification_overlap(self, session, person, body, exclude=None):
        return (await session.execute(select(MesPersonProcess.id).where(
            MesPersonProcess.production_person_id == person.id, MesPersonProcess.process_id == body.process_id,
            MesPersonProcess.deleted_at.is_(None), MesPersonProcess.is_active.is_(True),
            MesPersonProcess.id != exclude if exclude else True,
            or_(MesPersonProcess.valid_to.is_(None), MesPersonProcess.valid_to > body.valid_from),
            MesPersonProcess.valid_from < body.valid_to if body.valid_to else True))).first() is not None

    async def calendar_overlap(self, session, body, exclude=None):
        model = MesResourceCalendar
        return (await session.execute(select(model.id).where(model.org_id == body.org_id, model.deleted_at.is_(None),
            model.production_person_id == body.production_person_id if body.production_person_id else model.equipment_id == body.equipment_id,
            model.id != exclude if exclude else True, or_(model.valid_to.is_(None), model.valid_to > body.valid_from),
            model.valid_from < body.valid_to if body.valid_to else True))).first() is not None

    async def calendar_children(self, session, calendar, user, permission):
        result = []
        for model in (MesResourceCalendarPeriod, MesResourceCalendarException):
            result.append((await session.execute(select(model).where(model.calendar_id == calendar.id,
                model.org_id == calendar.org_id, *scoped_conditions(model, user, permission)).order_by(model.id))).scalars().all())
        return result

    async def calendar_child_counts(self, session, calendar):
        result = []
        for model in (MesResourceCalendarPeriod, MesResourceCalendarException):
            result.append((await session.execute(select(func.count()).select_from(model).where(model.calendar_id == calendar.id,
                model.org_id == calendar.org_id, model.deleted_at.is_(None)))).scalar_one())
        return result

    async def name(self, session, person):
        return (await session.execute(select(MdParty.display_name).where(MdParty.id == person.party_id,
            MdParty.deleted_at.is_(None)))).scalar_one_or_none()

    async def resource_options(self, session, org_id, user, permission):
        people = (await session.execute(select(MesProductionPerson, MdParty.display_name).join(MdParty, MdParty.id == MesProductionPerson.party_id)
            .where(MesProductionPerson.org_id == org_id, MesProductionPerson.is_active.is_(True), MdParty.deleted_at.is_(None),
                MdParty.is_active.is_(True), *scoped_conditions(MesProductionPerson, user, permission)).order_by(MesProductionPerson.person_no))).all()
        equipment = (await session.execute(select(MesEquipment).where(MesEquipment.org_id == org_id, MesEquipment.is_active.is_(True),
            *scoped_conditions(MesEquipment, user, permission)).order_by(MesEquipment.equipment_no))).scalars().all()
        return people, equipment

    async def process_options(self, session, org_id, keyword, user, permission):
        condition = scoped_conditions(MesProcess, user, permission)
        condition.extend([MesProcess.org_id == org_id, MesProcess.is_active.is_(True)])
        if keyword: condition.append(or_(MesProcess.process_name.ilike(f"%{keyword}%"), MesProcess.process_no.ilike(f"%{keyword}%")))
        return (await session.execute(select(MesProcess.id, MesProcess.process_name, MesProcess.process_no)
            .where(*condition).order_by(MesProcess.process_no).limit(50))).all()

    def add(self, session, row): session.add(row)


repository = ResourceRepository()
