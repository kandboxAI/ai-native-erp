export type LessonPlanStatus =
  "未创建" | "草稿" | "待提交" | "已提交" | "待整改" | "待复查" | "已合格";

export type LessonPlanSource =
  "电子教案" | "手写照片" | "文件教案" | "混合材料";
export type InspectionResult = "" | "合格" | "基本合格" | "需整改";
export type TaskStatus = "未开始" | "检查中" | "已完成";
export type HomeworkMode = "线上提交" | "纸质作业" | "混合提交";
export type SubmissionStatus = "已交" | "未交" | "迟交";

export type TeacherOption = {
  id: string;
  name: string;
  department: string;
};

export type InspectionTask = {
  id: string;
  month: string;
  schoolYear: string;
  term: string;
  title: string;
  checkDate: string;
  scope: string;
  departments: string[];
  snapshotAt: string;
  snapshotCount: number;
  status: TaskStatus;
};

export type LessonSection = {
  title: string;
  content: string;
};

export type InspectionCheck = {
  key: string;
  label: string;
  passed: boolean;
};

export type LessonPlanSnapshot = {
  topic: string;
  textbook: string;
  studentAnalysis: string;
  objectives: string;
  keyPoints: string;
  difficulties: string;
  methods: string;
  processHtml: string;
  reflection: string;
  homework: string;
  source: LessonPlanSource;
  attachments: string[];
  updatedAt: string;
};

export type LessonInspection = {
  result: InspectionResult;
  inspector: string;
  inspectedAt: string;
  feedback: string;
  dueDate: string;
  checks: InspectionCheck[];
  rectification: string;
  rectifiedAt: string;
  recheckResult: string;
  recheckedAt: string;
  originalSnapshot?: LessonPlanSnapshot;
  rectificationChangedFields?: string[];
};

export type LessonPlan = {
  id: string;
  taskId: string;
  month: string;
  schoolYear: string;
  term: string;
  teacherId: string;
  teacherName: string;
  department: string;
  courseName: string;
  classNames: string[];
  lessonDate: string;
  weekNo: number;
  weekday: string;
  sectionText: string;
  hourText: string;
  topic: string;
  lessonType: "理论课" | "实训课";
  textbook: string;
  studentAnalysis: string;
  objectives: string;
  keyPoints: string;
  difficulties: string;
  methods: string;
  processHtml: string;
  reflection: string;
  homework: string;
  status: LessonPlanStatus;
  source: LessonPlanSource;
  submittedAt: string;
  attachments: string[];
  updatedAt: string;
  inspection: LessonInspection;
};

export type StudentSubmission = {
  studentId: string;
  studentName: string;
  status: SubmissionStatus;
  medium: "线上" | "纸质" | "未提交";
  submittedAt: string;
  attachments: string[];
  teacherReviewed: boolean;
  remark: string;
};

export type HomeworkAssignment = {
  id: string;
  lessonPlanId: string;
  title: string;
  courseName: string;
  className: string;
  teacherId: string;
  teacherName: string;
  requirement: string;
  publishDate: string;
  dueDate: string;
  mode: HomeworkMode;
  status: "收集中" | "已截止" | "已完成";
  paperReceivedAt: string;
  paperRemark: string;
  submissions: StudentSubmission[];
};

export type SampleEntry = {
  studentId: string;
  studentName: string;
  submissionStatus: SubmissionStatus;
  quality: "" | "优秀" | "良好" | "合格" | "不合格";
  meetsRequirement: boolean;
  teacherReviewed: boolean;
  comment: string;
};

export type SampleSession = {
  id: string;
  assignmentId: string;
  assignmentTitle: string;
  className: string;
  method: string;
  createdAt: string;
  inspector: string;
  locked: boolean;
  conclusion: string;
  entries: SampleEntry[];
};

