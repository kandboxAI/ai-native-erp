"""课件云盘数据访问。"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import and_, delete, exists, false, func, literal, or_
from sqlmodel import select

from app.auth.data_scope import DATA_SCOPE_ALL, DATA_SCOPE_RELATED, DATA_SCOPE_SELF, ORG_ACCESS_ALL, effective_data_scope
from app.auth.scope_filters import (
    accessible_org_ids, alive_condition, register_related_scope, resolve_effective_data_scope,
    scoped_conditions, table_scope_condition,
)
from app.modules.user_profile.models import SysUser

from .models import EduClass, EduCourse, EduTeacherCourse
from .scope import my_teacher_ids, own_class_ids, staff_class_ids
from app.modules.file.models import FileAttachment

from .courseware_models import (
    EduCourseware, EduCoursewareExternalShare, EduCoursewareFolder, EduCoursewareFolderShare,
    EduCoursewareShare, EduCoursewareUserShare,
)

register_related_scope("edu_res_courseware", lambda table, user: table.uploader_user_id == user.user_id)
RECIPIENT_PERMISSIONS = ("courseware:list", "courseware:mobile")
Folder = EduCoursewareFolder
FolderShare = EduCoursewareFolderShare


class CoursewareRepository:
    @staticmethod
    def _recipient_condition(grant, user):
        has_global_scope = any(
            permission in user.permissions and effective_data_scope(permission, user.permission_scopes) == DATA_SCOPE_ALL
            for permission in RECIPIENT_PERMISSIONS
        )
        recipient = grant.recipient_user_id == user.user_id
        if user.org_access_mode_code != ORG_ACCESS_ALL and not has_global_scope:
            recipient = and_(recipient, grant.org_id.in_(accessible_org_ids(user)))
        return recipient

    def _direct_share(self, user):
        return exists(select(EduCoursewareUserShare.id).where(
            EduCoursewareUserShare.courseware_id == EduCourseware.id,
            EduCoursewareUserShare.org_id == EduCourseware.org_id,
            self._recipient_condition(EduCoursewareUserShare, user),
        ))

    @staticmethod
    def _folder_matches_courseware():
        return and_(Folder.id == EduCourseware.folder_id, Folder.org_id == EduCourseware.org_id,
                    Folder.course_id == EduCourseware.course_id, alive_condition(Folder))

    @staticmethod
    def _folder_share_join():
        return and_(FolderShare.folder_id == Folder.id, FolderShare.org_id == Folder.org_id)

    def _folder_share_for(self, user, class_ids):
        return or_(self._recipient_condition(FolderShare, user), FolderShare.class_id.in_(class_ids))

    def _inherited_share(self, user=None, class_ids=None):
        query = select(FolderShare.id).join(Folder, self._folder_share_join()).where(
            self._folder_matches_courseware(),
        )
        if user is not None:
            query = query.where(self._folder_share_for(user, class_ids))
        return exists(query)

    def _has_shares(self):
        return or_(
            exists(select(EduCoursewareShare.id).where(EduCoursewareShare.courseware_id == EduCourseware.id)),
            exists(select(EduCoursewareUserShare.id).where(EduCoursewareUserShare.courseware_id == EduCourseware.id)),
            self._inherited_share(),
        )

    def _read_conditions(self, user, permission):
        alive = alive_condition(EduCourseware)
        scope = table_scope_condition(EduCourseware, user, permission) if permission in user.permissions else false()
        if scope is None:
            return [alive]
        granted = or_(self._direct_share(user), self._inherited_share(user, self._visible_class_ids(user)))
        return [alive, or_(scope, granted)]

    @staticmethod
    def _in_folder(folder_id):
        if folder_id == "root":
            return EduCourseware.folder_id.is_(None)
        return EduCourseware.folder_id == folder_id

    def _owned_folder(self, user):
        if not {"courseware:list", "courseware:create"}.issubset(user.permissions):
            return false()
        return and_(
            EduCoursewareFolder.created_by == user.user_id,
            EduCoursewareFolder.course_id.in_(self._available_courses(user).with_only_columns(EduCourse.id)),
        )

    async def folders(self, session, user, *, mobile=False):
        owned = self._owned_folder(user)
        if mobile:
            visible = EduCourseware.id.in_(self._shared_to_me(user))
        else:
            visible = and_(*self._read_conditions(user, "courseware:list"))
        # 分享整夹时，接收人也能进入还没有上传课件的文件夹。
        shared_folder = exists(select(FolderShare.id).where(
            self._folder_share_join(), self._folder_share_for(user, self._visible_class_ids(user)),
        ))
        visible_folders = select(EduCourseware.folder_id).where(visible, EduCourseware.folder_id.is_not(None))
        statement = (
            select(EduCoursewareFolder, EduCourse.course_name, owned.label("can_manage"))
            .join(EduCourse, EduCourse.id == EduCoursewareFolder.course_id)
            .where(alive_condition(Folder), or_(owned, shared_folder, Folder.id.in_(visible_folders)))
            .order_by(EduCourse.course_name, EduCoursewareFolder.folder_name, EduCoursewareFolder.id)
        )
        return (await session.exec(statement)).all()

    async def owned_folder(self, session, folder_id, user, *, lock=False):
        statement = select(EduCoursewareFolder).where(
            EduCoursewareFolder.id == folder_id,
            alive_condition(EduCoursewareFolder),
            self._owned_folder(user),
        )
        if lock:
            statement = statement.with_for_update()
        return (await session.exec(statement)).first()

    async def folder_has_courseware(self, session, folder_id, *, denied=None):
        statement = select(EduCourseware.id).where(
            EduCourseware.folder_id == folder_id, alive_condition(EduCourseware),
        ).limit(1)
        if denied is not None:
            statement = statement.where(denied)
        return (await session.exec(statement)).first() is not None

    async def folder_has_children(self, session, folder_id):
        statement = select(Folder.id).where(
            Folder.parent_folder_id == folder_id, alive_condition(Folder),
        ).limit(1)
        return (await session.exec(statement)).first() is not None

    async def folder_has_unshareable_courseware(self, session, folder, user, permission, *, folder_ids=None):
        allowed = scoped_conditions(EduCourseware, user, permission)
        if permission == "courseware:create" or resolve_effective_data_scope(user, permission) in (DATA_SCOPE_SELF, DATA_SCOPE_RELATED):
            allowed.append(EduCourseware.uploader_user_id == user.user_id)
        allowed.extend([EduCourseware.org_id == folder.org_id, EduCourseware.course_id == folder.course_id])
        if folder_ids is not None:
            query = select(EduCourseware.id).where(
                EduCourseware.folder_id.in_(folder_ids), alive_condition(EduCourseware), ~and_(*allowed),
            ).limit(1)
            return (await session.exec(query)).first() is not None
        return await self.folder_has_courseware(session, folder.id, denied=~and_(*allowed))

    async def folder_shares(self, session, folder_ids):
        if not folder_ids:
            return {}
        statement = select(FolderShare).where(FolderShare.folder_id.in_(folder_ids))
        result = {}
        for grant in (await session.exec(statement)).all():
            result.setdefault(grant.folder_id, []).append(grant)
        return result

    async def replace_folder_shares(self, session, folder, class_ids, user_ids, user):
        await session.exec(delete(FolderShare).where(FolderShare.folder_id == folder.id))
        values = [*(dict(class_id=item) for item in class_ids), *(dict(recipient_user_id=item) for item in user_ids)]
        session.add_all(FolderShare(
            org_id=folder.org_id, folder_id=folder.id, created_by=user.user_id, updated_by=user.user_id, **value,
        ) for value in values)

    async def folder_share_classes(self, session, folder):
        statement = select(EduClass.id, EduClass.class_name).join(
            FolderShare, (FolderShare.class_id == EduClass.id) & (FolderShare.org_id == EduClass.org_id),
        ).where(FolderShare.folder_id == folder.id, FolderShare.org_id == folder.org_id).order_by(EduClass.class_name)
        return (await session.exec(statement)).all()

    async def has_folder_share(self, session, courseware_id):
        statement = select(EduCourseware.id).where(EduCourseware.id == courseware_id, self._inherited_share())
        return (await session.exec(statement)).first() is not None

    async def course_folders(self, session, course_id, org_id):
        statement = select(Folder).where(Folder.course_id == course_id, Folder.org_id == org_id, alive_condition(Folder))
        return {row.id: row for row in (await session.exec(statement)).all()}

    async def archive_sources(self, session, course_id, org_id, *, folder_ids=None):
        # 课程管理员发起整门课程的归档，仅提供同机构未删除课件的文件来源。
        statement = select(EduCourseware.id, EduCourseware.file_id, EduCourseware.folder_id).where(
            EduCourseware.course_id == course_id, EduCourseware.org_id == org_id,
            EduCourseware.deleted_at.is_(None),
        )
        if folder_ids is not None:
            statement = statement.where(EduCourseware.folder_id.in_(folder_ids))
        statement = statement.order_by(EduCourseware.created_at, EduCourseware.id)
        return (await session.exec(statement)).all()

    async def folder_files(self, session, folder_ids, course_id, org_id, user):
        statement = select(EduCourseware).where(
            EduCourseware.folder_id.in_(folder_ids), EduCourseware.course_id == course_id,
            EduCourseware.org_id == org_id, *self._read_conditions(user, "courseware:list"),
        ).order_by(EduCourseware.created_at, EduCourseware.id)
        return (await session.exec(statement)).all()

    async def list(self, session, params, user):
        conditions = self._read_conditions(user, "courseware:list")
        if params.folder_id is not None:
            conditions.append(self._in_folder(params.folder_id))
        if params.keyword:
            word = f"%{params.keyword.strip()}%"
            conditions.append(or_(EduCourseware.name.ilike(word), EduCourseware.file_id.in_(select(FileAttachment.id).where(FileAttachment.original_file_name.ilike(word))), SysUser.display_name.ilike(word), EduCourse.course_name.ilike(word)))
        if params.course_id:
            conditions.append(EduCourseware.course_id == params.course_id)
        if params.file_type:
            conditions.append(EduCourseware.file_type_code == params.file_type)
        shared = self._has_shares()
        if params.share_status == "shared":
            conditions.append(shared)
        elif params.share_status == "private":
            conditions.append(~shared)
        base = select(EduCourseware, EduCourse, SysUser).join(EduCourse, EduCourse.id == EduCourseware.course_id).join(SysUser, SysUser.id == EduCourseware.uploader_user_id).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(base.subquery()))).one()
        # 联查包含多个 updated_at，单独命名课件列供通用排序识别。
        statement = base.add_columns(EduCourseware.updated_at.label("courseware_updated_at")).order_by(
            EduCourseware.updated_at.desc(), EduCourseware.id.desc(),
        ).offset((params.page - 1) * params.page_size).limit(params.page_size)
        rows = (await session.exec(statement)).all()
        return [(row[0], row[1], row[2]) for row in rows], int(total)

    async def summary(self, session, user):
        conditions = self._read_conditions(user, "courseware:list")
        # 文件大小已归文件中心；只读可见课件绑定的同组织文件元数据。
        total, total_size = (await session.exec(
            select(func.count(EduCourseware.id), func.coalesce(func.sum(FileAttachment.file_size), 0))
            .outerjoin(FileAttachment, (FileAttachment.id == EduCourseware.file_id) & (FileAttachment.org_id == EduCourseware.org_id))
            .where(*conditions)
        )).one()
        visible_ids = select(EduCourseware.id).where(*conditions)
        shared_count = (await session.exec(select(func.count(EduCourseware.id)).where(*conditions, self._has_shares()))).one()
        class_ids = select(EduCoursewareShare.class_id).where(EduCoursewareShare.courseware_id.in_(visible_ids)).union(
            select(FolderShare.class_id).join(Folder, self._folder_share_join())
            .join(EduCourseware, self._folder_matches_courseware())
            .where(EduCourseware.id.in_(visible_ids), FolderShare.class_id.is_not(None)),
        )
        class_count = (await session.exec(select(func.count()).select_from(class_ids.subquery()))).one()
        return {"totalCount": int(total), "totalSize": int(total_size), "sharedCount": int(shared_count), "sharedClassCount": int(class_count)}

    async def shares(self, session, courseware_ids: list[UUID]):
        if not courseware_ids:
            return {}
        result: dict[UUID, list[UUID]] = {item: [] for item in courseware_ids}
        for courseware_id, class_id in (await session.exec(select(EduCoursewareShare.courseware_id, EduCoursewareShare.class_id).where(EduCoursewareShare.courseware_id.in_(courseware_ids)))).all():
            result.setdefault(courseware_id, []).append(class_id)
        return result

    async def user_shares(self, session, courseware_ids):
        if not courseware_ids:
            return {}
        statement = select(EduCoursewareUserShare.courseware_id, EduCoursewareUserShare.recipient_user_id).where(
            EduCoursewareUserShare.courseware_id.in_(courseware_ids)
        )
        result = {}
        for courseware_id, user_id in (await session.exec(statement)).all():
            result.setdefault(courseware_id, []).append(user_id)
        return result

    async def replace_user_shares(self, session, row, user_ids, user):
        await session.exec(delete(EduCoursewareUserShare).where(EduCoursewareUserShare.courseware_id == row.id))
        session.add_all(EduCoursewareUserShare(
            org_id=row.org_id, courseware_id=row.id, recipient_user_id=user_id,
            created_by=user.user_id, updated_by=user.user_id,
        ) for user_id in user_ids)

    # ───────── 移动端（小程序）可见性 ─────────
    # 不走 `scoped_conditions(EduCourseware, user, "courseware:list")`：那条路在
    # self → `created_by == user_id`、related → `uploader_user_id == user_id`，
    # 学生与家长都会恒空（本表 registered builder 见文件末尾 `register_related_scope`）。
    #
    # 移动端按以下来源取并集：
    #   ① 分享给本人 / 被监护子女所在班级 —— 学生课后复习、家长代看；
    #   ② 分享给本人任班主任或任课的班级 —— 教师核对本班课件发放情况；
    #   ③ 本人上传的课件 —— 需求原文「教师将课件上传云端，可在一体机/白板上随时调用授课」。
    #   ④ 直接分享给当前账号的课件。
    # 教师不是 `edu_class_member`，只给 ① 的话依旧恒空（`own_class_ids` 对教师无行）。

    def _visible_class_ids(self, user):
        """对当前用户有教学/就读关系的班级。"""
        return own_class_ids(user).union(staff_class_ids(user))

    def _shared_to_me(self, user):
        """对当前用户可见的课件 ID：班级分享、个人分享和本人上传。"""
        class_ids = self._visible_class_ids(user)
        return select(EduCourseware.id).where(
            EduCourseware.deleted_at.is_(None),
            or_(
                EduCourseware.id.in_(
                    select(EduCoursewareShare.courseware_id).where(
                        EduCoursewareShare.class_id.in_(class_ids)
                    )
                ),
                EduCourseware.uploader_user_id == user.user_id,
                self._direct_share(user),
                self._inherited_share(user, class_ids),
            ),
        )

    async def list_shared(self, session, params, user):
        conditions = [
            EduCourseware.deleted_at.is_(None),
            EduCourseware.id.in_(self._shared_to_me(user)),
        ]
        if params.folder_id is not None:
            conditions.append(self._in_folder(params.folder_id))
        if params.keyword:
            word = f"%{params.keyword.strip()}%"
            conditions.append(
                or_(
                    EduCourseware.name.ilike(word),
                    EduCourseware.file_id.in_(select(FileAttachment.id).where(FileAttachment.original_file_name.ilike(word))),
                    SysUser.display_name.ilike(word),
                    EduCourse.course_name.ilike(word),
                )
            )
        if params.course_id:
            conditions.append(EduCourseware.course_id == params.course_id)
        if params.file_type:
            conditions.append(EduCourseware.file_type_code == params.file_type)
        base = select(EduCourseware, EduCourse, SysUser).join(EduCourse, EduCourse.id == EduCourseware.course_id).join(SysUser, SysUser.id == EduCourseware.uploader_user_id).where(*conditions)
        total = (await session.exec(select(func.count()).select_from(base.subquery()))).one()
        rows = (await session.exec(base.order_by(EduCourseware.created_at.desc(), EduCourseware.id.desc()).offset((params.page - 1) * params.page_size).limit(params.page_size))).all()
        return list(rows), int(total)

    async def shared_class_names(self, session, courseware_ids: list[UUID], user):
        """课件对本人生效的班级名（多子女/跨班时展示「分享给：X 班」）。

        班级取 `own_class_ids ∪ staff_class_ids`；对教师/班主任而言②让他们看到自己
        任课班级的分享情况。未分享出去的课件（仅凭「上传者」可见）返回空列表，
        页面据此显示「未分享」。
        """
        if not courseware_ids:
            return {}
        class_ids = self._visible_class_ids(user)
        direct = select(EduCoursewareShare.courseware_id, EduClass.class_name).join(
            EduClass, EduClass.id == EduCoursewareShare.class_id,
        ).where(EduCoursewareShare.courseware_id.in_(courseware_ids), EduCoursewareShare.class_id.in_(class_ids))
        inherited = select(EduCourseware.id, EduClass.class_name).select_from(EduCourseware).join(
            Folder, self._folder_matches_courseware(),
        ).join(FolderShare, self._folder_share_join()).join(
            EduClass, EduClass.id == FolderShare.class_id,
        ).where(EduCourseware.id.in_(courseware_ids), FolderShare.class_id.in_(class_ids))
        rows = (await session.exec(direct.union(inherited).order_by("class_name"))).all()
        result: dict[UUID, list[str]] = {}
        for courseware_id, class_name in rows:
            result.setdefault(courseware_id, []).append(class_name)
        return result

    async def get_shared(self, session, courseware_id: UUID, user):
        """按小程序列表的可见范围查看单条课件。"""
        return (
            await session.exec(
                select(EduCourseware, EduCourse, SysUser)
                .join(EduCourse, EduCourse.id == EduCourseware.course_id)
                .join(SysUser, SysUser.id == EduCourseware.uploader_user_id)
                .where(
                    EduCourseware.id == courseware_id,
                    EduCourseware.deleted_at.is_(None),
                    EduCourseware.id.in_(self._shared_to_me(user)),
                )
            )
        ).first()

    async def is_visible_on_mobile(self, session, user, courseware_id: UUID) -> bool:
        """文件访问钩子用：该课件是否对当前用户可见。

        判定直接复用 `_shared_to_me`，保证与移动端列表**同一口径**——否则会出现
        「列表能看到、点开预览或下载 403」。
        """
        row = (
            await session.exec(
                select(EduCourseware.id).where(
                    EduCourseware.id == courseware_id,
                    EduCourseware.id.in_(self._shared_to_me(user)),
                )
            )
        ).first()
        return row is not None

    async def get(self, session, courseware_id: UUID, user, permission: str, lock=False, *, readable=False):
        conditions = self._read_conditions(user, permission) if readable else scoped_conditions(EduCourseware, user, permission)
        query = select(EduCourseware, EduCourse, SysUser).join(EduCourse, EduCourse.id == EduCourseware.course_id).join(SysUser, SysUser.id == EduCourseware.uploader_user_id).where(EduCourseware.id == courseware_id, *conditions)
        return (await session.exec(query.with_for_update(of=EduCourseware) if lock else query)).first()

    async def replace_shares(self, session, row: EduCourseware, class_ids: list[UUID], user):
        await session.exec(delete(EduCoursewareShare).where(EduCoursewareShare.courseware_id == row.id))
        session.add_all(EduCoursewareShare(org_id=row.org_id, courseware_id=row.id, class_id=class_id, created_by=user.user_id, updated_by=user.user_id) for class_id in class_ids)

    async def external_share(self, session, target_id, *, folder=False):
        share = EduCoursewareExternalShare
        target = share.folder_id if folder else share.courseware_id
        return (await session.exec(select(share).where(target == target_id))).first()

    @staticmethod
    def _share_targets(folder):
        if folder:
            return [(FolderShare, FolderShare.folder_id)], EduCoursewareExternalShare.folder_id
        return [
            (EduCoursewareShare, EduCoursewareShare.courseware_id),
            (EduCoursewareUserShare, EduCoursewareUserShare.courseware_id),
        ], EduCoursewareExternalShare.courseware_id

    async def my_shares(self, session, user, permission, now, page, page_size):
        share = EduCoursewareExternalShare
        courseware = EduCourseware
        file_scope = scoped_conditions(courseware, user, permission)
        if permission != "courseware:update" or resolve_effective_data_scope(user, permission) in (
            None, DATA_SCOPE_SELF, DATA_SCOPE_RELATED,
        ):
            file_scope.append(courseware.uploader_user_id == user.user_id)

        def shared_targets(model, name, folder, *scope):
            internal_targets, external_target = self._share_targets(folder)
            internal = or_(*(exists(select(grant.id).where(
                target == model.id, grant.org_id == model.org_id, grant.created_by == user.user_id,
            )) for grant, target in internal_targets))
            link_token = select(share.link_token).where(
                external_target == model.id, share.org_id == model.org_id,
                share.updated_by == user.user_id, or_(share.expires_at.is_(None), share.expires_at > now),
            ).scalar_subquery()
            return select(model.id, name.label("name"), literal(folder).label("folder"),
                          internal.label("internal"), link_token.label("link_token")).where(
                *scope, or_(internal, link_token.is_not(None)),
            )

        files = shared_targets(courseware, courseware.name, False, *file_scope)
        folders = shared_targets(Folder, Folder.folder_name, True, alive_condition(Folder), self._owned_folder(user))
        combined = files.union_all(folders).subquery()
        total = (await session.exec(select(func.count()).select_from(combined))).one()
        statement = select(*combined.c).order_by(combined.c.name, combined.c.id, combined.c.folder)
        rows = (await session.exec(statement.offset((page - 1) * page_size).limit(page_size))).mappings().all()
        return {"list": [dict(row) for row in rows], "total": total}

    async def revoke_my_share(self, session, row, user, *, folder, external):
        internal_targets, external_target = self._share_targets(folder)
        if external:
            share = EduCoursewareExternalShare
            await session.exec(delete(share).where(
                external_target == row.id, share.org_id == row.org_id, share.updated_by == user.user_id,
            ))
            return
        for grant, target in internal_targets:
            await session.exec(delete(grant).where(
                target == row.id, grant.org_id == row.org_id, grant.created_by == user.user_id,
            ))

    async def external_share_by_token(self, session, link_token, now):
        share = EduCoursewareExternalShare
        courseware = EduCourseware
        query = (
            select(share, Folder)
            .select_from(share)
            .outerjoin(Folder, and_(Folder.id == share.folder_id, Folder.org_id == share.org_id, alive_condition(Folder)))
            .outerjoin(courseware, and_(courseware.id == share.courseware_id, courseware.org_id == share.org_id,
                                       alive_condition(courseware)))
            .where(share.link_token == link_token, or_(share.expires_at.is_(None), share.expires_at > now),
                   or_(Folder.id.is_not(None), courseware.id.is_not(None)))
        )
        return (await session.exec(query)).first()

    async def external_share_files(self, session, share, folder, courseware_id, *, folder_ids=(), archive=False):
        from app.modules.file.models import STATUS_BOUND

        courseware = EduCourseware
        file = FileAttachment
        query = (
            select(courseware.name, file)
            .select_from(courseware)
            .join(file, and_(file.id == courseware.file_id, file.org_id == courseware.org_id,
                             file.business_id == courseware.id, file.business_type_code == courseware.__tablename__))
            .where(courseware.org_id == share.org_id, alive_condition(courseware),
                   file.status_code == STATUS_BOUND, file.scene_code == "courseware")
        )
        if folder is not None:
            query = query.where(courseware.folder_id.in_(folder_ids), courseware.course_id == folder.course_id)
            if archive:
                entries = query.with_only_columns(courseware.id, courseware.file_id, courseware.org_id, courseware.folder_id)
                return (await session.exec(entries.order_by(courseware.name, courseware.id))).all()
            if courseware_id is None:
                entries = query.with_only_columns(
                    courseware.id, courseware.name, file.original_file_name, courseware.folder_id,
                    file.file_size, file.extension, file.file_kind_code,
                )
                rows = (await session.exec(entries.order_by(courseware.name, courseware.id))).all()
                return [{"id": row.id, "name": row.name, "file_name": row.original_file_name, "folder_id": row.folder_id,
                         "file_size": row.file_size, "extension": row.extension, "file_kind": row.file_kind_code} for row in rows]
        else:
            query = query.where(courseware.id == share.courseware_id)
        if courseware_id is not None:
            query = query.where(courseware.id == courseware_id)
        return (await session.exec(query)).first()

    @staticmethod
    def _available_courses(user):
        # 复用课程关系提供器：可教课程及实际任课课程，避免只录了开课计划却无法上传课件。
        return select(EduCourse).where(
            EduCourse.is_active.is_(True), *scoped_conditions(EduCourse, user, "courseware:list"),
        )

    async def course_options(self, session, user):
        query = self._available_courses(user)
        return list((await session.exec(query.order_by(EduCourse.course_name))).all())

    async def class_options(self, session, user):
        scope = resolve_effective_data_scope(user, "courseware:list")
        query = select(EduClass).where(EduClass.deleted_at.is_(None), EduClass.is_active.is_(True))
        if scope in (DATA_SCOPE_RELATED, DATA_SCOPE_SELF):
            query = query.where(EduClass.id.in_(staff_class_ids(user)))
        else:
            query = query.where(*scoped_conditions(EduClass, user, "courseware:list"))
        return list((await session.exec(query.order_by(EduClass.class_name))).all())


courseware_repository = CoursewareRepository()
