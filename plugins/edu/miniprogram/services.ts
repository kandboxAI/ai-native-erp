import type {
  PluginSecondTab,
  RoleServiceItem,
  RoleServiceOptions,
} from "@/config/pluginServices";
/** 课程消息在 EDU 内解释，保留通知所对应的日期。 */
export function notificationTarget(item: { redirect_url?: string }): string | undefined {
  const [path, query = ""] = (item.redirect_url || "").split("?");
  if (path === "/finance/my-payslips") {
    const id = query.split("&").find(p => p.startsWith("batch_id="))?.slice(9);
    return "/pages/payslip/index" + (id && /^[a-f0-9-]{36}$/.test(id) ? `?batch_id=${id}` : "");
  }
  const target = path === "/students/fee-collections" ? "/pages/fee-collection/index"
    : path === "/education/training-room/lesson-resources" ? "/pages/lesson-resources/index"
    : ["/education/timetable", "/education/timetable-query"].includes(path || "") ? "/pages/timetable/index" : undefined;
  if (!target) return undefined;
  const rawDay = query.split("&").find(part => part.startsWith("day="))?.slice(4);
  return rawDay && /^\d{4}-\d{2}-\d{2}$/.test(rawDay) ? `${target}?day=${rawDay}` : target;
}
export function notificationActionLabel(sceneKey: string | undefined, target: string): string | undefined {
  if (sceneKey === "education.insurance.purchase_notice" &&
      target.startsWith("/pages/insurance-purchase-notice/index?notice_id=")) {
    return "不购买登记";
  }
}