export type LessonPlanCheckState = {
  tasks: InspectionTask[];
  lessonPlans: LessonPlan[];
  assignments: HomeworkAssignment[];
  sampleSessions: SampleSession[];
};

export const STORAGE_KEY = "edu:education:lesson-plan-check:v1";

export const teacherOptions: TeacherOption[] = [
  { id: "TEA-001", name: "班主任演示", department: "商贸服务系" },
  { id: "TEA-002", name: "演示人员26", department: "装备制造系" },
  { id: "TEA-003", name: "演示人员19", department: "公共基础部" },
  { id: "TEA-004", name: "演示人员09", department: "信息工程系" },
  { id: "TEA-005", name: "演示人员45", department: "商贸服务系" },
  { id: "TEA-006", name: "演示人员01", department: "装备制造系" }
];

export const departmentOptions = [
  "商贸服务系",
  "装备制造系",
  "信息工程系",
  "公共基础部"
];

export const inspectionCheckOptions = [
  { key: "topic", label: "课题及课时填写完整" },
  { key: "objectives", label: "教学目标明确" },
  { key: "keyPoints", label: "教学重点、难点完整" },
  { key: "methods", label: "教学方法填写完整" },
  { key: "process", label: "教学流程完整" },
  { key: "relevance", label: "流程内容与课题相符" },
  { key: "practice", label: "包含课堂练习" },
  { key: "summary", label: "包含课堂小结" },
  { key: "homework", label: "包含作业布置" },
  { key: "reflection", label: "已授课程填写教学后记" },
  { key: "schedule", label: "进度与课表、累计课时一致" },
  { key: "readable", label: "照片清晰或电子文件可查看" }
];

function checks(failedKeys: string[] = []): InspectionCheck[] {
  return inspectionCheckOptions.map(item => ({
    ...item,
    passed: !failedKeys.includes(item.key)
  }));
}

function emptyInspection(): LessonInspection {
  return {
    result: "",
    inspector: "",
    inspectedAt: "",
    feedback: "",
    dueDate: "",
    checks: checks(),
    rectification: "",
    rectifiedAt: "",
    recheckResult: "",
    recheckedAt: ""
  };
}

const marketingProcess = `<h3>一、导入</h3><p>上节课我们学习了市场营销的概念及其特点，本节课继续学习市场营销观念及其演变过程。</p><h3>二、新课讲授</h3><p><strong>（一）营销观念的含义</strong></p><p>市场营销观念是企业在开展经营活动时所遵循的指导思想。</p><p><span style="color: #d93025;"><strong>生产导向观念：</strong>以提高生产效率和扩大产量为中心。</span></p><p><span style="color: #d93025;"><strong>产品导向观念：</strong>重视产品质量、性能与持续改进。</span></p><h3>三、课堂练习</h3><p>判断企业案例分别属于哪一种营销观念，并说明理由。</p><h3>四、课堂小结</h3><p>梳理生产导向、产品导向和推销导向观念的特点与适用条件。</p><h3>五、作业布置</h3><p>背诵三种导向观念的概念及特点，下节课进行课堂检测。</p>`;

const informationProcess = `<h3>一、任务导入</h3><p>观察校园网络拓扑图，识别交换机、路由器和终端设备。</p><h3>二、新课讲授</h3><p><strong>IP 地址</strong>用于标识网络中的设备，子网掩码用于判断网络号和主机号。</p><p><span style="background-color: #fff2a8;"><strong>重点：</strong>掌握 IPv4 地址组成及常用子网掩码。</span></p><h3>三、分组练习</h3><p>完成 5 组 IP 地址与子网掩码的网络号计算。</p><h3>四、课堂小结</h3><p>总结 IP 地址分类与子网划分的基本步骤。</p><h3>五、作业布置</h3><p>完成教材第 42 页练习 1—6 题。</p>`;

