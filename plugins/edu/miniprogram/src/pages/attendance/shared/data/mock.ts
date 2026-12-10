import type {
  AttendanceRecord,
  CampusRequest,
  MessageItem,
  NoticeItem,
  RoleKey,
  RoleProfile,
  Student,
} from "@plugins/edu/miniprogram/src/pages/attendance/shared/types";
import { addDays, dateKey } from "@plugins/edu/miniprogram/src/pages/attendance/shared/utils/date";

export const SCHOOL_NAME = "示例职业学校";
export const CAMPUS_LOCATION = "示例校区 · 教学楼A区";

export const roleProfiles: Record<RoleKey, RoleProfile> = {
  student: {
    role: "student",
    roleName: "学生",
    name: "演示人员42",
    subtitle: "2024级跨境电子商务1班 · EDU-STU-0001",
    avatarText: "陈",
    studentId: "EDU-STU-0001",
    className: "2024级跨境电子商务1班",
    classCode: "2024-CBEC-01",
  },
  parent: {
    role: "parent",
    roleName: "家长",
    name: "演示人员48",
    subtitle: "已关联 2 名学生",
    avatarText: "陈",
    studentId: "EDU-STU-0001",
    className: "2024级跨境电子商务1班",
    classCode: "2024-CBEC-01",
  },
  teacher: {
    role: "teacher",
    roleName: "教师",
    name: "班主任演示",
    subtitle: "2024级跨境电子商务1班 · 班主任/语文教师",
    avatarText: "李",
    className: "2024级跨境电子商务1班",
    classCode: "2024-CBEC-01",
    teacherCode: "T002",
    headTeacherClassCode: "2024-CBEC-01",
    department: "教务科",
  },
  staff: {
    role: "staff",
    roleName: "行政人员",
    name: "科室人员",
    subtitle: "请选择所属科室",
    avatarText: "科",
    className: "教务科",
    department: "教务科",
  },
  principal: {
    role: "principal",
    roleName: "校长",
    name: "演示人员28",
    subtitle: "学校管理层 · 全校审批与决策",
    avatarText: "王",
  },
  admissions: {
    role: "admissions",
    roleName: "招生老师",
    name: "招生教师演示",
    subtitle: "招生办 · 招生信息与工作留痕",
    avatarText: "周",
    department: "招生科",
  },
};

export const departmentProfiles = {
  教务科: { name: "演示人员44", avatarText: "陈" },
  学生科: { name: "演示人员29", avatarText: "王" },
  后勤科: { name: "演示人员08", avatarText: "周" },
  招生科: { name: "演示人员39", avatarText: "赵" },
  财务科: { name: "演示人员12", avatarText: "孙" },
  团委: { name: "演示人员03", avatarText: "吴" },
} as const;

export const departments = Object.keys(departmentProfiles) as Array<
  keyof typeof departmentProfiles
>;

export const students: Student[] = [
  {
    id: "EDU-STU-0001",
    name: "演示人员42",
    className: "2024级跨境电子商务1班",
    dorm: "知行苑3栋·305",
    avatarColor: "#1769e0",
  },
  {
    id: "EDU-STU-0002",
    name: "林浩然",
    className: "2024级跨境电子商务1班",
    dorm: "知行苑2栋·218",
    avatarColor: "#8b5cf6",
  },
  {
    id: "EDU-STU-0004",
    name: "演示人员35",
    className: "2024级跨境电子商务1班",
    dorm: "知行苑3栋·306",
    avatarColor: "#0ea5a8",
  },
  {
    id: "EDU-STU-0005",
    name: "演示人员14",
    className: "2024级跨境电子商务1班",
    dorm: "知行苑2栋·219",
    avatarColor: "#e97b37",
  },
  {
    id: "EDU-STU-0006",
    name: "演示人员07",
    className: "2024级跨境电子商务1班",
    dorm: "知行苑3栋·307",
    avatarColor: "#ef5366",
  },
  {
    id: "STU-260113",
    name: "演示人员17",
    className: "2024级跨境电子商务1班",
    dorm: "知行苑2栋·220",
    avatarColor: "#16a36d",
  },
  {
    id: "STU-260114",
    name: "演示人员40",
    className: "2024级跨境电子商务1班",
    dorm: "知行苑3栋·308",
    avatarColor: "#3a7bd5",
  },
  {
    id: "STU-260115",
    name: "演示人员34",
    className: "2024级跨境电子商务1班",
    dorm: "知行苑2栋·221",
    avatarColor: "#d35fa2",
  },
];

export function initialAttendance(): AttendanceRecord[] {
  return [
    {
      id: "ATT-DEMO-001",
      studentId: "EDU-STU-0001",
      studentName: "演示人员42",
      className: "2024级跨境电子商务1班",
      date: addDays(-1),
      session: "上学打卡",
      checkIn: "07:42",
      checkOut: "17:18",
      status: "正常",
      source: "学生定位打卡",
      disposition: "无需处理",
    },
    {
      id: "ATT-DEMO-002",
      studentId: "EDU-STU-0001",
      studentName: "演示人员42",
      className: "2024级跨境电子商务1班",
      date: addDays(-2),
      session: "上学打卡",
      checkIn: "08:13",
      checkOut: "17:20",
      status: "迟到",
      source: "学生定位打卡",
      disposition: "已处理",
      note: "公交临时延误，班主任已核实",
    },
    {
      id: "ATT-DEMO-003",
      studentId: "EDU-STU-0002",
      studentName: "林浩然",
      className: "2024级跨境电子商务1班",
      date: dateKey(),
      session: "晨间点名",
      status: "请假",
      source: "请假联动",
      disposition: "无需处理",
    },
    {
      id: "ATT-DEMO-004",
      studentId: "EDU-STU-0004",
      studentName: "演示人员35",
      className: "2024级跨境电子商务1班",
      date: dateKey(),
      session: "晨间点名",
      status: "迟到",
      source: "班主任点名",
      disposition: "待处理",
    },
  ];
}