const entries = [
  {title: "我的工资条", desc: "按月查看本人已发布的工资明细", icon: "/static/edu/service-icons/fee.png", tone: "blue", url: "/pages/payslip/index", permission: "education:payroll:mine"},
  {title: "费用报销", desc: "申请报销、查看审批进度及登记付款", icon: "/static/edu/service-icons/fee.png", tone: "blue", url: "/pages/reimbursement/index", permission: "finance_reimbursement:list"},
  { title: "食堂点盘", desc: "餐后填报盘子总数，统计每日就餐人次", icon: "/static/edu/service-icons/food.png", tone: "blue", url: "/pages/canteen-plate-count/index", permission: "canteen_plate_count:list" },
  { title: "班级收款登记", desc: "班主任预录交款，财务核对入账", icon: "/static/edu/service-icons/fee.png", tone: "blue", url: "/pages/fee-collection/index", permission: "education:collection:view" },
  {
    "title": "课程资源保障",
    "desc": "确认课前资源，跟进故障维修",
    "icon": "/static/edu/service-icons/repair.png",
    "tone": "blue",
    "url": "/pages/lesson-resources/index",
    "permission": "education:lab:confirm"
  },
  {
    "title": "督察记录",
    "desc": "登记班级督察，查看考核记录",
    "icon": "/static/edu/service-icons/survey.png",
    "tone": "blue",
    "url": "/pages/eval-ledger/index",
    "permission": "homeroom_ledger:list"
  },
  {
    "title": "家校通知与回执",
    "desc": "查看通知回执，跟进家校联系",
    "icon": "/static/service-icons/mail.png",
    "tone": "blue",
    "url": "/pages/family-receipts/index",
    "permission": "notification_center:list"
  },
  {
    "title": "学业预警与帮扶",
    "desc": "核实学业预警，记录帮扶进展",
    "icon": "/static/edu/service-icons/support.png",
    "tone": "blue",
    "url": "/pages/student-warning/index",
    "permission": "student_warning:list"
  },
  {
    "title": "班级缴费情况",
    "desc": "查看所管班级的学生缴费状态",
    "icon": "/static/edu/service-icons/fee.png",
    "tone": "blue",
    "url": "/pages/fee-status/index",
    "permission": "education:fee:class-status"
  },
  {
    "title": "招生申请",
    "desc": "登记招生申请，跟进学生意向",
    "icon": "/static/edu/service-icons/admission.png",
    "tone": "purple",
    "url": "/pages/admissions-info/index",
    "permission": "admission_application:list"
  },
  {
    "title": "招生名额",
    "desc": "查看各专业招生计划与名额",
    "icon": "/static/edu/service-icons/brochure.png",
    "tone": "purple",
    "url": "/pages/admission-brochures/index",
    "permission": "admission_campaign:list"
  },
  {
    "title": "招生工作留痕",
    "desc": "记录招生联系与跟进情况",
    "icon": "/static/edu/service-icons/log.png",
    "tone": "purple",
    "url": "/pages/work-trace/index",
    "permission": "admission_work_log:list"
  },
  {
    "title": "学生考勤",
    "desc": "查看学生出勤、缺勤与核验记录",
    "icon": "/static/edu/service-icons/attendance.png",
    "tone": "blue",
    "url": "/pages/attendance/index",
    "permission": "attendance:list"
  },
  {
    "title": "课堂点名",
    "desc": "按班级点名，登记课堂出勤情况",
    "icon": "/static/edu/service-icons/rollcall.png",
    "tone": "blue",
    "url": "/pages/rollcall/index",
    "permission": "attendance:create"
  },
  {
    "title": "课表",
    "desc": "查看课程时间、任课教师与地点",
    "icon": "/static/edu/service-icons/timetable.png",
    "tone": "blue",
    "url": "/pages/timetable/index",
    "permission": "education:schedule:view"
  },
  {
    title: "课表查询", desc: "按班级、教师或教室查询正式课表",
    icon: "/static/edu/service-icons/timetable.png", tone: "blue",
    url: "/pages/timetable-query/index", permission: "education:schedule:view"
  },
  {
    "title": "教师请假",
    "desc": "发起请假或办理教务审批",
    "icon": "/static/edu/service-icons/leave.png",
    "tone": "blue",
    "url": "/pages/teacher-leave/index",
    "permission": "education:teacher-leave:view"
  },
  {
    "title": "调代课",
    "desc": "提交调课、代课申请并跟进进度",
    "icon": "/static/edu/service-icons/schedule-change.png",
    "tone": "blue",
    "url": "/pages/schedule-change/index",
    "permission": "education:schedule-change:view"
  },
  {
    "title": "考试成绩",
    "desc": "查看各科考试成绩与成绩单",
    "icon": "/static/edu/service-icons/grades.png",
    "tone": "blue",
    "url": "/pages/grades/index",
    "permission": "education:grade:mobile"
  },
  {
    "title": "课堂课件",
    "desc": "查阅课程课件与教学资料",
    "icon": "/static/edu/service-icons/courseware.png",
    "tone": "blue",
    "url": "/pages/courseware/index",
    "permission": "courseware:list"
  },
  {
    "title": "学生请假",
    "desc": "办理学生请假，跟进审批进度",
    "icon": "/static/edu/service-icons/leave.png",
    "tone": "blue",
    "url": "/pages/apply/index",
    "permission": "student_leave:list"
  },
  {
    "title": "满意度调查",
    "desc": "评价教师教学，提交意见建议",
    "icon": "/static/edu/service-icons/survey.png",
    "tone": "blue",
    "url": "/pages/satisfaction/index",
    "permission": "education:satisfaction:respond"
  },
  {
    "title": "公共区卫生",
    "desc": "登记责任区卫生检查与现场照片",
    "icon": "/static/edu/service-icons/cleaning.png",
    "tone": "blue",
    "url": "/pages/hygiene/index",
    "permission": "hygiene:list"
  },
  {
    "title": "周末留宿",
    "desc": "登记周末留宿，查看留校安排",
    "icon": "/static/edu/service-icons/dorm.png",
    "tone": "blue",
    "url": "/pages/stay/index",
    "permission": "student:list"
  },
  {
    "title": "手机收发",
    "desc": "登记手机上交、发还与签收",
    "icon": "/static/edu/service-icons/phone.png",
    "tone": "blue",
    "url": "/pages/phone/index",
    "permission": "phone:list"
  },
  {
    "title": "手机上交",
    "desc": "扫码上交手机，查看收发记录",
    "icon": "/static/edu/service-icons/phone-submit.png",
    "tone": "blue",
    "url": "/pages/phone-submit/index",
    "permission": "phone:submit"
  },
  {
    "title": "假期作业",
    "desc": "布置假期作业，跟踪学生提交",
    "icon": "/static/edu/service-icons/homework.png",
    "tone": "blue",
    "url": "/pages/holiday-homework/index",
    "permission": "holiday_homework:list"
  },
  {
    "title": "假期作业提交",
    "desc": "查看假期任务，上传作业并打卡",
    "icon": "/static/edu/service-icons/upload.png",
    "tone": "blue",
    "url": "/pages/holiday-checkin/index",
    "permission": "holiday_homework:submit"
  },
  {
    "title": "学生作品",
    "desc": "上传学习作品，展示实践成果",
    "icon": "/static/edu/service-icons/artwork.png",
    "tone": "blue",
    "url": "/pages/student-works/index",
    "permission": "student:list"
  },
  {
    "title": "班务日志",
    "desc": "记录班级日常事项与学生访谈",
    "icon": "/static/edu/service-icons/log.png",
    "tone": "blue",
    "url": "/pages/class-log/index",
    "permission": "class_log:list"
  },
  {
    "title": "家校动态",
    "desc": "查看孩子在校动态与家校沟通记录",
    "icon": "/static/edu/service-icons/family.png",
    "tone": "blue",
    "url": "/pages/parent-feed/index",
    "permission": "class_log:parent"
  },
  {
    "title": "学生画像",
    "desc": "查看在校数据、成长建议和历史画像",
    "icon": "/static/edu/service-icons/artwork.png",
    "tone": "blue",
    "url": "/pages/student-portrait/index",
    "permission": "student_portrait:mobile"
  },
  {
    "title": "团员申请",
    "desc": "查看入团申请书和入团志愿书草稿",
    "icon": "/static/edu/service-icons/artwork.png",
    "tone": "blue",
    "url": "/pages/league-application/index",
    "permission": "student_league:mobile"
  },
  {
    "title": "安全事件",
    "desc": "上报校园安全事件，跟进处理进度",
    "icon": "/static/edu/service-icons/safety.png",
    "tone": "blue",
    "url": "/pages/safety-incident/index",
    "permission": "safety_incident:list"
  },
  {
    "title": "隐患上报",
    "desc": "登记校园隐患，跟进整改与验收",
    "icon": "/static/edu/service-icons/safety.png",
    "tone": "blue",
    "url": "/pages/safety-incident/index?hazard=1",
    "permission": "student_hazard:list"
  },
  {
    "title": "巡查打卡",
    "desc": "使用学生科巡查地点进行现场打卡",
    "icon": "/static/edu/service-icons/patrol.png",
    "tone": "blue",
    "url": "/pages/patrol/index?student=1",
    "permission": "student_patrol_record:create"
  },
  {
    "title": "一天八到",
    "desc": "记录每日到岗履职与检查情况",
    "icon": "/static/edu/service-icons/duty.png",
    "tone": "blue",
    "url": "/pages/duty-eight/index",
    "permission": "duty_eight:list"
  },
  {
    "title": "匿名上报",
    "desc": "匿名反映校园问题，查看上报记录",
    "icon": "/static/edu/service-icons/anonymous.png",
    "tone": "blue",
    "url": "/pages/anonymous-report/index",
    "permission": "anonymous_report:submit"
  },
  {
    "title": "宿舍检查",
    "desc": "记录查寝结果，登记异常情况",
    "icon": "/static/edu/service-icons/dorm-check.png",
    "tone": "blue",
    "url": "/pages/dorm-check/index",
    "permission": "dormitory:check:manage"
  },
  {
    "title": "菜品调研",
    "desc": "评价食堂菜品，反馈口味建议",
    "icon": "/static/edu/service-icons/food.png",
    "tone": "blue",
    "url": "/pages/taste-survey/index",
    "permission": "canteen:survey:respond"
  },
  {
    "title": "现场巡查",
    "desc": "记录现场巡查，上传问题与照片",
    "icon": "/static/edu/service-icons/patrol.png",
    "tone": "blue",
    "url": "/pages/patrol/index",
    "permission": "patrol_record:create"
  },
  {
    "title": "我的报修",
    "desc": "提交本人报修，跟进进度并验收结果",
    "icon": "/static/edu/service-icons/repair.png",
    "tone": "blue",
    "url": "/pages/repair/index",
    "permission": "repair_order:create"
  },
  {
    "title": "报修处理",
    "desc": "接单处理设备故障，记录维修结果",
    "icon": "/static/edu/service-icons/repair.png",
    "tone": "green",
    "url": "/pages/repair-handle/index",
    "permission": "repair_order:handle"
  }
];
export function getRoleServiceItems(options: RoleServiceOptions): RoleServiceItem[] {
 const permissions = options.permissions ?? [];
 return entries.filter(item => permissions.includes(item.permission)).map(({ permission, ...item }) => ({ ...item, tone: item.tone as RoleServiceItem["tone"] }));
}