const defaultTasks: InspectionTask[] = [
  {
    id: "TASK-202609",
    month: "2026-09",
    schoolYear: "2026—2027学年",
    term: "第一学期",
    title: "2026年9月教师教案月度检查",
    checkDate: "2026-09-20",
    scope: "全校在岗任课教师",
    departments: [...departmentOptions],
    snapshotAt: "2026-09-01 08:00",
    snapshotCount: 9,
    status: "检查中"
  },
  {
    id: "TASK-202608",
    month: "2026-08",
    schoolYear: "2025—2026学年",
    term: "第二学期",
    title: "2026年8月教师教案月度检查",
    checkDate: "2026-08-20",
    scope: "全校在岗任课教师",
    departments: [...departmentOptions],
    snapshotAt: "2026-08-01 08:00",
    snapshotCount: 42,
    status: "已完成"
  },
  {
    id: "TASK-202610",
    month: "2026-10",
    schoolYear: "2026—2027学年",
    term: "第一学期",
    title: "2026年10月教师教案月度检查",
    checkDate: "2026-10-20",
    scope: "全校在岗任课教师",
    departments: [...departmentOptions],
    snapshotAt: "2026-10-01 08:00",
    snapshotCount: 0,
    status: "未开始"
  }
];

const defaultLessonPlans: LessonPlan[] = [
  {
    id: "LP-202609-001",
    taskId: "TASK-202609",
    month: "2026-09",
    schoolYear: "2026—2027学年",
    term: "第一学期",
    teacherId: "TEA-001",
    teacherName: "班主任演示",
    department: "商贸服务系",
    courseName: "市场营销基础",
    classNames: ["2025级电子商务1班"],
    lessonDate: "2026-09-03",
    weekNo: 1,
    weekday: "星期四",
    sectionText: "第3—4节",
    hourText: "第3、4课时",
    topic: "营销观念及其演变（1）",
    lessonType: "理论课",
    textbook: "《市场营销基础》第一章第二节",
    studentAnalysis: "学生已了解市场和营销的基本概念，具备案例讨论基础。",
    objectives:
      "掌握营销观念的概念、产生背景和主要特点；能够结合企业案例辨别不同营销观念；形成以客户需求为导向的职业意识。",
    keyPoints: "掌握生产导向、产品导向和推销导向观念的概念与特点。",
    difficulties: "能够根据企业经营案例准确判断其营销观念。",
    methods: "讲授法、讨论法、案例分析法、提问法",
    processHtml: marketingProcess,
    reflection:
      "本节课案例贴近生活，学生参与度较高；后续应增加企业情境辨析练习。",
    homework: "背诵三种导向观念的概念及特点，完成教材课后练习。",
    status: "已合格",
    source: "电子教案",
    submittedAt: "2026-09-02 16:20",
    attachments: ["营销观念及其演变（1）.docx", "课堂案例卡.pdf"],
    updatedAt: "2026-09-20 10:15",
    inspection: {
      result: "合格",
      inspector: "陈教务",
      inspectedAt: "2026-09-20 10:15",
      feedback: "结构完整，重点标注明确，教学流程与授课进度一致。",
      dueDate: "",
      checks: checks(),
      rectification: "",
      rectifiedAt: "",
      recheckResult: "",
      recheckedAt: ""
    }
  },
  {
    id: "LP-202609-002",
    taskId: "TASK-202609",
    month: "2026-09",
    schoolYear: "2026—2027学年",
    term: "第一学期",
    teacherId: "TEA-001",
    teacherName: "班主任演示",
    department: "商贸服务系",
    courseName: "市场营销基础",
    classNames: ["2025级电子商务1班", "2025级电子商务2班"],
    lessonDate: "2026-09-08",
    weekNo: 2,
    weekday: "星期二",
    sectionText: "第5—6节",
    hourText: "第5、6课时",
    topic: "营销观念及其演变（2）",
    lessonType: "理论课",
    textbook: "《市场营销基础》第一章第二节",
    studentAnalysis: "学生已掌握前三种传统营销观念，需要建立现代市场营销思维。",
    objectives: "掌握市场导向与社会导向观念的特点；能够通过案例对应相关观念。",
    keyPoints:
      "市场导向观念以客户需求为中心，社会导向兼顾企业、顾客和社会利益。",
    difficulties: "辨析市场导向观念与推销导向观念。",
    methods: "讲授法、案例分析法、小组讨论法",
    processHtml: marketingProcess.replaceAll("生产导向", "市场导向"),
    reflection: "学生对案例讨论积极，但概念辨析仍需加强。",
    homework: "完成五种营销观念对比表，并寻找一家企业案例。",
    status: "已提交",
    source: "混合材料",
    submittedAt: "2026-09-18 17:05",
    attachments: ["教案第5-6课时.pdf", "手写补充页1.jpg", "手写补充页2.jpg"],
    updatedAt: "2026-09-18 17:05",
    inspection: emptyInspection()
  },
  {
    id: "LP-202609-003",
    taskId: "TASK-202609",
    month: "2026-09",
    schoolYear: "2026—2027学年",
    term: "第一学期",
    teacherId: "TEA-002",
    teacherName: "演示人员26",
    department: "装备制造系",
    courseName: "汽车发动机构造与维修",
    classNames: ["2025级汽车维修1班"],
    lessonDate: "2026-09-10",
    weekNo: 2,
    weekday: "星期四",
    sectionText: "第1—4节",
    hourText: "第9—12课时",
    topic: "发动机气缸盖拆装与检测",
    lessonType: "实训课",
    textbook: "《汽车发动机构造与维修》项目二任务三",
    studentAnalysis: "学生已完成常用量具训练，但规范操作意识仍需强化。",
    objectives:
      "能够按工艺流程完成气缸盖拆装；规范使用扭力扳手；落实实训安全要求。",
    keyPoints: "拆装顺序、紧固扭矩与检测记录。",
    difficulties: "按标准工艺完成交叉紧固并控制误差。",
    methods: "任务驱动法、示范教学法、分组实训法",
    processHtml:
      "<h3>一、任务导入</h3><p>展示故障气缸盖，引导学生分析检修任务。</p><h3>二、教师示范</h3><p>示范拆装顺序与量具使用。</p><h3>三、分组实训</h3><p>学生分组完成拆装并填写检测记录。</p>",
    reflection: "",
    homework: "整理气缸盖检测记录并完成实训报告。",
    status: "待整改",
    source: "手写照片",
    submittedAt: "2026-09-16 19:30",
    attachments: ["气缸盖实训教案01.jpg", "气缸盖实训教案02.jpg"],
    updatedAt: "2026-09-20 11:00",
    inspection: {
      result: "需整改",
      inspector: "陈教务",
      inspectedAt: "2026-09-20 11:00",
      feedback: "缺少课堂小结和教学后记，实训安全要求需单独列明。",
      dueDate: "2026-09-23",
      checks: checks(["summary", "reflection"]),
      rectification: "",
      rectifiedAt: "",
      recheckResult: "",
      recheckedAt: ""
    }
  },
  {
    id: "LP-202609-004",
    taskId: "TASK-202609",
    month: "2026-09",
    schoolYear: "2026—2027学年",
    term: "第一学期",
    teacherId: "TEA-003",
    teacherName: "演示人员19",
    department: "公共基础部",
    courseName: "语文",
    classNames: ["2025级计算机应用1班"],
    lessonDate: "2026-09-15",
    weekNo: 3,
    weekday: "星期二",
    sectionText: "第1—2节",
    hourText: "第7、8课时",
    topic: "《荷塘月色》语言赏析",
    lessonType: "理论课",
    textbook: "高等教育出版社《语文》基础模块上册",
    studentAnalysis: "学生能够概括文章内容，但赏析语言表达效果的能力较弱。",
    objectives: "赏析比喻、通感等修辞手法；体会情景交融的表达效果。",
    keyPoints: "品味第四至六段景物描写。",
    difficulties: "理解通感手法及作者复杂情感。",
    methods: "诵读法、情境教学法、合作探究法",
    processHtml:
      "<h3>一、诵读导入</h3><p>配乐朗读重点段落。</p><h3>二、文本赏析</h3><p>从修辞、用词和情感三个角度赏析。</p><h3>三、课堂练习</h3><p>仿写一段校园月景。</p><h3>四、课堂小结</h3><p>归纳情景交融的写作方法。</p><h3>五、作业布置</h3><p>完成仿写并修改。</p>",
    reflection: "已增加学生仿写展示和同伴评价，课堂反馈较好。",
    homework: "完成一段不少于300字的校园月景仿写。",
    status: "待复查",
    source: "电子教案",
    submittedAt: "2026-09-14 15:40",
    attachments: ["荷塘月色教案.docx"],
    updatedAt: "2026-09-22 09:18",
    inspection: {
      result: "需整改",
      inspector: "陈教务",
      inspectedAt: "2026-09-20 09:45",
      feedback: "课堂练习缺少成果展示与评价环节。",
      dueDate: "2026-09-23",
      checks: checks(["practice"]),
      rectification: "已补充仿写展示、同伴互评和教师点拨环节。",
      rectifiedAt: "2026-09-22 09:18",
      recheckResult: "",
      recheckedAt: ""
    }
  },
  {
    id: "LP-202609-005",
    taskId: "TASK-202609",
    month: "2026-09",
    schoolYear: "2026—2027学年",
    term: "第一学期",
    teacherId: "TEA-004",
    teacherName: "演示人员09",
    department: "信息工程系",
    courseName: "计算机网络基础",
    classNames: ["2025级计算机应用1班"],
    lessonDate: "2026-09-22",
    weekNo: 4,
    weekday: "星期二",
    sectionText: "第3—4节",
    hourText: "第11、12课时",
    topic: "IP地址与子网掩码",
    lessonType: "理论课",
    textbook: "《计算机网络基础》第三章第一节",
    studentAnalysis: "学生已掌握二进制转换，能够开展基础地址计算。",
    objectives: "掌握 IPv4 地址组成；能够结合子网掩码判断网络号。",
    keyPoints: "IPv4 地址组成及常用子网掩码。",
    difficulties: "通过子网掩码计算网络号。",
    methods: "任务驱动法、讲练结合法、小组讨论法",
    processHtml: informationProcess,
    reflection: "",
    homework: "完成教材第42页练习1—6题。",
    status: "草稿",
    source: "电子教案",
    submittedAt: "",
    attachments: [],
    updatedAt: "2026-09-19 16:10",
    inspection: emptyInspection()
  },
  {
    id: "LP-202609-006",
    taskId: "TASK-202609",
    month: "2026-09",
    schoolYear: "2026—2027学年",
    term: "第一学期",
    teacherId: "TEA-005",
    teacherName: "演示人员45",
    department: "商贸服务系",
    courseName: "基础会计",
    classNames: ["2025级电子商务2班"],
    lessonDate: "2026-09-24",
    weekNo: 4,
    weekday: "星期四",
    sectionText: "第1—2节",
    hourText: "第13、14课时",
    topic: "借贷记账法的应用",
    lessonType: "理论课",
    textbook: "《基础会计》第四章",
    studentAnalysis: "",
    objectives: "",
    keyPoints: "",
    difficulties: "",
    methods: "",
    processHtml: "",
    reflection: "",
    homework: "",
    status: "未创建",
    source: "电子教案",
    submittedAt: "",
    attachments: [],
    updatedAt: "",
    inspection: emptyInspection()
  },
  {
    id: "LP-202609-007",
    taskId: "TASK-202609",
    month: "2026-09",
    schoolYear: "2026—2027学年",
    term: "第一学期",
    teacherId: "TEA-006",
    teacherName: "演示人员01",
    department: "装备制造系",
    courseName: "电工电子技术",
    classNames: ["2025级机电技术1班"],
    lessonDate: "2026-09-07",
    weekNo: 2,
    weekday: "星期一",
    sectionText: "第5—6节",
    hourText: "第5、6课时",
    topic: "万用表的规范使用",
    lessonType: "实训课",
    textbook: "《电工电子技术与技能》项目一",
    studentAnalysis: "学生首次接触电工仪表，安全意识需要重点强化。",
    objectives: "掌握万用表量程选择和读数方法；能够规范测量电阻和电压。",
    keyPoints: "量程选择、表笔连接和规范读数。",
    difficulties: "根据被测对象正确选择档位。",
    methods: "示范法、任务驱动法、分组实训法",
    processHtml:
      "<h3>一、安全教育</h3><p>明确带电测量注意事项。</p><h3>二、教师示范</h3><p>示范量程选择与读数。</p><h3>三、分组实训</h3><p>完成电阻、电压测量任务。</p><h3>四、课堂小结</h3><p>总结常见误操作。</p><h3>五、作业布置</h3><p>完成实训报告。</p>",
    reflection: "学生操作较规范，个别小组量程选择仍不熟练。",
    homework: "完成万用表使用实训报告。",
    status: "已合格",
    source: "手写照片",
    submittedAt: "2026-09-06 18:12",
    attachments: [
      "万用表教案第1页.jpg",
      "万用表教案第2页.jpg",
      "实训安全单.pdf"
    ],
    updatedAt: "2026-09-20 14:30",
    inspection: {
      result: "基本合格",
      inspector: "陈教务",
      inspectedAt: "2026-09-20 14:30",
      feedback: "内容完整，建议进一步细化分组评价标准。",
      dueDate: "",
      checks: checks(),
      rectification: "",
      rectifiedAt: "",
      recheckResult: "",
      recheckedAt: ""
    }
  },
  {
    id: "LP-202609-008",
    taskId: "TASK-202609",
    month: "2026-09",
    schoolYear: "2026—2027学年",
    term: "第一学期",
    teacherId: "TEA-003",
    teacherName: "演示人员19",
    department: "公共基础部",
    courseName: "语文",
    classNames: ["2025级电子商务1班"],
    lessonDate: "2026-09-28",
    weekNo: 5,
    weekday: "星期一",
    sectionText: "第1—2节",
    hourText: "第15、16课时",
    topic: "应用文写作：通知",
    lessonType: "理论课",
    textbook: "《语文》基础模块上册",
    studentAnalysis: "学生具备基础写作能力，对规范格式掌握不牢。",
    objectives: "掌握通知的结构与格式；能够根据情境撰写规范通知。",
    keyPoints: "通知的标题、称谓、正文和落款格式。",
    difficulties: "根据不同对象准确组织正文内容。",
    methods: "情境教学法、任务驱动法、互评法",
    processHtml:
      "<h3>一、情境导入</h3><p>辨析两则校园通知。</p><h3>二、格式讲解</h3><p>归纳通知格式。</p><h3>三、写作练习</h3><p>完成运动会通知。</p><h3>四、互评小结</h3><p>依据量表互评。</p><h3>五、作业布置</h3><p>修改课堂习作。</p>",
    reflection: "",
    homework: "修改课堂通知习作并提交电子版。",
    status: "待提交",
    source: "文件教案",
    submittedAt: "",
    attachments: ["应用文写作通知.docx"],
    updatedAt: "2026-09-19 10:05",
    inspection: emptyInspection()
  },
  {
    id: "LP-202609-009",
    taskId: "TASK-202609",
    month: "2026-09",
    schoolYear: "2026—2027学年",
    term: "第一学期",
    teacherId: "TEA-001",
    teacherName: "班主任演示",
    department: "商贸服务系",
    courseName: "市场营销基础",
    classNames: ["2025级电子商务1班"],
    lessonDate: "2026-09-29",
    weekNo: 5,
    weekday: "星期二",
    sectionText: "第5—6节",
    hourText: "第17、18课时",
    topic: "市场营销环境分析",
    lessonType: "理论课",
    textbook: "《市场营销基础》第二章第一节",
    studentAnalysis: "学生能够观察日常市场现象，但缺少系统分析框架。",
    objectives: "理解营销环境构成；能够使用分析框架识别机会与威胁。",
    keyPoints: "宏观环境与微观环境的构成。",
    difficulties: "将环境因素与企业营销决策建立联系。",
    methods: "案例分析法、小组讨论法、任务驱动法",
    processHtml:
      "<h3>一、导入</h3><p>分析奶茶品牌校园促销案例。</p><h3>二、新课讲授</h3><p>梳理宏观与微观环境。</p><h3>三、小组任务</h3><p>完成环境因素卡片分类。</p><h3>四、课堂小结</h3><p>形成营销环境分析框架。</p><h3>五、作业布置</h3><p>选择一家本地企业完成环境分析。</p>",
    reflection: "",
    homework: "选择一家本地企业，完成营销环境因素分析表。",
    status: "草稿",
    source: "电子教案",
    submittedAt: "",
    attachments: [],
    updatedAt: "2026-09-19 20:30",
    inspection: emptyInspection()
  }
];

