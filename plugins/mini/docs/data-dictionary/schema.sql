-- 建表语句（设计态 v0.1，2026-10-06），由数据字典定义生成。
-- 每个租户一个 schema（t_<租户编号>），此处以本地默认租户 t_edu 为例；本文件仅用于评审与 AI 理解结构，正式基线由 Alembic 生成。

create schema if not exists t_edu;
create extension if not exists btree_gist;

-- 目标版本 PostgreSQL 18：主键默认值使用内置 uuidv7()。

create table public.auth_user (
    id                           uuid default uuidv7() not null,
    email                        varchar(255),
    mobile                       varchar(32),
    password_hash                varchar(255),
    is_active                    boolean default true not null,
    is_email_verified            boolean default false not null,
    password_changed_at          timestamptz,
    is_password_change_required  boolean default false not null,
    failed_login_count           integer default 0 not null,
    locked_until                 timestamptz,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_auth_user primary key (id)
);

create table public.auth_identity (
    id                           uuid default uuidv7() not null,
    auth_user_id                 uuid not null,
    provider                     varchar(64) not null,
    appid                        varchar(128) not null,
    external_user_no             varchar(128) not null,
    unionid                      varchar(128),
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_auth_identity primary key (id)
);

create table public.auth_password_history (
    id                           uuid default uuidv7() not null,
    auth_user_id                 uuid not null,
    password_hash                varchar(255) not null,
    created_at                   timestamptz default now() not null,
    constraint pk_auth_password_history primary key (id)
);

create table public.auth_tenant (
    id                           uuid default uuidv7() not null,
    tenant_no                    varchar(32) not null,
    tenant_name                  varchar(128) not null,
    schema_name                  varchar(63) not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_auth_tenant primary key (id)
);

create table public.auth_tenant_plugin (
    id                           uuid default uuidv7() not null,
    tenant_id                    uuid not null,
    plugin_key                   varchar(64) not null,
    installed_version            varchar(32),
    provisioning_status_code     varchar(64) not null,
    is_active                    boolean default true not null,
    enabled_at                   timestamptz,
    last_error_type              varchar(64),
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_auth_tenant_plugin primary key (id)
);

create table public.auth_membership (
    id                           uuid default uuidv7() not null,
    auth_user_id                 uuid not null,
    tenant_id                    uuid not null,
    last_entered_at              timestamptz,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_auth_membership primary key (id)
);

create table public.auth_login_log (
    id                           uuid default uuidv7() not null,
    auth_user_id                 uuid,
    login_name                   varchar(128),
    ip_address                   varchar(64),
    user_agent                   text,
    is_success                   boolean default false not null,
    message                      text,
    created_at                   timestamptz default now() not null,
    constraint pk_auth_login_log primary key (id)
);

create table t_edu.sys_org (
    id                           uuid default uuidv7() not null,
    org_no                       varchar(64) not null,
    org_name                     varchar(128) not null,
    org_type_code                varchar(64) not null,
    parent_id                    uuid,
    contact_name                 varchar(64),
    contact_phone                varchar(32),
    province                     varchar(64),
    city                         varchar(64),
    district                     varchar(64),
    address                      varchar(255),
    sort_no                      integer,
    is_active                    boolean default true not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_org primary key (id)
);

create table t_edu.sys_department (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    department_no                varchar(64) not null,
    department_name              varchar(128) not null,
    parent_id                    uuid,
    manager_user_id              uuid,
    sort_no                      integer,
    is_active                    boolean default true not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_department primary key (id)
);

create table t_edu.sys_setting (
    id                           uuid default uuidv7() not null,
    setting_key                  varchar(128) not null,
    setting_name                 varchar(128) not null,
    setting_value                varchar(2048),
    value_type_code              varchar(64) not null,
    setting_group_code           varchar(64),
    description                  varchar(512),
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_setting primary key (id)
);

create table t_edu.sys_user (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    auth_user_id                 uuid not null,
    display_name                 varchar(128) not null,
    avatar_url                   varchar(1024),
    department_id                uuid,
    org_access_mode_code         varchar(64) not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_user primary key (id)
);

create table t_edu.sys_user_org (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    user_id                      uuid not null,
    access_type_code             varchar(64) not null,
    is_primary                   boolean default false not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_user_org primary key (id)
);

create table t_edu.sys_role (
    id                           uuid default uuidv7() not null,
    role_no                      varchar(64) not null,
    role_name                    varchar(128) not null,
    description                  text,
    data_scope_code              varchar(64) not null,
    is_builtin                   boolean default false not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_role primary key (id)
);

create table t_edu.sys_user_role (
    id                           uuid default uuidv7() not null,
    user_id                      uuid not null,
    role_id                      uuid not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_user_role primary key (id)
);

create table t_edu.sys_permission (
    id                           uuid default uuidv7() not null,
    permission_key               varchar(128) not null,
    permission_name              varchar(128) not null,
    module_code                  varchar(64) not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_permission primary key (id)
);

create table t_edu.sys_role_permission (
    id                           uuid default uuidv7() not null,
    role_id                      uuid not null,
    permission_id                uuid not null,
    data_scope_code              varchar(64),
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_role_permission primary key (id)
);

create table t_edu.sys_menu (
    id                           uuid default uuidv7() not null,
    menu_key                     varchar(128) not null,
    menu_name                    varchar(128) not null,
    menu_type_code               varchar(64) not null,
    parent_id                    uuid,
    path                         varchar(255),
    component                    varchar(255),
    icon                         varchar(128),
    permission_id                uuid,
    is_external                  boolean default false not null,
    external_url                 varchar(1024),
    open_target_code             varchar(64),
    sort_no                      integer,
    is_visible                   boolean default true not null,
    is_active                    boolean default true not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_menu primary key (id)
);

create table t_edu.sys_role_menu (
    id                           uuid default uuidv7() not null,
    role_id                      uuid not null,
    menu_id                      uuid not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_role_menu primary key (id)
);

create table t_edu.sys_user_favorite (
    id                           uuid default uuidv7() not null,
    user_id                      uuid not null,
    menu_id                      uuid not null,
    sort_no                      integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_user_favorite primary key (id)
);

create table t_edu.sys_miniapp_menu (
    id                           uuid default uuidv7() not null,
    portal_code                  varchar(64) not null,
    menu_key                     varchar(128) not null,
    menu_name                    varchar(128) not null,
    group_key                    varchar(128),
    group_name                   varchar(128),
    path                         varchar(512),
    sort_no                      integer,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_miniapp_menu primary key (id)
);

create table t_edu.sys_user_miniapp_favorite (
    id                           uuid default uuidv7() not null,
    user_id                      uuid not null,
    miniapp_menu_id              uuid not null,
    sort_no                      integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_user_miniapp_favorite primary key (id)
);

create table t_edu.sys_role_miniapp_menu (
    id                           uuid default uuidv7() not null,
    role_id                      uuid not null,
    miniapp_menu_id              uuid not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_role_miniapp_menu primary key (id)
);

create table t_edu.sys_dict (
    id                           uuid default uuidv7() not null,
    dict_code                    varchar(64) not null,
    dict_name                    varchar(128) not null,
    description                  text,
    is_tenant_extensible         boolean default true not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_dict primary key (id)
);

create table t_edu.sys_dict_item (
    id                           uuid default uuidv7() not null,
    dict_id                      uuid not null,
    item_code                    varchar(64) not null,
    item_name                    varchar(128) not null,
    sort_no                      integer,
    is_builtin                   boolean default false not null,
    is_active                    boolean default true not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_sys_dict_item primary key (id)
);

create table t_edu.md_party (
    id                           uuid default uuidv7() not null,
    party_type_code              varchar(64) not null,
    display_name                 varchar(128) not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_md_party primary key (id)
);

create table t_edu.md_person (
    party_id                     uuid not null,
    full_name                    varchar(128) not null,
    gender_code                  varchar(64),
    birth_date                   date,
    user_id                      uuid,
    photo_file_id                uuid,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_md_person primary key (party_id)
);

create table t_edu.md_person_pii (
    id                           uuid default uuidv7() not null,
    party_id                     uuid not null,
    identity_type_code           varchar(64) not null,
    identity_no_encrypted        text not null,
    identity_no_hash             varchar(128) not null,
    identity_no_masked           varchar(64),
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_md_person_pii primary key (id)
);

create table t_edu.md_person_contact (
    id                           uuid default uuidv7() not null,
    party_id                     uuid not null,
    contact_type_code            varchar(64) not null,
    contact_value                varchar(512) not null,
    contact_value_hash           varchar(128),
    purpose_code                 varchar(64),
    is_primary                   boolean default false not null,
    is_verified                  boolean default false not null,
    verified_at                  timestamptz,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_md_person_contact primary key (id)
);

create table t_edu.md_organization (
    party_id                     uuid not null,
    legal_name                   varchar(128) not null,
    credit_no                    varchar(64),
    organization_type_code       varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_md_organization primary key (party_id)
);

create table t_edu.hr_employee_bank_account (
    id                           uuid default uuidv7() not null,
    party_id                     uuid not null,
    account_name                 varchar(128) not null,
    account_no_encrypted         text not null,
    account_no_masked            varchar(64),
    bank_name                    varchar(128),
    is_primary                   boolean default false not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_hr_employee_bank_account primary key (id)
);

create table t_edu.edu_academic_year (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    academic_year_no             varchar(64) not null,
    start_date                   date not null,
    end_date                     date not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_academic_year primary key (id)
);

create table t_edu.edu_term (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    academic_year_id             uuid not null,
    term_name                    varchar(128) not null,
    term_no                      integer not null,
    start_date                   date not null,
    end_date                     date not null,
    teaching_weeks               integer,
    is_current                   boolean default false not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_term primary key (id)
);

create table t_edu.edu_time_slot (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    slot_name                    varchar(128) not null,
    sort_no                      integer not null,
    start_time                   time not null,
    end_time                     time not null,
    slot_type_code               varchar(64) not null,
    is_schedulable               boolean default false not null,
    is_teaching                  boolean default false not null,
    is_shown_in_timetable        boolean default false not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_time_slot primary key (id)
);

create table t_edu.edu_room (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    room_no                      varchar(64) not null,
    room_name                    varchar(128) not null,
    room_type_code               varchar(64) not null,
    capacity                     integer,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_room primary key (id)
);

create table t_edu.edu_major (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    major_no                     varchar(64) not null,
    major_name                   varchar(128) not null,
    department_id                uuid,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_major primary key (id)
);

create table t_edu.edu_course (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    course_no                    varchar(64) not null,
    course_name                  varchar(128) not null,
    major_id                     uuid,
    course_type_code             varchar(64) not null,
    is_lab_required              boolean default false not null,
    default_consecutive_periods  integer,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_course primary key (id)
);

create table t_edu.edu_student (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    party_id                     uuid not null,
    student_no                   varchar(64) not null,
    admission_date               date,
    status_code                  varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_student primary key (id)
);

create table t_edu.edu_registration (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    student_id                   uuid not null,
    registration_no              varchar(64),
    cohort                       integer not null,
    major_id                     uuid,
    study_years                  integer,
    study_mode_code              varchar(64),
    status_code                  varchar(64) not null,
    valid_from                   date not null,
    valid_to                     date,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_registration primary key (id)
);

create table t_edu.edu_registration_change (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    registration_id              uuid not null,
    change_type_code             varchar(64) not null,
    effective_date               date not null,
    from_class_id                uuid,
    to_class_id                  uuid,
    from_major_id                uuid,
    to_major_id                  uuid,
    reason                       text,
    wf_instance_id               uuid,
    status_code                  varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_registration_change primary key (id)
);

create table t_edu.edu_grad_exit (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    student_id                   uuid not null,
    date_of_leaving              date not null,
    leaving_type                 varchar(32) not null,
    destination                  varchar(255),
    leaving_certificate_number   varchar(128),
    reason_for_leaving           text not null,
    status                       varchar(32) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_grad_exit primary key (id)
);

create table t_edu.edu_grad_asset_check (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    exit_id                      uuid not null,
    student_id                   uuid not null,
    class_id                     uuid,
    class_name_snapshot          varchar(128),
    dorm_assignment_id           uuid,
    dorm_room_snapshot           varchar(255),
    has_dormitory_assignment     boolean default false not null,
    status_code                  varchar(64) not null,
    result_code                  varchar(64),
    wf_instance_id               uuid,
    homeroom_approved_at         timestamptz,
    homeroom_approved_by         uuid,
    inspected_at                 timestamptz,
    inspected_by                 uuid,
    inspection_note              text,
    completed_at                 timestamptz,
    completed_by                 uuid,
    version_no                   integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_grad_asset_check primary key (id)
);

create table t_edu.edu_grad_asset_check_line (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    check_id                     uuid not null,
    source_code                  varchar(64) not null,
    source_id                    uuid,
    category_code                varchar(64) not null,
    item_no_snapshot             varchar(64),
    item_name_snapshot           varchar(128) not null,
    specification_snapshot       varchar(255),
    quantity                     numeric(18,3) not null,
    unit_name_snapshot           varchar(32) not null,
    result_code                  varchar(64) not null,
    is_blocking                  boolean default false not null,
    note                         text,
    inspected_at                 timestamptz,
    inspected_by                 uuid,
    sort_no                      integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_grad_asset_check_line primary key (id),
    constraint ck_edu_grad_asset_check_line_quantity_positive check (quantity > 0)
);

create table t_edu.edu_grad_asset_check_action (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    check_id                     uuid not null,
    event_code                   varchar(64) not null,
    actor_user_id                uuid,
    actor_name_snapshot          varchar(128),
    note                         text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_grad_asset_check_action primary key (id)
);

create table t_edu.edu_class (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    class_no                     varchar(64) not null,
    class_name                   varchar(128) not null,
    cohort                       integer not null,
    grade_level                  integer,
    class_type_code              varchar(64) not null,
    default_room_id              uuid,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_class primary key (id)
);

create table t_edu.edu_class_major (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    class_id                     uuid not null,
    major_id                     uuid not null,
    is_primary                   boolean default false not null,
    study_mode_code              varchar(64),
    group_name                   varchar(128),
    group_size                   integer,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_class_major primary key (id)
);

create table t_edu.edu_class_member (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    class_id                     uuid not null,
    student_id                   uuid not null,
    member_role_code             varchar(64) not null,
    valid_from                   date not null,
    valid_to                     date,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_class_member primary key (id)
);

create table t_edu.edu_class_head_teacher (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    class_id                     uuid not null,
    teacher_id                   uuid not null,
    valid_from                   date not null,
    valid_to                     date,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_class_head_teacher primary key (id)
);

create table t_edu.edu_teacher (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    party_id                     uuid not null,
    teacher_no                   varchar(64) not null,
    department_id                uuid,
    teacher_type_code            varchar(64) not null,
    title_code                   varchar(64),
    education_level_code         varchar(64),
    hire_date                    date,
    employment_status_code       varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_teacher primary key (id)
);

create table t_edu.edu_teacher_course (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    teacher_id                   uuid not null,
    course_id                    uuid not null,
    capability_code              varchar(64) not null,
    is_preferred                 boolean default false not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_teacher_course primary key (id)
);

create table t_edu.edu_teacher_schedule_profile (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    teacher_id                   uuid not null,
    can_teach_offline            boolean default false not null,
    can_teach_online             boolean default false not null,
    max_online_classes           integer,
    max_weekly_periods           integer,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_teacher_schedule_profile primary key (id)
);

create table t_edu.edu_teacher_unavailable (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    term_id                      uuid not null,
    teacher_id                   uuid not null,
    weekday                      integer not null,
    time_slot_id                 uuid not null,
    reason                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_teacher_unavailable primary key (id)
);

create table t_edu.edu_course_offering (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    offering_no                  varchar(64) not null,
    term_id                      uuid not null,
    class_id                     uuid not null,
    course_id                    uuid not null,
    class_major_id               uuid,
    target_scope_code            varchar(64) not null,
    weekly_periods               integer,
    total_periods                integer,
    delivery_mode_code           varchar(64) not null,
    joint_group_no               varchar(64),
    is_lab_required              boolean,
    consecutive_periods          integer,
    fixed_room_id                uuid,
    priority                     integer,
    status_code                  varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_course_offering primary key (id)
);

create table t_edu.edu_offering_teacher (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    offering_id                  uuid not null,
    teacher_id                   uuid not null,
    teacher_role_code            varchar(64) not null,
    valid_from                   date not null,
    valid_to                     date,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_offering_teacher primary key (id)
);

create table t_edu.edu_scheduling_rule (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    term_id                      uuid not null,
    rule_no                      varchar(64) not null,
    rule_name                    varchar(128) not null,
    rule_type_code               varchar(64) not null,
    weight                       integer,
    description                  text,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_scheduling_rule primary key (id)
);

create table t_edu.edu_schedule_plan (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    term_id                      uuid not null,
    plan_no                      varchar(64) not null,
    plan_name                    varchar(128) not null,
    version_no                   integer not null,
    status_code                  varchar(64) not null,
    is_current                   boolean default false not null,
    description                  text,
    published_at                 timestamptz,
    published_by                 uuid,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_schedule_plan primary key (id)
);

create table t_edu.edu_schedule_entry (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    plan_id                      uuid not null,
    offering_id                  uuid not null,
    weekday                      integer not null,
    start_slot_id                uuid not null,
    consecutive_periods          integer not null,
    room_id                      uuid,
    week_pattern_code            varchar(64) not null,
    source_code                  varchar(64) not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_schedule_entry primary key (id)
);

create table t_edu.edu_schedule_change (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    change_no                    varchar(64) not null,
    change_type_code             varchar(64) not null,
    original_entry_id            uuid not null,
    original_date                date not null,
    target_entry_id              uuid,
    target_date                  date,
    applicant_teacher_id         uuid not null,
    counterpart_teacher_id       uuid,
    reason                       text,
    status_code                  varchar(64) not null,
    submitted_at                 timestamptz,
    counterpart_confirmed_at     timestamptz,
    wf_instance_id               uuid,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_schedule_change primary key (id)
);

create table t_edu.edu_attendance_session (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    session_type_code            varchar(64) not null,
    session_date                 date not null,
    schedule_entry_id            uuid,
    class_id                     uuid not null,
    time_slot_id                 uuid,
    taken_by                     uuid not null,
    taken_at                     timestamptz not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_attendance_session primary key (id)
);

create table t_edu.edu_attendance_record (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    session_id                   uuid not null,
    student_id                   uuid not null,
    attendance_status_code       varchar(64) not null,
    leave_request_id             uuid,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_attendance_record primary key (id)
);

create table t_edu.edu_leave_request (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    request_no                   varchar(64) not null,
    student_id                   uuid not null,
    class_id                     uuid not null,
    class_name_snapshot          varchar(128),
    leave_type_code              varchar(64) not null,
    from_at                      timestamptz not null,
    to_at                        timestamptz not null,
    leave_days                   numeric(18,3) not null,
    reason                       text,
    applicant_type_code          varchar(64) not null,
    applicant_user_id            uuid not null,
    status_code                  varchar(64) not null,
    returned_at                  timestamptz,
    wf_instance_id               uuid,
    attachment_file_id           uuid,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_leave_request primary key (id)
);

create table t_edu.edu_exam (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    term_id                      uuid not null,
    exam_type_code               varchar(64) not null,
    exam_name                    varchar(128) not null,
    start_date                   date,
    end_date                     date,
    scope_code                   varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_exam primary key (id)
);

create table t_edu.edu_score_sheet (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    sheet_no                     varchar(64) not null,
    offering_id                  uuid not null,
    exam_id                      uuid not null,
    teacher_id                   uuid,
    full_score                   numeric(18,2) not null,
    source_code                  varchar(64) not null,
    status_code                  varchar(64) not null,
    submitted_at                 timestamptz,
    published_at                 timestamptz,
    import_batch_id              uuid,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_score_sheet primary key (id)
);

create table t_edu.edu_score (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    sheet_id                     uuid not null,
    student_id                   uuid not null,
    score_value                  numeric(18,2),
    score_level_code             varchar(64),
    is_absent                    boolean default false not null,
    is_makeup                    boolean default false not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_score primary key (id)
);

create table t_edu.edu_score_level_rule (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    level_code                   varchar(64) not null,
    level_label                  varchar(128),
    min_score                    numeric(18,2) not null,
    max_score                    numeric(18,2) not null,
    valid_from                   date not null,
    valid_to                     date,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_score_level_rule primary key (id)
);

create table t_edu.edu_score_history (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    score_id                     uuid not null,
    old_score_value              numeric(18,2),
    new_score_value              numeric(18,2),
    reason                       text not null,
    actor_user_id                uuid not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    constraint pk_edu_score_history primary key (id)
);

create table t_edu.edu_guardian (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    party_id                     uuid not null,
    occupation                   varchar(128),
    work_unit                    varchar(255),
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_guardian primary key (id)
);

create table t_edu.edu_student_guardian (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    student_party_id             uuid not null,
    guardian_id                  uuid not null,
    relation_code                varchar(64) not null,
    valid_from                   date not null,
    valid_to                     date,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_student_guardian primary key (id)
);

create table t_edu.edu_guardian_binding (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    binding_no                   varchar(64) not null,
    student_id                   uuid not null,
    applicant_user_id            uuid not null,
    claimed_relation_code        varchar(64) not null,
    request_note                 text,
    status_code                  varchar(64) not null,
    reviewed_by                  uuid,
    reviewed_at                  timestamptz,
    reject_reason                text,
    unbound_by                   uuid,
    unbound_at                   timestamptz,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_guardian_binding primary key (id)
);

create table t_edu.edu_lesson_evaluation_template (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    template_name                varchar(128) not null,
    description                  text,
    dimension_config             jsonb not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_lesson_evaluation_template primary key (id)
);

create table t_edu.edu_lesson_evaluation_task (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    task_no                      varchar(64) not null,
    evaluation_type_code         varchar(64) not null,
    schedule_entry_id            uuid not null,
    scheduled_date               date not null,
    teacher_id                   uuid not null,
    template_id                  uuid not null,
    template_snapshot            jsonb,
    deadline_at                  timestamptz,
    status_code                  varchar(64) not null,
    published_at                 timestamptz,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_lesson_evaluation_task primary key (id)
);

create table t_edu.edu_lesson_evaluation_assignment (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    task_id                      uuid not null,
    evaluator_user_id            uuid not null,
    total_score                  numeric(18,2),
    score_level_code             varchar(64),
    highlights                   text,
    issues                       text,
    suggestions                  text,
    status_code                  varchar(64) not null,
    submitted_at                 timestamptz,
    reviewed_by                  uuid,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_lesson_evaluation_assignment primary key (id)
);

create table t_edu.edu_lesson_evaluation_score (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    assignment_id                uuid not null,
    dimension_key                varchar(128) not null,
    dimension_name_snapshot      varchar(128),
    score_value                  numeric(18,2) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_lesson_evaluation_score primary key (id)
);

create table t_edu.edu_survey (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    month_start_date             date not null,
    class_id                     uuid not null,
    title                        varchar(256) not null,
    deadline_at                  timestamptz,
    status_code                  varchar(64) not null,
    published_at                 timestamptz,
    closed_at                    timestamptz,
    last_reminded_at             timestamptz,
    reminder_count               integer,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_survey primary key (id)
);

create table t_edu.edu_survey_item (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    survey_id                    uuid not null,
    course_id                    uuid not null,
    teacher_id                   uuid not null,
    course_name_snapshot         varchar(128),
    teacher_name_snapshot        varchar(128),
    sort_no                      integer,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_survey_item primary key (id)
);

create table t_edu.edu_survey_participant (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    survey_id                    uuid not null,
    student_id                   uuid not null,
    first_seen_at                timestamptz,
    last_notified_at             timestamptz,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_survey_participant primary key (id)
);

create table t_edu.edu_survey_submission (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    survey_id                    uuid not null,
    respondent_user_id           uuid,
    identity_mode_code           varchar(64) not null,
    submitted_at                 timestamptz not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_survey_submission primary key (id)
);

create table t_edu.edu_survey_answer (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    submission_id                uuid not null,
    item_id                      uuid not null,
    rating_code                  varchar(64) not null,
    explanation                  text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_survey_answer primary key (id)
);

create table t_edu.edu_lesson_plan_check_task (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    title                        varchar(256) not null,
    month                        date not null,
    deadline_at                  timestamptz not null,
    status_code                  varchar(64) not null,
    teacher_count                integer default 0 not null,
    expected_count               integer default 0 not null,
    snapshot_at                  timestamptz,
    published_at                 timestamptz,
    published_by                 uuid,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_lesson_plan_check_task primary key (id)
);

create table t_edu.edu_lesson_plan_task_teacher (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    task_id                      uuid not null,
    teacher_id                   uuid not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_lesson_plan_task_teacher primary key (id)
);

create table t_edu.edu_lesson_plan_assignment (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    task_id                      uuid not null,
    teacher_id                   uuid not null,
    teacher_user_id              uuid not null,
    department_id                uuid,
    teacher_name_snapshot        varchar(128),
    department_name_snapshot     varchar(128),
    expected_count               integer default 0 not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_lesson_plan_assignment primary key (id)
);

create table t_edu.edu_lesson_plan_requirement (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    task_id                      uuid not null,
    assignment_id                uuid not null,
    teacher_id                   uuid not null,
    schedule_entry_id            uuid not null,
    offering_id                  uuid not null,
    lesson_date                  date not null,
    weekday                      integer not null,
    consecutive_periods          integer not null,
    course_name_snapshot         varchar(128),
    class_name_snapshot          varchar(128),
    slot_name_snapshot           varchar(128),
    status_code                  varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_lesson_plan_requirement primary key (id)
);

create table t_edu.edu_lesson_plan_submission (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    requirement_id               uuid not null,
    version_no                   integer not null,
    submit_note                  text,
    status_code                  varchar(64) not null,
    submitted_at                 timestamptz not null,
    submitted_by                 uuid not null,
    reviewed_at                  timestamptz,
    reviewed_by                  uuid,
    reject_reason                text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_lesson_plan_submission primary key (id)
);

create table t_edu.edu_homework_task (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    offering_id                  uuid not null,
    course_id                    uuid not null,
    class_id                     uuid not null,
    teacher_id                   uuid not null,
    teacher_user_id              uuid not null,
    title                        varchar(256) not null,
    description                  text not null,
    course_name_snapshot         varchar(128),
    class_name_snapshot          varchar(128),
    teacher_name_snapshot        varchar(128),
    deadline_at                  timestamptz not null,
    status_code                  varchar(64) not null,
    student_count                integer default 0 not null,
    published_at                 timestamptz not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_homework_task primary key (id)
);

create table t_edu.edu_homework_recipient (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    task_id                      uuid not null,
    student_id                   uuid not null,
    student_user_id              uuid,
    student_no_snapshot          varchar(64),
    student_name_snapshot        varchar(128),
    status_code                  varchar(64) not null,
    is_sampled                   boolean default false not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_homework_recipient primary key (id)
);

create table t_edu.edu_homework_submission (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    recipient_id                 uuid not null,
    version_no                   integer not null,
    submit_note                  text,
    submitted_at                 timestamptz not null,
    submitted_by                 uuid not null,
    reviewed_at                  timestamptz,
    reviewed_by                  uuid,
    teacher_comment              text,
    score_level_code             varchar(64),
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_homework_submission primary key (id)
);

create table t_edu.edu_homeroom_ledger (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    class_id                     uuid not null,
    teacher_id                   uuid not null,
    class_name_snapshot          varchar(128),
    teacher_name_snapshot        varchar(1024),
    record_date                  date not null,
    ledger_type_code             varchar(64) not null,
    item_key                     varchar(128),
    item_name_snapshot           varchar(128),
    score                        numeric(18,2) not null,
    note                         text,
    source_code                  varchar(64) not null,
    recorder_name_snapshot       varchar(128),
    request_id                   uuid not null,
    version                      integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_homeroom_ledger primary key (id)
);

create table t_edu.edu_homeroom_performance (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    month                        date not null,
    class_id                     uuid not null,
    teacher_id                   uuid not null,
    class_no_snapshot            varchar(64),
    class_name_snapshot          varchar(128),
    teacher_name_snapshot        varchar(1024),
    category_code                varchar(64) not null,
    remark                       text,
    version                      integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_homeroom_performance primary key (id)
);

create table t_edu.edu_homeroom_base_allowance_rule (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    base_student_count           integer default 0 not null,
    minimum_allowance_amount     numeric(18,2) not null,
    excess_student_amount        numeric(18,2) not null,
    work_study_student_amount    numeric(18,2) not null,
    version                      integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_homeroom_base_allowance_rule primary key (id)
);

create table t_edu.edu_homeroom_base_allowance (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    month                        date not null,
    count_date                   date not null,
    class_id                     uuid not null,
    teacher_id                   uuid not null,
    class_no_snapshot            varchar(64),
    class_name_snapshot          varchar(128),
    teacher_name_snapshot        varchar(1024),
    category_code                varchar(64) not null,
    class_size                   integer not null,
    enrolled_count               integer default 0 not null,
    work_study_count             integer default 0 not null,
    rule_snapshot                jsonb,
    class_allowance_amount       numeric(18,2) not null,
    student_allowance_amount     numeric(18,2) not null,
    base_allowance_amount        numeric(18,2) not null,
    remark                       text,
    version                      integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_homeroom_base_allowance primary key (id)
);

create table t_edu.edu_homeroom_performance_allowance_rule (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    a_amount                     numeric(18,2) not null,
    b_amount                     numeric(18,2) not null,
    c_amount                     numeric(18,2) not null,
    version                      integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_homeroom_performance_allowance_rule primary key (id)
);

create table t_edu.edu_homeroom_allowance (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    month                        date not null,
    class_id                     uuid not null,
    teacher_id                   uuid not null,
    class_no_snapshot            varchar(64),
    class_name_snapshot          varchar(128),
    teacher_name_snapshot        varchar(1024),
    category_code                varchar(64) not null,
    base_allowance_id            uuid not null,
    base_allowance_version       integer,
    performance_id               uuid not null,
    performance_version          integer,
    performance_score            numeric(18,2) not null,
    performance_rank             integer not null,
    cohort_count                 integer default 0 not null,
    performance_level_code       varchar(64) not null,
    base_allowance_amount        numeric(18,2) not null,
    performance_allowance_amount numeric(18,2) not null,
    rule_snapshot                jsonb,
    other_amount                 numeric(18,2) not null,
    adjustment_amount            numeric(18,2) not null,
    payable_amount               numeric(18,2) not null,
    remark                       text,
    calculated_at                timestamptz not null,
    version                      integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_homeroom_allowance primary key (id)
);

create table t_edu.edu_adm_teacher (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    party_id                     uuid not null,
    teacher_no                   varchar(64) not null,
    employment_type_code         varchar(64) not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_adm_teacher primary key (id)
);

create table t_edu.edu_adm_work_log (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    teacher_id                   uuid not null,
    punched_at                   timestamptz not null,
    location                     varchar(255),
    description                  text not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_adm_work_log primary key (id)
);

create table t_edu.edu_adm_settlement (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    teacher_id                   uuid not null,
    period_start                 date not null,
    period_end                   date not null,
    base_per_student_snapshot    numeric(18,2) not null,
    reduction_factor_snapshot    numeric(9,4) not null,
    student_count                integer default 0 not null,
    paid_count                   integer default 0 not null,
    commission_amount            numeric(18,2) not null,
    adjustment_amount            numeric(18,2) not null,
    total_amount                 numeric(18,2) not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_adm_settlement primary key (id)
);

create table t_edu.edu_adm_settlement_line (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    settlement_id                uuid not null,
    student_id                   uuid not null,
    student_no_snapshot          varchar(64) not null,
    student_name_snapshot        varchar(128) not null,
    has_bill_snapshot            boolean default false not null,
    is_paid_snapshot             boolean default false not null,
    tuition_reduction_snapshot   numeric(18,2) not null,
    commission_amount            numeric(18,2) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_adm_settlement_line primary key (id)
);

create table t_edu.edu_adm_campaign (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    academic_year_id             uuid not null,
    campaign_name                varchar(128) not null,
    introduction                 text,
    start_date                   date not null,
    end_date                     date not null,
    status_code                  varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_adm_campaign primary key (id)
);

create table t_edu.edu_adm_campaign_quota (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    campaign_id                  uuid not null,
    major_id                     uuid not null,
    study_mode_code              varchar(64),
    quota                        integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_adm_campaign_quota primary key (id)
);

create table t_edu.adm_lead (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    lead_no                      varchar(64) not null,
    campaign_id                  uuid not null,
    party_id                     uuid,
    display_name                 varchar(128) not null,
    contact_phone_encrypted      text,
    contact_phone_hash           varchar(128),
    source_school_id             uuid,
    channel_code                 varchar(64) not null,
    intended_major_id            uuid,
    advisor_user_id              uuid,
    status_code                  varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_adm_lead primary key (id)
);

create table t_edu.adm_follow_up (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    lead_id                      uuid not null,
    follow_up_type_code          varchar(64) not null,
    followed_at                  timestamptz not null,
    followed_by                  uuid not null,
    content                      text,
    next_follow_up_date          date,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_adm_follow_up primary key (id)
);

create table t_edu.edu_adm_application (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    application_no               varchar(64) not null,
    lead_id                      uuid,
    campaign_id                  uuid not null,
    major_id                     uuid not null,
    party_id                     uuid not null,
    teacher_id                   uuid,
    term_id                      uuid,
    batch_name                   varchar(128),
    residence_type_code          varchar(64),
    category_code                varchar(64),
    is_payment_confirmed         boolean default false not null,
    requested_tuition_reduction  numeric(18,2) not null,
    applied_at                   timestamptz not null,
    status_code                  varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_edu_adm_application primary key (id)
);

create table t_edu.adm_offer (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    offer_no                     varchar(64) not null,
    application_id               uuid not null,
    major_id                     uuid not null,
    offered_at                   timestamptz not null,
    offer_status_code            varchar(64) not null,
    student_id                   uuid,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_adm_offer primary key (id)
);

create table t_edu.fee_item (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    item_no                      varchar(64) not null,
    item_name                    varchar(128) not null,
    item_type_code               varchar(64) not null,
    is_refundable                boolean default false not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_fee_item primary key (id)
);

create table t_edu.fee_standard (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    fee_item_id                  uuid not null,
    major_id                     uuid,
    cohort                       integer,
    grade_level                  integer,
    study_mode_code              varchar(64),
    amount                       numeric(18,2) not null,
    currency_code                varchar(64) not null,
    billing_cycle_code           varchar(64) not null,
    valid_from                   date not null,
    valid_to                     date,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_fee_standard primary key (id)
);

create table t_edu.fee_bill (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    bill_no                      varchar(64) not null,
    student_id                   uuid not null,
    term_id                      uuid,
    academic_year_id             uuid,
    bill_date                    date not null,
    due_date                     date,
    total_amount                 numeric(18,2) not null,
    waived_amount                numeric(18,2) not null,
    paid_amount                  numeric(18,2) not null,
    currency_code                varchar(64) not null,
    status_code                  varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_fee_bill primary key (id)
);

create table t_edu.fee_bill_line (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    bill_id                      uuid not null,
    line_no                      integer not null,
    fee_item_id                  uuid not null,
    fee_standard_id              uuid,
    amount_snapshot              numeric(18,2) not null,
    waived_amount                numeric(18,2) not null,
    paid_amount                  numeric(18,2) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_fee_bill_line primary key (id)
);

create table t_edu.fee_waiver (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    waiver_no                    varchar(64) not null,
    bill_line_id                 uuid not null,
    waiver_type_code             varchar(64) not null,
    amount                       numeric(18,2) not null,
    reason                       text,
    wf_instance_id               uuid,
    status_code                  varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_fee_waiver primary key (id)
);

create table t_edu.fee_payment (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    payment_no                   varchar(64) not null,
    student_id                   uuid not null,
    payer_name                   varchar(128),
    amount                       numeric(18,2) not null,
    currency_code                varchar(64) not null,
    pay_method_code              varchar(64) not null,
    channel_trade_no             varchar(128),
    paid_at                      timestamptz not null,
    status_code                  varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_fee_payment primary key (id)
);

create table t_edu.fee_payment_allocation (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    payment_id                   uuid not null,
    bill_line_id                 uuid not null,
    amount                       numeric(18,2) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_fee_payment_allocation primary key (id)
);

create table t_edu.fee_refund (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    refund_no                    varchar(64) not null,
    payment_id                   uuid not null,
    bill_line_id                 uuid not null,
    amount                       numeric(18,2) not null,
    reason                       text,
    wf_instance_id               uuid,
    refunded_at                  timestamptz,
    status_code                  varchar(64) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_fee_refund primary key (id)
);

create table t_edu.md_item_category (
    id                           uuid default uuidv7() not null,
    category_name                varchar(128) not null,
    parent_id                    uuid,
    description                  text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_md_item_category primary key (id)
);

create table t_edu.md_item (
    id                           uuid default uuidv7() not null,
    item_no                      varchar(64) not null,
    item_name                    varchar(128) not null,
    category_id                  uuid,
    specification                varchar(128),
    unit_code                    varchar(64) not null,
    sub_unit_code                varchar(64),
    unit_price                   numeric(18,2),
    default_supplier_id          uuid,
    is_lot_controlled            boolean default false not null,
    shelf_life_days              integer,
    min_quantity                 numeric(18,3),
    max_quantity                 numeric(18,3),
    is_active                    boolean default true not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_md_item primary key (id)
);

create table t_edu.md_supplier_category (
    id                           uuid default uuidv7() not null,
    category_name                varchar(128) not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_md_supplier_category primary key (id)
);

create table t_edu.md_supplier (
    id                           uuid default uuidv7() not null,
    supplier_no                  varchar(64) not null,
    party_id                     uuid not null,
    category_id                  uuid,
    contact_name                 varchar(64),
    contact_phone                varchar(32),
    settlement_method_code       varchar(64),
    settlement_cycle_code        varchar(64),
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_md_supplier primary key (id)
);

create table t_edu.md_supplier_bank_account (
    id                           uuid default uuidv7() not null,
    supplier_id                  uuid not null,
    account_name                 varchar(128) not null,
    account_no_encrypted         text not null,
    account_no_masked            varchar(64),
    bank_name                    varchar(128),
    is_primary                   boolean default false not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_md_supplier_bank_account primary key (id)
);

create table t_edu.inv_warehouse (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    warehouse_no                 varchar(64) not null,
    warehouse_name               varchar(128) not null,
    warehouse_type_code          varchar(64) not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_inv_warehouse primary key (id)
);

create table t_edu.inv_item_warehouse_setting (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    item_id                      uuid not null,
    warehouse_id                 uuid not null,
    min_quantity                 numeric(18,3) not null,
    max_quantity                 numeric(18,3) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_inv_item_warehouse_setting primary key (id)
);

create table t_edu.inv_lot (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    item_id                      uuid not null,
    lot_no                       varchar(64) not null,
    production_date              date,
    expiry_date                  date,
    supplier_id                  uuid,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_inv_lot primary key (id)
);

create table t_edu.inv_stock_balance (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    item_id                      uuid not null,
    warehouse_id                 uuid not null,
    lot_id                       uuid,
    stock_status_code            varchar(64) not null,
    owner_party_id               uuid,
    quantity                     numeric(18,3) not null,
    reserved_quantity            numeric(18,3) not null,
    version_no                   integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_inv_stock_balance primary key (id)
);

create table t_edu.inv_stock_transaction (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    transaction_no               varchar(64) not null,
    transaction_type_code        varchar(64) not null,
    item_id                      uuid not null,
    from_warehouse_id            uuid,
    to_warehouse_id              uuid,
    lot_id                       uuid,
    from_stock_status_code       varchar(64),
    to_stock_status_code         varchar(64),
    quantity                     numeric(18,3) not null,
    stock_order_id               uuid not null,
    stock_order_line_id          uuid not null,
    occurred_at                  timestamptz not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_inv_stock_transaction primary key (id)
);

create table t_edu.inv_stock_order_type (
    id                           uuid default uuidv7() not null,
    type_no                      varchar(64) not null,
    type_name                    varchar(128) not null,
    direction_code               varchar(64) not null,
    default_from_status_code     varchar(64),
    default_to_status_code       varchar(64),
    is_approval_required         boolean default false not null,
    wf_definition_id             uuid,
    required_field_config        jsonb,
    is_negative_allowed          boolean default false not null,
    is_builtin                   boolean default false not null,
    is_active                    boolean default true not null,
    sort_no                      integer,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_inv_stock_order_type primary key (id)
);

create table t_edu.inv_stock_order (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    order_no                     varchar(64) not null,
    order_type_id                uuid not null,
    status_code                  varchar(64) not null,
    business_date                date not null,
    from_warehouse_id            uuid,
    to_warehouse_id              uuid,
    counterparty_party_id        uuid,
    counterparty_name_snapshot   varchar(128),
    department_id                uuid,
    purpose                      text,
    reason                       text,
    handling_method_code         varchar(64),
    expected_return_date         date,
    source_doc_type_code         varchar(64),
    source_doc_id                uuid,
    reversal_of_order_id         uuid,
    total_amount                 numeric(18,2),
    currency_code                varchar(64),
    wf_instance_id               uuid,
    confirmed_at                 timestamptz,
    confirmed_by                 uuid,
    voided_at                    timestamptz,
    voided_by                    uuid,
    void_reason                  text,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_inv_stock_order primary key (id)
);

create table t_edu.inv_stock_order_line (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    stock_order_id               uuid not null,
    line_no                      integer not null,
    item_id                      uuid not null,
    lot_id                       uuid,
    from_warehouse_id            uuid,
    to_warehouse_id              uuid,
    from_stock_status_code       varchar(64),
    to_stock_status_code         varchar(64),
    quantity                     numeric(18,3) not null,
    unit_code                    varchar(64) not null,
    unit_price                   numeric(18,2),
    amount                       numeric(18,2),
    source_line_id               uuid,
    counted_quantity             numeric(18,3),
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_inv_stock_order_line primary key (id)
);

create table t_edu.inv_material_requisition (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    request_no                   varchar(64) not null,
    submission_batch_no          varchar(64) not null,
    warehouse_id                 uuid not null,
    applicant_user_id            uuid not null,
    applicant_name_snapshot      varchar(128),
    department_id                uuid,
    department_name_snapshot     varchar(128),
    purpose                      text not null,
    status_code                  varchar(64) not null,
    approval_note                text,
    approved_by                  uuid,
    approved_by_name_snapshot    varchar(128),
    approved_at                  timestamptz,
    rejected_by                  uuid,
    rejected_by_name_snapshot    varchar(128),
    rejected_at                  timestamptz,
    withdrawn_at                 timestamptz,
    issued_by                    uuid,
    issued_by_name_snapshot      varchar(128),
    issued_at                    timestamptz,
    stock_order_id               uuid,
    version_no                   integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_inv_material_requisition primary key (id)
);

create table t_edu.inv_material_requisition_line (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    requisition_id               uuid not null,
    line_no                      integer not null,
    item_id                      uuid not null,
    item_no_snapshot             varchar(64),
    item_name_snapshot           varchar(128),
    specification_snapshot       varchar(128),
    unit_code_snapshot           varchar(64) not null,
    quantity                     numeric(18,3) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    constraint pk_inv_material_requisition_line primary key (id),
    constraint ck_inv_material_requisition_line_quantity_positive check (quantity > 0)
);

create table t_edu.inv_material_requisition_event (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    requisition_id               uuid not null,
    event_type_code              varchar(64) not null,
    from_status_code             varchar(64),
    to_status_code               varchar(64) not null,
    note                         text,
    operator_user_id             uuid not null,
    operator_name_snapshot       varchar(128) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    constraint pk_inv_material_requisition_event primary key (id)
);

create table t_edu.asset_location (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    location_no                  varchar(64) not null,
    location_name                varchar(128) not null,
    location_type_code           varchar(64) not null,
    parent_id                    uuid,
    default_department_id        uuid,
    default_custodian_user_id    uuid,
    is_active                    boolean default true not null,
    version_no                   integer not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_asset_location primary key (id)
);

create table t_edu.asset_location_item (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    location_id                  uuid not null,
    item_id                      uuid not null,
    asset_type_code              varchar(64) not null,
    quantity                     numeric(18,3) not null,
    unit_code_snapshot           varchar(64) not null,
    department_id                uuid,
    custodian_user_id            uuid,
    status_code                  varchar(64) not null,
    registration_status_code     varchar(64) not null,
    registered_at                timestamptz,
    registered_by                uuid,
    voided_at                    timestamptz,
    voided_by                    uuid,
    void_reason                  text,
    version_no                   integer not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_asset_location_item primary key (id),
    constraint ck_asset_location_item_quantity_nonnegative check (quantity >= 0)
);

create table t_edu.asset_register (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    asset_no                     varchar(64) not null,
    item_id                      uuid not null,
    asset_type_code              varchar(64) not null,
    serial_no                    varchar(64),
    location_id                  uuid not null,
    department_id                uuid,
    custodian_user_id            uuid,
    status_code                  varchar(64) not null,
    acquired_date                date,
    original_amount              numeric(18,2),
    registration_status_code     varchar(64) not null,
    registered_at                timestamptz,
    registered_by                uuid,
    voided_at                    timestamptz,
    voided_by                    uuid,
    void_reason                  text,
    version_no                   integer not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_asset_register primary key (id),
    constraint ck_asset_register_original_amount_nonnegative check (original_amount is null or original_amount >= 0)
);

create table t_edu.asset_handover (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    handover_no                  varchar(64) not null,
    source_type_code             varchar(64) not null,
    source_id                    uuid,
    transferor_user_id           uuid,
    transferor_name_snapshot     varchar(128) not null,
    status_code                  varchar(64) not null,
    submitted_at                 timestamptz,
    submitted_by                 uuid,
    completed_at                 timestamptz,
    completed_by                 uuid,
    voided_at                    timestamptz,
    voided_by                    uuid,
    void_reason                  text,
    version_no                   integer not null,
    remark                       text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_asset_handover primary key (id)
);

create table t_edu.asset_handover_line (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    handover_id                  uuid not null,
    asset_register_id            uuid,
    location_item_id             uuid,
    asset_no_snapshot            varchar(64),
    asset_name_snapshot          varchar(128) not null,
    specification_snapshot       varchar(255),
    quantity                     numeric(18,3) not null,
    unit_code_snapshot           varchar(64) not null,
    disposition_code             varchar(64) not null,
    from_location_id             uuid not null,
    from_department_id           uuid,
    from_custodian_user_id       uuid,
    to_location_id               uuid not null,
    to_department_id             uuid not null,
    to_custodian_user_id         uuid,
    status_code                  varchar(64) not null,
    rejection_reason             text,
    confirmed_at                 timestamptz,
    confirmed_by                 uuid,
    sort_no                      integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_asset_handover_line primary key (id),
    constraint ck_asset_handover_line_one_target check ((asset_register_id is not null) <> (location_item_id is not null)),
    constraint ck_asset_handover_line_quantity_positive check (quantity > 0),
    constraint ck_asset_handover_line_individual_quantity_one check (asset_register_id is null or quantity = 1)
);

create table t_edu.asset_change_event (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    asset_register_id            uuid,
    location_item_id             uuid,
    event_type_code              varchar(64) not null,
    quantity_before              numeric(18,3),
    quantity_after               numeric(18,3),
    from_location_id             uuid,
    to_location_id               uuid,
    from_department_id           uuid,
    to_department_id             uuid,
    from_custodian_user_id       uuid,
    to_custodian_user_id         uuid,
    from_status_code             varchar(64),
    to_status_code               varchar(64),
    source_type_code             varchar(64) not null,
    source_id                    uuid,
    note                         text not null,
    operator_user_id             uuid not null,
    operator_name_snapshot       varchar(128) not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_asset_change_event primary key (id),
    constraint ck_asset_change_event_one_target check ((asset_register_id is not null) <> (location_item_id is not null))
);

create table t_edu.asset_disposal (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    disposal_no                  varchar(64) not null,
    asset_id                     uuid,
    source_repair_order_id       uuid,
    source_repair_order_no_snapshot varchar(64),
    applicant_name_snapshot      varchar(128),
    device_name_snapshot         varchar(128),
    category_code                varchar(64) not null,
    asset_no_snapshot            varchar(64),
    brand_model_snapshot         varchar(128),
    department_name_snapshot     varchar(128),
    location_snapshot            varchar(255),
    disposal_reason              text not null,
    assessment_note              text,
    remark                       text,
    status_code                  varchar(64) not null,
    disposal_method_code         varchar(64),
    disposal_date                date,
    handler_name_snapshot        varchar(128),
    disposal_note                text,
    disposed_at                  timestamptz,
    disposed_by                  uuid,
    voided_at                    timestamptz,
    voided_by                    uuid,
    void_reason                  text,
    version                      integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_asset_disposal primary key (id)
);

create table t_edu.wf_definition (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    definition_no                varchar(64) not null,
    definition_name              varchar(128) not null,
    business_type_code           varchar(64) not null,
    description                  text,
    current_version_id           uuid,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_wf_definition primary key (id)
);

create table t_edu.wf_definition_version (
    id                           uuid default uuidv7() not null,
    definition_id                uuid not null,
    version_no                   integer not null,
    bpmn_process_no              varchar(128) not null,
    bpmn_xml                     text,
    spiff_spec_snapshot          jsonb,
    status_code                  varchar(64) not null,
    published_at                 timestamptz,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_wf_definition_version primary key (id)
);

create table t_edu.wf_instance (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    definition_id                uuid not null,
    version_id                   uuid not null,
    business_type_code           varchar(64) not null,
    business_id                  uuid not null,
    status_code                  varchar(64) not null,
    bpmn_activity_no             varchar(128),
    workflow_state_snapshot      jsonb,
    started_by                   uuid not null,
    started_at                   timestamptz not null,
    ended_at                     timestamptz,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_wf_instance primary key (id)
);

create table t_edu.wf_task (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    instance_id                  uuid not null,
    task_key                     varchar(128) not null,
    task_name                    varchar(128) not null,
    spiff_task_no                varchar(64),
    assignee_type_code           varchar(64) not null,
    assignee_value               varchar(256),
    approval_mode_code           varchar(64) not null,
    assignee_user_id             uuid,
    status_code                  varchar(64) not null,
    arrived_at                   timestamptz not null,
    completed_at                 timestamptz,
    completed_by                 uuid,
    outcome_code                 varchar(64),
    comment                      text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_wf_task primary key (id)
);

create table t_edu.wf_task_candidate (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    task_id                      uuid not null,
    user_id                      uuid not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_wf_task_candidate primary key (id)
);

create table t_edu.wf_task_action (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    instance_id                  uuid not null,
    task_id                      uuid,
    action_code                  varchar(64) not null,
    actor_user_id                uuid not null,
    comment                      text,
    payload                      jsonb,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    constraint pk_wf_task_action primary key (id)
);

create table t_edu.wf_cc_record (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    instance_id                  uuid not null,
    task_id                      uuid,
    task_key                     varchar(128),
    business_type_code           varchar(64) not null,
    business_id                  uuid not null,
    cc_type_code                 varchar(64) not null,
    recipient_user_id            uuid not null,
    status_code                  varchar(64) not null,
    read_at                      timestamptz,
    payload                      jsonb,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_wf_cc_record primary key (id)
);

create table t_edu.ntf_notice (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    title                        varchar(256) not null,
    summary                      text,
    notice_type_code             varchar(64) not null,
    is_shown_on_home             boolean default false not null,
    status_code                  varchar(64) not null,
    published_by                 uuid,
    publisher_name_snapshot      varchar(128),
    published_at                 timestamptz,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ntf_notice primary key (id)
);

create table t_edu.ntf_notice_target (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    notice_id                    uuid not null,
    target_type_code             varchar(64) not null,
    role_id                      uuid,
    user_id                      uuid,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ntf_notice_target primary key (id)
);

create table t_edu.ntf_notice_read (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    notice_id                    uuid not null,
    user_id                      uuid not null,
    read_at                      timestamptz not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ntf_notice_read primary key (id)
);

create table t_edu.ntf_scene (
    id                           uuid default uuidv7() not null,
    scene_key                    varchar(128) not null,
    scene_name                   varchar(128) not null,
    module_code                  varchar(64) not null,
    description                  text,
    severity_code                varchar(64) not null,
    fallback_policy_code         varchar(64) not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ntf_scene primary key (id)
);

create table t_edu.ntf_scene_channel (
    id                           uuid default uuidv7() not null,
    scene_id                     uuid not null,
    channel_code                 varchar(64) not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ntf_scene_channel primary key (id)
);

create table t_edu.ntf_template (
    id                           uuid default uuidv7() not null,
    scene_id                     uuid not null,
    channel_code                 varchar(64) not null,
    title_template               varchar(512),
    content_template             text,
    wechat_template_no           varchar(128),
    data_mapping_config          jsonb,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ntf_template primary key (id)
);

create table t_edu.ntf_route (
    id                           uuid default uuidv7() not null,
    scene_id                     uuid not null,
    target_type_code             varchar(64) not null,
    role_id                      uuid,
    user_id                      uuid,
    permission_id                uuid,
    actor_key                    varchar(128),
    org_scope_code               varchar(64) not null,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ntf_route primary key (id)
);

create table t_edu.ntf_notification (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    scene_id                     uuid not null,
    scene_name_snapshot          varchar(128),
    title                        varchar(256) not null,
    content                      text,
    severity_code                varchar(64) not null,
    status_code                  varchar(64) not null,
    source_module_code           varchar(64),
    business_type_code           varchar(64),
    business_id                  uuid,
    event_key                    varchar(128),
    redirect_url                 varchar(1024),
    payload                      jsonb,
    occurred_at                  timestamptz not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ntf_notification primary key (id)
);

create table t_edu.ntf_recipient (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    notification_id              uuid not null,
    user_id                      uuid not null,
    status_code                  varchar(64) not null,
    read_at                      timestamptz,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ntf_recipient primary key (id)
);

create table t_edu.ntf_preference (
    id                           uuid default uuidv7() not null,
    user_id                      uuid not null,
    scene_id                     uuid not null,
    channel_code                 varchar(64) not null,
    is_enabled_by_user           boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ntf_preference primary key (id)
);

create table t_edu.ntf_channel_binding (
    id                           uuid default uuidv7() not null,
    user_id                      uuid not null,
    channel_code                 varchar(64) not null,
    provider_code                varchar(64) not null,
    appid                        varchar(128) not null,
    external_user_no             varchar(128) not null,
    unionid                      varchar(128),
    bound_at                     timestamptz,
    is_active                    boolean default true not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    deleted_at                   timestamptz,
    deleted_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ntf_channel_binding primary key (id)
);

create table t_edu.ntf_delivery_log (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    recipient_id                 uuid not null,
    channel_code                 varchar(64) not null,
    provider_code                varchar(64),
    target_address               varchar(255),
    status_code                  varchar(64) not null,
    request_payload              jsonb,
    response_payload             jsonb,
    error_message                text,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    constraint pk_ntf_delivery_log primary key (id)
);

create table t_edu.ntf_event_log (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    scene_id                     uuid,
    business_type_code           varchar(64),
    business_id                  uuid,
    status_code                  varchar(64) not null,
    message                      text,
    payload                      jsonb,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    constraint pk_ntf_event_log primary key (id)
);

create table t_edu.audit_operation_log (
    id                           uuid default uuidv7() not null,
    org_id                       uuid not null,
    module_code                  varchar(64) not null,
    action_code                  varchar(64) not null,
    target_type_code             varchar(64),
    target_id                    uuid,
    actor_user_id                uuid,
    is_agent_action              boolean default false not null,
    content                      text,
    ip_address                   varchar(64),
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    constraint pk_audit_operation_log primary key (id)
);

create table t_edu.int_outbox_event (
    id                           uuid default uuidv7() not null,
    producer_module_code         varchar(64) not null,
    event_type_code              varchar(64) not null,
    exchange                     varchar(128) not null,
    routing_key                  varchar(128) not null,
    payload                      jsonb not null,
    header_meta                  jsonb,
    status_code                  varchar(64) not null,
    retry_count                  integer default 0 not null,
    max_retries                  integer not null,
    next_attempt_at              timestamptz,
    last_error                   text,
    published_at                 timestamptz,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_int_outbox_event primary key (id)
);

create table t_edu.ai_resource_bundle (
    id                           uuid default uuidv7() not null,
    namespace                    varchar(128) not null,
    revision                     varchar(64) not null,
    model                        text not null,
    dimensions                   integer not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ai_resource_bundle primary key (id),
    constraint ck_ai_resource_bundle_dimensions check (dimensions > 0),
    constraint uk_ai_resource_bundle_namespace_revision unique (namespace, revision)
);

create table t_edu.ai_resource_document (
    id                           uuid default uuidv7() not null,
    bundle_id                    uuid not null,
    document_key                 text not null,
    content_hash                 varchar(64) not null,
    embedding                    vector not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ai_resource_document primary key (id),
    constraint uk_ai_resource_document_bundle_id_document_key unique (bundle_id, document_key)
);

create table t_edu.ai_resource_active (
    id                           uuid default uuidv7() not null,
    namespace                    varchar(128) not null,
    bundle_id                    uuid not null,
    created_at                   timestamptz default now() not null,
    created_by                   uuid,
    updated_at                   timestamptz default now() not null,
    updated_by                   uuid,
    flex_form                    jsonb default '{}' not null,
    constraint pk_ai_resource_active primary key (id),
    constraint uk_ai_resource_active_namespace unique (namespace)
);

-- 外键
alter table public.auth_user add constraint fk_auth_user_created_by foreign key (created_by) references public.auth_user (id);
alter table public.auth_user add constraint fk_auth_user_updated_by foreign key (updated_by) references public.auth_user (id);
alter table public.auth_identity add constraint fk_auth_identity_auth_user_id foreign key (auth_user_id) references public.auth_user (id);
alter table public.auth_identity add constraint fk_auth_identity_created_by foreign key (created_by) references public.auth_user (id);
alter table public.auth_identity add constraint fk_auth_identity_updated_by foreign key (updated_by) references public.auth_user (id);
alter table public.auth_password_history add constraint fk_auth_password_history_auth_user_id foreign key (auth_user_id) references public.auth_user (id);
alter table public.auth_tenant add constraint fk_auth_tenant_created_by foreign key (created_by) references public.auth_user (id);
alter table public.auth_tenant add constraint fk_auth_tenant_updated_by foreign key (updated_by) references public.auth_user (id);
alter table public.auth_tenant_plugin add constraint fk_auth_tenant_plugin_tenant_id foreign key (tenant_id) references public.auth_tenant (id);
alter table public.auth_tenant_plugin add constraint fk_auth_tenant_plugin_created_by foreign key (created_by) references public.auth_user (id);
alter table public.auth_tenant_plugin add constraint fk_auth_tenant_plugin_updated_by foreign key (updated_by) references public.auth_user (id);
alter table public.auth_membership add constraint fk_auth_membership_auth_user_id foreign key (auth_user_id) references public.auth_user (id);
alter table public.auth_membership add constraint fk_auth_membership_tenant_id foreign key (tenant_id) references public.auth_tenant (id);
alter table public.auth_membership add constraint fk_auth_membership_created_by foreign key (created_by) references public.auth_user (id);
alter table public.auth_membership add constraint fk_auth_membership_updated_by foreign key (updated_by) references public.auth_user (id);
alter table public.auth_login_log add constraint fk_auth_login_log_auth_user_id foreign key (auth_user_id) references public.auth_user (id);
alter table t_edu.sys_org add constraint fk_sys_org_parent_id foreign key (parent_id) references t_edu.sys_org (id);
alter table t_edu.sys_org add constraint fk_sys_org_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_org add constraint fk_sys_org_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_org add constraint fk_sys_org_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.sys_department add constraint fk_sys_department_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.sys_department add constraint fk_sys_department_parent_id foreign key (parent_id) references t_edu.sys_department (id);
alter table t_edu.sys_department add constraint fk_sys_department_manager_user_id foreign key (manager_user_id) references t_edu.sys_user (id);
alter table t_edu.sys_department add constraint fk_sys_department_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_department add constraint fk_sys_department_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_department add constraint fk_sys_department_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.sys_setting add constraint fk_sys_setting_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_setting add constraint fk_sys_setting_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_setting add constraint fk_sys_setting_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.sys_user add constraint fk_sys_user_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.sys_user add constraint fk_sys_user_auth_user_id foreign key (auth_user_id) references public.auth_user (id);
alter table t_edu.sys_user add constraint fk_sys_user_department_id foreign key (department_id) references t_edu.sys_department (id);
alter table t_edu.sys_user add constraint fk_sys_user_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_user add constraint fk_sys_user_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_user add constraint fk_sys_user_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.sys_user_org add constraint fk_sys_user_org_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.sys_user_org add constraint fk_sys_user_org_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.sys_user_org add constraint fk_sys_user_org_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_user_org add constraint fk_sys_user_org_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_role add constraint fk_sys_role_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_role add constraint fk_sys_role_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_role add constraint fk_sys_role_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.sys_user_role add constraint fk_sys_user_role_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.sys_user_role add constraint fk_sys_user_role_role_id foreign key (role_id) references t_edu.sys_role (id);
alter table t_edu.sys_user_role add constraint fk_sys_user_role_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_user_role add constraint fk_sys_user_role_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_permission add constraint fk_sys_permission_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_permission add constraint fk_sys_permission_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_permission add constraint fk_sys_permission_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.sys_role_permission add constraint fk_sys_role_permission_role_id foreign key (role_id) references t_edu.sys_role (id);
alter table t_edu.sys_role_permission add constraint fk_sys_role_permission_permission_id foreign key (permission_id) references t_edu.sys_permission (id);
alter table t_edu.sys_role_permission add constraint fk_sys_role_permission_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_role_permission add constraint fk_sys_role_permission_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_menu add constraint fk_sys_menu_parent_id foreign key (parent_id) references t_edu.sys_menu (id);
alter table t_edu.sys_menu add constraint fk_sys_menu_permission_id foreign key (permission_id) references t_edu.sys_permission (id);
alter table t_edu.sys_menu add constraint fk_sys_menu_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_menu add constraint fk_sys_menu_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_menu add constraint fk_sys_menu_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.sys_role_menu add constraint fk_sys_role_menu_role_id foreign key (role_id) references t_edu.sys_role (id);
alter table t_edu.sys_role_menu add constraint fk_sys_role_menu_menu_id foreign key (menu_id) references t_edu.sys_menu (id);
alter table t_edu.sys_role_menu add constraint fk_sys_role_menu_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_role_menu add constraint fk_sys_role_menu_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_user_favorite add constraint fk_sys_user_favorite_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.sys_user_favorite add constraint fk_sys_user_favorite_menu_id foreign key (menu_id) references t_edu.sys_menu (id);
alter table t_edu.sys_user_favorite add constraint fk_sys_user_favorite_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_user_favorite add constraint fk_sys_user_favorite_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_miniapp_menu add constraint fk_sys_miniapp_menu_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_miniapp_menu add constraint fk_sys_miniapp_menu_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_miniapp_menu add constraint fk_sys_miniapp_menu_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.sys_user_miniapp_favorite add constraint fk_sys_user_miniapp_favorite_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.sys_user_miniapp_favorite add constraint fk_sys_user_miniapp_favorite_miniapp_menu_id foreign key (miniapp_menu_id) references t_edu.sys_miniapp_menu (id);
alter table t_edu.sys_user_miniapp_favorite add constraint fk_sys_user_miniapp_favorite_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_user_miniapp_favorite add constraint fk_sys_user_miniapp_favorite_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_role_miniapp_menu add constraint fk_sys_role_miniapp_menu_role_id foreign key (role_id) references t_edu.sys_role (id);
alter table t_edu.sys_role_miniapp_menu add constraint fk_sys_role_miniapp_menu_miniapp_menu_id foreign key (miniapp_menu_id) references t_edu.sys_miniapp_menu (id);
alter table t_edu.sys_role_miniapp_menu add constraint fk_sys_role_miniapp_menu_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_role_miniapp_menu add constraint fk_sys_role_miniapp_menu_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_dict add constraint fk_sys_dict_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_dict add constraint fk_sys_dict_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_dict add constraint fk_sys_dict_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.sys_dict_item add constraint fk_sys_dict_item_dict_id foreign key (dict_id) references t_edu.sys_dict (id);
alter table t_edu.sys_dict_item add constraint fk_sys_dict_item_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.sys_dict_item add constraint fk_sys_dict_item_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.sys_dict_item add constraint fk_sys_dict_item_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.md_party add constraint fk_md_party_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.md_party add constraint fk_md_party_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.md_party add constraint fk_md_party_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.md_person add constraint fk_md_person_party_id foreign key (party_id) references t_edu.md_party (id);
alter table t_edu.md_person add constraint fk_md_person_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.md_person add constraint fk_md_person_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.md_person add constraint fk_md_person_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.md_person add constraint fk_md_person_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.md_person_pii add constraint fk_md_person_pii_party_id foreign key (party_id) references t_edu.md_person (party_id);
alter table t_edu.md_person_pii add constraint fk_md_person_pii_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.md_person_pii add constraint fk_md_person_pii_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.md_person_pii add constraint fk_md_person_pii_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.md_person_contact add constraint fk_md_person_contact_party_id foreign key (party_id) references t_edu.md_person (party_id);
alter table t_edu.md_person_contact add constraint fk_md_person_contact_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.md_person_contact add constraint fk_md_person_contact_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.md_person_contact add constraint fk_md_person_contact_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.md_organization add constraint fk_md_organization_party_id foreign key (party_id) references t_edu.md_party (id);
alter table t_edu.md_organization add constraint fk_md_organization_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.md_organization add constraint fk_md_organization_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.md_organization add constraint fk_md_organization_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.hr_employee_bank_account add constraint fk_hr_employee_bank_account_party_id foreign key (party_id) references t_edu.md_person (party_id);
alter table t_edu.hr_employee_bank_account add constraint fk_hr_employee_bank_account_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.hr_employee_bank_account add constraint fk_hr_employee_bank_account_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.hr_employee_bank_account add constraint fk_hr_employee_bank_account_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_academic_year add constraint fk_edu_academic_year_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_academic_year add constraint fk_edu_academic_year_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_academic_year add constraint fk_edu_academic_year_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_academic_year add constraint fk_edu_academic_year_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_term add constraint fk_edu_term_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_term add constraint fk_edu_term_academic_year_id foreign key (academic_year_id) references t_edu.edu_academic_year (id);
alter table t_edu.edu_term add constraint fk_edu_term_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_term add constraint fk_edu_term_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_term add constraint fk_edu_term_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_time_slot add constraint fk_edu_time_slot_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_time_slot add constraint fk_edu_time_slot_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_time_slot add constraint fk_edu_time_slot_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_time_slot add constraint fk_edu_time_slot_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_room add constraint fk_edu_room_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_room add constraint fk_edu_room_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_room add constraint fk_edu_room_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_room add constraint fk_edu_room_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_major add constraint fk_edu_major_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_major add constraint fk_edu_major_department_id foreign key (department_id) references t_edu.sys_department (id);
alter table t_edu.edu_major add constraint fk_edu_major_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_major add constraint fk_edu_major_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_major add constraint fk_edu_major_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_course add constraint fk_edu_course_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_course add constraint fk_edu_course_major_id foreign key (major_id) references t_edu.edu_major (id);
alter table t_edu.edu_course add constraint fk_edu_course_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_course add constraint fk_edu_course_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_course add constraint fk_edu_course_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_student add constraint fk_edu_student_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_student add constraint fk_edu_student_party_id foreign key (party_id) references t_edu.md_person (party_id);
alter table t_edu.edu_student add constraint fk_edu_student_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_student add constraint fk_edu_student_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_student add constraint fk_edu_student_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_registration add constraint fk_edu_registration_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_registration add constraint fk_edu_registration_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.edu_registration add constraint fk_edu_registration_major_id foreign key (major_id) references t_edu.edu_major (id);
alter table t_edu.edu_registration add constraint fk_edu_registration_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_registration add constraint fk_edu_registration_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_registration add constraint fk_edu_registration_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_registration_change add constraint fk_edu_registration_change_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_registration_change add constraint fk_edu_registration_change_registration_id foreign key (registration_id) references t_edu.edu_registration (id);
alter table t_edu.edu_registration_change add constraint fk_edu_registration_change_from_class_id foreign key (from_class_id) references t_edu.edu_class (id);
alter table t_edu.edu_registration_change add constraint fk_edu_registration_change_to_class_id foreign key (to_class_id) references t_edu.edu_class (id);
alter table t_edu.edu_registration_change add constraint fk_edu_registration_change_from_major_id foreign key (from_major_id) references t_edu.edu_major (id);
alter table t_edu.edu_registration_change add constraint fk_edu_registration_change_to_major_id foreign key (to_major_id) references t_edu.edu_major (id);
alter table t_edu.edu_registration_change add constraint fk_edu_registration_change_wf_instance_id foreign key (wf_instance_id) references t_edu.wf_instance (id);
alter table t_edu.edu_registration_change add constraint fk_edu_registration_change_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_registration_change add constraint fk_edu_registration_change_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_grad_exit add constraint fk_edu_grad_exit_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_grad_exit add constraint fk_edu_grad_exit_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.edu_grad_exit add constraint fk_edu_grad_exit_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_grad_exit add constraint fk_edu_grad_exit_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_grad_exit add constraint fk_edu_grad_exit_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_grad_asset_check add constraint fk_edu_grad_asset_check_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_grad_asset_check add constraint fk_edu_grad_asset_check_exit_id foreign key (exit_id) references t_edu.edu_grad_exit (id) on delete restrict;
alter table t_edu.edu_grad_asset_check add constraint fk_edu_grad_asset_check_student_id foreign key (student_id) references t_edu.edu_student (id) on delete restrict;
alter table t_edu.edu_grad_asset_check add constraint fk_edu_grad_asset_check_class_id foreign key (class_id) references t_edu.edu_class (id) on delete restrict;
alter table t_edu.edu_grad_asset_check add constraint fk_edu_grad_asset_check_wf_instance_id foreign key (wf_instance_id) references t_edu.wf_instance (id) on delete restrict;
alter table t_edu.edu_grad_asset_check add constraint fk_edu_grad_asset_check_homeroom_approved_by foreign key (homeroom_approved_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.edu_grad_asset_check add constraint fk_edu_grad_asset_check_inspected_by foreign key (inspected_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.edu_grad_asset_check add constraint fk_edu_grad_asset_check_completed_by foreign key (completed_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.edu_grad_asset_check add constraint fk_edu_grad_asset_check_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_grad_asset_check add constraint fk_edu_grad_asset_check_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_grad_asset_check_line add constraint fk_edu_grad_asset_check_line_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_grad_asset_check_line add constraint fk_edu_grad_asset_check_line_check_id foreign key (check_id) references t_edu.edu_grad_asset_check (id) on delete cascade;
alter table t_edu.edu_grad_asset_check_line add constraint fk_edu_grad_asset_check_line_inspected_by foreign key (inspected_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.edu_grad_asset_check_line add constraint fk_edu_grad_asset_check_line_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_grad_asset_check_line add constraint fk_edu_grad_asset_check_line_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_grad_asset_check_action add constraint fk_edu_grad_asset_check_action_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_grad_asset_check_action add constraint fk_edu_grad_asset_check_action_check_id foreign key (check_id) references t_edu.edu_grad_asset_check (id) on delete restrict;
alter table t_edu.edu_grad_asset_check_action add constraint fk_edu_grad_asset_check_action_actor_user_id foreign key (actor_user_id) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.edu_grad_asset_check_action add constraint fk_edu_grad_asset_check_action_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_class add constraint fk_edu_class_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_class add constraint fk_edu_class_default_room_id foreign key (default_room_id) references t_edu.edu_room (id);
alter table t_edu.edu_class add constraint fk_edu_class_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_class add constraint fk_edu_class_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_class add constraint fk_edu_class_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_class_major add constraint fk_edu_class_major_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_class_major add constraint fk_edu_class_major_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_class_major add constraint fk_edu_class_major_major_id foreign key (major_id) references t_edu.edu_major (id);
alter table t_edu.edu_class_major add constraint fk_edu_class_major_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_class_major add constraint fk_edu_class_major_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_class_member add constraint fk_edu_class_member_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_class_member add constraint fk_edu_class_member_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_class_member add constraint fk_edu_class_member_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.edu_class_member add constraint fk_edu_class_member_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_class_member add constraint fk_edu_class_member_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_class_head_teacher add constraint fk_edu_class_head_teacher_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_class_head_teacher add constraint fk_edu_class_head_teacher_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_class_head_teacher add constraint fk_edu_class_head_teacher_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_class_head_teacher add constraint fk_edu_class_head_teacher_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_class_head_teacher add constraint fk_edu_class_head_teacher_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_teacher add constraint fk_edu_teacher_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_teacher add constraint fk_edu_teacher_party_id foreign key (party_id) references t_edu.md_person (party_id);
alter table t_edu.edu_teacher add constraint fk_edu_teacher_department_id foreign key (department_id) references t_edu.sys_department (id);
alter table t_edu.edu_teacher add constraint fk_edu_teacher_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_teacher add constraint fk_edu_teacher_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_teacher add constraint fk_edu_teacher_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_teacher_course add constraint fk_edu_teacher_course_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_teacher_course add constraint fk_edu_teacher_course_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_teacher_course add constraint fk_edu_teacher_course_course_id foreign key (course_id) references t_edu.edu_course (id);
alter table t_edu.edu_teacher_course add constraint fk_edu_teacher_course_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_teacher_course add constraint fk_edu_teacher_course_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_teacher_schedule_profile add constraint fk_edu_teacher_schedule_profile_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_teacher_schedule_profile add constraint fk_edu_teacher_schedule_profile_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_teacher_schedule_profile add constraint fk_edu_teacher_schedule_profile_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_teacher_schedule_profile add constraint fk_edu_teacher_schedule_profile_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_teacher_unavailable add constraint fk_edu_teacher_unavailable_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_teacher_unavailable add constraint fk_edu_teacher_unavailable_term_id foreign key (term_id) references t_edu.edu_term (id);
alter table t_edu.edu_teacher_unavailable add constraint fk_edu_teacher_unavailable_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_teacher_unavailable add constraint fk_edu_teacher_unavailable_time_slot_id foreign key (time_slot_id) references t_edu.edu_time_slot (id);
alter table t_edu.edu_teacher_unavailable add constraint fk_edu_teacher_unavailable_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_teacher_unavailable add constraint fk_edu_teacher_unavailable_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_course_offering add constraint fk_edu_course_offering_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_course_offering add constraint fk_edu_course_offering_term_id foreign key (term_id) references t_edu.edu_term (id);
alter table t_edu.edu_course_offering add constraint fk_edu_course_offering_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_course_offering add constraint fk_edu_course_offering_course_id foreign key (course_id) references t_edu.edu_course (id);
alter table t_edu.edu_course_offering add constraint fk_edu_course_offering_class_major_id foreign key (class_major_id) references t_edu.edu_class_major (id);
alter table t_edu.edu_course_offering add constraint fk_edu_course_offering_fixed_room_id foreign key (fixed_room_id) references t_edu.edu_room (id);
alter table t_edu.edu_course_offering add constraint fk_edu_course_offering_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_course_offering add constraint fk_edu_course_offering_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_offering_teacher add constraint fk_edu_offering_teacher_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_offering_teacher add constraint fk_edu_offering_teacher_offering_id foreign key (offering_id) references t_edu.edu_course_offering (id);
alter table t_edu.edu_offering_teacher add constraint fk_edu_offering_teacher_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_offering_teacher add constraint fk_edu_offering_teacher_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_offering_teacher add constraint fk_edu_offering_teacher_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_scheduling_rule add constraint fk_edu_scheduling_rule_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_scheduling_rule add constraint fk_edu_scheduling_rule_term_id foreign key (term_id) references t_edu.edu_term (id);
alter table t_edu.edu_scheduling_rule add constraint fk_edu_scheduling_rule_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_scheduling_rule add constraint fk_edu_scheduling_rule_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_scheduling_rule add constraint fk_edu_scheduling_rule_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_schedule_plan add constraint fk_edu_schedule_plan_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_schedule_plan add constraint fk_edu_schedule_plan_term_id foreign key (term_id) references t_edu.edu_term (id);
alter table t_edu.edu_schedule_plan add constraint fk_edu_schedule_plan_published_by foreign key (published_by) references t_edu.sys_user (id);
alter table t_edu.edu_schedule_plan add constraint fk_edu_schedule_plan_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_schedule_plan add constraint fk_edu_schedule_plan_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_schedule_plan add constraint fk_edu_schedule_plan_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_schedule_entry add constraint fk_edu_schedule_entry_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_schedule_entry add constraint fk_edu_schedule_entry_plan_id foreign key (plan_id) references t_edu.edu_schedule_plan (id);
alter table t_edu.edu_schedule_entry add constraint fk_edu_schedule_entry_offering_id foreign key (offering_id) references t_edu.edu_course_offering (id);
alter table t_edu.edu_schedule_entry add constraint fk_edu_schedule_entry_start_slot_id foreign key (start_slot_id) references t_edu.edu_time_slot (id);
alter table t_edu.edu_schedule_entry add constraint fk_edu_schedule_entry_room_id foreign key (room_id) references t_edu.edu_room (id);
alter table t_edu.edu_schedule_entry add constraint fk_edu_schedule_entry_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_schedule_entry add constraint fk_edu_schedule_entry_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_schedule_change add constraint fk_edu_schedule_change_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_schedule_change add constraint fk_edu_schedule_change_original_entry_id foreign key (original_entry_id) references t_edu.edu_schedule_entry (id);
alter table t_edu.edu_schedule_change add constraint fk_edu_schedule_change_target_entry_id foreign key (target_entry_id) references t_edu.edu_schedule_entry (id);
alter table t_edu.edu_schedule_change add constraint fk_edu_schedule_change_applicant_teacher_id foreign key (applicant_teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_schedule_change add constraint fk_edu_schedule_change_counterpart_teacher_id foreign key (counterpart_teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_schedule_change add constraint fk_edu_schedule_change_wf_instance_id foreign key (wf_instance_id) references t_edu.wf_instance (id);
alter table t_edu.edu_schedule_change add constraint fk_edu_schedule_change_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_schedule_change add constraint fk_edu_schedule_change_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_attendance_session add constraint fk_edu_attendance_session_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_attendance_session add constraint fk_edu_attendance_session_schedule_entry_id foreign key (schedule_entry_id) references t_edu.edu_schedule_entry (id);
alter table t_edu.edu_attendance_session add constraint fk_edu_attendance_session_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_attendance_session add constraint fk_edu_attendance_session_time_slot_id foreign key (time_slot_id) references t_edu.edu_time_slot (id);
alter table t_edu.edu_attendance_session add constraint fk_edu_attendance_session_taken_by foreign key (taken_by) references t_edu.sys_user (id);
alter table t_edu.edu_attendance_session add constraint fk_edu_attendance_session_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_attendance_session add constraint fk_edu_attendance_session_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_attendance_record add constraint fk_edu_attendance_record_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_attendance_record add constraint fk_edu_attendance_record_session_id foreign key (session_id) references t_edu.edu_attendance_session (id);
alter table t_edu.edu_attendance_record add constraint fk_edu_attendance_record_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.edu_attendance_record add constraint fk_edu_attendance_record_leave_request_id foreign key (leave_request_id) references t_edu.edu_leave_request (id);
alter table t_edu.edu_attendance_record add constraint fk_edu_attendance_record_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_attendance_record add constraint fk_edu_attendance_record_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_leave_request add constraint fk_edu_leave_request_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_leave_request add constraint fk_edu_leave_request_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.edu_leave_request add constraint fk_edu_leave_request_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_leave_request add constraint fk_edu_leave_request_applicant_user_id foreign key (applicant_user_id) references t_edu.sys_user (id);
alter table t_edu.edu_leave_request add constraint fk_edu_leave_request_wf_instance_id foreign key (wf_instance_id) references t_edu.wf_instance (id);
alter table t_edu.edu_leave_request add constraint fk_edu_leave_request_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_leave_request add constraint fk_edu_leave_request_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_exam add constraint fk_edu_exam_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_exam add constraint fk_edu_exam_term_id foreign key (term_id) references t_edu.edu_term (id);
alter table t_edu.edu_exam add constraint fk_edu_exam_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_exam add constraint fk_edu_exam_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_exam add constraint fk_edu_exam_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_score_sheet add constraint fk_edu_score_sheet_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_score_sheet add constraint fk_edu_score_sheet_offering_id foreign key (offering_id) references t_edu.edu_course_offering (id);
alter table t_edu.edu_score_sheet add constraint fk_edu_score_sheet_exam_id foreign key (exam_id) references t_edu.edu_exam (id);
alter table t_edu.edu_score_sheet add constraint fk_edu_score_sheet_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_score_sheet add constraint fk_edu_score_sheet_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_score_sheet add constraint fk_edu_score_sheet_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_score add constraint fk_edu_score_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_score add constraint fk_edu_score_sheet_id foreign key (sheet_id) references t_edu.edu_score_sheet (id);
alter table t_edu.edu_score add constraint fk_edu_score_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.edu_score add constraint fk_edu_score_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_score add constraint fk_edu_score_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_score_level_rule add constraint fk_edu_score_level_rule_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_score_level_rule add constraint fk_edu_score_level_rule_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_score_level_rule add constraint fk_edu_score_level_rule_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_score_level_rule add constraint fk_edu_score_level_rule_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_score_history add constraint fk_edu_score_history_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_score_history add constraint fk_edu_score_history_score_id foreign key (score_id) references t_edu.edu_score (id);
alter table t_edu.edu_score_history add constraint fk_edu_score_history_actor_user_id foreign key (actor_user_id) references t_edu.sys_user (id);
alter table t_edu.edu_score_history add constraint fk_edu_score_history_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_guardian add constraint fk_edu_guardian_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_guardian add constraint fk_edu_guardian_party_id foreign key (party_id) references t_edu.md_person (party_id);
alter table t_edu.edu_guardian add constraint fk_edu_guardian_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_guardian add constraint fk_edu_guardian_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_guardian add constraint fk_edu_guardian_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_student_guardian add constraint fk_edu_student_guardian_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_student_guardian add constraint fk_edu_student_guardian_student_party_id foreign key (student_party_id) references t_edu.md_person (party_id);
alter table t_edu.edu_student_guardian add constraint fk_edu_student_guardian_guardian_id foreign key (guardian_id) references t_edu.edu_guardian (id);
alter table t_edu.edu_student_guardian add constraint fk_edu_student_guardian_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_student_guardian add constraint fk_edu_student_guardian_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_guardian_binding add constraint fk_edu_guardian_binding_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_guardian_binding add constraint fk_edu_guardian_binding_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.edu_guardian_binding add constraint fk_edu_guardian_binding_applicant_user_id foreign key (applicant_user_id) references t_edu.sys_user (id);
alter table t_edu.edu_guardian_binding add constraint fk_edu_guardian_binding_reviewed_by foreign key (reviewed_by) references t_edu.sys_user (id);
alter table t_edu.edu_guardian_binding add constraint fk_edu_guardian_binding_unbound_by foreign key (unbound_by) references t_edu.sys_user (id);
alter table t_edu.edu_guardian_binding add constraint fk_edu_guardian_binding_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_guardian_binding add constraint fk_edu_guardian_binding_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_evaluation_template add constraint fk_edu_lesson_evaluation_template_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_lesson_evaluation_template add constraint fk_edu_lesson_evaluation_template_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_evaluation_template add constraint fk_edu_lesson_evaluation_template_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_evaluation_template add constraint fk_edu_lesson_evaluation_template_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_evaluation_task add constraint fk_edu_lesson_evaluation_task_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_lesson_evaluation_task add constraint fk_edu_lesson_evaluation_task_schedule_entry_id foreign key (schedule_entry_id) references t_edu.edu_schedule_entry (id);
alter table t_edu.edu_lesson_evaluation_task add constraint fk_edu_lesson_evaluation_task_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_lesson_evaluation_task add constraint fk_edu_lesson_evaluation_task_template_id foreign key (template_id) references t_edu.edu_lesson_evaluation_template (id);
alter table t_edu.edu_lesson_evaluation_task add constraint fk_edu_lesson_evaluation_task_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_evaluation_task add constraint fk_edu_lesson_evaluation_task_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_evaluation_assignment add constraint fk_edu_lesson_evaluation_assignment_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_lesson_evaluation_assignment add constraint fk_edu_lesson_evaluation_assignment_task_id foreign key (task_id) references t_edu.edu_lesson_evaluation_task (id);
alter table t_edu.edu_lesson_evaluation_assignment add constraint fk_edu_lesson_evaluation_assignment_evaluator_user_id foreign key (evaluator_user_id) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_evaluation_assignment add constraint fk_edu_lesson_evaluation_assignment_reviewed_by foreign key (reviewed_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_evaluation_assignment add constraint fk_edu_lesson_evaluation_assignment_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_evaluation_assignment add constraint fk_edu_lesson_evaluation_assignment_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_evaluation_score add constraint fk_edu_lesson_evaluation_score_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_lesson_evaluation_score add constraint fk_edu_lesson_evaluation_score_assignment_id foreign key (assignment_id) references t_edu.edu_lesson_evaluation_assignment (id);
alter table t_edu.edu_lesson_evaluation_score add constraint fk_edu_lesson_evaluation_score_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_evaluation_score add constraint fk_edu_lesson_evaluation_score_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_survey add constraint fk_edu_survey_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_survey add constraint fk_edu_survey_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_survey add constraint fk_edu_survey_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_survey add constraint fk_edu_survey_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_survey add constraint fk_edu_survey_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_survey_item add constraint fk_edu_survey_item_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_survey_item add constraint fk_edu_survey_item_survey_id foreign key (survey_id) references t_edu.edu_survey (id);
alter table t_edu.edu_survey_item add constraint fk_edu_survey_item_course_id foreign key (course_id) references t_edu.edu_course (id);
alter table t_edu.edu_survey_item add constraint fk_edu_survey_item_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_survey_item add constraint fk_edu_survey_item_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_survey_item add constraint fk_edu_survey_item_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_survey_participant add constraint fk_edu_survey_participant_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_survey_participant add constraint fk_edu_survey_participant_survey_id foreign key (survey_id) references t_edu.edu_survey (id);
alter table t_edu.edu_survey_participant add constraint fk_edu_survey_participant_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.edu_survey_participant add constraint fk_edu_survey_participant_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_survey_participant add constraint fk_edu_survey_participant_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_survey_submission add constraint fk_edu_survey_submission_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_survey_submission add constraint fk_edu_survey_submission_survey_id foreign key (survey_id) references t_edu.edu_survey (id);
alter table t_edu.edu_survey_submission add constraint fk_edu_survey_submission_respondent_user_id foreign key (respondent_user_id) references t_edu.sys_user (id);
alter table t_edu.edu_survey_submission add constraint fk_edu_survey_submission_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_survey_submission add constraint fk_edu_survey_submission_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_survey_answer add constraint fk_edu_survey_answer_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_survey_answer add constraint fk_edu_survey_answer_submission_id foreign key (submission_id) references t_edu.edu_survey_submission (id);
alter table t_edu.edu_survey_answer add constraint fk_edu_survey_answer_item_id foreign key (item_id) references t_edu.edu_survey_item (id);
alter table t_edu.edu_survey_answer add constraint fk_edu_survey_answer_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_survey_answer add constraint fk_edu_survey_answer_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_check_task add constraint fk_edu_lesson_plan_check_task_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_lesson_plan_check_task add constraint fk_edu_lesson_plan_check_task_published_by foreign key (published_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_check_task add constraint fk_edu_lesson_plan_check_task_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_check_task add constraint fk_edu_lesson_plan_check_task_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_check_task add constraint fk_edu_lesson_plan_check_task_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_task_teacher add constraint fk_edu_lesson_plan_task_teacher_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_lesson_plan_task_teacher add constraint fk_edu_lesson_plan_task_teacher_task_id foreign key (task_id) references t_edu.edu_lesson_plan_check_task (id);
alter table t_edu.edu_lesson_plan_task_teacher add constraint fk_edu_lesson_plan_task_teacher_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_lesson_plan_task_teacher add constraint fk_edu_lesson_plan_task_teacher_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_task_teacher add constraint fk_edu_lesson_plan_task_teacher_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_assignment add constraint fk_edu_lesson_plan_assignment_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_lesson_plan_assignment add constraint fk_edu_lesson_plan_assignment_task_id foreign key (task_id) references t_edu.edu_lesson_plan_check_task (id);
alter table t_edu.edu_lesson_plan_assignment add constraint fk_edu_lesson_plan_assignment_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_lesson_plan_assignment add constraint fk_edu_lesson_plan_assignment_teacher_user_id foreign key (teacher_user_id) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_assignment add constraint fk_edu_lesson_plan_assignment_department_id foreign key (department_id) references t_edu.sys_department (id);
alter table t_edu.edu_lesson_plan_assignment add constraint fk_edu_lesson_plan_assignment_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_assignment add constraint fk_edu_lesson_plan_assignment_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_requirement add constraint fk_edu_lesson_plan_requirement_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_lesson_plan_requirement add constraint fk_edu_lesson_plan_requirement_task_id foreign key (task_id) references t_edu.edu_lesson_plan_check_task (id);
alter table t_edu.edu_lesson_plan_requirement add constraint fk_edu_lesson_plan_requirement_assignment_id foreign key (assignment_id) references t_edu.edu_lesson_plan_assignment (id);
alter table t_edu.edu_lesson_plan_requirement add constraint fk_edu_lesson_plan_requirement_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_lesson_plan_requirement add constraint fk_edu_lesson_plan_requirement_schedule_entry_id foreign key (schedule_entry_id) references t_edu.edu_schedule_entry (id);
alter table t_edu.edu_lesson_plan_requirement add constraint fk_edu_lesson_plan_requirement_offering_id foreign key (offering_id) references t_edu.edu_course_offering (id);
alter table t_edu.edu_lesson_plan_requirement add constraint fk_edu_lesson_plan_requirement_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_requirement add constraint fk_edu_lesson_plan_requirement_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_submission add constraint fk_edu_lesson_plan_submission_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_lesson_plan_submission add constraint fk_edu_lesson_plan_submission_requirement_id foreign key (requirement_id) references t_edu.edu_lesson_plan_requirement (id);
alter table t_edu.edu_lesson_plan_submission add constraint fk_edu_lesson_plan_submission_submitted_by foreign key (submitted_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_submission add constraint fk_edu_lesson_plan_submission_reviewed_by foreign key (reviewed_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_submission add constraint fk_edu_lesson_plan_submission_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_lesson_plan_submission add constraint fk_edu_lesson_plan_submission_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_homework_task add constraint fk_edu_homework_task_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_homework_task add constraint fk_edu_homework_task_offering_id foreign key (offering_id) references t_edu.edu_course_offering (id);
alter table t_edu.edu_homework_task add constraint fk_edu_homework_task_course_id foreign key (course_id) references t_edu.edu_course (id);
alter table t_edu.edu_homework_task add constraint fk_edu_homework_task_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_homework_task add constraint fk_edu_homework_task_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_homework_task add constraint fk_edu_homework_task_teacher_user_id foreign key (teacher_user_id) references t_edu.sys_user (id);
alter table t_edu.edu_homework_task add constraint fk_edu_homework_task_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_homework_task add constraint fk_edu_homework_task_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_homework_task add constraint fk_edu_homework_task_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_homework_recipient add constraint fk_edu_homework_recipient_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_homework_recipient add constraint fk_edu_homework_recipient_task_id foreign key (task_id) references t_edu.edu_homework_task (id);
alter table t_edu.edu_homework_recipient add constraint fk_edu_homework_recipient_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.edu_homework_recipient add constraint fk_edu_homework_recipient_student_user_id foreign key (student_user_id) references t_edu.sys_user (id);
alter table t_edu.edu_homework_recipient add constraint fk_edu_homework_recipient_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_homework_recipient add constraint fk_edu_homework_recipient_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_homework_submission add constraint fk_edu_homework_submission_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_homework_submission add constraint fk_edu_homework_submission_recipient_id foreign key (recipient_id) references t_edu.edu_homework_recipient (id);
alter table t_edu.edu_homework_submission add constraint fk_edu_homework_submission_submitted_by foreign key (submitted_by) references t_edu.sys_user (id);
alter table t_edu.edu_homework_submission add constraint fk_edu_homework_submission_reviewed_by foreign key (reviewed_by) references t_edu.sys_user (id);
alter table t_edu.edu_homework_submission add constraint fk_edu_homework_submission_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_homework_submission add constraint fk_edu_homework_submission_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_ledger add constraint fk_edu_homeroom_ledger_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_homeroom_ledger add constraint fk_edu_homeroom_ledger_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_homeroom_ledger add constraint fk_edu_homeroom_ledger_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_homeroom_ledger add constraint fk_edu_homeroom_ledger_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_ledger add constraint fk_edu_homeroom_ledger_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_ledger add constraint fk_edu_homeroom_ledger_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_performance add constraint fk_edu_homeroom_performance_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_homeroom_performance add constraint fk_edu_homeroom_performance_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_homeroom_performance add constraint fk_edu_homeroom_performance_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_homeroom_performance add constraint fk_edu_homeroom_performance_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_performance add constraint fk_edu_homeroom_performance_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_performance add constraint fk_edu_homeroom_performance_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_base_allowance_rule add constraint fk_edu_homeroom_base_allowance_rule_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_homeroom_base_allowance_rule add constraint fk_edu_homeroom_base_allowance_rule_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_base_allowance_rule add constraint fk_edu_homeroom_base_allowance_rule_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_base_allowance_rule add constraint fk_edu_homeroom_base_allowance_rule_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_base_allowance add constraint fk_edu_homeroom_base_allowance_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_homeroom_base_allowance add constraint fk_edu_homeroom_base_allowance_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_homeroom_base_allowance add constraint fk_edu_homeroom_base_allowance_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_homeroom_base_allowance add constraint fk_edu_homeroom_base_allowance_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_base_allowance add constraint fk_edu_homeroom_base_allowance_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_base_allowance add constraint fk_edu_homeroom_base_allowance_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_performance_allowance_rule add constraint fk_edu_homeroom_performance_allowance_rule_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_homeroom_performance_allowance_rule add constraint fk_edu_homeroom_performance_allowance_rule_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_performance_allowance_rule add constraint fk_edu_homeroom_performance_allowance_rule_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_performance_allowance_rule add constraint fk_edu_homeroom_performance_allowance_rule_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_allowance add constraint fk_edu_homeroom_allowance_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_homeroom_allowance add constraint fk_edu_homeroom_allowance_class_id foreign key (class_id) references t_edu.edu_class (id);
alter table t_edu.edu_homeroom_allowance add constraint fk_edu_homeroom_allowance_teacher_id foreign key (teacher_id) references t_edu.edu_teacher (id);
alter table t_edu.edu_homeroom_allowance add constraint fk_edu_homeroom_allowance_base_allowance_id foreign key (base_allowance_id) references t_edu.edu_homeroom_base_allowance (id);
alter table t_edu.edu_homeroom_allowance add constraint fk_edu_homeroom_allowance_performance_id foreign key (performance_id) references t_edu.edu_homeroom_performance (id);
alter table t_edu.edu_homeroom_allowance add constraint fk_edu_homeroom_allowance_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_allowance add constraint fk_edu_homeroom_allowance_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_homeroom_allowance add constraint fk_edu_homeroom_allowance_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_teacher add constraint fk_edu_adm_teacher_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_adm_teacher add constraint fk_edu_adm_teacher_party_id foreign key (party_id) references t_edu.md_person (party_id);
alter table t_edu.edu_adm_teacher add constraint fk_edu_adm_teacher_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_teacher add constraint fk_edu_adm_teacher_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_teacher add constraint fk_edu_adm_teacher_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_work_log add constraint fk_edu_adm_work_log_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_adm_work_log add constraint fk_edu_adm_work_log_teacher_id foreign key (teacher_id) references t_edu.edu_adm_teacher (id);
alter table t_edu.edu_adm_work_log add constraint fk_edu_adm_work_log_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_work_log add constraint fk_edu_adm_work_log_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_work_log add constraint fk_edu_adm_work_log_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_settlement add constraint fk_edu_adm_settlement_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_adm_settlement add constraint fk_edu_adm_settlement_teacher_id foreign key (teacher_id) references t_edu.edu_adm_teacher (id);
alter table t_edu.edu_adm_settlement add constraint fk_edu_adm_settlement_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_settlement add constraint fk_edu_adm_settlement_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_settlement add constraint fk_edu_adm_settlement_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_settlement_line add constraint fk_edu_adm_settlement_line_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_adm_settlement_line add constraint fk_edu_adm_settlement_line_settlement_id foreign key (settlement_id) references t_edu.edu_adm_settlement (id);
alter table t_edu.edu_adm_settlement_line add constraint fk_edu_adm_settlement_line_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.edu_adm_settlement_line add constraint fk_edu_adm_settlement_line_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_settlement_line add constraint fk_edu_adm_settlement_line_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_campaign add constraint fk_edu_adm_campaign_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_adm_campaign add constraint fk_edu_adm_campaign_academic_year_id foreign key (academic_year_id) references t_edu.edu_academic_year (id);
alter table t_edu.edu_adm_campaign add constraint fk_edu_adm_campaign_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_campaign add constraint fk_edu_adm_campaign_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_campaign add constraint fk_edu_adm_campaign_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_campaign_quota add constraint fk_edu_adm_campaign_quota_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_adm_campaign_quota add constraint fk_edu_adm_campaign_quota_campaign_id foreign key (campaign_id) references t_edu.edu_adm_campaign (id);
alter table t_edu.edu_adm_campaign_quota add constraint fk_edu_adm_campaign_quota_major_id foreign key (major_id) references t_edu.edu_major (id);
alter table t_edu.edu_adm_campaign_quota add constraint fk_edu_adm_campaign_quota_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_campaign_quota add constraint fk_edu_adm_campaign_quota_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.adm_lead add constraint fk_adm_lead_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.adm_lead add constraint fk_adm_lead_campaign_id foreign key (campaign_id) references t_edu.edu_adm_campaign (id);
alter table t_edu.adm_lead add constraint fk_adm_lead_party_id foreign key (party_id) references t_edu.md_person (party_id);
alter table t_edu.adm_lead add constraint fk_adm_lead_source_school_id foreign key (source_school_id) references t_edu.md_organization (party_id);
alter table t_edu.adm_lead add constraint fk_adm_lead_intended_major_id foreign key (intended_major_id) references t_edu.edu_major (id);
alter table t_edu.adm_lead add constraint fk_adm_lead_advisor_user_id foreign key (advisor_user_id) references t_edu.sys_user (id);
alter table t_edu.adm_lead add constraint fk_adm_lead_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.adm_lead add constraint fk_adm_lead_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.adm_lead add constraint fk_adm_lead_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.adm_follow_up add constraint fk_adm_follow_up_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.adm_follow_up add constraint fk_adm_follow_up_lead_id foreign key (lead_id) references t_edu.adm_lead (id);
alter table t_edu.adm_follow_up add constraint fk_adm_follow_up_followed_by foreign key (followed_by) references t_edu.sys_user (id);
alter table t_edu.adm_follow_up add constraint fk_adm_follow_up_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.adm_follow_up add constraint fk_adm_follow_up_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_application add constraint fk_edu_adm_application_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.edu_adm_application add constraint fk_edu_adm_application_lead_id foreign key (lead_id) references t_edu.adm_lead (id);
alter table t_edu.edu_adm_application add constraint fk_edu_adm_application_campaign_id foreign key (campaign_id) references t_edu.edu_adm_campaign (id);
alter table t_edu.edu_adm_application add constraint fk_edu_adm_application_major_id foreign key (major_id) references t_edu.edu_major (id);
alter table t_edu.edu_adm_application add constraint fk_edu_adm_application_party_id foreign key (party_id) references t_edu.md_person (party_id);
alter table t_edu.edu_adm_application add constraint fk_edu_adm_application_teacher_id foreign key (teacher_id) references t_edu.edu_adm_teacher (id);
alter table t_edu.edu_adm_application add constraint fk_edu_adm_application_term_id foreign key (term_id) references t_edu.edu_term (id);
alter table t_edu.edu_adm_application add constraint fk_edu_adm_application_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.edu_adm_application add constraint fk_edu_adm_application_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.adm_offer add constraint fk_adm_offer_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.adm_offer add constraint fk_adm_offer_application_id foreign key (application_id) references t_edu.edu_adm_application (id);
alter table t_edu.adm_offer add constraint fk_adm_offer_major_id foreign key (major_id) references t_edu.edu_major (id);
alter table t_edu.adm_offer add constraint fk_adm_offer_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.adm_offer add constraint fk_adm_offer_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.adm_offer add constraint fk_adm_offer_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.fee_item add constraint fk_fee_item_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.fee_item add constraint fk_fee_item_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.fee_item add constraint fk_fee_item_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.fee_item add constraint fk_fee_item_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.fee_standard add constraint fk_fee_standard_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.fee_standard add constraint fk_fee_standard_fee_item_id foreign key (fee_item_id) references t_edu.fee_item (id);
alter table t_edu.fee_standard add constraint fk_fee_standard_major_id foreign key (major_id) references t_edu.edu_major (id);
alter table t_edu.fee_standard add constraint fk_fee_standard_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.fee_standard add constraint fk_fee_standard_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.fee_standard add constraint fk_fee_standard_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.fee_bill add constraint fk_fee_bill_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.fee_bill add constraint fk_fee_bill_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.fee_bill add constraint fk_fee_bill_term_id foreign key (term_id) references t_edu.edu_term (id);
alter table t_edu.fee_bill add constraint fk_fee_bill_academic_year_id foreign key (academic_year_id) references t_edu.edu_academic_year (id);
alter table t_edu.fee_bill add constraint fk_fee_bill_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.fee_bill add constraint fk_fee_bill_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.fee_bill_line add constraint fk_fee_bill_line_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.fee_bill_line add constraint fk_fee_bill_line_bill_id foreign key (bill_id) references t_edu.fee_bill (id);
alter table t_edu.fee_bill_line add constraint fk_fee_bill_line_fee_item_id foreign key (fee_item_id) references t_edu.fee_item (id);
alter table t_edu.fee_bill_line add constraint fk_fee_bill_line_fee_standard_id foreign key (fee_standard_id) references t_edu.fee_standard (id);
alter table t_edu.fee_bill_line add constraint fk_fee_bill_line_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.fee_bill_line add constraint fk_fee_bill_line_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.fee_waiver add constraint fk_fee_waiver_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.fee_waiver add constraint fk_fee_waiver_bill_line_id foreign key (bill_line_id) references t_edu.fee_bill_line (id);
alter table t_edu.fee_waiver add constraint fk_fee_waiver_wf_instance_id foreign key (wf_instance_id) references t_edu.wf_instance (id);
alter table t_edu.fee_waiver add constraint fk_fee_waiver_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.fee_waiver add constraint fk_fee_waiver_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.fee_payment add constraint fk_fee_payment_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.fee_payment add constraint fk_fee_payment_student_id foreign key (student_id) references t_edu.edu_student (id);
alter table t_edu.fee_payment add constraint fk_fee_payment_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.fee_payment add constraint fk_fee_payment_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.fee_payment_allocation add constraint fk_fee_payment_allocation_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.fee_payment_allocation add constraint fk_fee_payment_allocation_payment_id foreign key (payment_id) references t_edu.fee_payment (id);
alter table t_edu.fee_payment_allocation add constraint fk_fee_payment_allocation_bill_line_id foreign key (bill_line_id) references t_edu.fee_bill_line (id);
alter table t_edu.fee_payment_allocation add constraint fk_fee_payment_allocation_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.fee_payment_allocation add constraint fk_fee_payment_allocation_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.fee_refund add constraint fk_fee_refund_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.fee_refund add constraint fk_fee_refund_payment_id foreign key (payment_id) references t_edu.fee_payment (id);
alter table t_edu.fee_refund add constraint fk_fee_refund_bill_line_id foreign key (bill_line_id) references t_edu.fee_bill_line (id);
alter table t_edu.fee_refund add constraint fk_fee_refund_wf_instance_id foreign key (wf_instance_id) references t_edu.wf_instance (id);
alter table t_edu.fee_refund add constraint fk_fee_refund_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.fee_refund add constraint fk_fee_refund_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.md_item_category add constraint fk_md_item_category_parent_id foreign key (parent_id) references t_edu.md_item_category (id);
alter table t_edu.md_item_category add constraint fk_md_item_category_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.md_item_category add constraint fk_md_item_category_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.md_item_category add constraint fk_md_item_category_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.md_item add constraint fk_md_item_category_id foreign key (category_id) references t_edu.md_item_category (id);
alter table t_edu.md_item add constraint fk_md_item_default_supplier_id foreign key (default_supplier_id) references t_edu.md_supplier (id);
alter table t_edu.md_item add constraint fk_md_item_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.md_item add constraint fk_md_item_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.md_item add constraint fk_md_item_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.md_supplier_category add constraint fk_md_supplier_category_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.md_supplier_category add constraint fk_md_supplier_category_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.md_supplier_category add constraint fk_md_supplier_category_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.md_supplier add constraint fk_md_supplier_party_id foreign key (party_id) references t_edu.md_party (id);
alter table t_edu.md_supplier add constraint fk_md_supplier_category_id foreign key (category_id) references t_edu.md_supplier_category (id);
alter table t_edu.md_supplier add constraint fk_md_supplier_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.md_supplier add constraint fk_md_supplier_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.md_supplier add constraint fk_md_supplier_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.md_supplier_bank_account add constraint fk_md_supplier_bank_account_supplier_id foreign key (supplier_id) references t_edu.md_supplier (id);
alter table t_edu.md_supplier_bank_account add constraint fk_md_supplier_bank_account_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.md_supplier_bank_account add constraint fk_md_supplier_bank_account_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.md_supplier_bank_account add constraint fk_md_supplier_bank_account_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.inv_warehouse add constraint fk_inv_warehouse_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.inv_warehouse add constraint fk_inv_warehouse_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.inv_warehouse add constraint fk_inv_warehouse_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.inv_warehouse add constraint fk_inv_warehouse_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.inv_item_warehouse_setting add constraint fk_inv_item_warehouse_setting_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.inv_item_warehouse_setting add constraint fk_inv_item_warehouse_setting_item_id foreign key (item_id) references t_edu.md_item (id);
alter table t_edu.inv_item_warehouse_setting add constraint fk_inv_item_warehouse_setting_warehouse_id foreign key (warehouse_id) references t_edu.inv_warehouse (id);
alter table t_edu.inv_item_warehouse_setting add constraint fk_inv_item_warehouse_setting_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.inv_item_warehouse_setting add constraint fk_inv_item_warehouse_setting_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.inv_item_warehouse_setting add constraint fk_inv_item_warehouse_setting_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.inv_lot add constraint fk_inv_lot_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.inv_lot add constraint fk_inv_lot_item_id foreign key (item_id) references t_edu.md_item (id);
alter table t_edu.inv_lot add constraint fk_inv_lot_supplier_id foreign key (supplier_id) references t_edu.md_supplier (id);
alter table t_edu.inv_lot add constraint fk_inv_lot_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.inv_lot add constraint fk_inv_lot_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.inv_lot add constraint fk_inv_lot_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_balance add constraint fk_inv_stock_balance_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.inv_stock_balance add constraint fk_inv_stock_balance_item_id foreign key (item_id) references t_edu.md_item (id);
alter table t_edu.inv_stock_balance add constraint fk_inv_stock_balance_warehouse_id foreign key (warehouse_id) references t_edu.inv_warehouse (id);
alter table t_edu.inv_stock_balance add constraint fk_inv_stock_balance_lot_id foreign key (lot_id) references t_edu.inv_lot (id);
alter table t_edu.inv_stock_balance add constraint fk_inv_stock_balance_owner_party_id foreign key (owner_party_id) references t_edu.md_party (id);
alter table t_edu.inv_stock_balance add constraint fk_inv_stock_balance_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_balance add constraint fk_inv_stock_balance_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_transaction add constraint fk_inv_stock_transaction_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.inv_stock_transaction add constraint fk_inv_stock_transaction_item_id foreign key (item_id) references t_edu.md_item (id);
alter table t_edu.inv_stock_transaction add constraint fk_inv_stock_transaction_from_warehouse_id foreign key (from_warehouse_id) references t_edu.inv_warehouse (id);
alter table t_edu.inv_stock_transaction add constraint fk_inv_stock_transaction_to_warehouse_id foreign key (to_warehouse_id) references t_edu.inv_warehouse (id);
alter table t_edu.inv_stock_transaction add constraint fk_inv_stock_transaction_lot_id foreign key (lot_id) references t_edu.inv_lot (id);
alter table t_edu.inv_stock_transaction add constraint fk_inv_stock_transaction_stock_order_id foreign key (stock_order_id) references t_edu.inv_stock_order (id);
alter table t_edu.inv_stock_transaction add constraint fk_inv_stock_transaction_stock_order_line_id foreign key (stock_order_line_id) references t_edu.inv_stock_order_line (id);
alter table t_edu.inv_stock_transaction add constraint fk_inv_stock_transaction_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_order_type add constraint fk_inv_stock_order_type_wf_definition_id foreign key (wf_definition_id) references t_edu.wf_definition (id);
alter table t_edu.inv_stock_order_type add constraint fk_inv_stock_order_type_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_order_type add constraint fk_inv_stock_order_type_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_order_type add constraint fk_inv_stock_order_type_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_order_type_id foreign key (order_type_id) references t_edu.inv_stock_order_type (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_from_warehouse_id foreign key (from_warehouse_id) references t_edu.inv_warehouse (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_to_warehouse_id foreign key (to_warehouse_id) references t_edu.inv_warehouse (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_counterparty_party_id foreign key (counterparty_party_id) references t_edu.md_party (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_department_id foreign key (department_id) references t_edu.sys_department (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_reversal_of_order_id foreign key (reversal_of_order_id) references t_edu.inv_stock_order (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_wf_instance_id foreign key (wf_instance_id) references t_edu.wf_instance (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_confirmed_by foreign key (confirmed_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_voided_by foreign key (voided_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_order add constraint fk_inv_stock_order_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_order_line add constraint fk_inv_stock_order_line_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.inv_stock_order_line add constraint fk_inv_stock_order_line_stock_order_id foreign key (stock_order_id) references t_edu.inv_stock_order (id);
alter table t_edu.inv_stock_order_line add constraint fk_inv_stock_order_line_item_id foreign key (item_id) references t_edu.md_item (id);
alter table t_edu.inv_stock_order_line add constraint fk_inv_stock_order_line_lot_id foreign key (lot_id) references t_edu.inv_lot (id);
alter table t_edu.inv_stock_order_line add constraint fk_inv_stock_order_line_from_warehouse_id foreign key (from_warehouse_id) references t_edu.inv_warehouse (id);
alter table t_edu.inv_stock_order_line add constraint fk_inv_stock_order_line_to_warehouse_id foreign key (to_warehouse_id) references t_edu.inv_warehouse (id);
alter table t_edu.inv_stock_order_line add constraint fk_inv_stock_order_line_source_line_id foreign key (source_line_id) references t_edu.inv_stock_order_line (id);
alter table t_edu.inv_stock_order_line add constraint fk_inv_stock_order_line_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.inv_stock_order_line add constraint fk_inv_stock_order_line_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.inv_material_requisition add constraint fk_inv_material_requisition_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.inv_material_requisition add constraint fk_inv_material_requisition_warehouse_id foreign key (warehouse_id) references t_edu.inv_warehouse (id);
alter table t_edu.inv_material_requisition add constraint fk_inv_material_requisition_applicant_user_id foreign key (applicant_user_id) references t_edu.sys_user (id);
alter table t_edu.inv_material_requisition add constraint fk_inv_material_requisition_department_id foreign key (department_id) references t_edu.sys_department (id);
alter table t_edu.inv_material_requisition add constraint fk_inv_material_requisition_approved_by foreign key (approved_by) references t_edu.sys_user (id);
alter table t_edu.inv_material_requisition add constraint fk_inv_material_requisition_rejected_by foreign key (rejected_by) references t_edu.sys_user (id);
alter table t_edu.inv_material_requisition add constraint fk_inv_material_requisition_issued_by foreign key (issued_by) references t_edu.sys_user (id);
alter table t_edu.inv_material_requisition add constraint fk_inv_material_requisition_stock_order_id foreign key (stock_order_id) references t_edu.inv_stock_order (id);
alter table t_edu.inv_material_requisition add constraint fk_inv_material_requisition_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.inv_material_requisition add constraint fk_inv_material_requisition_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.inv_material_requisition_line add constraint fk_inv_material_requisition_line_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.inv_material_requisition_line add constraint fk_inv_material_requisition_line_requisition_id foreign key (requisition_id) references t_edu.inv_material_requisition (id);
alter table t_edu.inv_material_requisition_line add constraint fk_inv_material_requisition_line_item_id foreign key (item_id) references t_edu.md_item (id);
alter table t_edu.inv_material_requisition_line add constraint fk_inv_material_requisition_line_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.inv_material_requisition_event add constraint fk_inv_material_requisition_event_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.inv_material_requisition_event add constraint fk_inv_material_requisition_event_requisition_id foreign key (requisition_id) references t_edu.inv_material_requisition (id);
alter table t_edu.inv_material_requisition_event add constraint fk_inv_material_requisition_event_operator_user_id foreign key (operator_user_id) references t_edu.sys_user (id);
alter table t_edu.inv_material_requisition_event add constraint fk_inv_material_requisition_event_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.asset_location add constraint fk_asset_location_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.asset_location add constraint fk_asset_location_parent_id foreign key (parent_id) references t_edu.asset_location (id) on delete restrict;
alter table t_edu.asset_location add constraint fk_asset_location_default_department_id foreign key (default_department_id) references t_edu.sys_department (id) on delete restrict;
alter table t_edu.asset_location add constraint fk_asset_location_default_custodian_user_id foreign key (default_custodian_user_id) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_location add constraint fk_asset_location_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.asset_location add constraint fk_asset_location_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.asset_location add constraint fk_asset_location_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.asset_location_item add constraint fk_asset_location_item_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.asset_location_item add constraint fk_asset_location_item_location_id foreign key (location_id) references t_edu.asset_location (id) on delete restrict;
alter table t_edu.asset_location_item add constraint fk_asset_location_item_item_id foreign key (item_id) references t_edu.md_item (id) on delete restrict;
alter table t_edu.asset_location_item add constraint fk_asset_location_item_department_id foreign key (department_id) references t_edu.sys_department (id) on delete restrict;
alter table t_edu.asset_location_item add constraint fk_asset_location_item_custodian_user_id foreign key (custodian_user_id) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_location_item add constraint fk_asset_location_item_registered_by foreign key (registered_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_location_item add constraint fk_asset_location_item_voided_by foreign key (voided_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_location_item add constraint fk_asset_location_item_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.asset_location_item add constraint fk_asset_location_item_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.asset_location_item add constraint fk_asset_location_item_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.asset_register add constraint fk_asset_register_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.asset_register add constraint fk_asset_register_item_id foreign key (item_id) references t_edu.md_item (id) on delete restrict;
alter table t_edu.asset_register add constraint fk_asset_register_location_id foreign key (location_id) references t_edu.asset_location (id) on delete restrict;
alter table t_edu.asset_register add constraint fk_asset_register_department_id foreign key (department_id) references t_edu.sys_department (id) on delete restrict;
alter table t_edu.asset_register add constraint fk_asset_register_custodian_user_id foreign key (custodian_user_id) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_register add constraint fk_asset_register_registered_by foreign key (registered_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_register add constraint fk_asset_register_voided_by foreign key (voided_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_register add constraint fk_asset_register_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.asset_register add constraint fk_asset_register_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.asset_register add constraint fk_asset_register_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.asset_handover add constraint fk_asset_handover_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.asset_handover add constraint fk_asset_handover_transferor_user_id foreign key (transferor_user_id) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_handover add constraint fk_asset_handover_submitted_by foreign key (submitted_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_handover add constraint fk_asset_handover_completed_by foreign key (completed_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_handover add constraint fk_asset_handover_voided_by foreign key (voided_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_handover add constraint fk_asset_handover_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.asset_handover add constraint fk_asset_handover_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_handover_id foreign key (handover_id) references t_edu.asset_handover (id) on delete cascade;
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_asset_register_id foreign key (asset_register_id) references t_edu.asset_register (id) on delete restrict;
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_location_item_id foreign key (location_item_id) references t_edu.asset_location_item (id) on delete restrict;
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_from_location_id foreign key (from_location_id) references t_edu.asset_location (id) on delete restrict;
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_from_department_id foreign key (from_department_id) references t_edu.sys_department (id) on delete restrict;
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_from_custodian_user_id foreign key (from_custodian_user_id) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_to_location_id foreign key (to_location_id) references t_edu.asset_location (id) on delete restrict;
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_to_department_id foreign key (to_department_id) references t_edu.sys_department (id) on delete restrict;
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_to_custodian_user_id foreign key (to_custodian_user_id) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_confirmed_by foreign key (confirmed_by) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.asset_handover_line add constraint fk_asset_handover_line_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.asset_change_event add constraint fk_asset_change_event_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.asset_change_event add constraint fk_asset_change_event_asset_register_id foreign key (asset_register_id) references t_edu.asset_register (id) on delete restrict;
alter table t_edu.asset_change_event add constraint fk_asset_change_event_location_item_id foreign key (location_item_id) references t_edu.asset_location_item (id) on delete restrict;
alter table t_edu.asset_change_event add constraint fk_asset_change_event_from_location_id foreign key (from_location_id) references t_edu.asset_location (id) on delete restrict;
alter table t_edu.asset_change_event add constraint fk_asset_change_event_to_location_id foreign key (to_location_id) references t_edu.asset_location (id) on delete restrict;
alter table t_edu.asset_change_event add constraint fk_asset_change_event_from_department_id foreign key (from_department_id) references t_edu.sys_department (id) on delete restrict;
alter table t_edu.asset_change_event add constraint fk_asset_change_event_to_department_id foreign key (to_department_id) references t_edu.sys_department (id) on delete restrict;
alter table t_edu.asset_change_event add constraint fk_asset_change_event_from_custodian_user_id foreign key (from_custodian_user_id) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_change_event add constraint fk_asset_change_event_to_custodian_user_id foreign key (to_custodian_user_id) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_change_event add constraint fk_asset_change_event_operator_user_id foreign key (operator_user_id) references t_edu.sys_user (id) on delete restrict;
alter table t_edu.asset_change_event add constraint fk_asset_change_event_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.asset_disposal add constraint fk_asset_disposal_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.asset_disposal add constraint fk_asset_disposal_asset_id foreign key (asset_id) references t_edu.asset_register (id) on delete restrict;
alter table t_edu.asset_disposal add constraint fk_asset_disposal_disposed_by foreign key (disposed_by) references t_edu.sys_user (id);
alter table t_edu.asset_disposal add constraint fk_asset_disposal_voided_by foreign key (voided_by) references t_edu.sys_user (id);
alter table t_edu.asset_disposal add constraint fk_asset_disposal_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.asset_disposal add constraint fk_asset_disposal_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.wf_definition add constraint fk_wf_definition_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.wf_definition add constraint fk_wf_definition_current_version_id foreign key (current_version_id) references t_edu.wf_definition_version (id);
alter table t_edu.wf_definition add constraint fk_wf_definition_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.wf_definition add constraint fk_wf_definition_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.wf_definition add constraint fk_wf_definition_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.wf_definition_version add constraint fk_wf_definition_version_definition_id foreign key (definition_id) references t_edu.wf_definition (id);
alter table t_edu.wf_definition_version add constraint fk_wf_definition_version_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.wf_definition_version add constraint fk_wf_definition_version_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.wf_instance add constraint fk_wf_instance_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.wf_instance add constraint fk_wf_instance_definition_id foreign key (definition_id) references t_edu.wf_definition (id);
alter table t_edu.wf_instance add constraint fk_wf_instance_version_id foreign key (version_id) references t_edu.wf_definition_version (id);
alter table t_edu.wf_instance add constraint fk_wf_instance_started_by foreign key (started_by) references t_edu.sys_user (id);
alter table t_edu.wf_instance add constraint fk_wf_instance_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.wf_instance add constraint fk_wf_instance_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.wf_task add constraint fk_wf_task_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.wf_task add constraint fk_wf_task_instance_id foreign key (instance_id) references t_edu.wf_instance (id);
alter table t_edu.wf_task add constraint fk_wf_task_assignee_user_id foreign key (assignee_user_id) references t_edu.sys_user (id);
alter table t_edu.wf_task add constraint fk_wf_task_completed_by foreign key (completed_by) references t_edu.sys_user (id);
alter table t_edu.wf_task add constraint fk_wf_task_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.wf_task add constraint fk_wf_task_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.wf_task_candidate add constraint fk_wf_task_candidate_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.wf_task_candidate add constraint fk_wf_task_candidate_task_id foreign key (task_id) references t_edu.wf_task (id);
alter table t_edu.wf_task_candidate add constraint fk_wf_task_candidate_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.wf_task_candidate add constraint fk_wf_task_candidate_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.wf_task_candidate add constraint fk_wf_task_candidate_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.wf_task_action add constraint fk_wf_task_action_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.wf_task_action add constraint fk_wf_task_action_instance_id foreign key (instance_id) references t_edu.wf_instance (id);
alter table t_edu.wf_task_action add constraint fk_wf_task_action_task_id foreign key (task_id) references t_edu.wf_task (id);
alter table t_edu.wf_task_action add constraint fk_wf_task_action_actor_user_id foreign key (actor_user_id) references t_edu.sys_user (id);
alter table t_edu.wf_task_action add constraint fk_wf_task_action_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.wf_cc_record add constraint fk_wf_cc_record_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.wf_cc_record add constraint fk_wf_cc_record_instance_id foreign key (instance_id) references t_edu.wf_instance (id);
alter table t_edu.wf_cc_record add constraint fk_wf_cc_record_task_id foreign key (task_id) references t_edu.wf_task (id);
alter table t_edu.wf_cc_record add constraint fk_wf_cc_record_recipient_user_id foreign key (recipient_user_id) references t_edu.sys_user (id);
alter table t_edu.wf_cc_record add constraint fk_wf_cc_record_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.wf_cc_record add constraint fk_wf_cc_record_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_notice add constraint fk_ntf_notice_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.ntf_notice add constraint fk_ntf_notice_published_by foreign key (published_by) references t_edu.sys_user (id);
alter table t_edu.ntf_notice add constraint fk_ntf_notice_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_notice add constraint fk_ntf_notice_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_notice add constraint fk_ntf_notice_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.ntf_notice_target add constraint fk_ntf_notice_target_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.ntf_notice_target add constraint fk_ntf_notice_target_notice_id foreign key (notice_id) references t_edu.ntf_notice (id);
alter table t_edu.ntf_notice_target add constraint fk_ntf_notice_target_role_id foreign key (role_id) references t_edu.sys_role (id);
alter table t_edu.ntf_notice_target add constraint fk_ntf_notice_target_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.ntf_notice_target add constraint fk_ntf_notice_target_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_notice_target add constraint fk_ntf_notice_target_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_notice_read add constraint fk_ntf_notice_read_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.ntf_notice_read add constraint fk_ntf_notice_read_notice_id foreign key (notice_id) references t_edu.ntf_notice (id);
alter table t_edu.ntf_notice_read add constraint fk_ntf_notice_read_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.ntf_notice_read add constraint fk_ntf_notice_read_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_notice_read add constraint fk_ntf_notice_read_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_scene add constraint fk_ntf_scene_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_scene add constraint fk_ntf_scene_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_scene add constraint fk_ntf_scene_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.ntf_scene_channel add constraint fk_ntf_scene_channel_scene_id foreign key (scene_id) references t_edu.ntf_scene (id);
alter table t_edu.ntf_scene_channel add constraint fk_ntf_scene_channel_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_scene_channel add constraint fk_ntf_scene_channel_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_template add constraint fk_ntf_template_scene_id foreign key (scene_id) references t_edu.ntf_scene (id);
alter table t_edu.ntf_template add constraint fk_ntf_template_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_template add constraint fk_ntf_template_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_template add constraint fk_ntf_template_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.ntf_route add constraint fk_ntf_route_scene_id foreign key (scene_id) references t_edu.ntf_scene (id);
alter table t_edu.ntf_route add constraint fk_ntf_route_role_id foreign key (role_id) references t_edu.sys_role (id);
alter table t_edu.ntf_route add constraint fk_ntf_route_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.ntf_route add constraint fk_ntf_route_permission_id foreign key (permission_id) references t_edu.sys_permission (id);
alter table t_edu.ntf_route add constraint fk_ntf_route_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_route add constraint fk_ntf_route_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_route add constraint fk_ntf_route_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.ntf_notification add constraint fk_ntf_notification_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.ntf_notification add constraint fk_ntf_notification_scene_id foreign key (scene_id) references t_edu.ntf_scene (id);
alter table t_edu.ntf_notification add constraint fk_ntf_notification_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_notification add constraint fk_ntf_notification_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_recipient add constraint fk_ntf_recipient_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.ntf_recipient add constraint fk_ntf_recipient_notification_id foreign key (notification_id) references t_edu.ntf_notification (id);
alter table t_edu.ntf_recipient add constraint fk_ntf_recipient_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.ntf_recipient add constraint fk_ntf_recipient_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_recipient add constraint fk_ntf_recipient_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_preference add constraint fk_ntf_preference_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.ntf_preference add constraint fk_ntf_preference_scene_id foreign key (scene_id) references t_edu.ntf_scene (id);
alter table t_edu.ntf_preference add constraint fk_ntf_preference_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_preference add constraint fk_ntf_preference_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_channel_binding add constraint fk_ntf_channel_binding_user_id foreign key (user_id) references t_edu.sys_user (id);
alter table t_edu.ntf_channel_binding add constraint fk_ntf_channel_binding_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_channel_binding add constraint fk_ntf_channel_binding_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ntf_channel_binding add constraint fk_ntf_channel_binding_deleted_by foreign key (deleted_by) references t_edu.sys_user (id);
alter table t_edu.ntf_delivery_log add constraint fk_ntf_delivery_log_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.ntf_delivery_log add constraint fk_ntf_delivery_log_recipient_id foreign key (recipient_id) references t_edu.ntf_recipient (id);
alter table t_edu.ntf_delivery_log add constraint fk_ntf_delivery_log_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.ntf_event_log add constraint fk_ntf_event_log_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.ntf_event_log add constraint fk_ntf_event_log_scene_id foreign key (scene_id) references t_edu.ntf_scene (id);
alter table t_edu.ntf_event_log add constraint fk_ntf_event_log_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.audit_operation_log add constraint fk_audit_operation_log_org_id foreign key (org_id) references t_edu.sys_org (id);
alter table t_edu.audit_operation_log add constraint fk_audit_operation_log_actor_user_id foreign key (actor_user_id) references t_edu.sys_user (id);
alter table t_edu.audit_operation_log add constraint fk_audit_operation_log_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.int_outbox_event add constraint fk_int_outbox_event_created_by foreign key (created_by) references t_edu.sys_user (id);
alter table t_edu.int_outbox_event add constraint fk_int_outbox_event_updated_by foreign key (updated_by) references t_edu.sys_user (id);
alter table t_edu.ai_resource_bundle add constraint fk_ai_resource_bundle_created_by foreign key (created_by) references t_edu.sys_user (id) on delete SET NULL;
alter table t_edu.ai_resource_bundle add constraint fk_ai_resource_bundle_updated_by foreign key (updated_by) references t_edu.sys_user (id) on delete SET NULL;
alter table t_edu.ai_resource_document add constraint fk_ai_resource_document_bundle_id foreign key (bundle_id) references t_edu.ai_resource_bundle (id) on delete CASCADE;
alter table t_edu.ai_resource_document add constraint fk_ai_resource_document_created_by foreign key (created_by) references t_edu.sys_user (id) on delete SET NULL;
alter table t_edu.ai_resource_document add constraint fk_ai_resource_document_updated_by foreign key (updated_by) references t_edu.sys_user (id) on delete SET NULL;
alter table t_edu.ai_resource_active add constraint fk_ai_resource_active_bundle_id foreign key (bundle_id) references t_edu.ai_resource_bundle (id) on delete RESTRICT;
alter table t_edu.ai_resource_active add constraint fk_ai_resource_active_created_by foreign key (created_by) references t_edu.sys_user (id) on delete SET NULL;
alter table t_edu.ai_resource_active add constraint fk_ai_resource_active_updated_by foreign key (updated_by) references t_edu.sys_user (id) on delete SET NULL;

-- 索引与唯一约束（软删除表使用部分唯一索引）
create unique index uk_auth_user_email on public.auth_user (email);
create unique index uk_auth_user_mobile on public.auth_user (mobile);
create index idx_auth_identity_auth_user_id on public.auth_identity (auth_user_id);
create index idx_auth_password_history_auth_user_id on public.auth_password_history (auth_user_id);
create unique index uk_auth_tenant_tenant_no on public.auth_tenant (tenant_no);
create unique index uk_auth_tenant_schema_name on public.auth_tenant (schema_name);
create unique index uk_auth_tenant_plugin_tenant_id_plugin_key on public.auth_tenant_plugin (tenant_id, plugin_key);
create index idx_auth_membership_tenant_id on public.auth_membership (tenant_id);
create unique index uk_auth_membership_auth_user_id_tenant_id on public.auth_membership (auth_user_id, tenant_id);
create index idx_auth_login_log_auth_user_id on public.auth_login_log (auth_user_id);
create index idx_sys_org_parent_id on t_edu.sys_org (parent_id);
create unique index uk_sys_org_org_no on t_edu.sys_org (org_no) where deleted_at is null;
create index idx_sys_department_parent_id on t_edu.sys_department (parent_id);
create index idx_sys_department_manager_user_id on t_edu.sys_department (manager_user_id);
create unique index uk_sys_department_org_id_department_no on t_edu.sys_department (org_id, department_no) where deleted_at is null;
create unique index uk_sys_setting_setting_key on t_edu.sys_setting (setting_key) where deleted_at is null;
create index idx_sys_user_org_id on t_edu.sys_user (org_id);
create index idx_sys_user_department_id on t_edu.sys_user (department_id);
create unique index uk_sys_user_auth_user_id on t_edu.sys_user (auth_user_id) where deleted_at is null;
create index idx_sys_user_org_org_id on t_edu.sys_user_org (org_id);
create unique index uk_sys_user_org_user_id_org_id on t_edu.sys_user_org (user_id, org_id);
create unique index uk_sys_role_role_no on t_edu.sys_role (role_no) where deleted_at is null;
create index idx_sys_user_role_role_id on t_edu.sys_user_role (role_id);
create unique index uk_sys_user_role_user_id_role_id on t_edu.sys_user_role (user_id, role_id);
create unique index uk_sys_permission_permission_key on t_edu.sys_permission (permission_key) where deleted_at is null;
create index idx_sys_role_permission_permission_id on t_edu.sys_role_permission (permission_id);
create unique index uk_sys_role_permission_role_id_permission_id on t_edu.sys_role_permission (role_id, permission_id);
create index idx_sys_menu_parent_id on t_edu.sys_menu (parent_id);
create index idx_sys_menu_permission_id on t_edu.sys_menu (permission_id);
create unique index uk_sys_menu_menu_key on t_edu.sys_menu (menu_key) where deleted_at is null;
create index idx_sys_role_menu_menu_id on t_edu.sys_role_menu (menu_id);
create unique index uk_sys_role_menu_role_id_menu_id on t_edu.sys_role_menu (role_id, menu_id);
create index idx_sys_user_favorite_menu_id on t_edu.sys_user_favorite (menu_id);
create unique index uk_sys_user_favorite_user_id_menu_id on t_edu.sys_user_favorite (user_id, menu_id);
create unique index uk_sys_user_favorite_user_id_sort_no on t_edu.sys_user_favorite (user_id, sort_no);
create unique index uk_sys_miniapp_menu_portal_code_menu_key on t_edu.sys_miniapp_menu (portal_code, menu_key) where deleted_at is null;
create index idx_sys_user_miniapp_favorite_miniapp_menu_id on t_edu.sys_user_miniapp_favorite (miniapp_menu_id);
create unique index uk_sys_user_miniapp_favorite_user_id_miniapp_menu_id on t_edu.sys_user_miniapp_favorite (user_id, miniapp_menu_id);
create unique index uk_sys_user_miniapp_favorite_user_id_sort_no on t_edu.sys_user_miniapp_favorite (user_id, sort_no);
create index idx_sys_role_miniapp_menu_miniapp_menu_id on t_edu.sys_role_miniapp_menu (miniapp_menu_id);
create unique index uk_sys_role_miniapp_menu_role_id_miniapp_menu_id on t_edu.sys_role_miniapp_menu (role_id, miniapp_menu_id);
create unique index uk_sys_dict_dict_code on t_edu.sys_dict (dict_code) where deleted_at is null;
create unique index uk_sys_dict_item_dict_id_item_code on t_edu.sys_dict_item (dict_id, item_code) where deleted_at is null;
create index idx_md_person_user_id on t_edu.md_person (user_id);
create index idx_md_person_pii_party_id on t_edu.md_person_pii (party_id);
create unique index uk_md_person_pii_identity_type_code_identity_no_hash on t_edu.md_person_pii (identity_type_code, identity_no_hash) where deleted_at is null;
create index idx_md_person_contact_party_id on t_edu.md_person_contact (party_id);
create index idx_hr_employee_bank_account_party_id on t_edu.hr_employee_bank_account (party_id);
create unique index uk_edu_academic_year_org_id_academic_year_no on t_edu.edu_academic_year (org_id, academic_year_no) where deleted_at is null;
create index idx_edu_term_academic_year_id on t_edu.edu_term (academic_year_id);
create unique index uk_edu_term_org_id_academic_year_id_term_no on t_edu.edu_term (org_id, academic_year_id, term_no) where deleted_at is null;
create index idx_edu_time_slot_org_id on t_edu.edu_time_slot (org_id);
create unique index uk_edu_room_org_id_room_no on t_edu.edu_room (org_id, room_no) where deleted_at is null;
create index idx_edu_major_department_id on t_edu.edu_major (department_id);
create unique index uk_edu_major_org_id_major_no on t_edu.edu_major (org_id, major_no) where deleted_at is null;
create index idx_edu_course_major_id on t_edu.edu_course (major_id);
create unique index uk_edu_course_org_id_course_no on t_edu.edu_course (org_id, course_no) where deleted_at is null;
create unique index uk_edu_student_org_id_student_no on t_edu.edu_student (org_id, student_no) where deleted_at is null;
create unique index uk_edu_student_party_id_org_id on t_edu.edu_student (party_id, org_id) where deleted_at is null;
create index idx_edu_registration_org_id on t_edu.edu_registration (org_id);
create index idx_edu_registration_student_id on t_edu.edu_registration (student_id);
create index idx_edu_registration_major_id on t_edu.edu_registration (major_id);
create index idx_edu_registration_change_org_id on t_edu.edu_registration_change (org_id);
create index idx_edu_registration_change_registration_id on t_edu.edu_registration_change (registration_id);
create index idx_edu_registration_change_from_class_id on t_edu.edu_registration_change (from_class_id);
create index idx_edu_registration_change_to_class_id on t_edu.edu_registration_change (to_class_id);
create index idx_edu_registration_change_from_major_id on t_edu.edu_registration_change (from_major_id);
create index idx_edu_registration_change_to_major_id on t_edu.edu_registration_change (to_major_id);
create index idx_edu_registration_change_wf_instance_id on t_edu.edu_registration_change (wf_instance_id);
create index idx_edu_grad_exit_org_id on t_edu.edu_grad_exit (org_id);
create index idx_edu_grad_exit_student_id on t_edu.edu_grad_exit (student_id);
create index idx_edu_grad_asset_check_org_id on t_edu.edu_grad_asset_check (org_id);
create index idx_edu_grad_asset_check_student_id on t_edu.edu_grad_asset_check (student_id);
create index idx_edu_grad_asset_check_class_id on t_edu.edu_grad_asset_check (class_id);
create index idx_edu_grad_asset_check_wf_instance_id on t_edu.edu_grad_asset_check (wf_instance_id);
create index idx_edu_grad_asset_check_homeroom_approved_by on t_edu.edu_grad_asset_check (homeroom_approved_by);
create index idx_edu_grad_asset_check_inspected_by on t_edu.edu_grad_asset_check (inspected_by);
create index idx_edu_grad_asset_check_completed_by on t_edu.edu_grad_asset_check (completed_by);
create unique index uk_edu_grad_asset_check_exit_id on t_edu.edu_grad_asset_check (exit_id);
create index idx_edu_grad_asset_check_line_org_id on t_edu.edu_grad_asset_check_line (org_id);
create index idx_edu_grad_asset_check_line_check_id on t_edu.edu_grad_asset_check_line (check_id);
create index idx_edu_grad_asset_check_line_inspected_by on t_edu.edu_grad_asset_check_line (inspected_by);
create index idx_edu_grad_asset_check_action_org_id on t_edu.edu_grad_asset_check_action (org_id);
create index idx_edu_grad_asset_check_action_check_id on t_edu.edu_grad_asset_check_action (check_id);
create index idx_edu_grad_asset_check_action_actor_user_id on t_edu.edu_grad_asset_check_action (actor_user_id);
create index idx_edu_class_default_room_id on t_edu.edu_class (default_room_id);
create unique index uk_edu_class_org_id_class_no on t_edu.edu_class (org_id, class_no) where deleted_at is null;
create index idx_edu_class_major_org_id on t_edu.edu_class_major (org_id);
create index idx_edu_class_major_major_id on t_edu.edu_class_major (major_id);
create unique index uk_edu_class_major_class_id_major_id on t_edu.edu_class_major (class_id, major_id);
create index idx_edu_class_member_org_id on t_edu.edu_class_member (org_id);
create index idx_edu_class_member_class_id on t_edu.edu_class_member (class_id);
create index idx_edu_class_member_student_id on t_edu.edu_class_member (student_id);
create index idx_edu_class_head_teacher_org_id on t_edu.edu_class_head_teacher (org_id);
create index idx_edu_class_head_teacher_class_id on t_edu.edu_class_head_teacher (class_id);
create index idx_edu_class_head_teacher_teacher_id on t_edu.edu_class_head_teacher (teacher_id);
create index idx_edu_teacher_org_id on t_edu.edu_teacher (org_id);
create index idx_edu_teacher_party_id on t_edu.edu_teacher (party_id);
create index idx_edu_teacher_department_id on t_edu.edu_teacher (department_id);
create unique index uk_edu_teacher_teacher_no on t_edu.edu_teacher (teacher_no) where deleted_at is null;
create index idx_edu_teacher_course_org_id on t_edu.edu_teacher_course (org_id);
create index idx_edu_teacher_course_course_id on t_edu.edu_teacher_course (course_id);
create unique index uk_edu_teacher_course_teacher_id_course_id on t_edu.edu_teacher_course (teacher_id, course_id);
create index idx_edu_teacher_schedule_profile_org_id on t_edu.edu_teacher_schedule_profile (org_id);
create unique index uk_edu_teacher_schedule_profile_teacher_id on t_edu.edu_teacher_schedule_profile (teacher_id);
create index idx_edu_teacher_unavailable_org_id on t_edu.edu_teacher_unavailable (org_id);
create index idx_edu_teacher_unavailable_teacher_id on t_edu.edu_teacher_unavailable (teacher_id);
create index idx_edu_teacher_unavailable_time_slot_id on t_edu.edu_teacher_unavailable (time_slot_id);
create unique index uk_edu_teacher_unavailable_term_id_teacher_id_weekday_time_slot on t_edu.edu_teacher_unavailable (term_id, teacher_id, weekday, time_slot_id);
create index idx_edu_course_offering_term_id on t_edu.edu_course_offering (term_id);
create index idx_edu_course_offering_class_id on t_edu.edu_course_offering (class_id);
create index idx_edu_course_offering_course_id on t_edu.edu_course_offering (course_id);
create index idx_edu_course_offering_class_major_id on t_edu.edu_course_offering (class_major_id);
create index idx_edu_course_offering_fixed_room_id on t_edu.edu_course_offering (fixed_room_id);
create unique index uk_edu_course_offering_org_id_offering_no on t_edu.edu_course_offering (org_id, offering_no);
create index idx_edu_offering_teacher_org_id on t_edu.edu_offering_teacher (org_id);
create index idx_edu_offering_teacher_offering_id on t_edu.edu_offering_teacher (offering_id);
create index idx_edu_offering_teacher_teacher_id on t_edu.edu_offering_teacher (teacher_id);
create index idx_edu_scheduling_rule_org_id on t_edu.edu_scheduling_rule (org_id);
create unique index uk_edu_scheduling_rule_term_id_rule_no on t_edu.edu_scheduling_rule (term_id, rule_no) where deleted_at is null;
create index idx_edu_schedule_plan_term_id on t_edu.edu_schedule_plan (term_id);
create index idx_edu_schedule_plan_published_by on t_edu.edu_schedule_plan (published_by);
create unique index uk_edu_schedule_plan_org_id_plan_no on t_edu.edu_schedule_plan (org_id, plan_no) where deleted_at is null;
create index idx_edu_schedule_entry_org_id on t_edu.edu_schedule_entry (org_id);
create index idx_edu_schedule_entry_plan_id on t_edu.edu_schedule_entry (plan_id);
create index idx_edu_schedule_entry_offering_id on t_edu.edu_schedule_entry (offering_id);
create index idx_edu_schedule_entry_start_slot_id on t_edu.edu_schedule_entry (start_slot_id);
create index idx_edu_schedule_entry_room_id on t_edu.edu_schedule_entry (room_id);
create index idx_edu_schedule_change_original_entry_id on t_edu.edu_schedule_change (original_entry_id);
create index idx_edu_schedule_change_target_entry_id on t_edu.edu_schedule_change (target_entry_id);
create index idx_edu_schedule_change_applicant_teacher_id on t_edu.edu_schedule_change (applicant_teacher_id);
create index idx_edu_schedule_change_counterpart_teacher_id on t_edu.edu_schedule_change (counterpart_teacher_id);
create index idx_edu_schedule_change_wf_instance_id on t_edu.edu_schedule_change (wf_instance_id);
create unique index uk_edu_schedule_change_org_id_change_no on t_edu.edu_schedule_change (org_id, change_no);
create index idx_edu_attendance_session_org_id on t_edu.edu_attendance_session (org_id);
create index idx_edu_attendance_session_schedule_entry_id on t_edu.edu_attendance_session (schedule_entry_id);
create index idx_edu_attendance_session_class_id on t_edu.edu_attendance_session (class_id);
create index idx_edu_attendance_session_time_slot_id on t_edu.edu_attendance_session (time_slot_id);
create index idx_edu_attendance_session_taken_by on t_edu.edu_attendance_session (taken_by);
create index idx_edu_attendance_record_org_id on t_edu.edu_attendance_record (org_id);
create index idx_edu_attendance_record_student_id on t_edu.edu_attendance_record (student_id);
create index idx_edu_attendance_record_leave_request_id on t_edu.edu_attendance_record (leave_request_id);
create unique index uk_edu_attendance_record_session_id_student_id on t_edu.edu_attendance_record (session_id, student_id);
create index idx_edu_leave_request_org_id on t_edu.edu_leave_request (org_id);
create index idx_edu_leave_request_student_id on t_edu.edu_leave_request (student_id);
create index idx_edu_leave_request_class_id on t_edu.edu_leave_request (class_id);
create index idx_edu_leave_request_applicant_user_id on t_edu.edu_leave_request (applicant_user_id);
create index idx_edu_leave_request_wf_instance_id on t_edu.edu_leave_request (wf_instance_id);
create unique index uk_edu_leave_request_request_no on t_edu.edu_leave_request (request_no);
create index idx_edu_exam_org_id on t_edu.edu_exam (org_id);
create index idx_edu_exam_term_id on t_edu.edu_exam (term_id);
create index idx_edu_score_sheet_exam_id on t_edu.edu_score_sheet (exam_id);
create index idx_edu_score_sheet_teacher_id on t_edu.edu_score_sheet (teacher_id);
create unique index uk_edu_score_sheet_org_id_sheet_no on t_edu.edu_score_sheet (org_id, sheet_no);
create unique index uk_edu_score_sheet_offering_id_exam_id on t_edu.edu_score_sheet (offering_id, exam_id);
create index idx_edu_score_org_id on t_edu.edu_score (org_id);
create index idx_edu_score_student_id on t_edu.edu_score (student_id);
create unique index uk_edu_score_sheet_id_student_id on t_edu.edu_score (sheet_id, student_id);
create index idx_edu_score_level_rule_org_id on t_edu.edu_score_level_rule (org_id);
create index idx_edu_score_history_org_id on t_edu.edu_score_history (org_id);
create index idx_edu_score_history_score_id on t_edu.edu_score_history (score_id);
create index idx_edu_score_history_actor_user_id on t_edu.edu_score_history (actor_user_id);
create index idx_edu_guardian_org_id on t_edu.edu_guardian (org_id);
create unique index uk_edu_guardian_party_id on t_edu.edu_guardian (party_id) where deleted_at is null;
create index idx_edu_student_guardian_org_id on t_edu.edu_student_guardian (org_id);
create index idx_edu_student_guardian_student_party_id on t_edu.edu_student_guardian (student_party_id);
create index idx_edu_student_guardian_guardian_id on t_edu.edu_student_guardian (guardian_id);
create index idx_edu_guardian_binding_student_id on t_edu.edu_guardian_binding (student_id);
create index idx_edu_guardian_binding_applicant_user_id on t_edu.edu_guardian_binding (applicant_user_id);
create index idx_edu_guardian_binding_reviewed_by on t_edu.edu_guardian_binding (reviewed_by);
create index idx_edu_guardian_binding_unbound_by on t_edu.edu_guardian_binding (unbound_by);
create unique index uk_edu_guardian_binding_org_id_binding_no on t_edu.edu_guardian_binding (org_id, binding_no);
create unique index uk_edu_lesson_evaluation_template_org_id_template_name on t_edu.edu_lesson_evaluation_template (org_id, template_name) where deleted_at is null;
create index idx_edu_lesson_evaluation_task_schedule_entry_id on t_edu.edu_lesson_evaluation_task (schedule_entry_id);
create index idx_edu_lesson_evaluation_task_teacher_id on t_edu.edu_lesson_evaluation_task (teacher_id);
create index idx_edu_lesson_evaluation_task_template_id on t_edu.edu_lesson_evaluation_task (template_id);
create unique index uk_edu_lesson_evaluation_task_org_id_task_no on t_edu.edu_lesson_evaluation_task (org_id, task_no);
create index idx_edu_lesson_evaluation_assignment_org_id on t_edu.edu_lesson_evaluation_assignment (org_id);
create index idx_edu_lesson_evaluation_assignment_evaluator_user_id on t_edu.edu_lesson_evaluation_assignment (evaluator_user_id);
create index idx_edu_lesson_evaluation_assignment_reviewed_by on t_edu.edu_lesson_evaluation_assignment (reviewed_by);
create unique index uk_edu_lesson_evaluation_assignment_task_id_evaluator_user_id on t_edu.edu_lesson_evaluation_assignment (task_id, evaluator_user_id);
create index idx_edu_lesson_evaluation_score_org_id on t_edu.edu_lesson_evaluation_score (org_id);
create unique index uk_edu_lesson_evaluation_score_assignment_id_dimension_key on t_edu.edu_lesson_evaluation_score (assignment_id, dimension_key);
create index idx_edu_survey_class_id on t_edu.edu_survey (class_id);
create unique index uk_edu_survey_org_id_month_start_date_class_id on t_edu.edu_survey (org_id, month_start_date, class_id) where deleted_at is null;
create index idx_edu_survey_item_org_id on t_edu.edu_survey_item (org_id);
create index idx_edu_survey_item_course_id on t_edu.edu_survey_item (course_id);
create index idx_edu_survey_item_teacher_id on t_edu.edu_survey_item (teacher_id);
create unique index uk_edu_survey_item_survey_id_course_id_teacher_id on t_edu.edu_survey_item (survey_id, course_id, teacher_id);
create index idx_edu_survey_participant_org_id on t_edu.edu_survey_participant (org_id);
create index idx_edu_survey_participant_student_id on t_edu.edu_survey_participant (student_id);
create unique index uk_edu_survey_participant_survey_id_student_id on t_edu.edu_survey_participant (survey_id, student_id);
create index idx_edu_survey_submission_org_id on t_edu.edu_survey_submission (org_id);
create index idx_edu_survey_submission_survey_id on t_edu.edu_survey_submission (survey_id);
create index idx_edu_survey_submission_respondent_user_id on t_edu.edu_survey_submission (respondent_user_id);
create index idx_edu_survey_answer_org_id on t_edu.edu_survey_answer (org_id);
create index idx_edu_survey_answer_item_id on t_edu.edu_survey_answer (item_id);
create unique index uk_edu_survey_answer_submission_id_item_id on t_edu.edu_survey_answer (submission_id, item_id);
create index idx_edu_lesson_plan_check_task_published_by on t_edu.edu_lesson_plan_check_task (published_by);
create unique index uk_edu_lesson_plan_check_task_org_id_month on t_edu.edu_lesson_plan_check_task (org_id, month) where deleted_at is null;
create index idx_edu_lesson_plan_task_teacher_org_id on t_edu.edu_lesson_plan_task_teacher (org_id);
create index idx_edu_lesson_plan_task_teacher_teacher_id on t_edu.edu_lesson_plan_task_teacher (teacher_id);
create unique index uk_edu_lesson_plan_task_teacher_task_id_teacher_id on t_edu.edu_lesson_plan_task_teacher (task_id, teacher_id);
create index idx_edu_lesson_plan_assignment_org_id on t_edu.edu_lesson_plan_assignment (org_id);
create index idx_edu_lesson_plan_assignment_teacher_id on t_edu.edu_lesson_plan_assignment (teacher_id);
create index idx_edu_lesson_plan_assignment_teacher_user_id on t_edu.edu_lesson_plan_assignment (teacher_user_id);
create index idx_edu_lesson_plan_assignment_department_id on t_edu.edu_lesson_plan_assignment (department_id);
create unique index uk_edu_lesson_plan_assignment_task_id_teacher_id on t_edu.edu_lesson_plan_assignment (task_id, teacher_id);
create index idx_edu_lesson_plan_requirement_org_id on t_edu.edu_lesson_plan_requirement (org_id);
create index idx_edu_lesson_plan_requirement_assignment_id on t_edu.edu_lesson_plan_requirement (assignment_id);
create index idx_edu_lesson_plan_requirement_teacher_id on t_edu.edu_lesson_plan_requirement (teacher_id);
create index idx_edu_lesson_plan_requirement_schedule_entry_id on t_edu.edu_lesson_plan_requirement (schedule_entry_id);
create index idx_edu_lesson_plan_requirement_offering_id on t_edu.edu_lesson_plan_requirement (offering_id);
create unique index uk_edu_lesson_plan_requirement_task_id_teacher_id_schedule_entr on t_edu.edu_lesson_plan_requirement (task_id, teacher_id, schedule_entry_id, lesson_date);
create index idx_edu_lesson_plan_submission_org_id on t_edu.edu_lesson_plan_submission (org_id);
create index idx_edu_lesson_plan_submission_submitted_by on t_edu.edu_lesson_plan_submission (submitted_by);
create index idx_edu_lesson_plan_submission_reviewed_by on t_edu.edu_lesson_plan_submission (reviewed_by);
create unique index uk_edu_lesson_plan_submission_requirement_id_version_no on t_edu.edu_lesson_plan_submission (requirement_id, version_no);
create index idx_edu_homework_task_org_id on t_edu.edu_homework_task (org_id);
create index idx_edu_homework_task_offering_id on t_edu.edu_homework_task (offering_id);
create index idx_edu_homework_task_course_id on t_edu.edu_homework_task (course_id);
create index idx_edu_homework_task_class_id on t_edu.edu_homework_task (class_id);
create index idx_edu_homework_task_teacher_id on t_edu.edu_homework_task (teacher_id);
create index idx_edu_homework_task_teacher_user_id on t_edu.edu_homework_task (teacher_user_id);
create index idx_edu_homework_recipient_org_id on t_edu.edu_homework_recipient (org_id);
create index idx_edu_homework_recipient_student_id on t_edu.edu_homework_recipient (student_id);
create index idx_edu_homework_recipient_student_user_id on t_edu.edu_homework_recipient (student_user_id);
create unique index uk_edu_homework_recipient_task_id_student_id on t_edu.edu_homework_recipient (task_id, student_id);
create index idx_edu_homework_submission_org_id on t_edu.edu_homework_submission (org_id);
create index idx_edu_homework_submission_submitted_by on t_edu.edu_homework_submission (submitted_by);
create index idx_edu_homework_submission_reviewed_by on t_edu.edu_homework_submission (reviewed_by);
create unique index uk_edu_homework_submission_recipient_id_version_no on t_edu.edu_homework_submission (recipient_id, version_no);
create index idx_edu_homeroom_ledger_class_id on t_edu.edu_homeroom_ledger (class_id);
create index idx_edu_homeroom_ledger_teacher_id on t_edu.edu_homeroom_ledger (teacher_id);
create unique index uk_edu_homeroom_ledger_org_id_request_id on t_edu.edu_homeroom_ledger (org_id, request_id) where deleted_at is null;
create index idx_edu_homeroom_performance_class_id on t_edu.edu_homeroom_performance (class_id);
create index idx_edu_homeroom_performance_teacher_id on t_edu.edu_homeroom_performance (teacher_id);
create unique index uk_edu_homeroom_performance_org_id_month_class_id on t_edu.edu_homeroom_performance (org_id, month, class_id) where deleted_at is null;
create unique index uk_edu_homeroom_base_allowance_rule_org_id on t_edu.edu_homeroom_base_allowance_rule (org_id) where deleted_at is null;
create index idx_edu_homeroom_base_allowance_class_id on t_edu.edu_homeroom_base_allowance (class_id);
create index idx_edu_homeroom_base_allowance_teacher_id on t_edu.edu_homeroom_base_allowance (teacher_id);
create unique index uk_edu_homeroom_base_allowance_org_id_month_class_id on t_edu.edu_homeroom_base_allowance (org_id, month, class_id) where deleted_at is null;
create unique index uk_edu_homeroom_performance_allowance_rule_org_id on t_edu.edu_homeroom_performance_allowance_rule (org_id) where deleted_at is null;
create index idx_edu_homeroom_allowance_class_id on t_edu.edu_homeroom_allowance (class_id);
create index idx_edu_homeroom_allowance_teacher_id on t_edu.edu_homeroom_allowance (teacher_id);
create index idx_edu_homeroom_allowance_base_allowance_id on t_edu.edu_homeroom_allowance (base_allowance_id);
create index idx_edu_homeroom_allowance_performance_id on t_edu.edu_homeroom_allowance (performance_id);
create unique index uk_edu_homeroom_allowance_org_id_month_class_id on t_edu.edu_homeroom_allowance (org_id, month, class_id) where deleted_at is null;
create index idx_edu_adm_teacher_party_id on t_edu.edu_adm_teacher (party_id);
create unique index uk_edu_adm_teacher_teacher_no on t_edu.edu_adm_teacher (teacher_no) where deleted_at is null;
create unique index uk_edu_adm_teacher_org_id_party_id on t_edu.edu_adm_teacher (org_id, party_id) where deleted_at is null;
create index idx_edu_adm_work_log_org_id on t_edu.edu_adm_work_log (org_id);
create index idx_edu_adm_work_log_teacher_id on t_edu.edu_adm_work_log (teacher_id);
create index idx_edu_adm_settlement_org_id on t_edu.edu_adm_settlement (org_id);
create unique index uk_edu_adm_settlement_teacher_id_period_start on t_edu.edu_adm_settlement (teacher_id, period_start) where deleted_at is null;
create index idx_edu_adm_settlement_line_org_id on t_edu.edu_adm_settlement_line (org_id);
create index idx_edu_adm_settlement_line_student_id on t_edu.edu_adm_settlement_line (student_id);
create unique index uk_edu_adm_settlement_line_settlement_id_student_id on t_edu.edu_adm_settlement_line (settlement_id, student_id);
create index idx_edu_adm_campaign_academic_year_id on t_edu.edu_adm_campaign (academic_year_id);
create unique index uk_edu_adm_campaign_org_id_academic_year_id on t_edu.edu_adm_campaign (org_id, academic_year_id) where deleted_at is null;
create index idx_edu_adm_campaign_quota_org_id on t_edu.edu_adm_campaign_quota (org_id);
create index idx_edu_adm_campaign_quota_major_id on t_edu.edu_adm_campaign_quota (major_id);
create unique index uk_edu_adm_campaign_quota_campaign_id_major_id on t_edu.edu_adm_campaign_quota (campaign_id, major_id);
create index idx_adm_lead_org_id on t_edu.adm_lead (org_id);
create index idx_adm_lead_party_id on t_edu.adm_lead (party_id);
create index idx_adm_lead_source_school_id on t_edu.adm_lead (source_school_id);
create index idx_adm_lead_intended_major_id on t_edu.adm_lead (intended_major_id);
create index idx_adm_lead_advisor_user_id on t_edu.adm_lead (advisor_user_id);
create unique index uk_adm_lead_lead_no on t_edu.adm_lead (lead_no) where deleted_at is null;
create unique index uk_adm_lead_campaign_id_contact_phone_hash on t_edu.adm_lead (campaign_id, contact_phone_hash) where deleted_at is null;
create index idx_adm_follow_up_org_id on t_edu.adm_follow_up (org_id);
create index idx_adm_follow_up_lead_id on t_edu.adm_follow_up (lead_id);
create index idx_adm_follow_up_followed_by on t_edu.adm_follow_up (followed_by);
create index idx_edu_adm_application_org_id on t_edu.edu_adm_application (org_id);
create index idx_edu_adm_application_lead_id on t_edu.edu_adm_application (lead_id);
create index idx_edu_adm_application_campaign_id on t_edu.edu_adm_application (campaign_id);
create index idx_edu_adm_application_major_id on t_edu.edu_adm_application (major_id);
create index idx_edu_adm_application_party_id on t_edu.edu_adm_application (party_id);
create index idx_edu_adm_application_teacher_id on t_edu.edu_adm_application (teacher_id);
create index idx_edu_adm_application_term_id on t_edu.edu_adm_application (term_id);
create unique index uk_edu_adm_application_application_no on t_edu.edu_adm_application (application_no);
create index idx_adm_offer_org_id on t_edu.adm_offer (org_id);
create index idx_adm_offer_application_id on t_edu.adm_offer (application_id);
create index idx_adm_offer_major_id on t_edu.adm_offer (major_id);
create index idx_adm_offer_student_id on t_edu.adm_offer (student_id);
create unique index uk_adm_offer_offer_no on t_edu.adm_offer (offer_no);
create index idx_fee_item_org_id on t_edu.fee_item (org_id);
create unique index uk_fee_item_item_no on t_edu.fee_item (item_no) where deleted_at is null;
create index idx_fee_standard_org_id on t_edu.fee_standard (org_id);
create index idx_fee_standard_fee_item_id on t_edu.fee_standard (fee_item_id);
create index idx_fee_standard_major_id on t_edu.fee_standard (major_id);
create index idx_fee_bill_org_id on t_edu.fee_bill (org_id);
create index idx_fee_bill_student_id on t_edu.fee_bill (student_id);
create index idx_fee_bill_term_id on t_edu.fee_bill (term_id);
create index idx_fee_bill_academic_year_id on t_edu.fee_bill (academic_year_id);
create unique index uk_fee_bill_bill_no on t_edu.fee_bill (bill_no);
create index idx_fee_bill_line_org_id on t_edu.fee_bill_line (org_id);
create index idx_fee_bill_line_fee_item_id on t_edu.fee_bill_line (fee_item_id);
create index idx_fee_bill_line_fee_standard_id on t_edu.fee_bill_line (fee_standard_id);
create unique index uk_fee_bill_line_bill_id_line_no on t_edu.fee_bill_line (bill_id, line_no);
create index idx_fee_waiver_org_id on t_edu.fee_waiver (org_id);
create index idx_fee_waiver_bill_line_id on t_edu.fee_waiver (bill_line_id);
create index idx_fee_waiver_wf_instance_id on t_edu.fee_waiver (wf_instance_id);
create unique index uk_fee_waiver_waiver_no on t_edu.fee_waiver (waiver_no);
create index idx_fee_payment_org_id on t_edu.fee_payment (org_id);
create index idx_fee_payment_student_id on t_edu.fee_payment (student_id);
create unique index uk_fee_payment_payment_no on t_edu.fee_payment (payment_no);
create unique index uk_fee_payment_channel_trade_no on t_edu.fee_payment (channel_trade_no);
create index idx_fee_payment_allocation_org_id on t_edu.fee_payment_allocation (org_id);
create index idx_fee_payment_allocation_payment_id on t_edu.fee_payment_allocation (payment_id);
create index idx_fee_payment_allocation_bill_line_id on t_edu.fee_payment_allocation (bill_line_id);
create index idx_fee_refund_org_id on t_edu.fee_refund (org_id);
create index idx_fee_refund_payment_id on t_edu.fee_refund (payment_id);
create index idx_fee_refund_bill_line_id on t_edu.fee_refund (bill_line_id);
create index idx_fee_refund_wf_instance_id on t_edu.fee_refund (wf_instance_id);
create unique index uk_fee_refund_refund_no on t_edu.fee_refund (refund_no);
create index idx_md_item_category_parent_id on t_edu.md_item_category (parent_id);
create unique index uk_md_item_category_category_name on t_edu.md_item_category (category_name) where deleted_at is null;
create index idx_md_item_category_id on t_edu.md_item (category_id);
create index idx_md_item_default_supplier_id on t_edu.md_item (default_supplier_id);
create unique index uk_md_item_item_no on t_edu.md_item (item_no) where deleted_at is null;
create unique index uk_md_supplier_category_category_name on t_edu.md_supplier_category (category_name) where deleted_at is null;
create index idx_md_supplier_category_id on t_edu.md_supplier (category_id);
create unique index uk_md_supplier_supplier_no on t_edu.md_supplier (supplier_no) where deleted_at is null;
create unique index uk_md_supplier_party_id on t_edu.md_supplier (party_id) where deleted_at is null;
create index idx_md_supplier_bank_account_supplier_id on t_edu.md_supplier_bank_account (supplier_id);
create unique index uk_inv_warehouse_org_id_warehouse_no on t_edu.inv_warehouse (org_id, warehouse_no) where deleted_at is null;
create index idx_inv_item_warehouse_setting_org_id on t_edu.inv_item_warehouse_setting (org_id);
create index idx_inv_item_warehouse_setting_warehouse_id on t_edu.inv_item_warehouse_setting (warehouse_id);
create unique index uk_inv_item_warehouse_setting_item_id_warehouse_id on t_edu.inv_item_warehouse_setting (item_id, warehouse_id) where deleted_at is null;
create index idx_inv_lot_org_id on t_edu.inv_lot (org_id);
create index idx_inv_lot_supplier_id on t_edu.inv_lot (supplier_id);
create unique index uk_inv_lot_item_id_lot_no on t_edu.inv_lot (item_id, lot_no) where deleted_at is null;
create index idx_inv_stock_balance_org_id on t_edu.inv_stock_balance (org_id);
create index idx_inv_stock_balance_warehouse_id on t_edu.inv_stock_balance (warehouse_id);
create index idx_inv_stock_balance_lot_id on t_edu.inv_stock_balance (lot_id);
create index idx_inv_stock_balance_owner_party_id on t_edu.inv_stock_balance (owner_party_id);
create unique index uk_inv_stock_balance_item_id_warehouse_id_lot_id_stock_status_c on t_edu.inv_stock_balance (item_id, warehouse_id, lot_id, stock_status_code, owner_party_id) nulls not distinct;
create index idx_inv_stock_transaction_org_id on t_edu.inv_stock_transaction (org_id);
create index idx_inv_stock_transaction_item_id on t_edu.inv_stock_transaction (item_id);
create index idx_inv_stock_transaction_from_warehouse_id on t_edu.inv_stock_transaction (from_warehouse_id);
create index idx_inv_stock_transaction_to_warehouse_id on t_edu.inv_stock_transaction (to_warehouse_id);
create index idx_inv_stock_transaction_lot_id on t_edu.inv_stock_transaction (lot_id);
create index idx_inv_stock_transaction_stock_order_id on t_edu.inv_stock_transaction (stock_order_id);
create index idx_inv_stock_transaction_stock_order_line_id on t_edu.inv_stock_transaction (stock_order_line_id);
create unique index uk_inv_stock_transaction_transaction_no on t_edu.inv_stock_transaction (transaction_no);
create index idx_inv_stock_order_type_wf_definition_id on t_edu.inv_stock_order_type (wf_definition_id);
create unique index uk_inv_stock_order_type_type_no on t_edu.inv_stock_order_type (type_no) where deleted_at is null;
create index idx_inv_stock_order_org_id on t_edu.inv_stock_order (org_id);
create index idx_inv_stock_order_order_type_id on t_edu.inv_stock_order (order_type_id);
create index idx_inv_stock_order_from_warehouse_id on t_edu.inv_stock_order (from_warehouse_id);
create index idx_inv_stock_order_to_warehouse_id on t_edu.inv_stock_order (to_warehouse_id);
create index idx_inv_stock_order_counterparty_party_id on t_edu.inv_stock_order (counterparty_party_id);
create index idx_inv_stock_order_department_id on t_edu.inv_stock_order (department_id);
create index idx_inv_stock_order_reversal_of_order_id on t_edu.inv_stock_order (reversal_of_order_id);
create index idx_inv_stock_order_wf_instance_id on t_edu.inv_stock_order (wf_instance_id);
create index idx_inv_stock_order_confirmed_by on t_edu.inv_stock_order (confirmed_by);
create index idx_inv_stock_order_voided_by on t_edu.inv_stock_order (voided_by);
create unique index uk_inv_stock_order_order_no on t_edu.inv_stock_order (order_no);
create index idx_inv_stock_order_line_org_id on t_edu.inv_stock_order_line (org_id);
create index idx_inv_stock_order_line_item_id on t_edu.inv_stock_order_line (item_id);
create index idx_inv_stock_order_line_lot_id on t_edu.inv_stock_order_line (lot_id);
create index idx_inv_stock_order_line_from_warehouse_id on t_edu.inv_stock_order_line (from_warehouse_id);
create index idx_inv_stock_order_line_to_warehouse_id on t_edu.inv_stock_order_line (to_warehouse_id);
create index idx_inv_stock_order_line_source_line_id on t_edu.inv_stock_order_line (source_line_id);
create unique index uk_inv_stock_order_line_stock_order_id_line_no on t_edu.inv_stock_order_line (stock_order_id, line_no);
create index idx_inv_material_requisition_org_id on t_edu.inv_material_requisition (org_id);
create index idx_inv_material_requisition_warehouse_id on t_edu.inv_material_requisition (warehouse_id);
create index idx_inv_material_requisition_applicant_user_id on t_edu.inv_material_requisition (applicant_user_id);
create index idx_inv_material_requisition_department_id on t_edu.inv_material_requisition (department_id);
create index idx_inv_material_requisition_approved_by on t_edu.inv_material_requisition (approved_by);
create index idx_inv_material_requisition_rejected_by on t_edu.inv_material_requisition (rejected_by);
create index idx_inv_material_requisition_issued_by on t_edu.inv_material_requisition (issued_by);
create index idx_inv_material_requisition_stock_order_id on t_edu.inv_material_requisition (stock_order_id);
create unique index uk_inv_material_requisition_request_no on t_edu.inv_material_requisition (request_no);
create index idx_inv_material_requisition_line_org_id on t_edu.inv_material_requisition_line (org_id);
create index idx_inv_material_requisition_line_item_id on t_edu.inv_material_requisition_line (item_id);
create unique index uk_inv_material_requisition_line_requisition_id_line_no on t_edu.inv_material_requisition_line (requisition_id, line_no);
create index idx_inv_material_requisition_event_org_id on t_edu.inv_material_requisition_event (org_id);
create index idx_inv_material_requisition_event_requisition_id on t_edu.inv_material_requisition_event (requisition_id);
create index idx_inv_material_requisition_event_operator_user_id on t_edu.inv_material_requisition_event (operator_user_id);
create index idx_asset_location_parent_id on t_edu.asset_location (parent_id);
create index idx_asset_location_default_department_id on t_edu.asset_location (default_department_id);
create index idx_asset_location_default_custodian_user_id on t_edu.asset_location (default_custodian_user_id);
create unique index uk_asset_location_org_id_location_no on t_edu.asset_location (org_id, location_no) where deleted_at is null;
create index idx_asset_location_item_org_id on t_edu.asset_location_item (org_id);
create index idx_asset_location_item_item_id on t_edu.asset_location_item (item_id);
create index idx_asset_location_item_department_id on t_edu.asset_location_item (department_id);
create index idx_asset_location_item_custodian_user_id on t_edu.asset_location_item (custodian_user_id);
create index idx_asset_location_item_registered_by on t_edu.asset_location_item (registered_by);
create index idx_asset_location_item_voided_by on t_edu.asset_location_item (voided_by);
create unique index uk_asset_location_item_location_id_item_id on t_edu.asset_location_item (location_id, item_id) where deleted_at is null;
create index idx_asset_register_item_id on t_edu.asset_register (item_id);
create index idx_asset_register_location_id on t_edu.asset_register (location_id);
create index idx_asset_register_department_id on t_edu.asset_register (department_id);
create index idx_asset_register_custodian_user_id on t_edu.asset_register (custodian_user_id);
create index idx_asset_register_registered_by on t_edu.asset_register (registered_by);
create index idx_asset_register_voided_by on t_edu.asset_register (voided_by);
create unique index uk_asset_register_org_id_asset_no on t_edu.asset_register (org_id, asset_no) where deleted_at is null;
create index idx_asset_handover_transferor_user_id on t_edu.asset_handover (transferor_user_id);
create index idx_asset_handover_submitted_by on t_edu.asset_handover (submitted_by);
create index idx_asset_handover_completed_by on t_edu.asset_handover (completed_by);
create index idx_asset_handover_voided_by on t_edu.asset_handover (voided_by);
create unique index uk_asset_handover_org_id_handover_no on t_edu.asset_handover (org_id, handover_no);
create index idx_asset_handover_line_org_id on t_edu.asset_handover_line (org_id);
create index idx_asset_handover_line_handover_id on t_edu.asset_handover_line (handover_id);
create index idx_asset_handover_line_asset_register_id on t_edu.asset_handover_line (asset_register_id);
create index idx_asset_handover_line_location_item_id on t_edu.asset_handover_line (location_item_id);
create index idx_asset_handover_line_from_location_id on t_edu.asset_handover_line (from_location_id);
create index idx_asset_handover_line_from_department_id on t_edu.asset_handover_line (from_department_id);
create index idx_asset_handover_line_from_custodian_user_id on t_edu.asset_handover_line (from_custodian_user_id);
create index idx_asset_handover_line_to_location_id on t_edu.asset_handover_line (to_location_id);
create index idx_asset_handover_line_to_department_id on t_edu.asset_handover_line (to_department_id);
create index idx_asset_handover_line_to_custodian_user_id on t_edu.asset_handover_line (to_custodian_user_id);
create index idx_asset_handover_line_confirmed_by on t_edu.asset_handover_line (confirmed_by);
create index idx_asset_change_event_org_id on t_edu.asset_change_event (org_id);
create index idx_asset_change_event_asset_register_id on t_edu.asset_change_event (asset_register_id);
create index idx_asset_change_event_location_item_id on t_edu.asset_change_event (location_item_id);
create index idx_asset_change_event_from_location_id on t_edu.asset_change_event (from_location_id);
create index idx_asset_change_event_to_location_id on t_edu.asset_change_event (to_location_id);
create index idx_asset_change_event_from_department_id on t_edu.asset_change_event (from_department_id);
create index idx_asset_change_event_to_department_id on t_edu.asset_change_event (to_department_id);
create index idx_asset_change_event_from_custodian_user_id on t_edu.asset_change_event (from_custodian_user_id);
create index idx_asset_change_event_to_custodian_user_id on t_edu.asset_change_event (to_custodian_user_id);
create index idx_asset_change_event_operator_user_id on t_edu.asset_change_event (operator_user_id);
create index idx_asset_disposal_org_id on t_edu.asset_disposal (org_id);
create index idx_asset_disposal_asset_id on t_edu.asset_disposal (asset_id);
create index idx_asset_disposal_disposed_by on t_edu.asset_disposal (disposed_by);
create index idx_asset_disposal_voided_by on t_edu.asset_disposal (voided_by);
create unique index uk_asset_disposal_disposal_no on t_edu.asset_disposal (disposal_no);
create unique index uk_asset_disposal_source_repair_order_id on t_edu.asset_disposal (source_repair_order_id);
create index idx_wf_definition_org_id on t_edu.wf_definition (org_id);
create index idx_wf_definition_current_version_id on t_edu.wf_definition (current_version_id);
create unique index uk_wf_definition_definition_no on t_edu.wf_definition (definition_no) where deleted_at is null;
create unique index uk_wf_definition_version_definition_id_version_no on t_edu.wf_definition_version (definition_id, version_no);
create index idx_wf_instance_org_id on t_edu.wf_instance (org_id);
create index idx_wf_instance_definition_id on t_edu.wf_instance (definition_id);
create index idx_wf_instance_version_id on t_edu.wf_instance (version_id);
create index idx_wf_instance_started_by on t_edu.wf_instance (started_by);
create index idx_wf_task_org_id on t_edu.wf_task (org_id);
create index idx_wf_task_instance_id on t_edu.wf_task (instance_id);
create index idx_wf_task_assignee_user_id on t_edu.wf_task (assignee_user_id);
create index idx_wf_task_completed_by on t_edu.wf_task (completed_by);
create index idx_wf_task_candidate_org_id on t_edu.wf_task_candidate (org_id);
create index idx_wf_task_candidate_user_id on t_edu.wf_task_candidate (user_id);
create unique index uk_wf_task_candidate_task_id_user_id on t_edu.wf_task_candidate (task_id, user_id);
create index idx_wf_task_action_org_id on t_edu.wf_task_action (org_id);
create index idx_wf_task_action_instance_id on t_edu.wf_task_action (instance_id);
create index idx_wf_task_action_task_id on t_edu.wf_task_action (task_id);
create index idx_wf_task_action_actor_user_id on t_edu.wf_task_action (actor_user_id);
create index idx_wf_cc_record_org_id on t_edu.wf_cc_record (org_id);
create index idx_wf_cc_record_instance_id on t_edu.wf_cc_record (instance_id);
create index idx_wf_cc_record_task_id on t_edu.wf_cc_record (task_id);
create index idx_wf_cc_record_recipient_user_id on t_edu.wf_cc_record (recipient_user_id);
create index idx_ntf_notice_org_id on t_edu.ntf_notice (org_id);
create index idx_ntf_notice_published_by on t_edu.ntf_notice (published_by);
create index idx_ntf_notice_target_org_id on t_edu.ntf_notice_target (org_id);
create index idx_ntf_notice_target_notice_id on t_edu.ntf_notice_target (notice_id);
create index idx_ntf_notice_target_role_id on t_edu.ntf_notice_target (role_id);
create index idx_ntf_notice_target_user_id on t_edu.ntf_notice_target (user_id);
create index idx_ntf_notice_read_org_id on t_edu.ntf_notice_read (org_id);
create index idx_ntf_notice_read_user_id on t_edu.ntf_notice_read (user_id);
create unique index uk_ntf_notice_read_notice_id_user_id on t_edu.ntf_notice_read (notice_id, user_id);
create unique index uk_ntf_scene_scene_key on t_edu.ntf_scene (scene_key) where deleted_at is null;
create unique index uk_ntf_scene_channel_scene_id_channel_code on t_edu.ntf_scene_channel (scene_id, channel_code);
create unique index uk_ntf_template_scene_id_channel_code on t_edu.ntf_template (scene_id, channel_code) where deleted_at is null;
create index idx_ntf_route_scene_id on t_edu.ntf_route (scene_id);
create index idx_ntf_route_role_id on t_edu.ntf_route (role_id);
create index idx_ntf_route_user_id on t_edu.ntf_route (user_id);
create index idx_ntf_route_permission_id on t_edu.ntf_route (permission_id);
create index idx_ntf_notification_org_id on t_edu.ntf_notification (org_id);
create index idx_ntf_notification_scene_id on t_edu.ntf_notification (scene_id);
create unique index uk_ntf_notification_event_key on t_edu.ntf_notification (event_key);
create index idx_ntf_recipient_org_id on t_edu.ntf_recipient (org_id);
create index idx_ntf_recipient_user_id on t_edu.ntf_recipient (user_id);
create unique index uk_ntf_recipient_notification_id_user_id on t_edu.ntf_recipient (notification_id, user_id);
create index idx_ntf_preference_scene_id on t_edu.ntf_preference (scene_id);
create unique index uk_ntf_preference_user_id_scene_id_channel_code on t_edu.ntf_preference (user_id, scene_id, channel_code);
create index idx_ntf_channel_binding_user_id on t_edu.ntf_channel_binding (user_id);
create unique index uk_ntf_channel_binding_channel_code_provider_code_appid_externa on t_edu.ntf_channel_binding (channel_code, provider_code, appid, external_user_no) where deleted_at is null;
create index idx_ntf_delivery_log_org_id on t_edu.ntf_delivery_log (org_id);
create index idx_ntf_delivery_log_recipient_id on t_edu.ntf_delivery_log (recipient_id);
create index idx_ntf_event_log_org_id on t_edu.ntf_event_log (org_id);
create index idx_ntf_event_log_scene_id on t_edu.ntf_event_log (scene_id);
create index idx_audit_operation_log_org_id on t_edu.audit_operation_log (org_id);
create index idx_audit_operation_log_actor_user_id on t_edu.audit_operation_log (actor_user_id);
create index idx_ai_resource_active_bundle_id on t_edu.ai_resource_active (bundle_id);

-- 有效期不重叠（排除约束）
alter table t_edu.edu_class_head_teacher add constraint ex_edu_class_head_teacher_period exclude using gist (class_id with =, daterange(valid_from, valid_to, '[)') with &&);
alter table t_edu.edu_registration add constraint ex_edu_registration_period exclude using gist (student_id with =, daterange(valid_from, valid_to, '[)') with &&) where (deleted_at is null);
-- 说明：行政班成员“同一时间只在一个行政班”需判断班级类型，由触发器或应用校验

-- 注释
comment on table public.auth_user is '登录账号：一行为一个可以登录的账号（全局唯一，不属于任何租户）。统一登录的账号。登录成功后，进入哪个租户、看到哪些数据，由该租户 schema 中的租户内用户 `sys_user` 决定。';
comment on column public.auth_user.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column public.auth_user.email is '登录邮箱；敏感：个人；全局唯一';
comment on column public.auth_user.mobile is '登录手机号；敏感：个人；全局唯一';
comment on column public.auth_user.password_hash is '密码哈希；敏感：机密；只供认证服务读取';
comment on column public.auth_user.is_active is '是否启用；停用后不能登录';
comment on column public.auth_user.is_email_verified is '邮箱是否已验证';
comment on column public.auth_user.password_changed_at is '最近改密时间';
comment on column public.auth_user.is_password_change_required is '下次登录必须改密';
comment on column public.auth_user.failed_login_count is '连续登录失败次数；达到阈值后锁定';
comment on column public.auth_user.locked_until is '锁定截止时间';
comment on column public.auth_user.created_at is '创建时间';
comment on column public.auth_user.created_by is '创建人；引用登录账号；系统任务写入时为空';
comment on column public.auth_user.updated_at is '修改时间';
comment on column public.auth_user.updated_by is '修改人；引用登录账号';
comment on column public.auth_user.flex_form is '扩展字段；账号级扩展信息，与租户无关；学校自定义的用户字段在 sys_user.flex_form；默认 {}';
comment on table public.auth_identity is '外部身份：一行为一个账号绑定的一个外部登录身份。微信、企业微信等外部身份与登录账号的绑定，用于扫码或一键登录。';
comment on column public.auth_identity.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column public.auth_identity.auth_user_id is '登录账号';
comment on column public.auth_identity.provider is '身份提供方；字典 ntf_provider';
comment on column public.auth_identity.appid is '应用 ID';
comment on column public.auth_identity.external_user_no is '外部用户标识；敏感：个人；如微信 openid';
comment on column public.auth_identity.unionid is '微信 unionid；敏感：个人';
comment on column public.auth_identity.created_at is '创建时间';
comment on column public.auth_identity.created_by is '创建人；引用登录账号；系统任务写入时为空';
comment on column public.auth_identity.updated_at is '修改时间';
comment on column public.auth_identity.updated_by is '修改人；引用登录账号';
comment on column public.auth_identity.flex_form is '扩展字段；账号级扩展信息，与租户无关；学校自定义的用户字段在 sys_user.flex_form；默认 {}';
comment on table public.auth_password_history is '密码历史：一行为一次密码设置。用于“不得与最近 N 次密码相同”的校验。';
comment on column public.auth_password_history.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column public.auth_password_history.auth_user_id is '登录账号';
comment on column public.auth_password_history.password_hash is '历史密码哈希；敏感：机密';
comment on column public.auth_password_history.created_at is '创建时间';
comment on table public.auth_tenant is '租户：一行为一个租户（一个教育集团或一所学校）。租户目录。每个租户的业务数据在自己的 schema 中（`schema_name`），不同租户互不可见；登录时据此切换 schema。';
comment on column public.auth_tenant.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column public.auth_tenant.tenant_no is '租户编号；小写字母、数字、下划线；schema 名为 t_<租户编号>';
comment on column public.auth_tenant.tenant_name is '租户名称';
comment on column public.auth_tenant.schema_name is '租户 schema；如 t_edu；创建后不修改';
comment on column public.auth_tenant.is_active is '是否启用；停用后该租户的用户不能登录';
comment on column public.auth_tenant.created_at is '创建时间';
comment on column public.auth_tenant.created_by is '创建人；引用登录账号；系统任务写入时为空';
comment on column public.auth_tenant.updated_at is '修改时间';
comment on column public.auth_tenant.updated_by is '修改人；引用登录账号';
comment on column public.auth_tenant.flex_form is '扩展字段；账号级扩展信息，与租户无关；学校自定义的用户字段在 sys_user.flex_form；默认 {}';
comment on table public.auth_tenant_plugin is '租户启用的能力包：一行为某个租户对某个能力包的启用状态。租户级能力包开通记录；ready 且 is_active 才允许请求，停用保留业务数据。';
comment on column public.auth_tenant_plugin.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column public.auth_tenant_plugin.tenant_id is '所属租户；删除租户时级联删除';
comment on column public.auth_tenant_plugin.plugin_key is '能力包稳定标识；与 plugin.toml 的 key 一致';
comment on column public.auth_tenant_plugin.installed_version is '最近成功开通的代码版本；迁移修订以租户 alembic_version 为准';
comment on column public.auth_tenant_plugin.provisioning_status_code is '开通状态；字典 auth_tenant_plugin_provisioning_status；pending、installing、ready、failed';
comment on column public.auth_tenant_plugin.is_active is '是否启用；只有 ready 且启用时开放入口';
comment on column public.auth_tenant_plugin.enabled_at is '最近一次启用时间';
comment on column public.auth_tenant_plugin.last_error_type is '最近开通失败的异常类别；不包含连接串、凭据或个人信息';
comment on column public.auth_tenant_plugin.created_at is '创建时间';
comment on column public.auth_tenant_plugin.created_by is '创建人；引用登录账号；系统任务写入时为空';
comment on column public.auth_tenant_plugin.updated_at is '修改时间';
comment on column public.auth_tenant_plugin.updated_by is '修改人；引用登录账号';
comment on column public.auth_tenant_plugin.flex_form is '扩展字段；账号级扩展信息，与租户无关；学校自定义的用户字段在 sys_user.flex_form；默认 {}';
comment on table public.auth_membership is '账号可进入的租户：一行为一个账号可以进入的一个租户。登录后供用户选择进入哪个租户。由开通、停用租户内用户的流程同步维护。';
comment on column public.auth_membership.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column public.auth_membership.auth_user_id is '登录账号';
comment on column public.auth_membership.tenant_id is '租户';
comment on column public.auth_membership.last_entered_at is '最近进入时间';
comment on column public.auth_membership.is_active is '是否可进入';
comment on column public.auth_membership.created_at is '创建时间';
comment on column public.auth_membership.created_by is '创建人；引用登录账号；系统任务写入时为空';
comment on column public.auth_membership.updated_at is '修改时间';
comment on column public.auth_membership.updated_by is '修改人；引用登录账号';
comment on column public.auth_membership.flex_form is '扩展字段；账号级扩展信息，与租户无关；学校自定义的用户字段在 sys_user.flex_form；默认 {}';
comment on table public.auth_login_log is '登录日志：一行为一次登录尝试。成功和失败的登录都记录。';
comment on column public.auth_login_log.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column public.auth_login_log.auth_user_id is '登录账号；登录失败且账号不存在时为空';
comment on column public.auth_login_log.login_name is '登录名；敏感：个人；用户输入的邮箱或手机号';
comment on column public.auth_login_log.ip_address is 'IP 地址；敏感：个人';
comment on column public.auth_login_log.user_agent is '终端信息';
comment on column public.auth_login_log.is_success is '是否成功';
comment on column public.auth_login_log.message is '结果说明';
comment on column public.auth_login_log.created_at is '创建时间';
comment on table t_edu.sys_org is '组织：一行为组织树中的一个节点（集团、学校或校区）。本租户内部的组织架构。教学数据的 `org_id` 指向校区；只有一个校区的学校，校区即学校本身。';
comment on column t_edu.sys_org.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_org.org_no is '组织编号';
comment on column t_edu.sys_org.org_name is '组织名称';
comment on column t_edu.sys_org.org_type_code is '组织类型；字典 sys_org_type';
comment on column t_edu.sys_org.parent_id is '上级组织';
comment on column t_edu.sys_org.contact_name is '联系人；敏感：个人';
comment on column t_edu.sys_org.contact_phone is '联系电话；敏感：个人';
comment on column t_edu.sys_org.province is '省';
comment on column t_edu.sys_org.city is '市';
comment on column t_edu.sys_org.district is '区县';
comment on column t_edu.sys_org.address is '详细地址';
comment on column t_edu.sys_org.sort_no is '排序';
comment on column t_edu.sys_org.is_active is '是否启用';
comment on column t_edu.sys_org.remark is '备注';
comment on column t_edu.sys_org.created_at is '创建时间';
comment on column t_edu.sys_org.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_org.updated_at is '修改时间';
comment on column t_edu.sys_org.updated_by is '修改人';
comment on column t_edu.sys_org.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.sys_org.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.sys_org.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_department is '部门：一行为一个部门（如教务科、学生科、教研组）。部门树；负责人引用租户内用户。';
comment on column t_edu.sys_department.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_department.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.sys_department.department_no is '部门编号';
comment on column t_edu.sys_department.department_name is '部门名称';
comment on column t_edu.sys_department.parent_id is '上级部门';
comment on column t_edu.sys_department.manager_user_id is '部门负责人';
comment on column t_edu.sys_department.sort_no is '排序';
comment on column t_edu.sys_department.is_active is '是否启用';
comment on column t_edu.sys_department.remark is '备注';
comment on column t_edu.sys_department.created_at is '创建时间';
comment on column t_edu.sys_department.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_department.updated_at is '修改时间';
comment on column t_edu.sys_department.updated_by is '修改人';
comment on column t_edu.sys_department.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.sys_department.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.sys_department.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_setting is '系统参数：一行为一个系统参数。代码读取的系统参数，`setting_key` 由代码定义，创建后不可修改。';
comment on column t_edu.sys_setting.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_setting.setting_key is '参数标识；代码中引用，如 password_min_length';
comment on column t_edu.sys_setting.setting_name is '参数名称';
comment on column t_edu.sys_setting.setting_value is '参数值';
comment on column t_edu.sys_setting.value_type_code is '值类型；字典 sys_value_type';
comment on column t_edu.sys_setting.setting_group_code is '参数分组；字典 sys_setting_group';
comment on column t_edu.sys_setting.description is '说明';
comment on column t_edu.sys_setting.is_active is '是否启用';
comment on column t_edu.sys_setting.created_at is '创建时间';
comment on column t_edu.sys_setting.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_setting.updated_at is '修改时间';
comment on column t_edu.sys_setting.updated_by is '修改人';
comment on column t_edu.sys_setting.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.sys_setting.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.sys_setting.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_user is '租户内用户：一行为一个登录账号在一个租户中的用户身份。用户进入租户后的身份：所属组织、部门、角色都挂在这里。姓名、电话等人员信息在 `md_person`（经 `md_person.user_id` 关联）。';
comment on column t_edu.sys_user.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_user.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.sys_user.auth_user_id is '登录账号；跨 schema 引用 `public.auth_user`；本租户内唯一';
comment on column t_edu.sys_user.display_name is '显示名称；敏感：个人';
comment on column t_edu.sys_user.avatar_url is '头像';
comment on column t_edu.sys_user.department_id is '所属部门';
comment on column t_edu.sys_user.org_access_mode_code is '组织访问方式；字典 sys_org_access_mode';
comment on column t_edu.sys_user.is_active is '是否启用';
comment on column t_edu.sys_user.created_at is '创建时间';
comment on column t_edu.sys_user.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_user.updated_at is '修改时间';
comment on column t_edu.sys_user.updated_by is '修改人';
comment on column t_edu.sys_user.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.sys_user.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.sys_user.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_user_org is '用户可访问的组织：一行为一个用户被授权访问的一个组织。用户除主组织外还能访问的组织（如集团管理人员访问多个校区）。';
comment on column t_edu.sys_user_org.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_user_org.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.sys_user_org.user_id is '用户';
comment on column t_edu.sys_user_org.access_type_code is '授权类型；字典 sys_user_org_access_type';
comment on column t_edu.sys_user_org.is_primary is '是否主组织';
comment on column t_edu.sys_user_org.created_at is '创建时间';
comment on column t_edu.sys_user_org.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_user_org.updated_at is '修改时间';
comment on column t_edu.sys_user_org.updated_by is '修改人';
comment on column t_edu.sys_user_org.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_role is '角色：一行为一个角色。角色是学校配置的权限与数据范围组合。代码不按角色名判断；内置管理员角色以 `is_builtin` 防止删除，数据范围为全部、拥有全部权限。';
comment on column t_edu.sys_role.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_role.role_no is '角色编号';
comment on column t_edu.sys_role.role_name is '角色名称';
comment on column t_edu.sys_role.description is '说明';
comment on column t_edu.sys_role.data_scope_code is '数据范围；字典 sys_data_scope';
comment on column t_edu.sys_role.is_builtin is '是否内置；内置角色不可删除';
comment on column t_edu.sys_role.is_active is '是否启用';
comment on column t_edu.sys_role.created_at is '创建时间';
comment on column t_edu.sys_role.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_role.updated_at is '修改时间';
comment on column t_edu.sys_role.updated_by is '修改人';
comment on column t_edu.sys_role.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.sys_role.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.sys_role.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_user_role is '用户角色：一行为一个用户拥有的一个角色。';
comment on column t_edu.sys_user_role.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_user_role.user_id is '用户';
comment on column t_edu.sys_user_role.role_id is '角色';
comment on column t_edu.sys_user_role.created_at is '创建时间';
comment on column t_edu.sys_user_role.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_user_role.updated_at is '修改时间';
comment on column t_edu.sys_user_role.updated_by is '修改人';
comment on column t_edu.sys_user_role.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_permission is '权限：一行为一个功能权限点。权限由代码定义，开通租户时从模板生成；接口按 `permission_key` 校验。';
comment on column t_edu.sys_permission.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_permission.permission_key is '权限标识；如 leave:approve';
comment on column t_edu.sys_permission.permission_name is '权限名称';
comment on column t_edu.sys_permission.module_code is '所属模块；字典 sys_module';
comment on column t_edu.sys_permission.is_active is '是否启用';
comment on column t_edu.sys_permission.created_at is '创建时间';
comment on column t_edu.sys_permission.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_permission.updated_at is '修改时间';
comment on column t_edu.sys_permission.updated_by is '修改人';
comment on column t_edu.sys_permission.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.sys_permission.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.sys_permission.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_role_permission is '角色权限：一行为一个角色拥有的一个权限。';
comment on column t_edu.sys_role_permission.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_role_permission.role_id is '角色';
comment on column t_edu.sys_role_permission.permission_id is '权限';
comment on column t_edu.sys_role_permission.data_scope_code is '数据范围；字典 sys_data_scope；为空时取角色的数据范围';
comment on column t_edu.sys_role_permission.created_at is '创建时间';
comment on column t_edu.sys_role_permission.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_role_permission.updated_at is '修改时间';
comment on column t_edu.sys_role_permission.updated_by is '修改人';
comment on column t_edu.sys_role_permission.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_menu is '菜单：一行为管理端的一个菜单、目录或按钮。菜单每个租户一份，`menu_key` 对应前端页面组件。';
comment on column t_edu.sys_menu.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_menu.menu_key is '菜单标识';
comment on column t_edu.sys_menu.menu_name is '菜单名称';
comment on column t_edu.sys_menu.menu_type_code is '菜单类型；字典 sys_menu_type';
comment on column t_edu.sys_menu.parent_id is '上级菜单';
comment on column t_edu.sys_menu.path is '路由路径';
comment on column t_edu.sys_menu.component is '页面组件';
comment on column t_edu.sys_menu.icon is '图标';
comment on column t_edu.sys_menu.permission_id is '所需权限';
comment on column t_edu.sys_menu.is_external is '是否外链';
comment on column t_edu.sys_menu.external_url is '外链地址';
comment on column t_edu.sys_menu.open_target_code is '打开方式；字典 sys_open_target';
comment on column t_edu.sys_menu.sort_no is '排序';
comment on column t_edu.sys_menu.is_visible is '是否显示';
comment on column t_edu.sys_menu.is_active is '是否启用';
comment on column t_edu.sys_menu.remark is '备注';
comment on column t_edu.sys_menu.created_at is '创建时间';
comment on column t_edu.sys_menu.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_menu.updated_at is '修改时间';
comment on column t_edu.sys_menu.updated_by is '修改人';
comment on column t_edu.sys_menu.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.sys_menu.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.sys_menu.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_role_menu is '角色菜单：一行为一个角色可见的一个菜单。';
comment on column t_edu.sys_role_menu.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_role_menu.role_id is '角色';
comment on column t_edu.sys_role_menu.menu_id is '菜单';
comment on column t_edu.sys_role_menu.created_at is '创建时间';
comment on column t_edu.sys_role_menu.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_role_menu.updated_at is '修改时间';
comment on column t_edu.sys_role_menu.updated_by is '修改人';
comment on column t_edu.sys_role_menu.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_user_favorite is '用户菜单收藏：一行为一个租户用户收藏的一个管理端菜单。用户只能收藏当前角色授权菜单树中启用、可见、非外链且可直接打开的叶子页面；`sort_no` 保存用户拖拽后的展示顺序。';
comment on column t_edu.sys_user_favorite.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_user_favorite.user_id is '收藏用户';
comment on column t_edu.sys_user_favorite.menu_id is '收藏菜单';
comment on column t_edu.sys_user_favorite.sort_no is '收藏展示顺序；从 0 开始';
comment on column t_edu.sys_user_favorite.created_at is '创建时间';
comment on column t_edu.sys_user_favorite.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_user_favorite.updated_at is '修改时间';
comment on column t_edu.sys_user_favorite.updated_by is '修改人';
comment on column t_edu.sys_user_favorite.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_miniapp_menu is '小程序菜单：一行为小程序某个门户中的一个菜单项。';
comment on column t_edu.sys_miniapp_menu.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_miniapp_menu.portal_code is '门户；字典 sys_miniapp_portal';
comment on column t_edu.sys_miniapp_menu.menu_key is '菜单标识；门户内唯一';
comment on column t_edu.sys_miniapp_menu.menu_name is '菜单名称';
comment on column t_edu.sys_miniapp_menu.group_key is '分组标识';
comment on column t_edu.sys_miniapp_menu.group_name is '分组名称';
comment on column t_edu.sys_miniapp_menu.path is '页面路径';
comment on column t_edu.sys_miniapp_menu.sort_no is '排序';
comment on column t_edu.sys_miniapp_menu.is_active is '是否启用';
comment on column t_edu.sys_miniapp_menu.created_at is '创建时间';
comment on column t_edu.sys_miniapp_menu.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_miniapp_menu.updated_at is '修改时间';
comment on column t_edu.sys_miniapp_menu.updated_by is '修改人';
comment on column t_edu.sys_miniapp_menu.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.sys_miniapp_menu.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.sys_miniapp_menu.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_user_miniapp_favorite is '用户小程序常用菜单：一行为一个租户用户固定的一个小程序入口。用户只能选择当前角色已授权、已启用且可直接打开的小程序菜单；数量不设业务上限，`sort_no` 保存用户调整后的首页展示顺序。';
comment on column t_edu.sys_user_miniapp_favorite.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_user_miniapp_favorite.user_id is '收藏用户';
comment on column t_edu.sys_user_miniapp_favorite.miniapp_menu_id is '小程序菜单';
comment on column t_edu.sys_user_miniapp_favorite.sort_no is '常用菜单展示顺序；从 0 开始';
comment on column t_edu.sys_user_miniapp_favorite.created_at is '创建时间';
comment on column t_edu.sys_user_miniapp_favorite.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_user_miniapp_favorite.updated_at is '修改时间';
comment on column t_edu.sys_user_miniapp_favorite.updated_by is '修改人';
comment on column t_edu.sys_user_miniapp_favorite.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_role_miniapp_menu is '角色小程序菜单：一行为一个角色在小程序中可见的一个菜单。';
comment on column t_edu.sys_role_miniapp_menu.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_role_miniapp_menu.role_id is '角色';
comment on column t_edu.sys_role_miniapp_menu.miniapp_menu_id is '小程序菜单';
comment on column t_edu.sys_role_miniapp_menu.created_at is '创建时间';
comment on column t_edu.sys_role_miniapp_menu.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_role_miniapp_menu.updated_at is '修改时间';
comment on column t_edu.sys_role_miniapp_menu.updated_by is '修改人';
comment on column t_edu.sys_role_miniapp_menu.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_dict is '字典：一行为一个字典（如“请假类型”）。每个租户 schema 一份完整字典。内置字典由平台定义，开通租户时生成、升级时同步。';
comment on column t_edu.sys_dict.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_dict.dict_code is '字典编码；如 edu_leave_type；字典表自身豁免“_code 引用字典”规则';
comment on column t_edu.sys_dict.dict_name is '字典名称';
comment on column t_edu.sys_dict.description is '说明';
comment on column t_edu.sys_dict.is_tenant_extensible is '学校可否扩展；是否允许学校增加自己的字典项';
comment on column t_edu.sys_dict.is_active is '是否启用';
comment on column t_edu.sys_dict.created_at is '创建时间';
comment on column t_edu.sys_dict.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_dict.updated_at is '修改时间';
comment on column t_edu.sys_dict.updated_by is '修改人';
comment on column t_edu.sys_dict.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.sys_dict.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.sys_dict.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.sys_dict_item is '字典项：一行为字典中的一个取值。业务表 `_code` 字段存的就是 `item_code`。内置项由平台定义，学校自己增加的项 `is_builtin` 为否。';
comment on column t_edu.sys_dict_item.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.sys_dict_item.dict_id is '所属字典';
comment on column t_edu.sys_dict_item.item_code is '取值编码；小写英文，业务表中保存的值';
comment on column t_edu.sys_dict_item.item_name is '取值名称；界面显示的中文';
comment on column t_edu.sys_dict_item.sort_no is '排序';
comment on column t_edu.sys_dict_item.is_builtin is '是否内置；平台定义的内置项不可删除，只能停用';
comment on column t_edu.sys_dict_item.is_active is '是否启用';
comment on column t_edu.sys_dict_item.remark is '备注';
comment on column t_edu.sys_dict_item.created_at is '创建时间';
comment on column t_edu.sys_dict_item.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.sys_dict_item.updated_at is '修改时间';
comment on column t_edu.sys_dict_item.updated_by is '修改人';
comment on column t_edu.sys_dict_item.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.sys_dict_item.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.sys_dict_item.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.md_party is '主体：一行为一个参与业务的主体（自然人或机构）。人员和外部机构的共同父表。';
comment on column t_edu.md_party.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.md_party.party_type_code is '主体类型；字典 md_party_type';
comment on column t_edu.md_party.display_name is '显示名称';
comment on column t_edu.md_party.is_active is '是否有效';
comment on column t_edu.md_party.created_at is '创建时间';
comment on column t_edu.md_party.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.md_party.updated_at is '修改时间';
comment on column t_edu.md_party.updated_by is '修改人';
comment on column t_edu.md_party.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.md_party.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.md_party.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.md_person is '人员：一行为一个人（终身一条）。子类型表，主键为 `party_id`。学生、教师、监护人都通过 `party_id` 关联到这里。';
comment on column t_edu.md_person.party_id is '主体 ID；主键兼外键，引用 md_party.id';
comment on column t_edu.md_person.full_name is '姓名；敏感：个人';
comment on column t_edu.md_person.gender_code is '性别；字典 md_gender';
comment on column t_edu.md_person.birth_date is '出生日期；敏感：个人';
comment on column t_edu.md_person.user_id is '租户内用户；有账号的人才有；本租户内唯一';
comment on column t_edu.md_person.photo_file_id is '照片文件；敏感：个人；引用文件中心';
comment on column t_edu.md_person.created_at is '创建时间';
comment on column t_edu.md_person.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.md_person.updated_at is '修改时间';
comment on column t_edu.md_person.updated_by is '修改人';
comment on column t_edu.md_person.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.md_person.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.md_person.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.md_person_pii is '人员身份信息：一行为一个人的一种证件（personal identity information）。人员身份信息（personal identity information）：证件类机密信息，单独授权，加密存储。AI 和报表不可读取。';
comment on column t_edu.md_person_pii.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.md_person_pii.party_id is '人员';
comment on column t_edu.md_person_pii.identity_type_code is '证件类型；字典 md_identity_type';
comment on column t_edu.md_person_pii.identity_no_encrypted is '证件号（密文）；敏感：机密';
comment on column t_edu.md_person_pii.identity_no_hash is '证件号哈希；敏感：机密；用于精确查找与去重';
comment on column t_edu.md_person_pii.identity_no_masked is '证件号（脱敏）；敏感：机密；如 3501**********1234';
comment on column t_edu.md_person_pii.created_at is '创建时间';
comment on column t_edu.md_person_pii.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.md_person_pii.updated_at is '修改时间';
comment on column t_edu.md_person_pii.updated_by is '修改人';
comment on column t_edu.md_person_pii.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.md_person_pii.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.md_person_pii.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.md_person_contact is '人员联系方式：一行为一个人的一个联系方式。一人可有多个手机号、住址等；登录手机号在 `public.auth_user`，与这里含义不同。';
comment on column t_edu.md_person_contact.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.md_person_contact.party_id is '人员';
comment on column t_edu.md_person_contact.contact_type_code is '联系方式类型；字典 md_contact_type';
comment on column t_edu.md_person_contact.contact_value is '联系方式；敏感：个人';
comment on column t_edu.md_person_contact.contact_value_hash is '联系方式哈希；按手机号查人用';
comment on column t_edu.md_person_contact.purpose_code is '用途；字典 md_contact_purpose';
comment on column t_edu.md_person_contact.is_primary is '是否主要联系方式';
comment on column t_edu.md_person_contact.is_verified is '是否已验证';
comment on column t_edu.md_person_contact.verified_at is '验证时间';
comment on column t_edu.md_person_contact.created_at is '创建时间';
comment on column t_edu.md_person_contact.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.md_person_contact.updated_at is '修改时间';
comment on column t_edu.md_person_contact.updated_by is '修改人';
comment on column t_edu.md_person_contact.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.md_person_contact.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.md_person_contact.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.md_organization is '外部机构：一行为一个与业务往来的外部机构。生源学校、实习企业、供应商等外部机构；不是本租户的组织架构（那是 `sys_org`）。子类型表，主键为 `party_id`。';
comment on column t_edu.md_organization.party_id is '主体 ID；主键兼外键，引用 md_party.id';
comment on column t_edu.md_organization.legal_name is '法定名称';
comment on column t_edu.md_organization.credit_no is '统一社会信用代码';
comment on column t_edu.md_organization.organization_type_code is '机构类型；字典 md_organization_type';
comment on column t_edu.md_organization.created_at is '创建时间';
comment on column t_edu.md_organization.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.md_organization.updated_at is '修改时间';
comment on column t_edu.md_organization.updated_by is '修改人';
comment on column t_edu.md_organization.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.md_organization.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.md_organization.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.hr_employee_bank_account is '员工银行账户：一行为一名员工的一个收款账户。机密信息，单独授权，加密存储。';
comment on column t_edu.hr_employee_bank_account.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.hr_employee_bank_account.party_id is '人员';
comment on column t_edu.hr_employee_bank_account.account_name is '户名；敏感：机密';
comment on column t_edu.hr_employee_bank_account.account_no_encrypted is '账号（密文）；敏感：机密';
comment on column t_edu.hr_employee_bank_account.account_no_masked is '账号（脱敏）；敏感：机密';
comment on column t_edu.hr_employee_bank_account.bank_name is '开户行；敏感：机密';
comment on column t_edu.hr_employee_bank_account.is_primary is '是否主要账户';
comment on column t_edu.hr_employee_bank_account.created_at is '创建时间';
comment on column t_edu.hr_employee_bank_account.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.hr_employee_bank_account.updated_at is '修改时间';
comment on column t_edu.hr_employee_bank_account.updated_by is '修改人';
comment on column t_edu.hr_employee_bank_account.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.hr_employee_bank_account.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.hr_employee_bank_account.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_academic_year is '学年：一行为一个学年。';
comment on column t_edu.edu_academic_year.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_academic_year.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_academic_year.academic_year_no is '学年编号；如 2026-2027';
comment on column t_edu.edu_academic_year.start_date is '开始日期';
comment on column t_edu.edu_academic_year.end_date is '结束日期';
comment on column t_edu.edu_academic_year.created_at is '创建时间';
comment on column t_edu.edu_academic_year.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_academic_year.updated_at is '修改时间';
comment on column t_edu.edu_academic_year.updated_by is '修改人';
comment on column t_edu.edu_academic_year.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_academic_year.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_academic_year.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_term is '学期：一行为一个学期。“本学期”统一指本组织 `is_current = true` 的学期。';
comment on column t_edu.edu_term.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_term.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_term.academic_year_id is '学年';
comment on column t_edu.edu_term.term_name is '学期名称；如 2026 秋季学期';
comment on column t_edu.edu_term.term_no is '学期序号；1 或 2';
comment on column t_edu.edu_term.start_date is '开始日期';
comment on column t_edu.edu_term.end_date is '结束日期';
comment on column t_edu.edu_term.teaching_weeks is '教学周数';
comment on column t_edu.edu_term.is_current is '是否当前学期；同一组织同时只有一个当前学期';
comment on column t_edu.edu_term.is_active is '是否启用';
comment on column t_edu.edu_term.created_at is '创建时间';
comment on column t_edu.edu_term.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_term.updated_at is '修改时间';
comment on column t_edu.edu_term.updated_by is '修改人';
comment on column t_edu.edu_term.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_term.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_term.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_time_slot is '节次：一行为一天中的一个节次。';
comment on column t_edu.edu_time_slot.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_time_slot.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_time_slot.slot_name is '节次名称；如 第一节';
comment on column t_edu.edu_time_slot.sort_no is '排序';
comment on column t_edu.edu_time_slot.start_time is '开始时间';
comment on column t_edu.edu_time_slot.end_time is '结束时间';
comment on column t_edu.edu_time_slot.slot_type_code is '节次类型；字典 edu_slot_type';
comment on column t_edu.edu_time_slot.is_schedulable is '是否可排课';
comment on column t_edu.edu_time_slot.is_teaching is '是否计入课时';
comment on column t_edu.edu_time_slot.is_shown_in_timetable is '是否在课表显示';
comment on column t_edu.edu_time_slot.is_active is '是否启用';
comment on column t_edu.edu_time_slot.created_at is '创建时间';
comment on column t_edu.edu_time_slot.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_time_slot.updated_at is '修改时间';
comment on column t_edu.edu_time_slot.updated_by is '修改人';
comment on column t_edu.edu_time_slot.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_time_slot.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_time_slot.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_room is '教室场地：一行为一个教室或场地。';
comment on column t_edu.edu_room.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_room.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_room.room_no is '场地编号';
comment on column t_edu.edu_room.room_name is '场地名称';
comment on column t_edu.edu_room.room_type_code is '场地类型；字典 edu_room_type';
comment on column t_edu.edu_room.capacity is '容纳人数';
comment on column t_edu.edu_room.is_active is '是否启用';
comment on column t_edu.edu_room.created_at is '创建时间';
comment on column t_edu.edu_room.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_room.updated_at is '修改时间';
comment on column t_edu.edu_room.updated_by is '修改人';
comment on column t_edu.edu_room.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_room.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_room.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_major is '专业：一行为一个专业。';
comment on column t_edu.edu_major.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_major.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_major.major_no is '专业编号';
comment on column t_edu.edu_major.major_name is '专业名称';
comment on column t_edu.edu_major.department_id is '所属系部';
comment on column t_edu.edu_major.is_active is '是否启用';
comment on column t_edu.edu_major.created_at is '创建时间';
comment on column t_edu.edu_major.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_major.updated_at is '修改时间';
comment on column t_edu.edu_major.updated_by is '修改人';
comment on column t_edu.edu_major.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_major.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_major.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_course is '课程：一行为一门课程。';
comment on column t_edu.edu_course.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_course.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_course.course_no is '课程编号';
comment on column t_edu.edu_course.course_name is '课程名称';
comment on column t_edu.edu_course.major_id is '所属专业；公共课为空';
comment on column t_edu.edu_course.course_type_code is '课程类型；字典 edu_course_type';
comment on column t_edu.edu_course.is_lab_required is '是否需要机房或实训室';
comment on column t_edu.edu_course.default_consecutive_periods is '默认连排节数';
comment on column t_edu.edu_course.is_active is '是否启用';
comment on column t_edu.edu_course.created_at is '创建时间';
comment on column t_edu.edu_course.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_course.updated_at is '修改时间';
comment on column t_edu.edu_course.updated_by is '修改人';
comment on column t_edu.edu_course.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_course.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_course.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_student is '学生（在校身份）：一行为一个人在一所学校的在校身份；同一人在不同学校各一行。角色表：以 `id` 为主键，`party_id` 关联人员。班级、考勤、请假、成绩、收费都关联这里的 `id`（即 `student_id`）。';
comment on column t_edu.edu_student.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_student.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_student.party_id is '人员';
comment on column t_edu.edu_student.student_no is '学号；本校编号';
comment on column t_edu.edu_student.admission_date is '入学日期';
comment on column t_edu.edu_student.status_code is '在校状态；字典 edu_student_status';
comment on column t_edu.edu_student.created_at is '创建时间';
comment on column t_edu.edu_student.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_student.updated_at is '修改时间';
comment on column t_edu.edu_student.updated_by is '修改人';
comment on column t_edu.edu_student.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_student.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_student.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_registration is '学籍：一行为一个在校身份从入学到离校的一条学籍。学籍状态只能经学籍异动改变。';
comment on column t_edu.edu_registration.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_registration.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_registration.student_id is '学生';
comment on column t_edu.edu_registration.registration_no is '全国学籍号；通常终身不变，可关联同一人在各校的记录';
comment on column t_edu.edu_registration.cohort is '届（入学年份）；如 2024';
comment on column t_edu.edu_registration.major_id is '专业';
comment on column t_edu.edu_registration.study_years is '学制（年）';
comment on column t_edu.edu_registration.study_mode_code is '学习形式；字典 edu_study_mode';
comment on column t_edu.edu_registration.status_code is '学籍状态；字典 edu_registration_status';
comment on column t_edu.edu_registration.valid_from is '生效日期';
comment on column t_edu.edu_registration.valid_to is '失效日期；为空表示至今有效';
comment on column t_edu.edu_registration.created_at is '创建时间';
comment on column t_edu.edu_registration.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_registration.updated_at is '修改时间';
comment on column t_edu.edu_registration.updated_by is '修改人';
comment on column t_edu.edu_registration.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_registration.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_registration.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_registration_change is '学籍异动：一行为一次学籍异动。';
comment on column t_edu.edu_registration_change.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_registration_change.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_registration_change.registration_id is '学籍';
comment on column t_edu.edu_registration_change.change_type_code is '异动类型；字典 edu_registration_change_type';
comment on column t_edu.edu_registration_change.effective_date is '生效日期';
comment on column t_edu.edu_registration_change.from_class_id is '原班级';
comment on column t_edu.edu_registration_change.to_class_id is '新班级';
comment on column t_edu.edu_registration_change.from_major_id is '原专业';
comment on column t_edu.edu_registration_change.to_major_id is '新专业';
comment on column t_edu.edu_registration_change.reason is '原因；敏感：个人';
comment on column t_edu.edu_registration_change.wf_instance_id is '审批实例';
comment on column t_edu.edu_registration_change.status_code is '审批状态；字典 fee_approval_status';
comment on column t_edu.edu_registration_change.created_at is '创建时间';
comment on column t_edu.edu_registration_change.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_registration_change.updated_at is '修改时间';
comment on column t_edu.edu_registration_change.updated_by is '修改人';
comment on column t_edu.edu_registration_change.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_grad_exit is '学生离校联办：一行为一个学生的一次离校联办申请。现有学生档案业务表；状态和类型字段仍使用历史字段名，由后续相关整改统一转换为字典编码字段。';
comment on column t_edu.edu_grad_exit.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_grad_exit.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_grad_exit.student_id is '学生';
comment on column t_edu.edu_grad_exit.date_of_leaving is '离校日期';
comment on column t_edu.edu_grad_exit.leaving_type is '离校类型；历史字段';
comment on column t_edu.edu_grad_exit.destination is '离校去向';
comment on column t_edu.edu_grad_exit.leaving_certificate_number is '离校证明编号';
comment on column t_edu.edu_grad_exit.reason_for_leaving is '离校原因';
comment on column t_edu.edu_grad_exit.status is '联办状态；历史字段';
comment on column t_edu.edu_grad_exit.created_at is '创建时间';
comment on column t_edu.edu_grad_exit.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_grad_exit.updated_at is '修改时间';
comment on column t_edu.edu_grad_exit.updated_by is '修改人';
comment on column t_edu.edu_grad_exit.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_grad_exit.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_grad_exit.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_grad_asset_check is '离校资产核查：一行为一个离校申请对应的一次后勤资产核查。班主任审批后，由宿管或后勤复查个人领用物品和宿舍共享资产。';
comment on column t_edu.edu_grad_asset_check.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_grad_asset_check.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_grad_asset_check.exit_id is '学生离校申请';
comment on column t_edu.edu_grad_asset_check.student_id is '学生';
comment on column t_edu.edu_grad_asset_check.class_id is '提交时所在班级';
comment on column t_edu.edu_grad_asset_check.class_name_snapshot is '班级名称快照；快照';
comment on column t_edu.edu_grad_asset_check.dorm_assignment_id is '提交时有效住宿分配；实际模型外键为 edu_dorm_assignment.id；该住宿表不在当前设计态字典范围';
comment on column t_edu.edu_grad_asset_check.dorm_room_snapshot is '宿舍房间快照；快照';
comment on column t_edu.edu_grad_asset_check.has_dormitory_assignment is '是否需要宿舍复查';
comment on column t_edu.edu_grad_asset_check.status_code is '核查状态；字典 edu_grad_asset_check_status';
comment on column t_edu.edu_grad_asset_check.result_code is '核查结果；字典 edu_grad_asset_check_result';
comment on column t_edu.edu_grad_asset_check.wf_instance_id is '班主任审批流程实例';
comment on column t_edu.edu_grad_asset_check.homeroom_approved_at is '班主任审批通过时间';
comment on column t_edu.edu_grad_asset_check.homeroom_approved_by is '班主任审批人';
comment on column t_edu.edu_grad_asset_check.inspected_at is '现场复查时间';
comment on column t_edu.edu_grad_asset_check.inspected_by is '现场复查人';
comment on column t_edu.edu_grad_asset_check.inspection_note is '现场复查说明';
comment on column t_edu.edu_grad_asset_check.completed_at is '核查完成时间';
comment on column t_edu.edu_grad_asset_check.completed_by is '核查完成人';
comment on column t_edu.edu_grad_asset_check.version_no is '乐观锁版本号';
comment on column t_edu.edu_grad_asset_check.created_at is '创建时间';
comment on column t_edu.edu_grad_asset_check.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_grad_asset_check.updated_at is '修改时间';
comment on column t_edu.edu_grad_asset_check.updated_by is '修改人';
comment on column t_edu.edu_grad_asset_check.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_grad_asset_check_line is '离校资产核查明细：一行为离校资产核查中的一个个人物品或宿舍共享资产项目。库存借用来源使用受控多态 UUID，由库存公开服务核验是否完成归还。';
comment on column t_edu.edu_grad_asset_check_line.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_grad_asset_check_line.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_grad_asset_check_line.check_id is '离校资产核查单';
comment on column t_edu.edu_grad_asset_check_line.source_code is '项目来源；字典 edu_grad_asset_check_source';
comment on column t_edu.edu_grad_asset_check_line.source_id is '来源业务记录；库存借用时为 inv_stock_order_line.id';
comment on column t_edu.edu_grad_asset_check_line.category_code is '项目类别；字典 edu_grad_asset_check_item_category';
comment on column t_edu.edu_grad_asset_check_line.item_no_snapshot is '物品编号快照；快照';
comment on column t_edu.edu_grad_asset_check_line.item_name_snapshot is '物品名称快照；快照';
comment on column t_edu.edu_grad_asset_check_line.specification_snapshot is '规格快照；快照';
comment on column t_edu.edu_grad_asset_check_line.quantity is '应核查数量；正数';
comment on column t_edu.edu_grad_asset_check_line.unit_name_snapshot is '单位名称快照；快照';
comment on column t_edu.edu_grad_asset_check_line.result_code is '明细核查结果；字典 edu_grad_asset_check_line_result';
comment on column t_edu.edu_grad_asset_check_line.is_blocking is '是否阻断退房或完成离校';
comment on column t_edu.edu_grad_asset_check_line.note is '损坏、缺失或归还说明';
comment on column t_edu.edu_grad_asset_check_line.inspected_at is '本项核查时间';
comment on column t_edu.edu_grad_asset_check_line.inspected_by is '本项核查人';
comment on column t_edu.edu_grad_asset_check_line.sort_no is '显示顺序';
comment on column t_edu.edu_grad_asset_check_line.created_at is '创建时间';
comment on column t_edu.edu_grad_asset_check_line.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_grad_asset_check_line.updated_at is '修改时间';
comment on column t_edu.edu_grad_asset_check_line.updated_by is '修改人';
comment on column t_edu.edu_grad_asset_check_line.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_grad_asset_check_action is '离校资产核查操作流水：一行为离校资产核查的一次业务动作。只追加，用于还原创建、班主任审批、现场复查、整改和完成过程。';
comment on column t_edu.edu_grad_asset_check_action.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_grad_asset_check_action.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_grad_asset_check_action.check_id is '离校资产核查单';
comment on column t_edu.edu_grad_asset_check_action.event_code is '操作类型；字典 edu_grad_asset_check_event';
comment on column t_edu.edu_grad_asset_check_action.actor_user_id is '动作人';
comment on column t_edu.edu_grad_asset_check_action.actor_name_snapshot is '动作人姓名快照；快照；敏感：个人';
comment on column t_edu.edu_grad_asset_check_action.note is '操作说明';
comment on column t_edu.edu_grad_asset_check_action.created_at is '创建时间';
comment on column t_edu.edu_grad_asset_check_action.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_grad_asset_check_action.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_class is '班级：一行为一个班级。当前班主任见班主任任职；班级人数是指标（统计日有效成员数），不存储。';
comment on column t_edu.edu_class.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_class.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_class.class_no is '班级编号';
comment on column t_edu.edu_class.class_name is '班级名称';
comment on column t_edu.edu_class.cohort is '届；入学年份';
comment on column t_edu.edu_class.grade_level is '当前年级；由届与当前学年推算';
comment on column t_edu.edu_class.class_type_code is '班级类型；字典 edu_class_type';
comment on column t_edu.edu_class.default_room_id is '固定教室';
comment on column t_edu.edu_class.is_active is '是否启用';
comment on column t_edu.edu_class.created_at is '创建时间';
comment on column t_edu.edu_class.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_class.updated_at is '修改时间';
comment on column t_edu.edu_class.updated_by is '修改人';
comment on column t_edu.edu_class.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_class.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_class.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_class_major is '班级专业：一行为班级与专业的一种对应。';
comment on column t_edu.edu_class_major.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_class_major.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_class_major.class_id is '班级';
comment on column t_edu.edu_class_major.major_id is '专业';
comment on column t_edu.edu_class_major.is_primary is '是否主专业';
comment on column t_edu.edu_class_major.study_mode_code is '学习形式；字典 edu_study_mode';
comment on column t_edu.edu_class_major.group_name is '专业方向组名称';
comment on column t_edu.edu_class_major.group_size is '组人数';
comment on column t_edu.edu_class_major.created_at is '创建时间';
comment on column t_edu.edu_class_major.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_class_major.updated_at is '修改时间';
comment on column t_edu.edu_class_major.updated_by is '修改人';
comment on column t_edu.edu_class_major.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_class_member is '班级成员：一行为学生在某个班级的一段在班期间。有效期建模：转班时关闭旧记录、插入新记录。“某日在班”= 有效期包含该日。';
comment on column t_edu.edu_class_member.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_class_member.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_class_member.class_id is '班级';
comment on column t_edu.edu_class_member.student_id is '学生';
comment on column t_edu.edu_class_member.member_role_code is '成员角色；字典 edu_class_member_role';
comment on column t_edu.edu_class_member.valid_from is '入班日期';
comment on column t_edu.edu_class_member.valid_to is '离班日期；为空表示仍在班';
comment on column t_edu.edu_class_member.created_at is '创建时间';
comment on column t_edu.edu_class_member.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_class_member.updated_at is '修改时间';
comment on column t_edu.edu_class_member.updated_by is '修改人';
comment on column t_edu.edu_class_member.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_class_head_teacher is '班主任任职：一行为一位教师担任某班班主任的一段期间。';
comment on column t_edu.edu_class_head_teacher.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_class_head_teacher.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_class_head_teacher.class_id is '班级';
comment on column t_edu.edu_class_head_teacher.teacher_id is '教师';
comment on column t_edu.edu_class_head_teacher.valid_from is '开始日期';
comment on column t_edu.edu_class_head_teacher.valid_to is '结束日期；为空表示仍在任';
comment on column t_edu.edu_class_head_teacher.created_at is '创建时间';
comment on column t_edu.edu_class_head_teacher.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_class_head_teacher.updated_at is '修改时间';
comment on column t_edu.edu_class_head_teacher.updated_by is '修改人';
comment on column t_edu.edu_class_head_teacher.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_teacher is '教师：一行为一个人在本租户的教师身份。角色表：姓名、出生日期在人员表。集团统一工号、在多个校区任课时只有一行。';
comment on column t_edu.edu_teacher.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_teacher.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_teacher.party_id is '人员';
comment on column t_edu.edu_teacher.teacher_no is '教师工号';
comment on column t_edu.edu_teacher.department_id is '所属部门';
comment on column t_edu.edu_teacher.teacher_type_code is '教师类型；字典 edu_teacher_type';
comment on column t_edu.edu_teacher.title_code is '职称；字典 edu_teacher_title';
comment on column t_edu.edu_teacher.education_level_code is '学历；字典 edu_education_level';
comment on column t_edu.edu_teacher.hire_date is '入职日期';
comment on column t_edu.edu_teacher.employment_status_code is '任职状态；字典 edu_employment_status';
comment on column t_edu.edu_teacher.created_at is '创建时间';
comment on column t_edu.edu_teacher.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_teacher.updated_at is '修改时间';
comment on column t_edu.edu_teacher.updated_by is '修改人';
comment on column t_edu.edu_teacher.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_teacher.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_teacher.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_teacher_course is '教师课程能力：一行为教师可教的一门课程。';
comment on column t_edu.edu_teacher_course.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_teacher_course.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_teacher_course.teacher_id is '教师';
comment on column t_edu.edu_teacher_course.course_id is '课程';
comment on column t_edu.edu_teacher_course.capability_code is '能力；字典 edu_teacher_capability';
comment on column t_edu.edu_teacher_course.is_preferred is '是否优先安排';
comment on column t_edu.edu_teacher_course.created_at is '创建时间';
comment on column t_edu.edu_teacher_course.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_teacher_course.updated_at is '修改时间';
comment on column t_edu.edu_teacher_course.updated_by is '修改人';
comment on column t_edu.edu_teacher_course.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_teacher_schedule_profile is '教师排课配置：一行为一位教师的排课配置。';
comment on column t_edu.edu_teacher_schedule_profile.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_teacher_schedule_profile.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_teacher_schedule_profile.teacher_id is '教师';
comment on column t_edu.edu_teacher_schedule_profile.can_teach_offline is '可线下授课';
comment on column t_edu.edu_teacher_schedule_profile.can_teach_online is '可线上授课';
comment on column t_edu.edu_teacher_schedule_profile.max_online_classes is '最多线上班级数';
comment on column t_edu.edu_teacher_schedule_profile.max_weekly_periods is '每周最多课时';
comment on column t_edu.edu_teacher_schedule_profile.is_active is '是否启用';
comment on column t_edu.edu_teacher_schedule_profile.created_at is '创建时间';
comment on column t_edu.edu_teacher_schedule_profile.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_teacher_schedule_profile.updated_at is '修改时间';
comment on column t_edu.edu_teacher_schedule_profile.updated_by is '修改人';
comment on column t_edu.edu_teacher_schedule_profile.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_teacher_unavailable is '教师不可排时间：一行为教师在某学期某周几某节次不可排课。';
comment on column t_edu.edu_teacher_unavailable.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_teacher_unavailable.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_teacher_unavailable.term_id is '学期';
comment on column t_edu.edu_teacher_unavailable.teacher_id is '教师';
comment on column t_edu.edu_teacher_unavailable.weekday is '星期几；1–7';
comment on column t_edu.edu_teacher_unavailable.time_slot_id is '节次';
comment on column t_edu.edu_teacher_unavailable.reason is '原因';
comment on column t_edu.edu_teacher_unavailable.created_at is '创建时间';
comment on column t_edu.edu_teacher_unavailable.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_teacher_unavailable.updated_at is '修改时间';
comment on column t_edu.edu_teacher_unavailable.updated_by is '修改人';
comment on column t_edu.edu_teacher_unavailable.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_course_offering is '开课计划：一行为某学期某班级的一门课程。任课、课表、成绩、课件都挂在开课计划上。';
comment on column t_edu.edu_course_offering.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_course_offering.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_course_offering.offering_no is '开课编号';
comment on column t_edu.edu_course_offering.term_id is '学期';
comment on column t_edu.edu_course_offering.class_id is '班级';
comment on column t_edu.edu_course_offering.course_id is '课程';
comment on column t_edu.edu_course_offering.class_major_id is '专业方向组；按方向组授课时';
comment on column t_edu.edu_course_offering.target_scope_code is '授课对象范围；字典 edu_offering_target_scope';
comment on column t_edu.edu_course_offering.weekly_periods is '周课时';
comment on column t_edu.edu_course_offering.total_periods is '学期总课时';
comment on column t_edu.edu_course_offering.delivery_mode_code is '授课方式；字典 edu_delivery_mode';
comment on column t_edu.edu_course_offering.joint_group_no is '联班组编号；线上联班';
comment on column t_edu.edu_course_offering.is_lab_required is '是否需要机房；覆盖课程默认值';
comment on column t_edu.edu_course_offering.consecutive_periods is '连排节数';
comment on column t_edu.edu_course_offering.fixed_room_id is '固定场地';
comment on column t_edu.edu_course_offering.priority is '排课优先级';
comment on column t_edu.edu_course_offering.status_code is '状态；字典 edu_offering_status';
comment on column t_edu.edu_course_offering.created_at is '创建时间';
comment on column t_edu.edu_course_offering.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_course_offering.updated_at is '修改时间';
comment on column t_edu.edu_course_offering.updated_by is '修改人';
comment on column t_edu.edu_course_offering.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_offering_teacher is '任课：一行为一位教师在一个开课计划中的角色。';
comment on column t_edu.edu_offering_teacher.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_offering_teacher.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_offering_teacher.offering_id is '开课计划';
comment on column t_edu.edu_offering_teacher.teacher_id is '教师';
comment on column t_edu.edu_offering_teacher.teacher_role_code is '任课角色；字典 edu_teacher_role';
comment on column t_edu.edu_offering_teacher.valid_from is '开始日期';
comment on column t_edu.edu_offering_teacher.valid_to is '结束日期；学期中换老师时关闭';
comment on column t_edu.edu_offering_teacher.created_at is '创建时间';
comment on column t_edu.edu_offering_teacher.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_offering_teacher.updated_at is '修改时间';
comment on column t_edu.edu_offering_teacher.updated_by is '修改人';
comment on column t_edu.edu_offering_teacher.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_scheduling_rule is '排课规则：一行为一个学期的一条排课约束。';
comment on column t_edu.edu_scheduling_rule.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_scheduling_rule.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_scheduling_rule.term_id is '学期';
comment on column t_edu.edu_scheduling_rule.rule_no is '规则编号；学期内唯一';
comment on column t_edu.edu_scheduling_rule.rule_name is '规则名称';
comment on column t_edu.edu_scheduling_rule.rule_type_code is '约束类型；字典 edu_scheduling_rule_type';
comment on column t_edu.edu_scheduling_rule.weight is '权重；软约束使用';
comment on column t_edu.edu_scheduling_rule.description is '说明';
comment on column t_edu.edu_scheduling_rule.is_active is '是否启用';
comment on column t_edu.edu_scheduling_rule.created_at is '创建时间';
comment on column t_edu.edu_scheduling_rule.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_scheduling_rule.updated_at is '修改时间';
comment on column t_edu.edu_scheduling_rule.updated_by is '修改人';
comment on column t_edu.edu_scheduling_rule.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_scheduling_rule.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_scheduling_rule.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_schedule_plan is '课表方案：一行为一个学期的一版课表。';
comment on column t_edu.edu_schedule_plan.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_schedule_plan.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_schedule_plan.term_id is '学期';
comment on column t_edu.edu_schedule_plan.plan_no is '方案编号';
comment on column t_edu.edu_schedule_plan.plan_name is '方案名称';
comment on column t_edu.edu_schedule_plan.version_no is '版本号';
comment on column t_edu.edu_schedule_plan.status_code is '状态；字典 edu_schedule_plan_status';
comment on column t_edu.edu_schedule_plan.is_current is '是否当前方案';
comment on column t_edu.edu_schedule_plan.description is '说明';
comment on column t_edu.edu_schedule_plan.published_at is '发布时间';
comment on column t_edu.edu_schedule_plan.published_by is '发布人';
comment on column t_edu.edu_schedule_plan.created_at is '创建时间';
comment on column t_edu.edu_schedule_plan.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_schedule_plan.updated_at is '修改时间';
comment on column t_edu.edu_schedule_plan.updated_by is '修改人';
comment on column t_edu.edu_schedule_plan.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_schedule_plan.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_schedule_plan.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_schedule_entry is '课表条目：一行为每周固定的一次课。任课教师由开课计划的任课关系获得；某日实际课表 = 当前方案的条目 + 当日生效的调代课。';
comment on column t_edu.edu_schedule_entry.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_schedule_entry.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_schedule_entry.plan_id is '课表方案';
comment on column t_edu.edu_schedule_entry.offering_id is '开课计划';
comment on column t_edu.edu_schedule_entry.weekday is '星期几；1–7';
comment on column t_edu.edu_schedule_entry.start_slot_id is '开始节次';
comment on column t_edu.edu_schedule_entry.consecutive_periods is '连排节数';
comment on column t_edu.edu_schedule_entry.room_id is '上课地点';
comment on column t_edu.edu_schedule_entry.week_pattern_code is '周次规则；字典 edu_week_pattern';
comment on column t_edu.edu_schedule_entry.source_code is '来源；字典 edu_schedule_entry_source';
comment on column t_edu.edu_schedule_entry.remark is '备注';
comment on column t_edu.edu_schedule_entry.created_at is '创建时间';
comment on column t_edu.edu_schedule_entry.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_schedule_entry.updated_at is '修改时间';
comment on column t_edu.edu_schedule_entry.updated_by is '修改人';
comment on column t_edu.edu_schedule_entry.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_schedule_change is '调代课：一行为一次调课、代课或改自习。';
comment on column t_edu.edu_schedule_change.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_schedule_change.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_schedule_change.change_no is '申请编号';
comment on column t_edu.edu_schedule_change.change_type_code is '类型；字典 edu_schedule_change_type';
comment on column t_edu.edu_schedule_change.original_entry_id is '原课次';
comment on column t_edu.edu_schedule_change.original_date is '原上课日期';
comment on column t_edu.edu_schedule_change.target_entry_id is '调换后的课次';
comment on column t_edu.edu_schedule_change.target_date is '调换后的日期';
comment on column t_edu.edu_schedule_change.applicant_teacher_id is '申请教师';
comment on column t_edu.edu_schedule_change.counterpart_teacher_id is '对方或代课教师';
comment on column t_edu.edu_schedule_change.reason is '原因';
comment on column t_edu.edu_schedule_change.status_code is '状态；字典 edu_schedule_change_status';
comment on column t_edu.edu_schedule_change.submitted_at is '提交时间';
comment on column t_edu.edu_schedule_change.counterpart_confirmed_at is '对方确认时间';
comment on column t_edu.edu_schedule_change.wf_instance_id is '审批实例';
comment on column t_edu.edu_schedule_change.created_at is '创建时间';
comment on column t_edu.edu_schedule_change.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_schedule_change.updated_at is '修改时间';
comment on column t_edu.edu_schedule_change.updated_by is '修改人';
comment on column t_edu.edu_schedule_change.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_attendance_session is '考勤场次：一行为一次点名（一节课或一次活动）。';
comment on column t_edu.edu_attendance_session.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_attendance_session.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_attendance_session.session_type_code is '点名类型；字典 edu_attendance_session_type';
comment on column t_edu.edu_attendance_session.session_date is '日期';
comment on column t_edu.edu_attendance_session.schedule_entry_id is '课表条目；课堂点名时';
comment on column t_edu.edu_attendance_session.class_id is '班级';
comment on column t_edu.edu_attendance_session.time_slot_id is '节次';
comment on column t_edu.edu_attendance_session.taken_by is '点名人';
comment on column t_edu.edu_attendance_session.taken_at is '点名时间';
comment on column t_edu.edu_attendance_session.created_at is '创建时间';
comment on column t_edu.edu_attendance_session.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_attendance_session.updated_at is '修改时间';
comment on column t_edu.edu_attendance_session.updated_by is '修改人';
comment on column t_edu.edu_attendance_session.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_attendance_record is '考勤记录：一行为一名学生在一次点名中的结果。已批准的请假覆盖的考勤自动记为请假并关联请假单。';
comment on column t_edu.edu_attendance_record.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_attendance_record.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_attendance_record.session_id is '考勤场次';
comment on column t_edu.edu_attendance_record.student_id is '学生';
comment on column t_edu.edu_attendance_record.attendance_status_code is '考勤结果；字典 edu_attendance_status';
comment on column t_edu.edu_attendance_record.leave_request_id is '关联请假单';
comment on column t_edu.edu_attendance_record.remark is '备注';
comment on column t_edu.edu_attendance_record.created_at is '创建时间';
comment on column t_edu.edu_attendance_record.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_attendance_record.updated_at is '修改时间';
comment on column t_edu.edu_attendance_record.updated_by is '修改人';
comment on column t_edu.edu_attendance_record.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_leave_request is '学生请假：一行为一条请假申请。请假时的班级同时保存外键与名称快照。按班统计有两种口径（规则 R-LEAVE-03）：按请假当时的班级（`class_id`），或按学生当前班级（经班级成员）。';
comment on column t_edu.edu_leave_request.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_leave_request.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_leave_request.request_no is '请假单号';
comment on column t_edu.edu_leave_request.student_id is '学生';
comment on column t_edu.edu_leave_request.class_id is '请假时班级；提交时的班级';
comment on column t_edu.edu_leave_request.class_name_snapshot is '请假时班级名称；快照';
comment on column t_edu.edu_leave_request.leave_type_code is '请假类型；字典 edu_leave_type';
comment on column t_edu.edu_leave_request.from_at is '开始时间';
comment on column t_edu.edu_leave_request.to_at is '结束时间；晚于开始时间';
comment on column t_edu.edu_leave_request.leave_days is '请假天数（天）；按工作日计算';
comment on column t_edu.edu_leave_request.reason is '请假事由；敏感：个人';
comment on column t_edu.edu_leave_request.applicant_type_code is '申请人类型；字典 edu_leave_applicant_type';
comment on column t_edu.edu_leave_request.applicant_user_id is '申请人';
comment on column t_edu.edu_leave_request.status_code is '状态；字典 edu_leave_status';
comment on column t_edu.edu_leave_request.returned_at is '销假时间';
comment on column t_edu.edu_leave_request.wf_instance_id is '审批实例';
comment on column t_edu.edu_leave_request.attachment_file_id is '附件；引用文件中心（如病历照片）';
comment on column t_edu.edu_leave_request.created_at is '创建时间';
comment on column t_edu.edu_leave_request.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_leave_request.updated_at is '修改时间';
comment on column t_edu.edu_leave_request.updated_by is '修改人';
comment on column t_edu.edu_leave_request.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_exam is '考试：一行为一次考试安排。';
comment on column t_edu.edu_exam.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_exam.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_exam.term_id is '学期';
comment on column t_edu.edu_exam.exam_type_code is '考试类型；字典 edu_exam_type';
comment on column t_edu.edu_exam.exam_name is '考试名称';
comment on column t_edu.edu_exam.start_date is '开始日期';
comment on column t_edu.edu_exam.end_date is '结束日期';
comment on column t_edu.edu_exam.scope_code is '考试范围；字典 edu_exam_scope';
comment on column t_edu.edu_exam.created_at is '创建时间';
comment on column t_edu.edu_exam.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_exam.updated_at is '修改时间';
comment on column t_edu.edu_exam.updated_by is '修改人';
comment on column t_edu.edu_exam.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_exam.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_exam.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_score_sheet is '成绩登记单：一行为一个开课计划在一次考试中的成绩单。学期、班级、课程、教师通过开课计划获得，不在此冗余。';
comment on column t_edu.edu_score_sheet.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_score_sheet.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_score_sheet.sheet_no is '成绩单号';
comment on column t_edu.edu_score_sheet.offering_id is '开课计划';
comment on column t_edu.edu_score_sheet.exam_id is '考试';
comment on column t_edu.edu_score_sheet.teacher_id is '登记教师';
comment on column t_edu.edu_score_sheet.full_score is '满分';
comment on column t_edu.edu_score_sheet.source_code is '来源；字典 edu_score_sheet_source';
comment on column t_edu.edu_score_sheet.status_code is '状态；字典 edu_score_sheet_status';
comment on column t_edu.edu_score_sheet.submitted_at is '提交时间';
comment on column t_edu.edu_score_sheet.published_at is '发布时间';
comment on column t_edu.edu_score_sheet.import_batch_id is '导入批次';
comment on column t_edu.edu_score_sheet.created_at is '创建时间';
comment on column t_edu.edu_score_sheet.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_score_sheet.updated_at is '修改时间';
comment on column t_edu.edu_score_sheet.updated_by is '修改人';
comment on column t_edu.edu_score_sheet.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_score is '成绩：一行为一名学生在一张成绩单上的成绩。学生按成绩单所属开课计划的班级归属（规则 R-SCORE-06）。';
comment on column t_edu.edu_score.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_score.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_score.sheet_id is '成绩单';
comment on column t_edu.edu_score.student_id is '学生';
comment on column t_edu.edu_score.score_value is '分数；缺考时为空';
comment on column t_edu.edu_score.score_level_code is '等级；字典 edu_score_level；发布时按有效的等级规则计算';
comment on column t_edu.edu_score.is_absent is '是否缺考';
comment on column t_edu.edu_score.is_makeup is '是否补考';
comment on column t_edu.edu_score.remark is '备注';
comment on column t_edu.edu_score.created_at is '创建时间';
comment on column t_edu.edu_score.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_score.updated_at is '修改时间';
comment on column t_edu.edu_score.updated_by is '修改人';
comment on column t_edu.edu_score.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_score_level_rule is '成绩等级规则：一行为一个分数段与等级的对应。';
comment on column t_edu.edu_score_level_rule.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_score_level_rule.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_score_level_rule.level_code is '等级；字典 edu_score_level';
comment on column t_edu.edu_score_level_rule.level_label is '等级显示名';
comment on column t_edu.edu_score_level_rule.min_score is '最低分';
comment on column t_edu.edu_score_level_rule.max_score is '最高分';
comment on column t_edu.edu_score_level_rule.valid_from is '生效日期';
comment on column t_edu.edu_score_level_rule.valid_to is '失效日期';
comment on column t_edu.edu_score_level_rule.created_at is '创建时间';
comment on column t_edu.edu_score_level_rule.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_score_level_rule.updated_at is '修改时间';
comment on column t_edu.edu_score_level_rule.updated_by is '修改人';
comment on column t_edu.edu_score_level_rule.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_score_level_rule.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_score_level_rule.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_score_history is '成绩修改历史：一行为一次成绩修改。成绩发布后的每次修改都留痕。';
comment on column t_edu.edu_score_history.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_score_history.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_score_history.score_id is '成绩';
comment on column t_edu.edu_score_history.old_score_value is '修改前分数';
comment on column t_edu.edu_score_history.new_score_value is '修改后分数';
comment on column t_edu.edu_score_history.reason is '修改原因';
comment on column t_edu.edu_score_history.actor_user_id is '修改人';
comment on column t_edu.edu_score_history.created_at is '创建时间';
comment on column t_edu.edu_score_history.created_by is '创建人；系统任务创建时为空';
comment on table t_edu.edu_guardian is '监护人：一行为一个人的监护人身份。';
comment on column t_edu.edu_guardian.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_guardian.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_guardian.party_id is '人员';
comment on column t_edu.edu_guardian.occupation is '职业；敏感：个人';
comment on column t_edu.edu_guardian.work_unit is '工作单位；敏感：个人';
comment on column t_edu.edu_guardian.created_at is '创建时间';
comment on column t_edu.edu_guardian.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_guardian.updated_at is '修改时间';
comment on column t_edu.edu_guardian.updated_by is '修改人';
comment on column t_edu.edu_guardian.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_guardian.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_guardian.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_student_guardian is '监护关系：一行为一名监护人与一名学生（人员）的一段监护关系。关联学生的人员而不是在校身份：升学、转学后关系不变。';
comment on column t_edu.edu_student_guardian.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_student_guardian.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_student_guardian.student_party_id is '被监护学生（人员）';
comment on column t_edu.edu_student_guardian.guardian_id is '监护人';
comment on column t_edu.edu_student_guardian.relation_code is '关系；字典 edu_guardian_relation';
comment on column t_edu.edu_student_guardian.valid_from is '开始日期';
comment on column t_edu.edu_student_guardian.valid_to is '结束日期';
comment on column t_edu.edu_student_guardian.created_at is '创建时间';
comment on column t_edu.edu_student_guardian.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_student_guardian.updated_at is '修改时间';
comment on column t_edu.edu_student_guardian.updated_by is '修改人';
comment on column t_edu.edu_student_guardian.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_guardian_binding is '家校绑定申请：一行为一次家长绑定孩子的申请。家长在小程序申请；审核通过后建立监护人身份与监护关系。';
comment on column t_edu.edu_guardian_binding.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_guardian_binding.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_guardian_binding.binding_no is '申请编号';
comment on column t_edu.edu_guardian_binding.student_id is '申请绑定的学生；用于核验的在校身份';
comment on column t_edu.edu_guardian_binding.applicant_user_id is '申请人';
comment on column t_edu.edu_guardian_binding.claimed_relation_code is '自述关系；字典 edu_guardian_relation';
comment on column t_edu.edu_guardian_binding.request_note is '申请说明；敏感：个人';
comment on column t_edu.edu_guardian_binding.status_code is '状态；字典 edu_binding_status';
comment on column t_edu.edu_guardian_binding.reviewed_by is '审核人';
comment on column t_edu.edu_guardian_binding.reviewed_at is '审核时间';
comment on column t_edu.edu_guardian_binding.reject_reason is '驳回原因';
comment on column t_edu.edu_guardian_binding.unbound_by is '解绑人';
comment on column t_edu.edu_guardian_binding.unbound_at is '解绑时间';
comment on column t_edu.edu_guardian_binding.created_at is '创建时间';
comment on column t_edu.edu_guardian_binding.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_guardian_binding.updated_at is '修改时间';
comment on column t_edu.edu_guardian_binding.updated_by is '修改人';
comment on column t_edu.edu_guardian_binding.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_lesson_evaluation_template is '听评课模板：一行为一个评分模板。';
comment on column t_edu.edu_lesson_evaluation_template.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_lesson_evaluation_template.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_lesson_evaluation_template.template_name is '模板名称';
comment on column t_edu.edu_lesson_evaluation_template.description is '说明';
comment on column t_edu.edu_lesson_evaluation_template.dimension_config is '评分维度配置';
comment on column t_edu.edu_lesson_evaluation_template.is_active is '是否启用';
comment on column t_edu.edu_lesson_evaluation_template.created_at is '创建时间';
comment on column t_edu.edu_lesson_evaluation_template.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_lesson_evaluation_template.updated_at is '修改时间';
comment on column t_edu.edu_lesson_evaluation_template.updated_by is '修改人';
comment on column t_edu.edu_lesson_evaluation_template.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_lesson_evaluation_template.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_lesson_evaluation_template.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_lesson_evaluation_task is '听评课任务：一行为一次听评课安排。';
comment on column t_edu.edu_lesson_evaluation_task.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_lesson_evaluation_task.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_lesson_evaluation_task.task_no is '任务编号';
comment on column t_edu.edu_lesson_evaluation_task.evaluation_type_code is '听评课类型；字典 edu_evaluation_type';
comment on column t_edu.edu_lesson_evaluation_task.schedule_entry_id is '听课的课表条目';
comment on column t_edu.edu_lesson_evaluation_task.scheduled_date is '听课日期';
comment on column t_edu.edu_lesson_evaluation_task.teacher_id is '授课教师';
comment on column t_edu.edu_lesson_evaluation_task.template_id is '评分模板';
comment on column t_edu.edu_lesson_evaluation_task.template_snapshot is '模板快照；快照';
comment on column t_edu.edu_lesson_evaluation_task.deadline_at is '截止时间';
comment on column t_edu.edu_lesson_evaluation_task.status_code is '状态；字典 edu_evaluation_task_status';
comment on column t_edu.edu_lesson_evaluation_task.published_at is '发布时间';
comment on column t_edu.edu_lesson_evaluation_task.remark is '备注';
comment on column t_edu.edu_lesson_evaluation_task.created_at is '创建时间';
comment on column t_edu.edu_lesson_evaluation_task.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_lesson_evaluation_task.updated_at is '修改时间';
comment on column t_edu.edu_lesson_evaluation_task.updated_by is '修改人';
comment on column t_edu.edu_lesson_evaluation_task.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_lesson_evaluation_assignment is '评课记录：一行为一位评课人对一次听课的评价。';
comment on column t_edu.edu_lesson_evaluation_assignment.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_lesson_evaluation_assignment.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_lesson_evaluation_assignment.task_id is '听评课任务';
comment on column t_edu.edu_lesson_evaluation_assignment.evaluator_user_id is '评课人';
comment on column t_edu.edu_lesson_evaluation_assignment.total_score is '总分';
comment on column t_edu.edu_lesson_evaluation_assignment.score_level_code is '等级；字典 edu_score_level';
comment on column t_edu.edu_lesson_evaluation_assignment.highlights is '亮点';
comment on column t_edu.edu_lesson_evaluation_assignment.issues is '问题';
comment on column t_edu.edu_lesson_evaluation_assignment.suggestions is '建议';
comment on column t_edu.edu_lesson_evaluation_assignment.status_code is '状态；字典 edu_evaluation_assignment_status';
comment on column t_edu.edu_lesson_evaluation_assignment.submitted_at is '提交时间';
comment on column t_edu.edu_lesson_evaluation_assignment.reviewed_by is '审核人';
comment on column t_edu.edu_lesson_evaluation_assignment.created_at is '创建时间';
comment on column t_edu.edu_lesson_evaluation_assignment.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_lesson_evaluation_assignment.updated_at is '修改时间';
comment on column t_edu.edu_lesson_evaluation_assignment.updated_by is '修改人';
comment on column t_edu.edu_lesson_evaluation_assignment.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_lesson_evaluation_score is '评课维度得分：一行为一条评课记录在一个维度上的得分。';
comment on column t_edu.edu_lesson_evaluation_score.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_lesson_evaluation_score.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_lesson_evaluation_score.assignment_id is '评课记录';
comment on column t_edu.edu_lesson_evaluation_score.dimension_key is '维度标识；对应模板的评分维度';
comment on column t_edu.edu_lesson_evaluation_score.dimension_name_snapshot is '维度名称；快照';
comment on column t_edu.edu_lesson_evaluation_score.score_value is '得分';
comment on column t_edu.edu_lesson_evaluation_score.created_at is '创建时间';
comment on column t_edu.edu_lesson_evaluation_score.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_lesson_evaluation_score.updated_at is '修改时间';
comment on column t_edu.edu_lesson_evaluation_score.updated_by is '修改人';
comment on column t_edu.edu_lesson_evaluation_score.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_survey is '满意度调查：一行为一个班级一个月的一次教师授课满意度调查。';
comment on column t_edu.edu_survey.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_survey.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_survey.month_start_date is '调查月份；存当月第一天';
comment on column t_edu.edu_survey.class_id is '班级';
comment on column t_edu.edu_survey.title is '标题';
comment on column t_edu.edu_survey.deadline_at is '截止时间';
comment on column t_edu.edu_survey.status_code is '状态；字典 edu_survey_status';
comment on column t_edu.edu_survey.published_at is '发布时间';
comment on column t_edu.edu_survey.closed_at is '结束时间';
comment on column t_edu.edu_survey.last_reminded_at is '最近提醒时间';
comment on column t_edu.edu_survey.reminder_count is '提醒次数';
comment on column t_edu.edu_survey.created_at is '创建时间';
comment on column t_edu.edu_survey.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_survey.updated_at is '修改时间';
comment on column t_edu.edu_survey.updated_by is '修改人';
comment on column t_edu.edu_survey.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_survey.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_survey.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_survey_item is '调查项：一行为调查中的一门课程及其教师。';
comment on column t_edu.edu_survey_item.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_survey_item.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_survey_item.survey_id is '调查';
comment on column t_edu.edu_survey_item.course_id is '课程';
comment on column t_edu.edu_survey_item.teacher_id is '教师';
comment on column t_edu.edu_survey_item.course_name_snapshot is '课程名称；快照';
comment on column t_edu.edu_survey_item.teacher_name_snapshot is '教师姓名；快照';
comment on column t_edu.edu_survey_item.sort_no is '排序';
comment on column t_edu.edu_survey_item.created_at is '创建时间';
comment on column t_edu.edu_survey_item.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_survey_item.updated_at is '修改时间';
comment on column t_edu.edu_survey_item.updated_by is '修改人';
comment on column t_edu.edu_survey_item.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_survey_participant is '调查参与学生：一行为一名应参与调查的学生。';
comment on column t_edu.edu_survey_participant.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_survey_participant.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_survey_participant.survey_id is '调查';
comment on column t_edu.edu_survey_participant.student_id is '学生';
comment on column t_edu.edu_survey_participant.first_seen_at is '首次查看时间';
comment on column t_edu.edu_survey_participant.last_notified_at is '最近提醒时间';
comment on column t_edu.edu_survey_participant.created_at is '创建时间';
comment on column t_edu.edu_survey_participant.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_survey_participant.updated_at is '修改时间';
comment on column t_edu.edu_survey_participant.updated_by is '修改人';
comment on column t_edu.edu_survey_participant.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_survey_submission is '调查提交：一行为一名学生的一次提交。匿名提交时不保存学生。';
comment on column t_edu.edu_survey_submission.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_survey_submission.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_survey_submission.survey_id is '调查';
comment on column t_edu.edu_survey_submission.respondent_user_id is '提交人；匿名时为空';
comment on column t_edu.edu_survey_submission.identity_mode_code is '提交方式；字典 edu_survey_identity_mode';
comment on column t_edu.edu_survey_submission.submitted_at is '提交时间';
comment on column t_edu.edu_survey_submission.created_at is '创建时间';
comment on column t_edu.edu_survey_submission.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_survey_submission.updated_at is '修改时间';
comment on column t_edu.edu_survey_submission.updated_by is '修改人';
comment on column t_edu.edu_survey_submission.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_survey_answer is '调查答案：一行为一次提交中对一个调查项的评价。';
comment on column t_edu.edu_survey_answer.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_survey_answer.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_survey_answer.submission_id is '提交';
comment on column t_edu.edu_survey_answer.item_id is '调查项';
comment on column t_edu.edu_survey_answer.rating_code is '满意度；字典 edu_satisfaction_rating';
comment on column t_edu.edu_survey_answer.explanation is '说明';
comment on column t_edu.edu_survey_answer.created_at is '创建时间';
comment on column t_edu.edu_survey_answer.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_survey_answer.updated_at is '修改时间';
comment on column t_edu.edu_survey_answer.updated_by is '修改人';
comment on column t_edu.edu_survey_answer.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_lesson_plan_check_task is '教案检查任务：一行为一个组织一个月份的教案检查任务。发布时冻结教师和课表范围。';
comment on column t_edu.edu_lesson_plan_check_task.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_lesson_plan_check_task.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_lesson_plan_check_task.title is '任务名称';
comment on column t_edu.edu_lesson_plan_check_task.month is '检查月份；固定为当月第一天';
comment on column t_edu.edu_lesson_plan_check_task.deadline_at is '提交截止时间';
comment on column t_edu.edu_lesson_plan_check_task.status_code is '任务状态；字典 edu_lesson_plan_task_status';
comment on column t_edu.edu_lesson_plan_check_task.teacher_count is '教师数';
comment on column t_edu.edu_lesson_plan_check_task.expected_count is '应交教案数';
comment on column t_edu.edu_lesson_plan_check_task.snapshot_at is '范围冻结时间';
comment on column t_edu.edu_lesson_plan_check_task.published_at is '发布时间';
comment on column t_edu.edu_lesson_plan_check_task.published_by is '发布人';
comment on column t_edu.edu_lesson_plan_check_task.created_at is '创建时间';
comment on column t_edu.edu_lesson_plan_check_task.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_lesson_plan_check_task.updated_at is '修改时间';
comment on column t_edu.edu_lesson_plan_check_task.updated_by is '修改人';
comment on column t_edu.edu_lesson_plan_check_task.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_lesson_plan_check_task.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_lesson_plan_check_task.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_lesson_plan_task_teacher is '教案任务选中教师：一行为一个草稿任务选中的一位教师。';
comment on column t_edu.edu_lesson_plan_task_teacher.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_lesson_plan_task_teacher.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_lesson_plan_task_teacher.task_id is '教案检查任务';
comment on column t_edu.edu_lesson_plan_task_teacher.teacher_id is '教师';
comment on column t_edu.edu_lesson_plan_task_teacher.created_at is '创建时间';
comment on column t_edu.edu_lesson_plan_task_teacher.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_lesson_plan_task_teacher.updated_at is '修改时间';
comment on column t_edu.edu_lesson_plan_task_teacher.updated_by is '修改人';
comment on column t_edu.edu_lesson_plan_task_teacher.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_lesson_plan_assignment is '教师教案任务：一行为月度教案任务分配给一位教师的汇总快照。';
comment on column t_edu.edu_lesson_plan_assignment.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_lesson_plan_assignment.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_lesson_plan_assignment.task_id is '教案检查任务';
comment on column t_edu.edu_lesson_plan_assignment.teacher_id is '教师';
comment on column t_edu.edu_lesson_plan_assignment.teacher_user_id is '教师租户用户';
comment on column t_edu.edu_lesson_plan_assignment.department_id is '发布时所属部门';
comment on column t_edu.edu_lesson_plan_assignment.teacher_name_snapshot is '教师姓名；快照；敏感：个人';
comment on column t_edu.edu_lesson_plan_assignment.department_name_snapshot is '部门名称；快照';
comment on column t_edu.edu_lesson_plan_assignment.expected_count is '应交教案数';
comment on column t_edu.edu_lesson_plan_assignment.created_at is '创建时间';
comment on column t_edu.edu_lesson_plan_assignment.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_lesson_plan_assignment.updated_at is '修改时间';
comment on column t_edu.edu_lesson_plan_assignment.updated_by is '修改人';
comment on column t_edu.edu_lesson_plan_assignment.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_lesson_plan_requirement is '应交教案：一行为按月课表展开的一堂课及其应交教案。';
comment on column t_edu.edu_lesson_plan_requirement.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_lesson_plan_requirement.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_lesson_plan_requirement.task_id is '教案检查任务';
comment on column t_edu.edu_lesson_plan_requirement.assignment_id is '教师任务';
comment on column t_edu.edu_lesson_plan_requirement.teacher_id is '教师';
comment on column t_edu.edu_lesson_plan_requirement.schedule_entry_id is '课表条目';
comment on column t_edu.edu_lesson_plan_requirement.offering_id is '开课计划';
comment on column t_edu.edu_lesson_plan_requirement.lesson_date is '授课日期';
comment on column t_edu.edu_lesson_plan_requirement.weekday is '授课星期；ISO 1 至 7';
comment on column t_edu.edu_lesson_plan_requirement.consecutive_periods is '连续课时数';
comment on column t_edu.edu_lesson_plan_requirement.course_name_snapshot is '课程名称；快照';
comment on column t_edu.edu_lesson_plan_requirement.class_name_snapshot is '班级名称；快照';
comment on column t_edu.edu_lesson_plan_requirement.slot_name_snapshot is '起始节次名称；快照';
comment on column t_edu.edu_lesson_plan_requirement.status_code is '应交状态；字典 edu_lesson_plan_requirement_status';
comment on column t_edu.edu_lesson_plan_requirement.created_at is '创建时间';
comment on column t_edu.edu_lesson_plan_requirement.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_lesson_plan_requirement.updated_at is '修改时间';
comment on column t_edu.edu_lesson_plan_requirement.updated_by is '修改人';
comment on column t_edu.edu_lesson_plan_requirement.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_lesson_plan_submission is '教案提交版本：一行为教师对一堂课提交的一版教案。附件通过统一文件服务关联，不在本表保存 ID 数组。';
comment on column t_edu.edu_lesson_plan_submission.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_lesson_plan_submission.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_lesson_plan_submission.requirement_id is '应交教案';
comment on column t_edu.edu_lesson_plan_submission.version_no is '提交版本号';
comment on column t_edu.edu_lesson_plan_submission.submit_note is '提交说明';
comment on column t_edu.edu_lesson_plan_submission.status_code is '审核状态；字典 edu_lesson_plan_requirement_status';
comment on column t_edu.edu_lesson_plan_submission.submitted_at is '提交时间';
comment on column t_edu.edu_lesson_plan_submission.submitted_by is '提交人';
comment on column t_edu.edu_lesson_plan_submission.reviewed_at is '审核时间';
comment on column t_edu.edu_lesson_plan_submission.reviewed_by is '审核人';
comment on column t_edu.edu_lesson_plan_submission.reject_reason is '驳回原因';
comment on column t_edu.edu_lesson_plan_submission.created_at is '创建时间';
comment on column t_edu.edu_lesson_plan_submission.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_lesson_plan_submission.updated_at is '修改时间';
comment on column t_edu.edu_lesson_plan_submission.updated_by is '修改人';
comment on column t_edu.edu_lesson_plan_submission.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_homework_task is '作业收集任务：一行为教师面向一个班级发布的一次作业收集任务。';
comment on column t_edu.edu_homework_task.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_homework_task.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_homework_task.offering_id is '开课计划';
comment on column t_edu.edu_homework_task.course_id is '课程';
comment on column t_edu.edu_homework_task.class_id is '班级';
comment on column t_edu.edu_homework_task.teacher_id is '发布教师';
comment on column t_edu.edu_homework_task.teacher_user_id is '发布教师租户用户';
comment on column t_edu.edu_homework_task.title is '作业标题';
comment on column t_edu.edu_homework_task.description is '作业要求';
comment on column t_edu.edu_homework_task.course_name_snapshot is '课程名称；快照';
comment on column t_edu.edu_homework_task.class_name_snapshot is '班级名称；快照';
comment on column t_edu.edu_homework_task.teacher_name_snapshot is '教师姓名；快照；敏感：个人';
comment on column t_edu.edu_homework_task.deadline_at is '提交截止时间';
comment on column t_edu.edu_homework_task.status_code is '任务状态；字典 edu_homework_task_status';
comment on column t_edu.edu_homework_task.student_count is '发布时学生数';
comment on column t_edu.edu_homework_task.published_at is '发布时间';
comment on column t_edu.edu_homework_task.created_at is '创建时间';
comment on column t_edu.edu_homework_task.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_homework_task.updated_at is '修改时间';
comment on column t_edu.edu_homework_task.updated_by is '修改人';
comment on column t_edu.edu_homework_task.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_homework_task.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_homework_task.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_homework_recipient is '学生作业任务：一行为作业任务分配给一名学生的状态。';
comment on column t_edu.edu_homework_recipient.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_homework_recipient.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_homework_recipient.task_id is '作业任务';
comment on column t_edu.edu_homework_recipient.student_id is '学生';
comment on column t_edu.edu_homework_recipient.student_user_id is '学生租户用户；未开通账号时为空';
comment on column t_edu.edu_homework_recipient.student_no_snapshot is '学号；快照';
comment on column t_edu.edu_homework_recipient.student_name_snapshot is '学生姓名；快照；敏感：个人';
comment on column t_edu.edu_homework_recipient.status_code is '提交状态；字典 edu_homework_recipient_status';
comment on column t_edu.edu_homework_recipient.is_sampled is '是否被教师抽检';
comment on column t_edu.edu_homework_recipient.created_at is '创建时间';
comment on column t_edu.edu_homework_recipient.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_homework_recipient.updated_at is '修改时间';
comment on column t_edu.edu_homework_recipient.updated_by is '修改人';
comment on column t_edu.edu_homework_recipient.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_homework_submission is '学生作业提交版本：一行为一名学生提交的一版作业。附件通过统一文件服务关联，不在本表保存 ID 数组。';
comment on column t_edu.edu_homework_submission.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_homework_submission.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_homework_submission.recipient_id is '学生作业任务';
comment on column t_edu.edu_homework_submission.version_no is '提交版本号';
comment on column t_edu.edu_homework_submission.submit_note is '提交说明';
comment on column t_edu.edu_homework_submission.submitted_at is '提交时间';
comment on column t_edu.edu_homework_submission.submitted_by is '提交人';
comment on column t_edu.edu_homework_submission.reviewed_at is '批阅时间';
comment on column t_edu.edu_homework_submission.reviewed_by is '批阅人';
comment on column t_edu.edu_homework_submission.teacher_comment is '教师评语';
comment on column t_edu.edu_homework_submission.score_level_code is '评价等级；字典 edu_homework_score_level';
comment on column t_edu.edu_homework_submission.created_at is '创建时间';
comment on column t_edu.edu_homework_submission.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_homework_submission.updated_at is '修改时间';
comment on column t_edu.edu_homework_submission.updated_by is '修改人';
comment on column t_edu.edu_homework_submission.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_homeroom_ledger is '班主任考核台账：一行为一个班级一次班主任考核加扣分记录。';
comment on column t_edu.edu_homeroom_ledger.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_homeroom_ledger.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_homeroom_ledger.class_id is '被考核班级';
comment on column t_edu.edu_homeroom_ledger.teacher_id is '登记时首位有效班主任';
comment on column t_edu.edu_homeroom_ledger.class_name_snapshot is '班级名称；快照';
comment on column t_edu.edu_homeroom_ledger.teacher_name_snapshot is '全部有效班主任姓名；快照；敏感：个人';
comment on column t_edu.edu_homeroom_ledger.record_date is '登记日期';
comment on column t_edu.edu_homeroom_ledger.ledger_type_code is '账本类型；字典 edu_homeroom_ledger_type';
comment on column t_edu.edu_homeroom_ledger.item_key is '固定考核项目标识';
comment on column t_edu.edu_homeroom_ledger.item_name_snapshot is '考核项目名称；快照';
comment on column t_edu.edu_homeroom_ledger.score is '加扣分值；正数加分、负数扣分';
comment on column t_edu.edu_homeroom_ledger.note is '登记说明';
comment on column t_edu.edu_homeroom_ledger.source_code is '登记来源；字典 edu_homeroom_record_source';
comment on column t_edu.edu_homeroom_ledger.recorder_name_snapshot is '登记人姓名；快照；敏感：个人';
comment on column t_edu.edu_homeroom_ledger.request_id is '客户端幂等请求标识';
comment on column t_edu.edu_homeroom_ledger.version is '乐观锁版本号';
comment on column t_edu.edu_homeroom_ledger.created_at is '创建时间';
comment on column t_edu.edu_homeroom_ledger.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_homeroom_ledger.updated_at is '修改时间';
comment on column t_edu.edu_homeroom_ledger.updated_by is '修改人';
comment on column t_edu.edu_homeroom_ledger.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_homeroom_ledger.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_homeroom_ledger.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_homeroom_performance is '班主任月度绩效：一行为一个班级一个月份的班主任绩效名单快照。';
comment on column t_edu.edu_homeroom_performance.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_homeroom_performance.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_homeroom_performance.month is '考核月份；固定为当月第一天';
comment on column t_edu.edu_homeroom_performance.class_id is '考核班级';
comment on column t_edu.edu_homeroom_performance.teacher_id is '生成时首位有效班主任';
comment on column t_edu.edu_homeroom_performance.class_no_snapshot is '班级编号；快照';
comment on column t_edu.edu_homeroom_performance.class_name_snapshot is '班级名称；快照';
comment on column t_edu.edu_homeroom_performance.teacher_name_snapshot is '全部有效班主任姓名；快照；敏感：个人';
comment on column t_edu.edu_homeroom_performance.category_code is '班主任类别；字典 edu_homeroom_category';
comment on column t_edu.edu_homeroom_performance.remark is '考核备注';
comment on column t_edu.edu_homeroom_performance.version is '乐观锁版本号';
comment on column t_edu.edu_homeroom_performance.created_at is '创建时间';
comment on column t_edu.edu_homeroom_performance.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_homeroom_performance.updated_at is '修改时间';
comment on column t_edu.edu_homeroom_performance.updated_by is '修改人';
comment on column t_edu.edu_homeroom_performance.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_homeroom_performance.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_homeroom_performance.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_homeroom_base_allowance_rule is '班主任基础津贴规则：一行为一个组织当前使用的一套班主任基础管理津贴规则。';
comment on column t_edu.edu_homeroom_base_allowance_rule.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_homeroom_base_allowance_rule.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_homeroom_base_allowance_rule.base_student_count is '基础在校人数';
comment on column t_edu.edu_homeroom_base_allowance_rule.minimum_allowance_amount is '最低班级管理津贴';
comment on column t_edu.edu_homeroom_base_allowance_rule.excess_student_amount is '超基础人数每人津贴';
comment on column t_edu.edu_homeroom_base_allowance_rule.work_study_student_amount is '勤工学生每人津贴';
comment on column t_edu.edu_homeroom_base_allowance_rule.version is '乐观锁版本号';
comment on column t_edu.edu_homeroom_base_allowance_rule.created_at is '创建时间';
comment on column t_edu.edu_homeroom_base_allowance_rule.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_homeroom_base_allowance_rule.updated_at is '修改时间';
comment on column t_edu.edu_homeroom_base_allowance_rule.updated_by is '修改人';
comment on column t_edu.edu_homeroom_base_allowance_rule.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_homeroom_base_allowance_rule.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_homeroom_base_allowance_rule.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_homeroom_base_allowance is '班主任基础管理津贴：一行为一个班级一个月份的基础管理津贴核算快照。';
comment on column t_edu.edu_homeroom_base_allowance.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_homeroom_base_allowance.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_homeroom_base_allowance.month is '核算月份';
comment on column t_edu.edu_homeroom_base_allowance.count_date is '人数统计日期';
comment on column t_edu.edu_homeroom_base_allowance.class_id is '核算班级';
comment on column t_edu.edu_homeroom_base_allowance.teacher_id is '生成时首位有效班主任';
comment on column t_edu.edu_homeroom_base_allowance.class_no_snapshot is '班级编号；快照';
comment on column t_edu.edu_homeroom_base_allowance.class_name_snapshot is '班级名称；快照';
comment on column t_edu.edu_homeroom_base_allowance.teacher_name_snapshot is '全部有效班主任姓名；快照；敏感：个人';
comment on column t_edu.edu_homeroom_base_allowance.category_code is '班主任类别；字典 edu_homeroom_category';
comment on column t_edu.edu_homeroom_base_allowance.class_size is '班级总人数';
comment on column t_edu.edu_homeroom_base_allowance.enrolled_count is '有效在籍人数';
comment on column t_edu.edu_homeroom_base_allowance.work_study_count is '勤工学生人数';
comment on column t_edu.edu_homeroom_base_allowance.rule_snapshot is '核算规则快照；快照';
comment on column t_edu.edu_homeroom_base_allowance.class_allowance_amount is '班级管理津贴';
comment on column t_edu.edu_homeroom_base_allowance.student_allowance_amount is '勤工学生管理津贴';
comment on column t_edu.edu_homeroom_base_allowance.base_allowance_amount is '基础管理津贴合计';
comment on column t_edu.edu_homeroom_base_allowance.remark is '核算备注';
comment on column t_edu.edu_homeroom_base_allowance.version is '乐观锁版本号';
comment on column t_edu.edu_homeroom_base_allowance.created_at is '创建时间';
comment on column t_edu.edu_homeroom_base_allowance.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_homeroom_base_allowance.updated_at is '修改时间';
comment on column t_edu.edu_homeroom_base_allowance.updated_by is '修改人';
comment on column t_edu.edu_homeroom_base_allowance.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_homeroom_base_allowance.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_homeroom_base_allowance.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_homeroom_performance_allowance_rule is '班主任绩效津贴规则：一行为一个组织当前使用的一套绩效档次津贴规则。';
comment on column t_edu.edu_homeroom_performance_allowance_rule.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_homeroom_performance_allowance_rule.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_homeroom_performance_allowance_rule.a_amount is 'A 档绩效津贴';
comment on column t_edu.edu_homeroom_performance_allowance_rule.b_amount is 'B 档绩效津贴';
comment on column t_edu.edu_homeroom_performance_allowance_rule.c_amount is 'C 档绩效津贴';
comment on column t_edu.edu_homeroom_performance_allowance_rule.version is '乐观锁版本号';
comment on column t_edu.edu_homeroom_performance_allowance_rule.created_at is '创建时间';
comment on column t_edu.edu_homeroom_performance_allowance_rule.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_homeroom_performance_allowance_rule.updated_at is '修改时间';
comment on column t_edu.edu_homeroom_performance_allowance_rule.updated_by is '修改人';
comment on column t_edu.edu_homeroom_performance_allowance_rule.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_homeroom_performance_allowance_rule.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_homeroom_performance_allowance_rule.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_homeroom_allowance is '班主任月度津贴汇总：一行为一个班级一个月份的应计津贴汇总。仅表示核算结果，不代表正式 HR 薪资或支付记录。';
comment on column t_edu.edu_homeroom_allowance.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_homeroom_allowance.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_homeroom_allowance.month is '核算月份';
comment on column t_edu.edu_homeroom_allowance.class_id is '核算班级';
comment on column t_edu.edu_homeroom_allowance.teacher_id is '生成时首位有效班主任';
comment on column t_edu.edu_homeroom_allowance.class_no_snapshot is '班级编号；快照';
comment on column t_edu.edu_homeroom_allowance.class_name_snapshot is '班级名称；快照';
comment on column t_edu.edu_homeroom_allowance.teacher_name_snapshot is '全部有效班主任姓名；快照；敏感：个人';
comment on column t_edu.edu_homeroom_allowance.category_code is '班主任类别；字典 edu_homeroom_category';
comment on column t_edu.edu_homeroom_allowance.base_allowance_id is '基础管理津贴记录';
comment on column t_edu.edu_homeroom_allowance.base_allowance_version is '基础津贴来源版本；快照';
comment on column t_edu.edu_homeroom_allowance.performance_id is '绩效考核记录';
comment on column t_edu.edu_homeroom_allowance.performance_version is '绩效来源版本；快照';
comment on column t_edu.edu_homeroom_allowance.performance_score is '绩效总分';
comment on column t_edu.edu_homeroom_allowance.performance_rank is '月度绩效排名';
comment on column t_edu.edu_homeroom_allowance.cohort_count is '参与排名班级数';
comment on column t_edu.edu_homeroom_allowance.performance_level_code is '绩效档次；字典 edu_homeroom_performance_level';
comment on column t_edu.edu_homeroom_allowance.base_allowance_amount is '基础管理津贴';
comment on column t_edu.edu_homeroom_allowance.performance_allowance_amount is '绩效档次津贴';
comment on column t_edu.edu_homeroom_allowance.rule_snapshot is '档次津贴规则快照；快照';
comment on column t_edu.edu_homeroom_allowance.other_amount is '其他津贴金额';
comment on column t_edu.edu_homeroom_allowance.adjustment_amount is '人工奖扣调整金额';
comment on column t_edu.edu_homeroom_allowance.payable_amount is '应计津贴合计';
comment on column t_edu.edu_homeroom_allowance.remark is '核算备注';
comment on column t_edu.edu_homeroom_allowance.calculated_at is '最近核算时间';
comment on column t_edu.edu_homeroom_allowance.version is '乐观锁版本号';
comment on column t_edu.edu_homeroom_allowance.created_at is '创建时间';
comment on column t_edu.edu_homeroom_allowance.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_homeroom_allowance.updated_at is '修改时间';
comment on column t_edu.edu_homeroom_allowance.updated_by is '修改人';
comment on column t_edu.edu_homeroom_allowance.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_homeroom_allowance.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_homeroom_allowance.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_adm_teacher is '招生老师：一行为一个人在一个学校或校区的招生身份。招生身份独立于教学教师、员工及登录账号；姓名和联系方式通过人员主数据读取。';
comment on column t_edu.edu_adm_teacher.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_adm_teacher.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_adm_teacher.party_id is '人员；引用 md_person.party_id';
comment on column t_edu.edu_adm_teacher.teacher_no is '招生老师编号；有效记录内唯一，留空由接口生成';
comment on column t_edu.edu_adm_teacher.employment_type_code is '任职类型；字典 hr_employee_type；regular 全职、part_time 兼职；不代表已建立员工档案';
comment on column t_edu.edu_adm_teacher.is_active is '是否在职；离职保留历史身份';
comment on column t_edu.edu_adm_teacher.created_at is '创建时间';
comment on column t_edu.edu_adm_teacher.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_adm_teacher.updated_at is '修改时间';
comment on column t_edu.edu_adm_teacher.updated_by is '修改人';
comment on column t_edu.edu_adm_teacher.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_adm_teacher.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_adm_teacher.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_adm_work_log is '招生工作记录：一行为一个招生老师的一次工作留痕。照片使用统一附件绑定，不保存 URL 数组。';
comment on column t_edu.edu_adm_work_log.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_adm_work_log.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_adm_work_log.teacher_id is '招生老师';
comment on column t_edu.edu_adm_work_log.punched_at is '工作时间';
comment on column t_edu.edu_adm_work_log.location is '工作地点；敏感：个人';
comment on column t_edu.edu_adm_work_log.description is '工作说明；敏感：个人；默认不开放 AI';
comment on column t_edu.edu_adm_work_log.created_at is '创建时间';
comment on column t_edu.edu_adm_work_log.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_adm_work_log.updated_at is '修改时间';
comment on column t_edu.edu_adm_work_log.updated_by is '修改人';
comment on column t_edu.edu_adm_work_log.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_adm_work_log.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_adm_work_log.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_adm_settlement is '招生核算：一行为一个招生老师一个月的核算快照。按当月入学学生和招生申请的人工缴清登记计算；不读取财务学费账单，不代表发薪。';
comment on column t_edu.edu_adm_settlement.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_adm_settlement.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_adm_settlement.teacher_id is '招生老师';
comment on column t_edu.edu_adm_settlement.period_start is '核算月首日';
comment on column t_edu.edu_adm_settlement.period_end is '下月首日；左闭右开';
comment on column t_edu.edu_adm_settlement.base_per_student_snapshot is '每人佣金；快照；元';
comment on column t_edu.edu_adm_settlement.reduction_factor_snapshot is '减免扣减系数；快照';
comment on column t_edu.edu_adm_settlement.student_count is '招生人数；快照';
comment on column t_edu.edu_adm_settlement.paid_count is '已缴清人数；快照';
comment on column t_edu.edu_adm_settlement.commission_amount is '佣金合计；元';
comment on column t_edu.edu_adm_settlement.adjustment_amount is '人工调整；元，可为负';
comment on column t_edu.edu_adm_settlement.total_amount is '核算金额；元，不能为负';
comment on column t_edu.edu_adm_settlement.remark is '核算说明；敏感：个人；人工调整时必填';
comment on column t_edu.edu_adm_settlement.created_at is '创建时间';
comment on column t_edu.edu_adm_settlement.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_adm_settlement.updated_at is '修改时间';
comment on column t_edu.edu_adm_settlement.updated_by is '修改人';
comment on column t_edu.edu_adm_settlement.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_adm_settlement.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_adm_settlement.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_adm_settlement_line is '招生核算明细：一行为一张核算单中的一个学生快照。仅随核算单保存，不接受客户端计算金额。';
comment on column t_edu.edu_adm_settlement_line.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_adm_settlement_line.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_adm_settlement_line.settlement_id is '核算单';
comment on column t_edu.edu_adm_settlement_line.student_id is '学生在校身份';
comment on column t_edu.edu_adm_settlement_line.student_no_snapshot is '学号；快照';
comment on column t_edu.edu_adm_settlement_line.student_name_snapshot is '姓名；快照；敏感：个人';
comment on column t_edu.edu_adm_settlement_line.has_bill_snapshot is '是否关联有效申请；快照；列名沿用，不表示财务账单';
comment on column t_edu.edu_adm_settlement_line.is_paid_snapshot is '申请是否已登记缴清；快照；人工登记';
comment on column t_edu.edu_adm_settlement_line.tuition_reduction_snapshot is '申请学费减免；快照；元；取关联申请';
comment on column t_edu.edu_adm_settlement_line.commission_amount is '佣金；元';
comment on column t_edu.edu_adm_settlement_line.created_at is '创建时间';
comment on column t_edu.edu_adm_settlement_line.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_adm_settlement_line.updated_at is '修改时间';
comment on column t_edu.edu_adm_settlement_line.updated_by is '修改人';
comment on column t_edu.edu_adm_settlement_line.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_adm_campaign is '招生计划：一行为一个学年的招生。';
comment on column t_edu.edu_adm_campaign.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_adm_campaign.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_adm_campaign.academic_year_id is '学年';
comment on column t_edu.edu_adm_campaign.campaign_name is '计划名称';
comment on column t_edu.edu_adm_campaign.introduction is '招生简章简介；纯文本';
comment on column t_edu.edu_adm_campaign.start_date is '开始日期';
comment on column t_edu.edu_adm_campaign.end_date is '结束日期';
comment on column t_edu.edu_adm_campaign.status_code is '状态；字典 adm_campaign_status';
comment on column t_edu.edu_adm_campaign.created_at is '创建时间';
comment on column t_edu.edu_adm_campaign.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_adm_campaign.updated_at is '修改时间';
comment on column t_edu.edu_adm_campaign.updated_by is '修改人';
comment on column t_edu.edu_adm_campaign.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.edu_adm_campaign.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.edu_adm_campaign.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_adm_campaign_quota is '招生名额：一行为计划中一个专业的名额。';
comment on column t_edu.edu_adm_campaign_quota.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_adm_campaign_quota.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_adm_campaign_quota.campaign_id is '招生计划';
comment on column t_edu.edu_adm_campaign_quota.major_id is '专业';
comment on column t_edu.edu_adm_campaign_quota.study_mode_code is '学习形式；字典 edu_study_mode';
comment on column t_edu.edu_adm_campaign_quota.quota is '名额';
comment on column t_edu.edu_adm_campaign_quota.created_at is '创建时间';
comment on column t_edu.edu_adm_campaign_quota.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_adm_campaign_quota.updated_at is '修改时间';
comment on column t_edu.edu_adm_campaign_quota.updated_by is '修改人';
comment on column t_edu.edu_adm_campaign_quota.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.adm_lead is '招生线索：一行为一个潜在生源。潜在生源多为未成年人：联系电话加密存储，按哈希去重。';
comment on column t_edu.adm_lead.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.adm_lead.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.adm_lead.lead_no is '线索编号';
comment on column t_edu.adm_lead.campaign_id is '招生计划';
comment on column t_edu.adm_lead.party_id is '人员；建档后关联';
comment on column t_edu.adm_lead.display_name is '姓名；敏感：个人';
comment on column t_edu.adm_lead.contact_phone_encrypted is '联系电话（密文）；敏感：机密';
comment on column t_edu.adm_lead.contact_phone_hash is '联系电话哈希；同一计划内去重';
comment on column t_edu.adm_lead.source_school_id is '生源学校';
comment on column t_edu.adm_lead.channel_code is '招生渠道；字典 adm_channel';
comment on column t_edu.adm_lead.intended_major_id is '意向专业';
comment on column t_edu.adm_lead.advisor_user_id is '招生顾问';
comment on column t_edu.adm_lead.status_code is '线索状态；字典 adm_lead_status';
comment on column t_edu.adm_lead.created_at is '创建时间';
comment on column t_edu.adm_lead.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.adm_lead.updated_at is '修改时间';
comment on column t_edu.adm_lead.updated_by is '修改人';
comment on column t_edu.adm_lead.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.adm_lead.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.adm_lead.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.adm_follow_up is '跟进记录：一行为对线索的一次跟进。';
comment on column t_edu.adm_follow_up.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.adm_follow_up.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.adm_follow_up.lead_id is '线索';
comment on column t_edu.adm_follow_up.follow_up_type_code is '跟进方式；字典 adm_follow_up_type';
comment on column t_edu.adm_follow_up.followed_at is '跟进时间';
comment on column t_edu.adm_follow_up.followed_by is '跟进人';
comment on column t_edu.adm_follow_up.content is '跟进内容；敏感：个人';
comment on column t_edu.adm_follow_up.next_follow_up_date is '下次跟进日期';
comment on column t_edu.adm_follow_up.created_at is '创建时间';
comment on column t_edu.adm_follow_up.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.adm_follow_up.updated_at is '修改时间';
comment on column t_edu.adm_follow_up.updated_by is '修改人';
comment on column t_edu.adm_follow_up.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.edu_adm_application is '报名：一行为一次报名。';
comment on column t_edu.edu_adm_application.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.edu_adm_application.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.edu_adm_application.application_no is '报名编号';
comment on column t_edu.edu_adm_application.lead_id is '来源线索；直接登记时为空';
comment on column t_edu.edu_adm_application.campaign_id is '招生计划';
comment on column t_edu.edu_adm_application.major_id is '报名专业';
comment on column t_edu.edu_adm_application.party_id is '申请人员；不代表已入学';
comment on column t_edu.edu_adm_application.teacher_id is '招生老师；与申请同组织';
comment on column t_edu.edu_adm_application.term_id is '意向学期；须属于计划学年';
comment on column t_edu.edu_adm_application.batch_name is '批次名称；登记文本';
comment on column t_edu.edu_adm_application.residence_type_code is '意向住宿；字典 edu_adm_residence_type';
comment on column t_edu.edu_adm_application.category_code is '招生类别；字典 edu_adm_category';
comment on column t_edu.edu_adm_application.is_payment_confirmed is '缴费登记；学费单缴清后回写，未缴清为否';
comment on column t_edu.edu_adm_application.requested_tuition_reduction is '申请学费减免；元；招生核算按此扣减佣金，不调整真实账单';
comment on column t_edu.edu_adm_application.applied_at is '报名时间';
comment on column t_edu.edu_adm_application.status_code is '状态；字典 adm_application_status';
comment on column t_edu.edu_adm_application.created_at is '创建时间';
comment on column t_edu.edu_adm_application.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.edu_adm_application.updated_at is '修改时间';
comment on column t_edu.edu_adm_application.updated_by is '修改人';
comment on column t_edu.edu_adm_application.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.adm_offer is '录取：一行为一次录取决定。报到时生成学生在校身份与学籍。';
comment on column t_edu.adm_offer.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.adm_offer.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.adm_offer.offer_no is '录取编号';
comment on column t_edu.adm_offer.application_id is '报名';
comment on column t_edu.adm_offer.major_id is '录取专业';
comment on column t_edu.adm_offer.offered_at is '录取时间';
comment on column t_edu.adm_offer.offer_status_code is '录取状态；字典 adm_offer_status';
comment on column t_edu.adm_offer.student_id is '报到后的学生';
comment on column t_edu.adm_offer.created_at is '创建时间';
comment on column t_edu.adm_offer.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.adm_offer.updated_at is '修改时间';
comment on column t_edu.adm_offer.updated_by is '修改人';
comment on column t_edu.adm_offer.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.fee_item is '收费项目：一行为一个收费项目。';
comment on column t_edu.fee_item.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.fee_item.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.fee_item.item_no is '项目编号';
comment on column t_edu.fee_item.item_name is '项目名称';
comment on column t_edu.fee_item.item_type_code is '项目类型；字典 fee_item_type';
comment on column t_edu.fee_item.is_refundable is '是否可退';
comment on column t_edu.fee_item.is_active is '是否启用';
comment on column t_edu.fee_item.created_at is '创建时间';
comment on column t_edu.fee_item.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.fee_item.updated_at is '修改时间';
comment on column t_edu.fee_item.updated_by is '修改人';
comment on column t_edu.fee_item.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.fee_item.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.fee_item.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.fee_standard is '收费标准：一行为一个收费项目在某适用范围内一段有效期的金额。调整标准不影响已生成账单（账单保存金额快照）。';
comment on column t_edu.fee_standard.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.fee_standard.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.fee_standard.fee_item_id is '收费项目';
comment on column t_edu.fee_standard.major_id is '适用专业；空表示全部';
comment on column t_edu.fee_standard.cohort is '适用届';
comment on column t_edu.fee_standard.grade_level is '适用年级';
comment on column t_edu.fee_standard.study_mode_code is '适用学习形式；字典 edu_study_mode';
comment on column t_edu.fee_standard.amount is '金额';
comment on column t_edu.fee_standard.currency_code is '币种；字典 md_currency';
comment on column t_edu.fee_standard.billing_cycle_code is '计费周期；字典 fee_billing_cycle';
comment on column t_edu.fee_standard.valid_from is '生效日期';
comment on column t_edu.fee_standard.valid_to is '失效日期';
comment on column t_edu.fee_standard.created_at is '创建时间';
comment on column t_edu.fee_standard.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.fee_standard.updated_at is '修改时间';
comment on column t_edu.fee_standard.updated_by is '修改人';
comment on column t_edu.fee_standard.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.fee_standard.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.fee_standard.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.fee_bill is '账单：一行为一名学生在一个计费周期的账单。应收、实收、欠费按账单的计费周期统计，而不是按收款日期（R-FEE-05）。状态由明细金额自动推导。';
comment on column t_edu.fee_bill.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.fee_bill.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.fee_bill.bill_no is '账单号';
comment on column t_edu.fee_bill.student_id is '学生';
comment on column t_edu.fee_bill.term_id is '学期；按学期计费时';
comment on column t_edu.fee_bill.academic_year_id is '学年；按学年计费时';
comment on column t_edu.fee_bill.bill_date is '出账日期';
comment on column t_edu.fee_bill.due_date is '应缴日期';
comment on column t_edu.fee_bill.total_amount is '应收金额';
comment on column t_edu.fee_bill.waived_amount is '减免金额';
comment on column t_edu.fee_bill.paid_amount is '已收金额';
comment on column t_edu.fee_bill.currency_code is '币种；字典 md_currency';
comment on column t_edu.fee_bill.status_code is '账单状态；字典 fee_bill_status';
comment on column t_edu.fee_bill.created_at is '创建时间';
comment on column t_edu.fee_bill.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.fee_bill.updated_at is '修改时间';
comment on column t_edu.fee_bill.updated_by is '修改人';
comment on column t_edu.fee_bill.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.fee_bill_line is '账单明细：一行为账单中的一个收费项目。';
comment on column t_edu.fee_bill_line.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.fee_bill_line.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.fee_bill_line.bill_id is '账单';
comment on column t_edu.fee_bill_line.line_no is '行号';
comment on column t_edu.fee_bill_line.fee_item_id is '收费项目';
comment on column t_edu.fee_bill_line.fee_standard_id is '收费标准';
comment on column t_edu.fee_bill_line.amount_snapshot is '应收金额；快照；生成账单时的标准金额';
comment on column t_edu.fee_bill_line.waived_amount is '减免金额';
comment on column t_edu.fee_bill_line.paid_amount is '已收金额；收款分配之和减退费';
comment on column t_edu.fee_bill_line.created_at is '创建时间';
comment on column t_edu.fee_bill_line.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.fee_bill_line.updated_at is '修改时间';
comment on column t_edu.fee_bill_line.updated_by is '修改人';
comment on column t_edu.fee_bill_line.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.fee_waiver is '减免：一行为对一条账单明细的一次减免。';
comment on column t_edu.fee_waiver.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.fee_waiver.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.fee_waiver.waiver_no is '减免编号';
comment on column t_edu.fee_waiver.bill_line_id is '账单明细';
comment on column t_edu.fee_waiver.waiver_type_code is '减免类型；字典 fee_waiver_type';
comment on column t_edu.fee_waiver.amount is '减免金额';
comment on column t_edu.fee_waiver.reason is '原因；敏感：个人';
comment on column t_edu.fee_waiver.wf_instance_id is '审批实例';
comment on column t_edu.fee_waiver.status_code is '审批状态；字典 fee_approval_status';
comment on column t_edu.fee_waiver.created_at is '创建时间';
comment on column t_edu.fee_waiver.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.fee_waiver.updated_at is '修改时间';
comment on column t_edu.fee_waiver.updated_by is '修改人';
comment on column t_edu.fee_waiver.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.fee_payment is '收款：一行为一笔收款。';
comment on column t_edu.fee_payment.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.fee_payment.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.fee_payment.payment_no is '收款编号';
comment on column t_edu.fee_payment.student_id is '学生';
comment on column t_edu.fee_payment.payer_name is '缴费人；敏感：个人';
comment on column t_edu.fee_payment.amount is '收款金额';
comment on column t_edu.fee_payment.currency_code is '币种；字典 md_currency';
comment on column t_edu.fee_payment.pay_method_code is '缴费方式；字典 fee_pay_method';
comment on column t_edu.fee_payment.channel_trade_no is '第三方交易号；防止重复入账';
comment on column t_edu.fee_payment.paid_at is '到账时间';
comment on column t_edu.fee_payment.status_code is '状态；字典 fee_payment_status';
comment on column t_edu.fee_payment.created_at is '创建时间';
comment on column t_edu.fee_payment.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.fee_payment.updated_at is '修改时间';
comment on column t_edu.fee_payment.updated_by is '修改人';
comment on column t_edu.fee_payment.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.fee_payment_allocation is '收款分配：一行为一笔收款分配到一条账单明细的金额。';
comment on column t_edu.fee_payment_allocation.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.fee_payment_allocation.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.fee_payment_allocation.payment_id is '收款';
comment on column t_edu.fee_payment_allocation.bill_line_id is '账单明细';
comment on column t_edu.fee_payment_allocation.amount is '分配金额';
comment on column t_edu.fee_payment_allocation.created_at is '创建时间';
comment on column t_edu.fee_payment_allocation.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.fee_payment_allocation.updated_at is '修改时间';
comment on column t_edu.fee_payment_allocation.updated_by is '修改人';
comment on column t_edu.fee_payment_allocation.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.fee_refund is '退费：一行为一笔退费。';
comment on column t_edu.fee_refund.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.fee_refund.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.fee_refund.refund_no is '退费编号';
comment on column t_edu.fee_refund.payment_id is '原收款';
comment on column t_edu.fee_refund.bill_line_id is '账单明细';
comment on column t_edu.fee_refund.amount is '退费金额';
comment on column t_edu.fee_refund.reason is '原因；敏感：个人';
comment on column t_edu.fee_refund.wf_instance_id is '审批实例';
comment on column t_edu.fee_refund.refunded_at is '退款时间';
comment on column t_edu.fee_refund.status_code is '状态；字典 fee_refund_status';
comment on column t_edu.fee_refund.created_at is '创建时间';
comment on column t_edu.fee_refund.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.fee_refund.updated_at is '修改时间';
comment on column t_edu.fee_refund.updated_by is '修改人';
comment on column t_edu.fee_refund.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.md_item_category is '物料分类：一行为一个物料分类。';
comment on column t_edu.md_item_category.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.md_item_category.category_name is '分类名称';
comment on column t_edu.md_item_category.parent_id is '上级分类';
comment on column t_edu.md_item_category.description is '说明';
comment on column t_edu.md_item_category.created_at is '创建时间';
comment on column t_edu.md_item_category.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.md_item_category.updated_at is '修改时间';
comment on column t_edu.md_item_category.updated_by is '修改人';
comment on column t_edu.md_item_category.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.md_item_category.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.md_item_category.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.md_item is '物料：一行为一种物料（办公用品、耗材、教具、设备等）。唯一的物料主数据；库存数量不在这里，在库存余额。';
comment on column t_edu.md_item.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.md_item.item_no is '物料编号';
comment on column t_edu.md_item.item_name is '物料名称';
comment on column t_edu.md_item.category_id is '物料分类';
comment on column t_edu.md_item.specification is '规格型号';
comment on column t_edu.md_item.unit_code is '基本单位；字典 md_unit';
comment on column t_edu.md_item.sub_unit_code is '辅助单位；字典 md_unit';
comment on column t_edu.md_item.unit_price is '参考单价';
comment on column t_edu.md_item.default_supplier_id is '默认供应商';
comment on column t_edu.md_item.is_lot_controlled is '是否批次管理';
comment on column t_edu.md_item.shelf_life_days is '保质期（天）';
comment on column t_edu.md_item.min_quantity is '旧全局库存下限；仅迁移兼容留存；当前预警使用 inv_item_warehouse_setting，不自动分配旧阈值到仓库';
comment on column t_edu.md_item.max_quantity is '旧全局库存上限；仅迁移兼容留存；当前预警使用 inv_item_warehouse_setting，不自动分配旧阈值到仓库';
comment on column t_edu.md_item.is_active is '是否启用';
comment on column t_edu.md_item.remark is '备注';
comment on column t_edu.md_item.created_at is '创建时间';
comment on column t_edu.md_item.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.md_item.updated_at is '修改时间';
comment on column t_edu.md_item.updated_by is '修改人';
comment on column t_edu.md_item.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.md_item.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.md_item.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.md_supplier_category is '供应商分类：一行为一个供应商分类。';
comment on column t_edu.md_supplier_category.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.md_supplier_category.category_name is '分类名称';
comment on column t_edu.md_supplier_category.is_active is '是否启用';
comment on column t_edu.md_supplier_category.created_at is '创建时间';
comment on column t_edu.md_supplier_category.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.md_supplier_category.updated_at is '修改时间';
comment on column t_edu.md_supplier_category.updated_by is '修改人';
comment on column t_edu.md_supplier_category.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.md_supplier_category.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.md_supplier_category.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.md_supplier is '供应商：一行为一个供应商角色。名称和主体类型取自 md_party；机构身份信息取自 md_organization。';
comment on column t_edu.md_supplier.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.md_supplier.supplier_no is '供应商编号';
comment on column t_edu.md_supplier.party_id is '主体；供应商是主体的角色';
comment on column t_edu.md_supplier.category_id is '分类';
comment on column t_edu.md_supplier.contact_name is '联系人；敏感：个人';
comment on column t_edu.md_supplier.contact_phone is '联系电话；敏感：个人';
comment on column t_edu.md_supplier.settlement_method_code is '结算方式；字典 md_settlement_method';
comment on column t_edu.md_supplier.settlement_cycle_code is '结算周期；字典 md_settlement_cycle';
comment on column t_edu.md_supplier.is_active is '是否启用';
comment on column t_edu.md_supplier.created_at is '创建时间';
comment on column t_edu.md_supplier.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.md_supplier.updated_at is '修改时间';
comment on column t_edu.md_supplier.updated_by is '修改人';
comment on column t_edu.md_supplier.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.md_supplier.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.md_supplier.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.md_supplier_bank_account is '供应商收款账户：一行为一个供应商的一个收款账户。商业机密，单独授权，加密存储。';
comment on column t_edu.md_supplier_bank_account.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.md_supplier_bank_account.supplier_id is '供应商';
comment on column t_edu.md_supplier_bank_account.account_name is '户名；敏感：机密';
comment on column t_edu.md_supplier_bank_account.account_no_encrypted is '账号（密文）；敏感：机密';
comment on column t_edu.md_supplier_bank_account.account_no_masked is '账号（脱敏）；敏感：机密';
comment on column t_edu.md_supplier_bank_account.bank_name is '开户行；敏感：机密';
comment on column t_edu.md_supplier_bank_account.is_primary is '是否主要账户';
comment on column t_edu.md_supplier_bank_account.created_at is '创建时间';
comment on column t_edu.md_supplier_bank_account.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.md_supplier_bank_account.updated_at is '修改时间';
comment on column t_edu.md_supplier_bank_account.updated_by is '修改人';
comment on column t_edu.md_supplier_bank_account.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.md_supplier_bank_account.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.md_supplier_bank_account.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.inv_warehouse is '仓库：一行为一个仓库。';
comment on column t_edu.inv_warehouse.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.inv_warehouse.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.inv_warehouse.warehouse_no is '仓库编号';
comment on column t_edu.inv_warehouse.warehouse_name is '仓库名称';
comment on column t_edu.inv_warehouse.warehouse_type_code is '仓库类型；字典 inv_warehouse_type';
comment on column t_edu.inv_warehouse.is_active is '是否启用';
comment on column t_edu.inv_warehouse.created_at is '创建时间';
comment on column t_edu.inv_warehouse.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.inv_warehouse.updated_at is '修改时间';
comment on column t_edu.inv_warehouse.updated_by is '修改人';
comment on column t_edu.inv_warehouse.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.inv_warehouse.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.inv_warehouse.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.inv_item_warehouse_setting is '物料仓库设置：一行为一种物料在一个仓库的安全库存阈值。阈值按物料 × 仓库独立配置；缺少设置表示尚未配置预警。';
comment on column t_edu.inv_item_warehouse_setting.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.inv_item_warehouse_setting.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.inv_item_warehouse_setting.item_id is '物料';
comment on column t_edu.inv_item_warehouse_setting.warehouse_id is '仓库';
comment on column t_edu.inv_item_warehouse_setting.min_quantity is '安全库存下限；可用库存小于或等于该值时预警';
comment on column t_edu.inv_item_warehouse_setting.max_quantity is '补货目标及库存上限；必须大于安全库存下限';
comment on column t_edu.inv_item_warehouse_setting.created_at is '创建时间';
comment on column t_edu.inv_item_warehouse_setting.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.inv_item_warehouse_setting.updated_at is '修改时间';
comment on column t_edu.inv_item_warehouse_setting.updated_by is '修改人';
comment on column t_edu.inv_item_warehouse_setting.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.inv_item_warehouse_setting.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.inv_item_warehouse_setting.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.inv_lot is '批次：一行为一种物料的一个批次。';
comment on column t_edu.inv_lot.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.inv_lot.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.inv_lot.item_id is '物料';
comment on column t_edu.inv_lot.lot_no is '批次号；物料内唯一';
comment on column t_edu.inv_lot.production_date is '生产日期';
comment on column t_edu.inv_lot.expiry_date is '有效期至';
comment on column t_edu.inv_lot.supplier_id is '供应商';
comment on column t_edu.inv_lot.created_at is '创建时间';
comment on column t_edu.inv_lot.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.inv_lot.updated_at is '修改时间';
comment on column t_edu.inv_lot.updated_by is '修改人';
comment on column t_edu.inv_lot.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.inv_lot.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.inv_lot.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.inv_stock_balance is '库存余额：一行为一种物料在一个仓库、批次、库存状态下的当前余额。当前状态，只能由库存流水驱动更新；不能与流水直接相加。历史时点库存由流水回推。';
comment on column t_edu.inv_stock_balance.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.inv_stock_balance.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.inv_stock_balance.item_id is '物料';
comment on column t_edu.inv_stock_balance.warehouse_id is '仓库';
comment on column t_edu.inv_stock_balance.lot_id is '批次';
comment on column t_edu.inv_stock_balance.stock_status_code is '库存状态；字典 inv_stock_status';
comment on column t_edu.inv_stock_balance.owner_party_id is '库存所有者；空表示自有';
comment on column t_edu.inv_stock_balance.quantity is '账面数量';
comment on column t_edu.inv_stock_balance.reserved_quantity is '预留数量';
comment on column t_edu.inv_stock_balance.version_no is '版本号；乐观锁';
comment on column t_edu.inv_stock_balance.created_at is '创建时间';
comment on column t_edu.inv_stock_balance.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.inv_stock_balance.updated_at is '修改时间';
comment on column t_edu.inv_stock_balance.updated_by is '修改人';
comment on column t_edu.inv_stock_balance.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.inv_stock_transaction is '库存流水：一行为一次库存变化。只由库存单据确认时生成，只追加不修改。';
comment on column t_edu.inv_stock_transaction.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.inv_stock_transaction.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.inv_stock_transaction.transaction_no is '流水号';
comment on column t_edu.inv_stock_transaction.transaction_type_code is '流水方向；字典 inv_transaction_type';
comment on column t_edu.inv_stock_transaction.item_id is '物料';
comment on column t_edu.inv_stock_transaction.from_warehouse_id is '来源仓库；入库为空';
comment on column t_edu.inv_stock_transaction.to_warehouse_id is '目标仓库；出库为空';
comment on column t_edu.inv_stock_transaction.lot_id is '批次';
comment on column t_edu.inv_stock_transaction.from_stock_status_code is '来源库存状态；字典 inv_stock_status';
comment on column t_edu.inv_stock_transaction.to_stock_status_code is '目标库存状态；字典 inv_stock_status';
comment on column t_edu.inv_stock_transaction.quantity is '数量；正数';
comment on column t_edu.inv_stock_transaction.stock_order_id is '库存单据';
comment on column t_edu.inv_stock_transaction.stock_order_line_id is '单据明细';
comment on column t_edu.inv_stock_transaction.occurred_at is '业务发生时间';
comment on column t_edu.inv_stock_transaction.created_at is '创建时间';
comment on column t_edu.inv_stock_transaction.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.inv_stock_transaction.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.inv_stock_order_type is '库存单据类型：一行为一种库存单据类型（如采购入库、领用出库、调拨、借出）。类型是租户可配置的数据；代码按 `direction_code` 等属性记账。';
comment on column t_edu.inv_stock_order_type.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.inv_stock_order_type.type_no is '类型编号';
comment on column t_edu.inv_stock_order_type.type_name is '类型名称';
comment on column t_edu.inv_stock_order_type.direction_code is '方向；字典 inv_stock_direction';
comment on column t_edu.inv_stock_order_type.default_from_status_code is '默认来源库存状态；字典 inv_stock_status';
comment on column t_edu.inv_stock_order_type.default_to_status_code is '默认目标库存状态；字典 inv_stock_status';
comment on column t_edu.inv_stock_order_type.is_approval_required is '是否需要审批';
comment on column t_edu.inv_stock_order_type.wf_definition_id is '审批流程';
comment on column t_edu.inv_stock_order_type.required_field_config is '必填字段配置';
comment on column t_edu.inv_stock_order_type.is_negative_allowed is '是否允许负库存';
comment on column t_edu.inv_stock_order_type.is_builtin is '是否内置';
comment on column t_edu.inv_stock_order_type.is_active is '是否启用';
comment on column t_edu.inv_stock_order_type.sort_no is '排序';
comment on column t_edu.inv_stock_order_type.created_at is '创建时间';
comment on column t_edu.inv_stock_order_type.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.inv_stock_order_type.updated_at is '修改时间';
comment on column t_edu.inv_stock_order_type.updated_by is '修改人';
comment on column t_edu.inv_stock_order_type.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.inv_stock_order_type.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.inv_stock_order_type.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.inv_stock_order is '库存单据：一行为一张库存单据（入库、出库、调拨、借出、归还、报损、盘点调整等）。所有改变库存的动作都用这一张单据，按类型区分；确认（记账）后不可修改，更正只能冲销。';
comment on column t_edu.inv_stock_order.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.inv_stock_order.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.inv_stock_order.order_no is '单号';
comment on column t_edu.inv_stock_order.order_type_id is '单据类型';
comment on column t_edu.inv_stock_order.status_code is '单据状态；字典 inv_stock_order_status';
comment on column t_edu.inv_stock_order.business_date is '业务日期';
comment on column t_edu.inv_stock_order.from_warehouse_id is '默认来源仓库';
comment on column t_edu.inv_stock_order.to_warehouse_id is '默认目标仓库';
comment on column t_edu.inv_stock_order.counterparty_party_id is '往来方；供应商、领用人、借用人';
comment on column t_edu.inv_stock_order.counterparty_name_snapshot is '往来方名称；快照';
comment on column t_edu.inv_stock_order.department_id is '领用部门';
comment on column t_edu.inv_stock_order.purpose is '用途';
comment on column t_edu.inv_stock_order.reason is '原因';
comment on column t_edu.inv_stock_order.handling_method_code is '报损处理方式；字典 inv_handling_method';
comment on column t_edu.inv_stock_order.expected_return_date is '预计归还日期';
comment on column t_edu.inv_stock_order.source_doc_type_code is '上游单据类型；字典 inv_source_doc_type';
comment on column t_edu.inv_stock_order.source_doc_id is '上游单据；多态引用：采购订单、领用申请、借用申请、生产工单';
comment on column t_edu.inv_stock_order.reversal_of_order_id is '冲销的原单据';
comment on column t_edu.inv_stock_order.total_amount is '金额合计';
comment on column t_edu.inv_stock_order.currency_code is '币种；字典 md_currency';
comment on column t_edu.inv_stock_order.wf_instance_id is '审批实例';
comment on column t_edu.inv_stock_order.confirmed_at is '确认（记账）时间';
comment on column t_edu.inv_stock_order.confirmed_by is '确认人';
comment on column t_edu.inv_stock_order.voided_at is '作废时间';
comment on column t_edu.inv_stock_order.voided_by is '作废人';
comment on column t_edu.inv_stock_order.void_reason is '作废原因';
comment on column t_edu.inv_stock_order.remark is '备注';
comment on column t_edu.inv_stock_order.created_at is '创建时间';
comment on column t_edu.inv_stock_order.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.inv_stock_order.updated_at is '修改时间';
comment on column t_edu.inv_stock_order.updated_by is '修改人';
comment on column t_edu.inv_stock_order.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.inv_stock_order_line is '库存单据明细：一行为单据中的一个物料行。';
comment on column t_edu.inv_stock_order_line.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.inv_stock_order_line.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.inv_stock_order_line.stock_order_id is '库存单据';
comment on column t_edu.inv_stock_order_line.line_no is '行号';
comment on column t_edu.inv_stock_order_line.item_id is '物料';
comment on column t_edu.inv_stock_order_line.lot_id is '批次';
comment on column t_edu.inv_stock_order_line.from_warehouse_id is '来源仓库；为空时取单据默认值';
comment on column t_edu.inv_stock_order_line.to_warehouse_id is '目标仓库；为空时取单据默认值';
comment on column t_edu.inv_stock_order_line.from_stock_status_code is '来源库存状态；字典 inv_stock_status；为空时取类型默认值';
comment on column t_edu.inv_stock_order_line.to_stock_status_code is '目标库存状态；字典 inv_stock_status；为空时取类型默认值';
comment on column t_edu.inv_stock_order_line.quantity is '数量；正数';
comment on column t_edu.inv_stock_order_line.unit_code is '单位；字典 md_unit';
comment on column t_edu.inv_stock_order_line.unit_price is '单价';
comment on column t_edu.inv_stock_order_line.amount is '金额';
comment on column t_edu.inv_stock_order_line.source_line_id is '关联明细；归还行引用借出行、冲销行引用原行';
comment on column t_edu.inv_stock_order_line.counted_quantity is '实盘数量；盘点调整';
comment on column t_edu.inv_stock_order_line.remark is '备注';
comment on column t_edu.inv_stock_order_line.created_at is '创建时间';
comment on column t_edu.inv_stock_order_line.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.inv_stock_order_line.updated_at is '修改时间';
comment on column t_edu.inv_stock_order_line.updated_by is '修改人';
comment on column t_edu.inv_stock_order_line.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.inv_material_requisition is '物资领用申请：一行为一次提交按仓库拆分后的一张领用申请。同一提交批次可拆成总仓库、食堂仓库两张申请；每张申请只对应一个发放仓库。';
comment on column t_edu.inv_material_requisition.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.inv_material_requisition.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.inv_material_requisition.request_no is '申请单号';
comment on column t_edu.inv_material_requisition.submission_batch_no is '提交批次号；同一次混合物料申请拆分出的申请共用';
comment on column t_edu.inv_material_requisition.warehouse_id is '发放仓库';
comment on column t_edu.inv_material_requisition.applicant_user_id is '申请人';
comment on column t_edu.inv_material_requisition.applicant_name_snapshot is '申请人姓名；快照；敏感：个人';
comment on column t_edu.inv_material_requisition.department_id is '申请部门';
comment on column t_edu.inv_material_requisition.department_name_snapshot is '申请部门名称；快照';
comment on column t_edu.inv_material_requisition.purpose is '领用用途';
comment on column t_edu.inv_material_requisition.status_code is '申请状态；字典 inv_requisition_status';
comment on column t_edu.inv_material_requisition.approval_note is '审批意见';
comment on column t_edu.inv_material_requisition.approved_by is '审批人';
comment on column t_edu.inv_material_requisition.approved_by_name_snapshot is '审批人姓名；快照；敏感：个人';
comment on column t_edu.inv_material_requisition.approved_at is '审批通过时间';
comment on column t_edu.inv_material_requisition.rejected_by is '驳回人';
comment on column t_edu.inv_material_requisition.rejected_by_name_snapshot is '驳回人姓名；快照；敏感：个人';
comment on column t_edu.inv_material_requisition.rejected_at is '驳回时间';
comment on column t_edu.inv_material_requisition.withdrawn_at is '撤回时间';
comment on column t_edu.inv_material_requisition.issued_by is '发放人';
comment on column t_edu.inv_material_requisition.issued_by_name_snapshot is '发放人姓名；快照；敏感：个人';
comment on column t_edu.inv_material_requisition.issued_at is '发放时间';
comment on column t_edu.inv_material_requisition.stock_order_id is '发放出库单';
comment on column t_edu.inv_material_requisition.version_no is '版本号；乐观锁';
comment on column t_edu.inv_material_requisition.created_at is '创建时间';
comment on column t_edu.inv_material_requisition.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.inv_material_requisition.updated_at is '修改时间';
comment on column t_edu.inv_material_requisition.updated_by is '修改人';
comment on column t_edu.inv_material_requisition.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.inv_material_requisition_line is '物资领用申请明细：一行为领用申请中的一个物料行。';
comment on column t_edu.inv_material_requisition_line.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.inv_material_requisition_line.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.inv_material_requisition_line.requisition_id is '领用申请';
comment on column t_edu.inv_material_requisition_line.line_no is '行号';
comment on column t_edu.inv_material_requisition_line.item_id is '物料';
comment on column t_edu.inv_material_requisition_line.item_no_snapshot is '物料编号；快照';
comment on column t_edu.inv_material_requisition_line.item_name_snapshot is '物料名称；快照';
comment on column t_edu.inv_material_requisition_line.specification_snapshot is '规格型号；快照';
comment on column t_edu.inv_material_requisition_line.unit_code_snapshot is '计量单位；字典 md_unit；快照';
comment on column t_edu.inv_material_requisition_line.quantity is '申请数量；正数';
comment on column t_edu.inv_material_requisition_line.created_at is '创建时间';
comment on column t_edu.inv_material_requisition_line.created_by is '创建人；系统任务创建时为空';
comment on table t_edu.inv_material_requisition_event is '物资领用操作记录：一行为领用申请的一次状态操作。只追加，不提供修改和删除接口。';
comment on column t_edu.inv_material_requisition_event.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.inv_material_requisition_event.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.inv_material_requisition_event.requisition_id is '领用申请';
comment on column t_edu.inv_material_requisition_event.event_type_code is '操作类型；字典 inv_requisition_event_type';
comment on column t_edu.inv_material_requisition_event.from_status_code is '操作前状态；字典 inv_requisition_status';
comment on column t_edu.inv_material_requisition_event.to_status_code is '操作后状态；字典 inv_requisition_status';
comment on column t_edu.inv_material_requisition_event.note is '操作说明';
comment on column t_edu.inv_material_requisition_event.operator_user_id is '操作人';
comment on column t_edu.inv_material_requisition_event.operator_name_snapshot is '操作人姓名；快照；敏感：个人';
comment on column t_edu.inv_material_requisition_event.created_at is '创建时间';
comment on column t_edu.inv_material_requisition_event.created_by is '创建人；系统任务创建时为空';
comment on table t_edu.asset_location is '资产位置：一行为一个用于资产管理的校区、楼栋、房间或区域。资产专用位置树；独立于排课教室、住宿床位和仓库库位，避免不同业务生命周期相互覆盖。';
comment on column t_edu.asset_location.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.asset_location.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.asset_location.location_no is '资产位置编号';
comment on column t_edu.asset_location.location_name is '资产位置名称';
comment on column t_edu.asset_location.location_type_code is '位置类型；字典 asset_location_type';
comment on column t_edu.asset_location.parent_id is '上级资产位置';
comment on column t_edu.asset_location.default_department_id is '默认管理部门；新登记资产未指定责任部门时使用';
comment on column t_edu.asset_location.default_custodian_user_id is '默认现场负责人；敏感：个人；新登记资产未指定保管人时使用；租户内用户';
comment on column t_edu.asset_location.is_active is '是否启用';
comment on column t_edu.asset_location.version_no is '乐观锁版本号';
comment on column t_edu.asset_location.remark is '备注';
comment on column t_edu.asset_location.created_at is '创建时间';
comment on column t_edu.asset_location.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.asset_location.updated_at is '修改时间';
comment on column t_edu.asset_location.updated_by is '修改人';
comment on column t_edu.asset_location.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.asset_location.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.asset_location.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.asset_location_item is '场所数量资产：一行为一种物品在一个资产位置的当前数量。桌、椅、床、柜等按位置和数量管理，不生成逐件资产卡；每次调整、调拨或移交写入资产变更事件。';
comment on column t_edu.asset_location_item.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.asset_location_item.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.asset_location_item.location_id is '资产位置';
comment on column t_edu.asset_location_item.item_id is '物料；定义资产名称、规格和基本单位';
comment on column t_edu.asset_location_item.asset_type_code is '资产类型；字典 asset_type';
comment on column t_edu.asset_location_item.quantity is '当前数量；按物料基本单位计量；不得小于零';
comment on column t_edu.asset_location_item.unit_code_snapshot is '单位快照；字典 md_unit；快照；保存建档时的物料基本单位';
comment on column t_edu.asset_location_item.department_id is '责任部门';
comment on column t_edu.asset_location_item.custodian_user_id is '保管人；敏感：个人；租户内用户';
comment on column t_edu.asset_location_item.status_code is '使用状态；字典 asset_status';
comment on column t_edu.asset_location_item.registration_status_code is '登记确认状态；字典 asset_registration_status；确认后原始登记信息不可修改';
comment on column t_edu.asset_location_item.registered_at is '登记确认时间';
comment on column t_edu.asset_location_item.registered_by is '登记确认人';
comment on column t_edu.asset_location_item.voided_at is '登记作废时间';
comment on column t_edu.asset_location_item.voided_by is '登记作废人';
comment on column t_edu.asset_location_item.void_reason is '登记作废原因';
comment on column t_edu.asset_location_item.version_no is '乐观锁版本号';
comment on column t_edu.asset_location_item.remark is '备注';
comment on column t_edu.asset_location_item.created_at is '创建时间';
comment on column t_edu.asset_location_item.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.asset_location_item.updated_at is '修改时间';
comment on column t_edu.asset_location_item.updated_by is '修改人';
comment on column t_edu.asset_location_item.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.asset_location_item.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.asset_location_item.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.asset_register is '单件设备台账：一行为一件需要独立编号和生命周期跟踪的资产。适用于设备、器材等单件资产；数量恒为一，可关联维修工单和报废处置。';
comment on column t_edu.asset_register.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.asset_register.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.asset_register.asset_no is '资产编号；组织内有效记录唯一';
comment on column t_edu.asset_register.item_id is '物料；定义资产名称、规格和基本单位';
comment on column t_edu.asset_register.asset_type_code is '资产类型；字典 asset_type';
comment on column t_edu.asset_register.serial_no is '生产序列号；出厂编号';
comment on column t_edu.asset_register.location_id is '当前资产位置';
comment on column t_edu.asset_register.department_id is '责任部门';
comment on column t_edu.asset_register.custodian_user_id is '保管人；敏感：个人；租户内用户';
comment on column t_edu.asset_register.status_code is '资产状态；字典 asset_status';
comment on column t_edu.asset_register.acquired_date is '购置日期';
comment on column t_edu.asset_register.original_amount is '购置原值；人民币元；一期仅记录，不计提折旧';
comment on column t_edu.asset_register.registration_status_code is '登记确认状态；字典 asset_registration_status；确认后原始登记信息不可修改';
comment on column t_edu.asset_register.registered_at is '登记确认时间';
comment on column t_edu.asset_register.registered_by is '登记确认人';
comment on column t_edu.asset_register.voided_at is '登记作废时间';
comment on column t_edu.asset_register.voided_by is '登记作废人';
comment on column t_edu.asset_register.void_reason is '登记作废原因';
comment on column t_edu.asset_register.version_no is '乐观锁版本号';
comment on column t_edu.asset_register.remark is '备注';
comment on column t_edu.asset_register.created_at is '创建时间';
comment on column t_edu.asset_register.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.asset_register.updated_at is '修改时间';
comment on column t_edu.asset_register.updated_by is '修改人';
comment on column t_edu.asset_register.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.asset_register.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.asset_register.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.asset_handover is '资产交接单：一行为一次固定资产责任关系交接。教师离职或人工发起的资产交接单；接任教师逐项接收，退回后勤的资产由后勤确认。';
comment on column t_edu.asset_handover.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.asset_handover.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.asset_handover.handover_no is '交接单号；组织内唯一';
comment on column t_edu.asset_handover.source_type_code is '来源类型；字典 asset_handover_source_type';
comment on column t_edu.asset_handover.source_id is '来源业务记录；受控多态引用，不声明外键';
comment on column t_edu.asset_handover.transferor_user_id is '交出人';
comment on column t_edu.asset_handover.transferor_name_snapshot is '交出人姓名快照；快照；敏感：个人';
comment on column t_edu.asset_handover.status_code is '交接状态；字典 asset_handover_status';
comment on column t_edu.asset_handover.submitted_at is '提交接收时间';
comment on column t_edu.asset_handover.submitted_by is '提交人';
comment on column t_edu.asset_handover.completed_at is '完成时间';
comment on column t_edu.asset_handover.completed_by is '完成人';
comment on column t_edu.asset_handover.voided_at is '作废时间';
comment on column t_edu.asset_handover.voided_by is '作废人';
comment on column t_edu.asset_handover.void_reason is '作废原因';
comment on column t_edu.asset_handover.version_no is '乐观锁版本号';
comment on column t_edu.asset_handover.remark is '交接备注';
comment on column t_edu.asset_handover.created_at is '创建时间';
comment on column t_edu.asset_handover.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.asset_handover.updated_at is '修改时间';
comment on column t_edu.asset_handover.updated_by is '修改人';
comment on column t_edu.asset_handover.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.asset_handover_line is '资产交接明细：一行为资产交接单中的一个资产接收项。单件资产与场所数量资产二选一；保存交接发生时的责任关系与资产信息快照。';
comment on column t_edu.asset_handover_line.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.asset_handover_line.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.asset_handover_line.handover_id is '资产交接单';
comment on column t_edu.asset_handover_line.asset_register_id is '单件设备；与场所数量资产二选一';
comment on column t_edu.asset_handover_line.location_item_id is '场所数量资产；与单件设备二选一';
comment on column t_edu.asset_handover_line.asset_no_snapshot is '资产编号快照；快照';
comment on column t_edu.asset_handover_line.asset_name_snapshot is '资产名称快照；快照';
comment on column t_edu.asset_handover_line.specification_snapshot is '规格快照；快照';
comment on column t_edu.asset_handover_line.quantity is '交接数量；正数；单件资产恒为一';
comment on column t_edu.asset_handover_line.unit_code_snapshot is '单位快照；字典 md_unit；快照';
comment on column t_edu.asset_handover_line.disposition_code is '处理方式；字典 asset_handover_disposition';
comment on column t_edu.asset_handover_line.from_location_id is '原资产位置';
comment on column t_edu.asset_handover_line.from_department_id is '原责任部门';
comment on column t_edu.asset_handover_line.from_custodian_user_id is '原保管人；敏感：个人';
comment on column t_edu.asset_handover_line.to_location_id is '目标资产位置';
comment on column t_edu.asset_handover_line.to_department_id is '目标责任部门';
comment on column t_edu.asset_handover_line.to_custodian_user_id is '目标保管人；敏感：个人；移交接任教师时必填；退回后勤时为空';
comment on column t_edu.asset_handover_line.status_code is '接收状态；字典 asset_handover_line_status';
comment on column t_edu.asset_handover_line.rejection_reason is '拒收原因';
comment on column t_edu.asset_handover_line.confirmed_at is '确认接收时间';
comment on column t_edu.asset_handover_line.confirmed_by is '确认接收人';
comment on column t_edu.asset_handover_line.sort_no is '显示顺序';
comment on column t_edu.asset_handover_line.created_at is '创建时间';
comment on column t_edu.asset_handover_line.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.asset_handover_line.updated_at is '修改时间';
comment on column t_edu.asset_handover_line.updated_by is '修改人';
comment on column t_edu.asset_handover_line.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.asset_change_event is '资产变更事件：一行为一次资产数量、地点、责任人或状态变化。只追加、不修改和删除；单件设备与场所数量资产二选一。来源业务记录使用受控多态引用。';
comment on column t_edu.asset_change_event.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.asset_change_event.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.asset_change_event.asset_register_id is '单件设备；与场所数量资产二选一';
comment on column t_edu.asset_change_event.location_item_id is '场所数量资产；与单件设备二选一';
comment on column t_edu.asset_change_event.event_type_code is '变更类型；字典 asset_change_event_type';
comment on column t_edu.asset_change_event.quantity_before is '变更前数量；单件设备为空';
comment on column t_edu.asset_change_event.quantity_after is '变更后数量；单件设备为空';
comment on column t_edu.asset_change_event.from_location_id is '变更前资产位置';
comment on column t_edu.asset_change_event.to_location_id is '变更后资产位置';
comment on column t_edu.asset_change_event.from_department_id is '变更前责任部门';
comment on column t_edu.asset_change_event.to_department_id is '变更后责任部门';
comment on column t_edu.asset_change_event.from_custodian_user_id is '变更前保管人；敏感：个人';
comment on column t_edu.asset_change_event.to_custodian_user_id is '变更后保管人；敏感：个人';
comment on column t_edu.asset_change_event.from_status_code is '变更前状态；字典 asset_status';
comment on column t_edu.asset_change_event.to_status_code is '变更后状态；字典 asset_status';
comment on column t_edu.asset_change_event.source_type_code is '来源类型；字典 asset_change_source_type';
comment on column t_edu.asset_change_event.source_id is '来源业务记录；维修或报废等跨模块多态引用，不声明外键；由服务校验';
comment on column t_edu.asset_change_event.note is '变更原因';
comment on column t_edu.asset_change_event.operator_user_id is '操作人';
comment on column t_edu.asset_change_event.operator_name_snapshot is '操作人姓名快照；快照；敏感：个人';
comment on column t_edu.asset_change_event.created_at is '创建时间';
comment on column t_edu.asset_change_event.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.asset_change_event.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.asset_disposal is '设备报废处置：一行为一台设备的一次报废处置过程。支持维修工单转入和后勤直接登记；附件通过统一文件服务关联。';
comment on column t_edu.asset_disposal.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.asset_disposal.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.asset_disposal.disposal_no is '报废处置单号';
comment on column t_edu.asset_disposal.asset_id is '关联单件资产；直接登记非台账设备时为空';
comment on column t_edu.asset_disposal.source_repair_order_id is '来源维修工单；直接登记时为空；工单域不在本设计态字典范围，应用模型中声明外键 tkt_repair_order.id';
comment on column t_edu.asset_disposal.source_repair_order_no_snapshot is '来源维修工单号；快照';
comment on column t_edu.asset_disposal.applicant_name_snapshot is '登记人姓名；快照；敏感：个人';
comment on column t_edu.asset_disposal.device_name_snapshot is '设备名称；快照';
comment on column t_edu.asset_disposal.category_code is '设备类别；字典 asset_device_category';
comment on column t_edu.asset_disposal.asset_no_snapshot is '资产编号；快照';
comment on column t_edu.asset_disposal.brand_model_snapshot is '品牌型号；快照';
comment on column t_edu.asset_disposal.department_name_snapshot is '使用部门名称；快照';
comment on column t_edu.asset_disposal.location_snapshot is '设备存放地点；快照';
comment on column t_edu.asset_disposal.disposal_reason is '报废原因';
comment on column t_edu.asset_disposal.assessment_note is '技术判断说明';
comment on column t_edu.asset_disposal.remark is '备注';
comment on column t_edu.asset_disposal.status_code is '处置状态；字典 asset_disposal_status';
comment on column t_edu.asset_disposal.disposal_method_code is '处置方式；字典 asset_disposal_method';
comment on column t_edu.asset_disposal.disposal_date is '实际处置日期';
comment on column t_edu.asset_disposal.handler_name_snapshot is '处置人姓名；快照；敏感：个人';
comment on column t_edu.asset_disposal.disposal_note is '处置说明';
comment on column t_edu.asset_disposal.disposed_at is '完成处置时间';
comment on column t_edu.asset_disposal.disposed_by is '完成处置人';
comment on column t_edu.asset_disposal.voided_at is '作废时间';
comment on column t_edu.asset_disposal.voided_by is '作废人';
comment on column t_edu.asset_disposal.void_reason is '作废原因';
comment on column t_edu.asset_disposal.version is '乐观锁版本号';
comment on column t_edu.asset_disposal.created_at is '创建时间';
comment on column t_edu.asset_disposal.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.asset_disposal.updated_at is '修改时间';
comment on column t_edu.asset_disposal.updated_by is '修改人';
comment on column t_edu.asset_disposal.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.wf_definition is '流程定义：一行为一个审批流程。';
comment on column t_edu.wf_definition.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.wf_definition.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.wf_definition.definition_no is '流程编号';
comment on column t_edu.wf_definition.definition_name is '流程名称';
comment on column t_edu.wf_definition.business_type_code is '业务类型；字典 wf_business_type';
comment on column t_edu.wf_definition.description is '说明';
comment on column t_edu.wf_definition.current_version_id is '当前版本';
comment on column t_edu.wf_definition.is_active is '是否启用';
comment on column t_edu.wf_definition.created_at is '创建时间';
comment on column t_edu.wf_definition.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.wf_definition.updated_at is '修改时间';
comment on column t_edu.wf_definition.updated_by is '修改人';
comment on column t_edu.wf_definition.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.wf_definition.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.wf_definition.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.wf_definition_version is '流程版本：一行为流程的一个版本。';
comment on column t_edu.wf_definition_version.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.wf_definition_version.definition_id is '流程定义';
comment on column t_edu.wf_definition_version.version_no is '版本号';
comment on column t_edu.wf_definition_version.bpmn_process_no is 'BPMN 流程标识';
comment on column t_edu.wf_definition_version.bpmn_xml is 'BPMN 定义';
comment on column t_edu.wf_definition_version.spiff_spec_snapshot is '引擎规格快照；快照';
comment on column t_edu.wf_definition_version.status_code is '状态；字典 wf_definition_version_status';
comment on column t_edu.wf_definition_version.published_at is '发布时间';
comment on column t_edu.wf_definition_version.created_at is '创建时间';
comment on column t_edu.wf_definition_version.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.wf_definition_version.updated_at is '修改时间';
comment on column t_edu.wf_definition_version.updated_by is '修改人';
comment on column t_edu.wf_definition_version.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.wf_instance is '流程实例：一行为一次审批流程的运行。';
comment on column t_edu.wf_instance.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.wf_instance.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.wf_instance.definition_id is '流程定义';
comment on column t_edu.wf_instance.version_id is '流程版本';
comment on column t_edu.wf_instance.business_type_code is '业务类型；字典 wf_business_type';
comment on column t_edu.wf_instance.business_id is '业务单据；多态引用，类型见业务类型';
comment on column t_edu.wf_instance.status_code is '状态；字典 wf_instance_status';
comment on column t_edu.wf_instance.bpmn_activity_no is '当前节点';
comment on column t_edu.wf_instance.workflow_state_snapshot is '引擎状态；快照';
comment on column t_edu.wf_instance.started_by is '发起人';
comment on column t_edu.wf_instance.started_at is '发起时间';
comment on column t_edu.wf_instance.ended_at is '结束时间';
comment on column t_edu.wf_instance.created_at is '创建时间';
comment on column t_edu.wf_instance.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.wf_instance.updated_at is '修改时间';
comment on column t_edu.wf_instance.updated_by is '修改人';
comment on column t_edu.wf_instance.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.wf_task is '审批任务：一行为流程中的一个待办审批任务。';
comment on column t_edu.wf_task.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.wf_task.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.wf_task.instance_id is '流程实例';
comment on column t_edu.wf_task.task_key is '节点标识；BPMN 中的任务节点';
comment on column t_edu.wf_task.task_name is '任务名称';
comment on column t_edu.wf_task.spiff_task_no is '引擎任务标识';
comment on column t_edu.wf_task.assignee_type_code is '审批人类型；字典 wf_assignee_type';
comment on column t_edu.wf_task.assignee_value is '审批人配置';
comment on column t_edu.wf_task.approval_mode_code is '多人审批方式；字典 wf_approval_mode';
comment on column t_edu.wf_task.assignee_user_id is '处理人';
comment on column t_edu.wf_task.status_code is '状态；字典 wf_task_status';
comment on column t_edu.wf_task.arrived_at is '到达时间';
comment on column t_edu.wf_task.completed_at is '完成时间';
comment on column t_edu.wf_task.completed_by is '完成人';
comment on column t_edu.wf_task.outcome_code is '审批结果；字典 wf_task_outcome';
comment on column t_edu.wf_task.comment is '审批意见';
comment on column t_edu.wf_task.created_at is '创建时间';
comment on column t_edu.wf_task.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.wf_task.updated_at is '修改时间';
comment on column t_edu.wf_task.updated_by is '修改人';
comment on column t_edu.wf_task.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.wf_task_candidate is '审批候选人：一行为一个审批任务的一个候选处理人。';
comment on column t_edu.wf_task_candidate.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.wf_task_candidate.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.wf_task_candidate.task_id is '审批任务';
comment on column t_edu.wf_task_candidate.user_id is '候选人';
comment on column t_edu.wf_task_candidate.created_at is '创建时间';
comment on column t_edu.wf_task_candidate.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.wf_task_candidate.updated_at is '修改时间';
comment on column t_edu.wf_task_candidate.updated_by is '修改人';
comment on column t_edu.wf_task_candidate.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.wf_task_action is '审批记录：一行为一次审批动作。';
comment on column t_edu.wf_task_action.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.wf_task_action.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.wf_task_action.instance_id is '流程实例';
comment on column t_edu.wf_task_action.task_id is '审批任务';
comment on column t_edu.wf_task_action.action_code is '动作；字典 wf_action';
comment on column t_edu.wf_task_action.actor_user_id is '操作人';
comment on column t_edu.wf_task_action.comment is '意见';
comment on column t_edu.wf_task_action.payload is '附加信息';
comment on column t_edu.wf_task_action.created_at is '创建时间';
comment on column t_edu.wf_task_action.created_by is '创建人；系统任务创建时为空';
comment on table t_edu.wf_cc_record is '抄送记录：一行为一次抄送给一个人。';
comment on column t_edu.wf_cc_record.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.wf_cc_record.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.wf_cc_record.instance_id is '流程实例';
comment on column t_edu.wf_cc_record.task_id is '审批任务';
comment on column t_edu.wf_cc_record.task_key is '节点标识';
comment on column t_edu.wf_cc_record.business_type_code is '业务类型；字典 wf_business_type';
comment on column t_edu.wf_cc_record.business_id is '业务单据；多态引用';
comment on column t_edu.wf_cc_record.cc_type_code is '抄送对象类型；字典 wf_cc_type';
comment on column t_edu.wf_cc_record.recipient_user_id is '接收人';
comment on column t_edu.wf_cc_record.status_code is '阅读状态；字典 wf_read_status';
comment on column t_edu.wf_cc_record.read_at is '阅读时间';
comment on column t_edu.wf_cc_record.payload is '附加信息';
comment on column t_edu.wf_cc_record.created_at is '创建时间';
comment on column t_edu.wf_cc_record.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.wf_cc_record.updated_at is '修改时间';
comment on column t_edu.wf_cc_record.updated_by is '修改人';
comment on column t_edu.wf_cc_record.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_notice is '公告：一行为一条通知公告。';
comment on column t_edu.ntf_notice.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_notice.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.ntf_notice.title is '标题';
comment on column t_edu.ntf_notice.summary is '内容';
comment on column t_edu.ntf_notice.notice_type_code is '公告类型；字典 ntf_notice_type';
comment on column t_edu.ntf_notice.is_shown_on_home is '是否在首页显示';
comment on column t_edu.ntf_notice.status_code is '状态；字典 ntf_notice_status';
comment on column t_edu.ntf_notice.published_by is '发布人';
comment on column t_edu.ntf_notice.publisher_name_snapshot is '发布人姓名；快照';
comment on column t_edu.ntf_notice.published_at is '发布时间';
comment on column t_edu.ntf_notice.created_at is '创建时间';
comment on column t_edu.ntf_notice.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ntf_notice.updated_at is '修改时间';
comment on column t_edu.ntf_notice.updated_by is '修改人';
comment on column t_edu.ntf_notice.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.ntf_notice.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.ntf_notice.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_notice_target is '公告接收范围：一行为一条公告的一个接收对象。';
comment on column t_edu.ntf_notice_target.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_notice_target.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.ntf_notice_target.notice_id is '公告';
comment on column t_edu.ntf_notice_target.target_type_code is '对象类型；字典 ntf_target_type';
comment on column t_edu.ntf_notice_target.role_id is '角色';
comment on column t_edu.ntf_notice_target.user_id is '用户';
comment on column t_edu.ntf_notice_target.created_at is '创建时间';
comment on column t_edu.ntf_notice_target.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ntf_notice_target.updated_at is '修改时间';
comment on column t_edu.ntf_notice_target.updated_by is '修改人';
comment on column t_edu.ntf_notice_target.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_notice_read is '公告阅读记录：一行为一个用户阅读一条公告。';
comment on column t_edu.ntf_notice_read.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_notice_read.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.ntf_notice_read.notice_id is '公告';
comment on column t_edu.ntf_notice_read.user_id is '用户';
comment on column t_edu.ntf_notice_read.read_at is '阅读时间';
comment on column t_edu.ntf_notice_read.created_at is '创建时间';
comment on column t_edu.ntf_notice_read.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ntf_notice_read.updated_at is '修改时间';
comment on column t_edu.ntf_notice_read.updated_by is '修改人';
comment on column t_edu.ntf_notice_read.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_scene is '通知场景：一行为一个由业务代码触发的通知场景。`scene_key` 由代码定义，如 leave_approved。';
comment on column t_edu.ntf_scene.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_scene.scene_key is '场景标识';
comment on column t_edu.ntf_scene.scene_name is '场景名称';
comment on column t_edu.ntf_scene.module_code is '所属模块；字典 sys_module';
comment on column t_edu.ntf_scene.description is '说明';
comment on column t_edu.ntf_scene.severity_code is '重要程度；字典 ntf_severity';
comment on column t_edu.ntf_scene.fallback_policy_code is '渠道降级策略；字典 ntf_fallback_policy';
comment on column t_edu.ntf_scene.is_active is '是否启用';
comment on column t_edu.ntf_scene.created_at is '创建时间';
comment on column t_edu.ntf_scene.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ntf_scene.updated_at is '修改时间';
comment on column t_edu.ntf_scene.updated_by is '修改人';
comment on column t_edu.ntf_scene.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.ntf_scene.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.ntf_scene.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_scene_channel is '场景渠道：一行为一个通知场景启用的一个渠道。';
comment on column t_edu.ntf_scene_channel.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_scene_channel.scene_id is '通知场景';
comment on column t_edu.ntf_scene_channel.channel_code is '渠道；字典 ntf_channel';
comment on column t_edu.ntf_scene_channel.is_active is '是否启用';
comment on column t_edu.ntf_scene_channel.created_at is '创建时间';
comment on column t_edu.ntf_scene_channel.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ntf_scene_channel.updated_at is '修改时间';
comment on column t_edu.ntf_scene_channel.updated_by is '修改人';
comment on column t_edu.ntf_scene_channel.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_template is '通知模板：一行为一个场景在一个渠道上的模板。';
comment on column t_edu.ntf_template.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_template.scene_id is '通知场景';
comment on column t_edu.ntf_template.channel_code is '渠道；字典 ntf_channel';
comment on column t_edu.ntf_template.title_template is '标题模板';
comment on column t_edu.ntf_template.content_template is '内容模板';
comment on column t_edu.ntf_template.wechat_template_no is '微信模板标识';
comment on column t_edu.ntf_template.data_mapping_config is '字段映射配置';
comment on column t_edu.ntf_template.is_active is '是否启用';
comment on column t_edu.ntf_template.created_at is '创建时间';
comment on column t_edu.ntf_template.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ntf_template.updated_at is '修改时间';
comment on column t_edu.ntf_template.updated_by is '修改人';
comment on column t_edu.ntf_template.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.ntf_template.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.ntf_template.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_route is '通知路由：一行为一个场景的一条接收人规则。';
comment on column t_edu.ntf_route.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_route.scene_id is '通知场景';
comment on column t_edu.ntf_route.target_type_code is '接收对象类型；字典 ntf_target_type';
comment on column t_edu.ntf_route.role_id is '角色';
comment on column t_edu.ntf_route.user_id is '用户';
comment on column t_edu.ntf_route.permission_id is '权限';
comment on column t_edu.ntf_route.actor_key is '业务相关人标识；如 applicant、homeroom_teacher';
comment on column t_edu.ntf_route.org_scope_code is '组织范围；字典 ntf_route_org_scope';
comment on column t_edu.ntf_route.is_active is '是否启用';
comment on column t_edu.ntf_route.created_at is '创建时间';
comment on column t_edu.ntf_route.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ntf_route.updated_at is '修改时间';
comment on column t_edu.ntf_route.updated_by is '修改人';
comment on column t_edu.ntf_route.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.ntf_route.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.ntf_route.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_notification is '站内通知：一行为一次业务事件产生的一条通知。';
comment on column t_edu.ntf_notification.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_notification.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.ntf_notification.scene_id is '通知场景';
comment on column t_edu.ntf_notification.scene_name_snapshot is '场景名称；快照';
comment on column t_edu.ntf_notification.title is '标题';
comment on column t_edu.ntf_notification.content is '内容';
comment on column t_edu.ntf_notification.severity_code is '重要程度；字典 ntf_severity';
comment on column t_edu.ntf_notification.status_code is '状态；字典 ntf_notification_status';
comment on column t_edu.ntf_notification.source_module_code is '来源模块；字典 sys_module';
comment on column t_edu.ntf_notification.business_type_code is '业务类型；字典 wf_business_type';
comment on column t_edu.ntf_notification.business_id is '业务单据；多态引用';
comment on column t_edu.ntf_notification.event_key is '事件幂等键';
comment on column t_edu.ntf_notification.redirect_url is '跳转地址';
comment on column t_edu.ntf_notification.payload is '附加信息';
comment on column t_edu.ntf_notification.occurred_at is '发生时间';
comment on column t_edu.ntf_notification.created_at is '创建时间';
comment on column t_edu.ntf_notification.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ntf_notification.updated_at is '修改时间';
comment on column t_edu.ntf_notification.updated_by is '修改人';
comment on column t_edu.ntf_notification.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_recipient is '通知接收人：一行为一条通知的一个接收人。';
comment on column t_edu.ntf_recipient.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_recipient.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.ntf_recipient.notification_id is '通知';
comment on column t_edu.ntf_recipient.user_id is '接收人';
comment on column t_edu.ntf_recipient.status_code is '阅读状态；字典 ntf_recipient_status';
comment on column t_edu.ntf_recipient.read_at is '阅读时间';
comment on column t_edu.ntf_recipient.created_at is '创建时间';
comment on column t_edu.ntf_recipient.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ntf_recipient.updated_at is '修改时间';
comment on column t_edu.ntf_recipient.updated_by is '修改人';
comment on column t_edu.ntf_recipient.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_preference is '通知偏好：一行为一个用户对一个场景一个渠道的偏好。';
comment on column t_edu.ntf_preference.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_preference.user_id is '用户';
comment on column t_edu.ntf_preference.scene_id is '通知场景';
comment on column t_edu.ntf_preference.channel_code is '渠道；字典 ntf_channel';
comment on column t_edu.ntf_preference.is_enabled_by_user is '是否接收';
comment on column t_edu.ntf_preference.created_at is '创建时间';
comment on column t_edu.ntf_preference.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ntf_preference.updated_at is '修改时间';
comment on column t_edu.ntf_preference.updated_by is '修改人';
comment on column t_edu.ntf_preference.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_channel_binding is '通知渠道绑定：一行为一个用户在一个外部渠道的绑定。';
comment on column t_edu.ntf_channel_binding.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_channel_binding.user_id is '用户';
comment on column t_edu.ntf_channel_binding.channel_code is '渠道；字典 ntf_channel';
comment on column t_edu.ntf_channel_binding.provider_code is '服务商；字典 ntf_provider';
comment on column t_edu.ntf_channel_binding.appid is '应用 ID';
comment on column t_edu.ntf_channel_binding.external_user_no is '外部用户标识；敏感：个人；如 openid';
comment on column t_edu.ntf_channel_binding.unionid is 'unionid；敏感：个人';
comment on column t_edu.ntf_channel_binding.bound_at is '绑定时间';
comment on column t_edu.ntf_channel_binding.is_active is '是否有效';
comment on column t_edu.ntf_channel_binding.created_at is '创建时间';
comment on column t_edu.ntf_channel_binding.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ntf_channel_binding.updated_at is '修改时间';
comment on column t_edu.ntf_channel_binding.updated_by is '修改人';
comment on column t_edu.ntf_channel_binding.deleted_at is '删除时间；软删除；有效数据为空';
comment on column t_edu.ntf_channel_binding.deleted_by is '删除人；与删除时间同时出现';
comment on column t_edu.ntf_channel_binding.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ntf_delivery_log is '通知投递日志：一行为一次渠道投递尝试。';
comment on column t_edu.ntf_delivery_log.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_delivery_log.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.ntf_delivery_log.recipient_id is '通知接收人';
comment on column t_edu.ntf_delivery_log.channel_code is '渠道；字典 ntf_channel';
comment on column t_edu.ntf_delivery_log.provider_code is '服务商；字典 ntf_provider';
comment on column t_edu.ntf_delivery_log.target_address is '投递地址；敏感：个人；openid 或手机号';
comment on column t_edu.ntf_delivery_log.status_code is '投递状态；字典 ntf_delivery_status';
comment on column t_edu.ntf_delivery_log.request_payload is '请求报文';
comment on column t_edu.ntf_delivery_log.response_payload is '响应报文';
comment on column t_edu.ntf_delivery_log.error_message is '错误信息';
comment on column t_edu.ntf_delivery_log.created_at is '创建时间';
comment on column t_edu.ntf_delivery_log.created_by is '创建人；系统任务创建时为空';
comment on table t_edu.ntf_event_log is '通知事件日志：一行为一次业务事件的处理记录。';
comment on column t_edu.ntf_event_log.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ntf_event_log.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.ntf_event_log.scene_id is '通知场景';
comment on column t_edu.ntf_event_log.business_type_code is '业务类型；字典 wf_business_type';
comment on column t_edu.ntf_event_log.business_id is '业务单据；多态引用';
comment on column t_edu.ntf_event_log.status_code is '处理结果；字典 ntf_event_status';
comment on column t_edu.ntf_event_log.message is '说明';
comment on column t_edu.ntf_event_log.payload is '事件内容';
comment on column t_edu.ntf_event_log.created_at is '创建时间';
comment on column t_edu.ntf_event_log.created_by is '创建人；系统任务创建时为空';
comment on table t_edu.audit_operation_log is '操作日志：一行为一次写操作（含智能体代为操作）。只追加，不可修改、删除。';
comment on column t_edu.audit_operation_log.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.audit_operation_log.org_id is '所属组织；学校或校区；数据范围按它过滤';
comment on column t_edu.audit_operation_log.module_code is '模块；字典 sys_module';
comment on column t_edu.audit_operation_log.action_code is '操作类型；字典 audit_action';
comment on column t_edu.audit_operation_log.target_type_code is '操作对象类型；字典 audit_target_type';
comment on column t_edu.audit_operation_log.target_id is '操作对象；多态引用';
comment on column t_edu.audit_operation_log.actor_user_id is '操作人';
comment on column t_edu.audit_operation_log.is_agent_action is '是否智能体代为操作';
comment on column t_edu.audit_operation_log.content is '操作摘要';
comment on column t_edu.audit_operation_log.ip_address is 'IP 地址；敏感：个人';
comment on column t_edu.audit_operation_log.created_at is '创建时间';
comment on column t_edu.audit_operation_log.created_by is '创建人；系统任务创建时为空';
comment on table t_edu.int_outbox_event is '事件出站：一行为一个待发送或已发送的领域事件。事务内写入，再由后台投递；通知、待办、智能体触发都从这里获取事件。';
comment on column t_edu.int_outbox_event.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.int_outbox_event.producer_module_code is '生产模块；字典 sys_module';
comment on column t_edu.int_outbox_event.event_type_code is '事件类型；字典 int_event_type';
comment on column t_edu.int_outbox_event.exchange is '交换机';
comment on column t_edu.int_outbox_event.routing_key is '路由键';
comment on column t_edu.int_outbox_event.payload is '事件内容';
comment on column t_edu.int_outbox_event.header_meta is '报文头';
comment on column t_edu.int_outbox_event.status_code is '状态；字典 int_outbox_status';
comment on column t_edu.int_outbox_event.retry_count is '已重试次数';
comment on column t_edu.int_outbox_event.max_retries is '最多重试次数';
comment on column t_edu.int_outbox_event.next_attempt_at is '下次尝试时间';
comment on column t_edu.int_outbox_event.last_error is '最近错误';
comment on column t_edu.int_outbox_event.published_at is '发送时间';
comment on column t_edu.int_outbox_event.created_at is '创建时间';
comment on column t_edu.int_outbox_event.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.int_outbox_event.updated_at is '修改时间';
comment on column t_edu.int_outbox_event.updated_by is '修改人';
comment on column t_edu.int_outbox_event.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ai_resource_bundle is 'AI 资源索引版本：一行为当前租户一个命名空间的一次元数据索引发布。只保存已审核元数据的向量模型身份和版本；不包含业务记录、聊天或模型密钥。';
comment on column t_edu.ai_resource_bundle.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ai_resource_bundle.namespace is '目录命名空间；服务端定义的资源目录命名空间';
comment on column t_edu.ai_resource_bundle.revision is '版本摘要；目录与向量模型身份的 SHA256 版本摘要';
comment on column t_edu.ai_resource_bundle.model is '向量模型身份；包含接口、模型、维度和文本版本，不含密钥';
comment on column t_edu.ai_resource_bundle.dimensions is '向量维度；正整数；所属定义向量的实际维度';
comment on column t_edu.ai_resource_bundle.created_at is '创建时间';
comment on column t_edu.ai_resource_bundle.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ai_resource_bundle.updated_at is '修改时间';
comment on column t_edu.ai_resource_bundle.updated_by is '修改人';
comment on column t_edu.ai_resource_bundle.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ai_resource_document is 'AI 资源索引定义：一行为一个索引版本内的一份已审核表、接口或指标定义的向量。只保存审核元数据的稠密向量和内容摘要，不包含业务记录。';
comment on column t_edu.ai_resource_document.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ai_resource_document.bundle_id is '所属索引版本；引用 ai_resource_bundle.id；命名空间与版本摘要从所属版本取得';
comment on column t_edu.ai_resource_document.document_key is '稳定定义标识；由服务端生成，如 resource:edu_teacher；不是业务实体主键';
comment on column t_edu.ai_resource_document.content_hash is '定义内容摘要；审核定义的 SHA256 摘要；检索时核对当前授权定义';
comment on column t_edu.ai_resource_document.embedding is '元数据向量；pgvector 稠密向量；维度由所属索引版本记录，不包含业务行';
comment on column t_edu.ai_resource_document.created_at is '创建时间';
comment on column t_edu.ai_resource_document.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ai_resource_document.updated_at is '修改时间';
comment on column t_edu.ai_resource_document.updated_by is '修改人';
comment on column t_edu.ai_resource_document.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';
comment on table t_edu.ai_resource_active is 'AI 资源活动索引：一行为当前租户一个目录命名空间的活动索引版本指针。发布事务内原子切换；构建失败保留旧版本。';
comment on column t_edu.ai_resource_active.id is '主键；UUIDv7：应用生成，数据库默认值 uuidv7()（PostgreSQL 18 内置）兜底';
comment on column t_edu.ai_resource_active.namespace is '目录命名空间；服务端定义的资源目录命名空间；租户内唯一';
comment on column t_edu.ai_resource_active.bundle_id is '活动索引版本；引用 ai_resource_bundle.id；发布事务内原子切换';
comment on column t_edu.ai_resource_active.created_at is '创建时间';
comment on column t_edu.ai_resource_active.created_by is '创建人；系统任务创建时为空';
comment on column t_edu.ai_resource_active.updated_at is '修改时间';
comment on column t_edu.ai_resource_active.updated_by is '修改人';
comment on column t_edu.ai_resource_active.flex_form is '扩展字段；租户自定义字段，结构见动态表单定义；默认 {}';

-- 字典名称视图：字典编码 + 取值编码 → 取值名称
create view t_edu.v_dict_label as
select d.dict_code, i.item_code, i.item_name
from t_edu.sys_dict d
join t_edu.sys_dict_item i on i.dict_id = d.id
where d.deleted_at is null and i.deleted_at is null and i.is_active;
comment on view t_edu.v_dict_label is '字典名称：字典编码与取值编码对应的取值名称（本租户）';
