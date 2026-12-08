export type LeagueStage = "未申请" | "已交申请书" | "待写志愿书" | "已是团员";
export type LeagueDocKind = "application" | "volunteer";

export type LeagueStudent = {
  name: string;
  student_name: string;
  gender: string;
  class_name: string;
  teacher: string;
  political_status: string;
  league_stage: LeagueStage;
  league_join_date: string;
  honors: string[];
  positions: string[];
  study: string;
};

export type LeagueFeeReminder = {
  id: string;
  sent_at: string;
  title: string;
  content: string;
  recipients: string[];
};

const REMIND_KEY = "edu-league-fee-v1";

export const leagueStudents: LeagueStudent[] = [
  {
    name: "EDU-STU-0001",
    student_name: "演示人员42",
    gender: "男",
    class_name: "计应2501",
    teacher: "招生教师演示",
    political_status: "共青团员",
    league_stage: "已是团员",
    league_join_date: "2023-05-04",
    honors: ["市技能大赛 Web 应用开发二等奖", "校级三好学生"],
    positions: ["学习委员", "学习部干事"],
    study: "学业均分 90，出勤率 72%"
  },
  {
    name: "EDU-STU-0002",
    student_name: "林浩然",
    gender: "男",
    class_name: "计应2501",
    teacher: "演示人员22",
    political_status: "群众",
    league_stage: "待写志愿书",
    league_join_date: "",
    honors: ["班级劳动积极分子"],
    positions: ["生活委员"],
    study: "学业均分 78，出勤率 91%"
  },
  {
    name: "EDU-STU-0004",
    student_name: "演示人员35",
    gender: "男",
    class_name: "护理2501",
    teacher: "演示人员47",
    political_status: "群众",
    league_stage: "已交申请书",
    league_join_date: "",
    honors: ["优秀实习生"],
    positions: ["团支部宣传委员"],
    study: "学业均分 82，出勤率 84%"
  },
  {
    name: "EDU-STU-0005",
    student_name: "演示人员14",
    gender: "男",
    class_name: "机电2501",
    teacher: "演示人员49",
    political_status: "共青团员",
    league_stage: "已是团员",
    league_join_date: "2024-05-04",
    honors: ["校运动会男子铅球第三名"],
    positions: ["体育委员"],
    study: "学业均分 76，出勤率 88%"
  },
  {
    name: "EDU-STU-0009",
    student_name: "演示人员50",
    gender: "女",
    class_name: "计应2501",
    teacher: "招生教师演示",
    political_status: "群众",
    league_stage: "未申请",
    league_join_date: "",
    honors: ["班级文明宿舍成员"],
    positions: ["小组长"],
    study: "学业均分 85，出勤率 96%"
  }
];

function pad(n: number) {
  return String(n).padStart(2, "0");
}

export function nowText(d = new Date()) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

export function loadFeeReminders(): LeagueFeeReminder[] {
  try {
    const raw = uni.getStorageSync(REMIND_KEY);
    return Array.isArray(raw) ? raw : [];
  } catch {
    return [];
  }
}

export function saveFeeReminder(input: Omit<LeagueFeeReminder, "id" | "sent_at">) {
  const rows = loadFeeReminders();
  const next: LeagueFeeReminder = {
    id: `LFR-${Date.now()}`,
    sent_at: nowText(),
    ...input
  };
  uni.setStorageSync(REMIND_KEY, [next, ...rows].slice(0, 30));
  return next;
}

export function leagueDocMaterials(student: LeagueStudent) {
  return [
    `${student.student_name} · ${student.gender} · ${student.class_name}`,
    student.political_status ? `政治面貌 ${student.political_status}` : "",
    student.study,
    ...student.honors,
    ...student.positions
  ].filter(Boolean);
}

export function generateLeagueDoc(kind: LeagueDocKind, student: LeagueStudent) {
  const honors = student.honors.join("；") || "认真完成学习任务，积极参加集体活动";
  const posts = student.positions.join("；") || "服从班级安排，热心为同学服务";
  const today = nowText().slice(0, 10);
  if (kind === "application") {
    return [
      "入团申请书",
      "",
      "敬爱的团组织：",
      "",
      `我叫${student.student_name}，${student.gender}，现就读于${student.class_name}。我志愿加入中国共产主义青年团，特向组织提出申请。`,
      "",
      `在校期间，${student.study}。获奖及实践：${honors}。担任职务：${posts}。`,
      "",
      "如果组织批准我的申请，我一定自觉履行团员义务；如果暂时不能批准，我也继续努力。",
      "",
      `申请人：${student.student_name}`,
      today
    ].join("\n");
  }
  return [
    "入团志愿书",
    "",
    `姓名：${student.student_name}`,
    `班级：${student.class_name}`,
    "",
    "我志愿加入中国共产主义青年团，承认团的章程，执行团的决议，履行团员义务。",
    "",
    `本人主要表现：${student.study}。获奖及实践：${honors}。担任职务：${posts}。`,
    "",
    `志愿人：${student.student_name}`,
    today
  ].join("\n");
}

export function defaultFeeText() {
  return "各位团员同学：本学期团费请按支部通知的时间、地点缴纳。团费由团组织收取，不进入学校财务系统。请按时完成。";
}