const classStudents: Record<string, string[]> = {
  "2025级电子商务1班": [
    "刘思雨",
    "陈浩然",
    "演示人员07",
    "彭子轩",
    "唐嘉琪",
    "罗俊杰",
    "许婉晴",
    "蒋明宇"
  ],
  "2025级汽车维修1班": [
    "王宇航",
    "李博文",
    "赵子豪",
    "杨俊熙",
    "邓皓轩",
    "孙启铭",
    "何志远",
    "谢嘉诚"
  ],
  "2025级计算机应用1班": [
    "张可欣",
    "黄思源",
    "梁雨桐",
    "吴天佑",
    "宋佳宁",
    "谭晨曦",
    "郭文博",
    "郑欣然"
  ]
};

function submissions(
  className: string,
  mode: "线上" | "纸质",
  missing: number[] = [],
  late: number[] = []
): StudentSubmission[] {
  return (classStudents[className] || []).map((name, index) => {
    const studentNo = String(index + 1).padStart(2, "0");
    const isMissing = missing.includes(index);
    const isLate = late.includes(index);
    return {
      studentId: `${className.slice(5, 9)}-${studentNo}`,
      studentName: name,
      status: isMissing ? "未交" : isLate ? "迟交" : "已交",
      medium: isMissing ? "未提交" : mode,
      submittedAt: isMissing
        ? ""
        : isLate
          ? "2026-09-10 09:20"
          : "2026-09-09 20:10",
      attachments:
        isMissing || mode === "纸质" ? [] : [`${name}-营销观念练习.pdf`],
      teacherReviewed: !isMissing && index % 3 !== 0,
      remark: isMissing ? "未提交" : isLate ? "迟交，已补齐" : ""
    };
  });
}