/** 入口用途独立于候选权限，授权菜单仍由服务端决定。 */
export function getServiceDescription(path: string): string | undefined {
  const extraDescriptions: Record<string, string> = {
    "/pages/homework/index": "发布与提交课程作业，查看完成情况",
    "/pages/leadership-meal/index": "登记陪餐情况，查看餐次与现场记录",
  };
  return entries.find(item => item.url === path)?.desc || extraDescriptions[path];
}

export function getSecondTab(
  options: RoleServiceOptions,
): PluginSecondTab | undefined {
  const services = getRoleServiceItems(options);
  if (!services.length) return undefined;

  const admissions = services.some((item) =>
    [
      "/pages/admissions-info/index",
      "/pages/admission-brochures/index",
      "/pages/work-trace/index",
    ].includes(item.url || ""),
  );
  const attendance = services.some(
    (item) => item.url === "/pages/attendance/index",
  );

  // 同时拥有多个教育业务域权限时使用聚合工作台，避免按角色名旁路权限。
  if (admissions && attendance)
    return {
      label: "工作台",
      path: "/pages/department-workspace/index",
      kind: "workspace",
    };
  if (admissions)
    return {
      label: "招生",
      path: "/pages/admissions-info/index",
      kind: "material",
    };
  if (attendance)
    return {
      label: "考勤",
      path: "/pages/attendance/index",
      kind: "attendance",
    };
  return {
    label: "工作台",
    path: "/pages/department-workspace/index",
    kind: "workspace",
  };
}

/** 展示映射不授予权限，由服务端菜单决定入口是否可见。 */
export function getServiceIcon(path: string): string | undefined {
  const extraIcons: Record<string, string> = {
    "/pages/homework/index": "homework",
    "/pages/leadership-meal/index": "food",
    "/pages/eval-ledger/index": "survey",
    "/pages/league/index": "family",
  };
  const icon = extraIcons[path];
  return icon ? `/static/edu/service-icons/${icon}.png` : entries.find(item => item.url === path)?.icon;
}