export function initialRequests(): CampusRequest[] {
  return [
    {
      id: "QJ-2609-001",
      kind: "leave",
      studentId: "EDU-STU-0002",
      studentName: "林浩然",
      className: "2024级跨境电子商务1班",
      applicant: "林浩然家长",
      createdAt: `${dateKey()} 07:10`,
      status: "待班主任审批",
      currentHandler: "班主任演示（班主任）",
      reason: "发热，需要到医院检查并居家观察。",
      leaveType: "病假",
      startDate: dateKey(),
      endDate: dateKey(),
      days: 1,
      attachment: "门诊预约凭证.jpg",
      timeline: [
        {
          title: "家长提交申请",
          time: `${dateKey()} 07:10`,
          description: "申请病假1天",
          tone: "done",
        },
        {
          title: "班主任审批",
          time: "等待处理",
          description: "当前处理人：班主任演示",
          tone: "current",
        },
      ],
    },
    {
      id: "QJ-2609-002",
      kind: "leave",
      studentId: "EDU-STU-0001",
      studentName: "演示人员42",
      className: "2024级跨境电子商务1班",
      applicant: "演示人员48（家长）",
      createdAt: `${addDays(-5)} 20:14`,
      status: "已批准",
      currentHandler: "学生返校后销假",
      reason: "参加市级职业技能比赛集训。",
      leaveType: "事假",
      startDate: addDays(2),
      endDate: addDays(4),
      days: 3,
      note: "同意，请注意往返安全并保持联系。",
      timeline: [
        {
          title: "家长提交申请",
          time: `${addDays(-5)} 20:14`,
          description: "申请事假3天",
          tone: "done",
        },
        {
          title: "班主任审批通过",
          time: `${addDays(-4)} 08:20`,
          description: "情况属实，请按时返校",
          tone: "done",
        },
        {
          title: "返校销假",
          time: "请假结束后",
          description: "学生或家长发起销假",
          tone: "current",
        },
      ],
    },
    {
      id: "BK-2609-001",
      kind: "makeup",
      studentId: "EDU-STU-0006",
      studentName: "演示人员07",
      className: "2024级跨境电子商务1班",
      applicant: "演示人员07",
      createdAt: `${dateKey()} 09:22`,
      status: "待补卡审批",
      currentHandler: "班主任演示（班主任）",
      reason: "进校时手机临时关机，已由门卫登记入校。",
      makeupDate: dateKey(),
      makeupSession: "上学打卡",
      timeline: [
        {
          title: "学生提交补卡",
          time: `${dateKey()} 09:22`,
          description: "补录上学打卡",
          tone: "done",
        },
        {
          title: "班主任审批",
          time: "等待处理",
          description: "核对门卫登记记录",
          tone: "current",
        },
      ],
    },
  ];
}

export const notices: NoticeItem[] = [
  {
    id: "NOTICE-001",
    title: "关于本周校园安全教育主题班会的通知",
    summary: "各班本周三下午第三节课开展秋季校园安全教育主题班会。",
    content:
      "各班主任：请于本周三下午第三节课组织开展校园安全教育主题班会，重点围绕交通安全、宿舍用电安全、防范电信诈骗三个主题。班会结束后，请在班级事务中提交活动记录。",
    category: "校务通知",
    publisher: "学生工作处",
    publishedAt: `${dateKey()} 08:30`,
    pinned: true,
  },
  {
    id: "NOTICE-002",
    title: "实训中心开放时间调整",
    summary: "本周起实训中心晚间开放时间调整为18:30—20:30。",
    content:
      "为满足技能训练需求，本周起实训中心周一至周四晚间开放时间调整为18:30—20:30。进入实训室须遵守设备操作规范，并由指导教师登记。",
    category: "教学通知",
    publisher: "教务处",
    publishedAt: `${addDays(-1)} 16:20`,
  },
  {
    id: "NOTICE-003",
    title: "秋季传染病预防温馨提示",
    summary: "注意教室通风和个人卫生，如有发热等症状请及时报备。",
    content:
      "近期昼夜温差较大，请同学们注意增减衣物、保持教室和宿舍通风。如出现发热、咳嗽等症状，请及时告知班主任并前往校医室。",
    category: "健康提醒",
    publisher: "校医室",
    publishedAt: `${addDays(-2)} 09:00`,
  },
];

export function initialMessages(): MessageItem[] {
  return [
    {
      id: "MSG-001",
      title: "待审批提醒",
      content: "林浩然提交了病假申请，请及时处理。",
      category: "审批",
      time: "10分钟前",
      read: false,
      target: "/pages/todo/index",
      audienceRoles: ["teacher"],
    },
    {
      id: "MSG-002",
      title: "考勤异常提醒",
      content: "演示人员35今日晨间点名状态为迟到，待完成核实。",
      category: "考勤",
      time: "35分钟前",
      read: false,
      target: "/pages/attendance/index",
      audienceRoles: ["teacher"],
    },
    {
      id: "MSG-003",
      title: "请假审批通过",
      content: "你的事假申请已通过，系统已同步考勤状态。",
      category: "审批",
      time: "昨天 10:05",
      read: true,
      target: "/pages/request-detail/index?id=QJ-2609-002",
      audienceRoles: ["student", "parent"],
    },
    {
      id: "MSG-004",
      title: "新公告发布",
      content: "请查收校园安全教育主题班会通知。",
      category: "公告",
      time: "昨天 08:30",
      read: true,
      target: "/pages/notice-detail/index?id=NOTICE-001",
    },
  ];
}