const defaultAssignments: HomeworkAssignment[] = [
  {
    id: "HW-202609-001",
    lessonPlanId: "LP-202609-001",
    title: "营销观念案例辨析",
    courseName: "市场营销基础",
    className: "2025级电子商务1班",
    teacherId: "TEA-001",
    teacherName: "班主任演示",
    requirement: "完成五种营销观念对比表，并结合一家企业说明其采用的营销观念。",
    publishDate: "2026-09-03",
    dueDate: "2026-09-09 22:00",
    mode: "混合提交",
    status: "已截止",
    paperReceivedAt: "2026-09-10",
    paperRemark: "纸质案例表已统一收取，2人请假后补交。",
    submissions: submissions("2025级电子商务1班", "线上", [5], [3])
  },
  {
    id: "HW-202609-002",
    lessonPlanId: "LP-202609-003",
    title: "气缸盖拆装实训报告",
    courseName: "汽车发动机构造与维修",
    className: "2025级汽车维修1班",
    teacherId: "TEA-002",
    teacherName: "演示人员26",
    requirement: "填写检测数据、操作步骤、安全注意事项和实训总结。",
    publishDate: "2026-09-10",
    dueDate: "2026-09-17 17:00",
    mode: "纸质作业",
    status: "已截止",
    paperReceivedAt: "2026-09-17",
    paperRemark: "实训报告由各组组长统一收取。",
    submissions: submissions("2025级汽车维修1班", "纸质", [4, 7])
  },
  {
    id: "HW-202609-003",
    lessonPlanId: "LP-202609-004",
    title: "校园月景仿写",
    courseName: "语文",
    className: "2025级计算机应用1班",
    teacherId: "TEA-003",
    teacherName: "演示人员19",
    requirement: "运用比喻或通感完成一段不少于300字的校园月景仿写。",
    publishDate: "2026-09-15",
    dueDate: "2026-09-22 20:00",
    mode: "线上提交",
    status: "收集中",
    paperReceivedAt: "",
    paperRemark: "",
    submissions: submissions("2025级计算机应用1班", "线上", [2, 6], [7])
  }
];

const defaultSampleSessions: SampleSession[] = [
  {
    id: "SAMPLE-202609-001",
    assignmentId: "HW-202609-001",
    assignmentTitle: "营销观念案例辨析",
    className: "2025级电子商务1班",
    method: "随机3人 + 指定1人",
    createdAt: "2026-09-20 15:20",
    inspector: "陈教务",
    locked: true,
    conclusion:
      "整体完成质量良好，教师批改及时；建议对案例分析较弱的学生增加针对性反馈。",
    entries: [0, 2, 3, 5].map(index => {
      const submission = defaultAssignments[0].submissions[index];
      return {
        studentId: submission.studentId,
        studentName: submission.studentName,
        submissionStatus: submission.status,
        quality: index === 5 ? "不合格" : index === 3 ? "合格" : "良好",
        meetsRequirement: index !== 5,
        teacherReviewed: submission.teacherReviewed,
        comment:
          index === 5
            ? "本次未提交，需督促补交。"
            : "内容完整，能够结合案例分析。"
      } as SampleEntry;
    })
  }
];

const defaultState: LessonPlanCheckState = {
  tasks: defaultTasks,
  lessonPlans: defaultLessonPlans,
  assignments: defaultAssignments,
  sampleSessions: defaultSampleSessions
};

function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T;
}

export function createDefaultState(): LessonPlanCheckState {
  return clone(defaultState);
}

export function loadState(): LessonPlanCheckState {
  if (typeof window === "undefined") return createDefaultState();
  try {
    const cached = window.localStorage.getItem(STORAGE_KEY);
    if (!cached) return createDefaultState();
    const parsed = JSON.parse(cached) as LessonPlanCheckState;
    if (
      !Array.isArray(parsed.tasks) ||
      !Array.isArray(parsed.lessonPlans) ||
      !Array.isArray(parsed.assignments) ||
      !Array.isArray(parsed.sampleSessions)
    ) {
      return createDefaultState();
    }
    return parsed;
  } catch {
    return createDefaultState();
  }
}

export function saveState(state: LessonPlanCheckState) {
  if (typeof window === "undefined") return;
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(state));
}

export function resetState() {
  if (typeof window !== "undefined")
    window.localStorage.removeItem(STORAGE_KEY);
  return createDefaultState();
}

export function nowText(date = new Date()) {
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
    date.getDate()
  )} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function dateText(date = new Date()) {
  return nowText(date).slice(0, 10);
}
