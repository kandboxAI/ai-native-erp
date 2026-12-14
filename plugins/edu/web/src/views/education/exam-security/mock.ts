import type {
  CourseConfig,
  ExamQuestion,
  PaperGenerateConfig,
  PaperQuestion,
  PaperTask,
  QuestionDifficulty,
  QuestionStatus,
  QuestionType,
  SecurityLog
} from "@plugins/edu/web/src/views/education/exam-security/types";

export const questionTypeOptions: { label: string; value: QuestionType }[] = [
  { label: "单选题", value: "single" },
  { label: "多选题", value: "multiple" },
  { label: "判断题", value: "judge" },
  { label: "填空题", value: "fill" },
  { label: "简答题", value: "short" },
  { label: "综合题", value: "comprehensive" }
];

export const difficultyOptions: {
  label: string;
  value: QuestionDifficulty;
}[] = [
  { label: "简单", value: "easy" },
  { label: "中等", value: "medium" },
  { label: "困难", value: "hard" }
];

export const questionStatusOptions: {
  label: string;
  value: QuestionStatus;
}[] = [
  { label: "草稿", value: "draft" },
  { label: "待审核", value: "pending" },
  { label: "已入库", value: "approved" },
  { label: "已驳回", value: "rejected" },
  { label: "已停用", value: "disabled" }
];

export const courseConfigs: CourseConfig[] = [
  {
    name: "Python 程序设计",
    major: "计算机应用",
    classes: ["计算机应用 2401 班", "计算机应用 2402 班"],
    chapters: ["Python 基础", "流程控制", "组合数据类型", "函数", "文件与异常"]
  },
  {
    name: "计算机应用基础",
    major: "全校公共基础",
    classes: ["电子商务 2401 班", "幼儿保育 2401 班"],
    chapters: ["计算机基础", "操作系统", "文字处理", "电子表格", "信息安全"]
  },
  {
    name: "数据库基础",
    major: "计算机应用",
    classes: ["计算机应用 2301 班", "计算机应用 2302 班"],
    chapters: ["数据库概念", "数据表设计", "SQL 查询", "数据更新", "事务与安全"]
  },
  {
    name: "计算机网络基础",
    major: "网络技术",
    classes: ["网络技术 2401 班", "网络技术 2402 班"],
    chapters: ["网络概述", "网络模型", "IP 地址", "网络设备", "网络安全"]
  }
];

export const teacherOptions = [
  { id: "T001", name: "演示人员24" },
  { id: "T002", name: "演示人员06" },
  { id: "T003", name: "演示人员43" },
  { id: "T004", name: "演示人员30" },
  { id: "T005", name: "演示人员38" },
  { id: "T006", name: "演示人员16" },
  { id: "T007", name: "演示人员04" },
  { id: "T008", name: "演示人员41" }
];

type TopicSeed = {
  chapter: string;
  name: string;
  fact: string;
  secondFact: string;
  distractors: string[];
  explanation: string;
  application: string;
};

const topicSeeds: Record<string, TopicSeed[]> = {
  "Python 程序设计": [
    {
      chapter: "Python 基础",
      name: "变量与数据类型",
      fact: "变量无需预先声明类型，类型由运行时绑定的对象决定",
      secondFact: "type() 函数可以查看对象的数据类型",
      distractors: ["变量名可以数字开头", "赋值后变量类型永久固定"],
      explanation: "Python 使用动态类型机制，变量保存的是对象引用。",
      application:
        "分析代码 x = 10; x = '10' 的执行结果及两次赋值后 x 的类型变化"
    },
    {
      chapter: "流程控制",
      name: "循环与分支",
      fact: "for 循环适合遍历可迭代对象",
      secondFact: "break 用于立即结束当前循环",
      distractors: ["else 不能与循环搭配", "continue 会结束整个程序"],
      explanation:
        "Python 的 for 可遍历序列，break 与 continue 分别用于终止和跳过本次循环。",
      application:
        "编写程序统计 1 到 100 中能被 3 整除但不能被 5 整除的整数个数"
    },
    {
      chapter: "组合数据类型",
      name: "列表与字典",
      fact: "列表有序且可变，字典通过键访问值",
      secondFact: "字典的键必须是可哈希对象",
      distractors: ["列表元素必须类型相同", "字典允许出现重复键并同时保留"],
      explanation: "列表适合保存有序集合，字典适合建立键值映射。",
      application:
        "使用字典统计字符串中每个字符出现的次数，并按字符输出统计结果"
    },
    {
      chapter: "函数",
      name: "函数参数与返回值",
      fact: "return 用于结束函数并把结果返回给调用方",
      secondFact: "关键字参数可以按参数名传值",
      distractors: [
        "函数只能返回一个基本类型值",
        "形参与实参必须使用相同变量名"
      ],
      explanation:
        "函数可以返回任意 Python 对象，也可以通过位置或关键字方式传参。",
      application:
        "定义函数接收成绩列表，返回平均分、最高分和及格人数，并说明返回值结构"
    },
    {
      chapter: "文件与异常",
      name: "文件读写与异常处理",
      fact: "with open(...) 可以在代码块结束后自动关闭文件",
      secondFact: "try-except 可以捕获并处理运行时异常",
      distractors: ["读取文件必须使用写入模式", "finally 只在发生异常时执行"],
      explanation: "上下文管理器可可靠释放文件资源，异常处理可增强程序健壮性。",
      application:
        "设计一个安全读取成绩文件的程序，处理文件不存在和数据格式错误两类异常"
    }
  ],
  计算机应用基础: [
    {
      chapter: "计算机基础",
      name: "计算机系统组成",
      fact: "计算机系统由硬件系统和软件系统共同组成",
      secondFact: "CPU 主要由运算器和控制器组成",
      distractors: ["内存断电后数据永久保留", "操作系统属于计算机硬件"],
      explanation: "硬件提供物理基础，软件指挥硬件完成信息处理。",
      application:
        "根据办公电脑配置单区分 CPU、内存、存储器与操作系统，并说明各自作用"
    },
    {
      chapter: "操作系统",
      name: "文件与文件夹管理",
      fact: "文件扩展名通常用于表示文件类型",
      secondFact: "规范的目录结构有助于分类和检索文件",
      distractors: [
        "删除快捷方式会同时删除源文件",
        "同一文件夹可存在完全同名文件"
      ],
      explanation: "文件系统通过目录层次组织数据，快捷方式只是指向目标的链接。",
      application: "为班级项目资料设计三级文件夹结构，并给出统一的文件命名规则"
    },
    {
      chapter: "文字处理",
      name: "Word 样式与排版",
      fact: "使用样式可以统一管理文档标题和正文格式",
      secondFact: "分页符比连续回车更适合控制分页",
      distractors: ["目录只能逐项手工输入", "页眉内容不能包含页码"],
      explanation: "样式、分节和自动目录是长文档规范排版的基础工具。",
      application:
        "说明如何为一份实训报告设置多级标题、自动目录、页眉和不同首页"
    },
    {
      chapter: "电子表格",
      name: "Excel 公式与引用",
      fact: "公式必须以等号开头，绝对引用复制时保持行列不变",
      secondFact: "SUMIF 可以按条件求和",
      distractors: [
        "所有单元格引用复制后都不变化",
        "筛选会永久删除不符合条件的数据"
      ],
      explanation: "相对引用和绝对引用决定公式复制时地址如何变化。",
      application: "利用成绩表计算总分、平均分和等级，并汇总各班级及格人数"
    },
    {
      chapter: "信息安全",
      name: "账户与数据安全",
      fact: "强密码、双因素认证和定期备份可以降低账户与数据风险",
      secondFact: "来源不明的附件和链接应先核验再打开",
      distractors: [
        "多个平台使用同一密码更方便且安全",
        "只要安装杀毒软件就无需备份"
      ],
      explanation: "信息安全需要身份保护、风险识别和数据恢复等多层措施。",
      application: "针对收到疑似钓鱼邮件的场景，给出识别、处置和上报步骤"
    }
  ],
  数据库基础: [
    {
      chapter: "数据库概念",
      name: "关系数据库基本概念",
      fact: "关系数据库使用二维表组织数据，表之间可通过键建立联系",
      secondFact: "主键用于唯一标识表中的一条记录",
      distractors: ["一个表只能包含一个字段", "主键字段可以任意重复"],
      explanation: "关系模型以表、行、列和键描述数据及其联系。",
      application: "为学生、课程和选课关系建立概念模型，并指出各实体的主键"
    },
    {
      chapter: "数据表设计",
      name: "字段与约束",
      fact: "合理的数据类型和约束能提高数据完整性",
      secondFact: "外键用于维护相关表之间的引用关系",
      distractors: ["所有字段都应使用文本类型", "NOT NULL 表示字段值必须为空"],
      explanation: "类型、非空、唯一、检查和外键约束共同保障数据质量。",
      application:
        "设计学生表的字段、数据类型与约束，并说明学号为何适合设置唯一约束"
    },
    {
      chapter: "SQL 查询",
      name: "SELECT 查询",
      fact: "WHERE 用于筛选记录，ORDER BY 用于对结果排序",
      secondFact: "GROUP BY 可配合聚合函数完成分组统计",
      distractors: ["SELECT 只能查询单个字段", "ORDER BY 用于删除重复记录"],
      explanation: "查询语句可组合投影、筛选、分组、聚合和排序。",
      application:
        "编写 SQL 查询各班平均成绩，仅显示平均分不低于 80 的班级并降序排列"
    },
    {
      chapter: "数据更新",
      name: "INSERT、UPDATE 与 DELETE",
      fact: "执行 UPDATE 或 DELETE 时应谨慎设置 WHERE 条件",
      secondFact: "INSERT 用于向表中新增记录",
      distractors: [
        "DELETE 可以修改字段值",
        "UPDATE 不带 WHERE 只影响第一条记录"
      ],
      explanation: "缺少筛选条件的更新或删除可能影响整张表的数据。",
      application:
        "写出新增学生、修改联系电话和删除无效测试记录的 SQL，并说明风险控制方法"
    },
    {
      chapter: "事务与安全",
      name: "事务与权限",
      fact: "事务保证一组操作作为整体提交或回滚",
      secondFact: "最小权限原则要求用户只获得完成工作所需的权限",
      distractors: [
        "COMMIT 用于撤销已完成操作",
        "所有用户都应拥有数据库管理员权限"
      ],
      explanation: "事务保障一致性，权限控制减少误操作和越权访问风险。",
      application: "分析转账业务为何需要事务，并设计失败时的回滚与权限控制方案"
    }
  ],
  计算机网络基础: [
    {
      chapter: "网络概述",
      name: "网络分类与性能",
      fact: "局域网通常覆盖较小地理范围并由单一组织管理",
      secondFact: "带宽和时延是衡量网络性能的重要指标",
      distractors: ["互联网属于个人局域网", "带宽越大时延一定为零"],
      explanation: "网络可按覆盖范围分类，性能需要结合带宽、时延和可靠性评价。",
      application: "比较校园局域网与互联网的覆盖范围、管理方式和典型应用"
    },
    {
      chapter: "网络模型",
      name: "TCP/IP 模型",
      fact: "TCP/IP 模型采用分层思想组织网络通信功能",
      secondFact: "传输层负责端到端进程通信",
      distractors: ["每一层都直接操作物理线路", "应用层只负责电信号传输"],
      explanation: "分层模型通过清晰接口降低网络协议设计与维护复杂度。",
      application:
        "说明浏览器访问网站时应用层、传输层和网络层分别承担的主要任务"
    },
    {
      chapter: "IP 地址",
      name: "IPv4 地址与子网",
      fact: "IPv4 地址由网络部分和主机部分组成",
      secondFact: "子网掩码用于确定网络号与主机号的边界",
      distractors: [
        "同一局域网设备可以使用完全相同的 IP 地址",
        "默认网关等同于本机回环地址"
      ],
      explanation: "IP 地址与掩码共同确定设备所属网络，网关用于访问其他网络。",
      application:
        "根据 192.168.10.34/24 判断网络地址、可用主机范围和默认网关设置原则"
    },
    {
      chapter: "网络设备",
      name: "交换机与路由器",
      fact: "交换机主要依据 MAC 地址在局域网内转发数据帧",
      secondFact: "路由器根据 IP 地址在不同网络之间转发数据包",
      distractors: ["路由器只能连接同一个局域网", "交换机使用域名决定转发端口"],
      explanation: "交换机完成局域网接入，路由器实现不同 IP 网络之间的互联。",
      application:
        "为两间实训室接入校园网选择交换机、路由器和无线接入点，并说明连接关系"
    },
    {
      chapter: "网络安全",
      name: "常见网络攻击与防护",
      fact: "及时更新补丁、访问控制和日志审计可以降低网络攻击风险",
      secondFact: "HTTPS 可保护传输过程中的机密性和完整性",
      distractors: [
        "防火墙可以阻止所有类型攻击",
        "公共无线网络中传输密码永远安全"
      ],
      explanation: "网络安全依赖技术、管理和人员意识的协同防护。",
      application:
        "针对校园网站异常登录和流量激增，设计初步排查、隔离、恢复与留痕步骤"
    }
  ]
};

const typeScore: Record<QuestionType, number> = {
  single: 2,
  multiple: 4,
  judge: 2,
  fill: 4,
  short: 8,
  comprehensive: 14
};

function pad(value: number, length = 4) {
  return String(value).padStart(length, "0");
}

function dateByOffset(offset: number) {
  const day = (offset % 24) + 1;
  return `2026-09-${pad(day, 2)} ${pad(8 + (offset % 9), 2)}:${pad(
    (offset * 7) % 60,
    2
  )}`;
}

function buildQuestionByType(
  topic: TopicSeed,
  type: QuestionType
): Pick<ExamQuestion, "stem" | "options" | "answer" | "analysis"> {
  if (type === "single") {
    return {
      stem: `下列关于“${topic.name}”的表述，正确的是（ ）。`,
      options: [topic.fact, ...topic.distractors, "以上说法均不正确"],
      answer: ["A"],
      analysis: topic.explanation
    };
  }
  if (type === "multiple") {
    return {
      stem: `关于“${topic.name}”，下列说法正确的有（ ）。`,
      options: [topic.fact, topic.secondFact, ...topic.distractors],
      answer: ["A", "B"],
      analysis: `${topic.explanation}前两项均符合相关原理。`
    };
  }
  if (type === "judge") {
    return {
      stem: `${topic.fact}。`,
      options: ["正确", "错误"],
      answer: ["正确"],
      analysis: topic.explanation
    };
  }
  if (type === "fill") {
    return {
      stem: `请补全“${topic.name}”的核心知识：________。`,
      options: [],
      answer: [topic.fact],
      analysis: `${topic.explanation}答案表达核心含义即可得分。`
    };
  }
  if (type === "short") {
    return {
      stem: `简述“${topic.name}”的关键原理，并说明其在实际学习或工作中的作用。`,
      options: [],
      answer: [topic.fact, topic.secondFact],
      analysis: `${topic.explanation}评分时关注概念准确性、要点完整性和表述逻辑。`
    };
  }
  return {
    stem: `综合应用：${topic.application}。请写出思路、关键步骤和必要说明。`,
    options: [],
    answer: [topic.fact, topic.secondFact, `结合任务完成规范步骤并验证结果`],
    analysis: `${topic.explanation}按原理说明、实施步骤、结果验证三个维度评分。`
  };
}

export function createSeedQuestions(): ExamQuestion[] {
  const questions: ExamQuestion[] = [];
  const types = questionTypeOptions.map(item => item.value);
  let index = 1;
  Object.entries(topicSeeds).forEach(([course, topics], courseIndex) => {
    topics.forEach((topic, topicIndex) => {
      types.forEach((type, typeIndex) => {
        const content = buildQuestionByType(topic, type);
        const teacher =
          teacherOptions[
            (courseIndex * 2 + topicIndex + typeIndex) % teacherOptions.length
          ];
        const difficultyPattern: QuestionDifficulty[] = [
          "easy",
          "medium",
          "medium",
          "hard",
          "easy"
        ];
        const difficulty =
          difficultyPattern[
            (topicIndex + typeIndex * 2) % difficultyPattern.length
          ];
        const createdAt = dateByOffset(index);
        questions.push({
          id: `Q-${pad(index)}`,
          code: `ST-${courseIndex + 1}${pad(index, 3)}`,
          course,
          type,
          ...content,
          score: typeScore[type],
          difficulty,
          chapter: topic.chapter,
          knowledgePoint: topic.name,
          tags: [
            topic.chapter,
            topic.name,
            typeIndex >= 4 ? "能力应用" : "基础知识"
          ],
          authorId: teacher.id,
          authorName: teacher.name,
          source: topicIndex % 2 === 0 ? "校本题库" : "教师原创",
          status: "approved",
          reviewComment: "内容准确，知识点与难度标注合理，同意入库。",
          reviewerName:
            courseIndex % 2 === 0 ? "教务科·刘老师" : "教务科·黄老师",
          reviewedAt: dateByOffset(index + 2),
          usedCount: (index * 3) % 8,
          lastUsedAt: index % 4 === 0 ? "2026-06-25 10:20" : "",
          recentExamRound: index % 13 === 0 ? 1 : index % 17 === 0 ? 2 : 0,
          similarityRisk: 70 + ((index * 7) % 21),
          createdAt,
          updatedAt: createdAt
        });
        index += 1;
      });
    });
  });

  Object.entries(topicSeeds).forEach(([course, topics], courseIndex) => {
    ["single", "multiple", "short"].forEach((type, reviewIndex) => {
      const topic = topics[(reviewIndex + 1) % topics.length];
      const content = buildQuestionByType(topic, type as QuestionType);
      const teacher =
        teacherOptions[
          (courseIndex * 2 + reviewIndex + 3) % teacherOptions.length
        ];
      const createdAt = `2026-09-${25 + reviewIndex} ${9 + reviewIndex}:30`;
      questions.push({
        id: `Q-${pad(index)}`,
        code: `DS-${courseIndex + 1}${pad(index, 3)}`,
        course,
        type: type as QuestionType,
        ...content,
        stem: `${content.stem}（教师新提交）`,
        score: typeScore[type as QuestionType],
        difficulty: reviewIndex === 2 ? "hard" : "medium",
        chapter: topic.chapter,
        knowledgePoint: topic.name,
        tags: [topic.chapter, "新题待审"],
        authorId: teacher.id,
        authorName: teacher.name,
        source: "教师原创",
        status: "pending",
        reviewComment: "",
        reviewerName: "",
        reviewedAt: "",
        usedCount: 0,
        lastUsedAt: "",
        recentExamRound: 0,
        similarityRisk: 66 + courseIndex * 3 + reviewIndex,
        createdAt,
        updatedAt: createdAt
      });
      index += 1;
    });
  });
  return questions;
}

export function createDefaultConfig(): PaperGenerateConfig {
  const course = courseConfigs[0];
  return {
    name: "2026 年秋季 Python 程序设计期中考试",
    course: course.name,
    examType: "期中考试",
    targetMajor: course.major,
    targetClasses: [...course.classes],
    duration: 90,
    totalScore: 100,
    paperCount: 2,
    chapters: [...course.chapters],
    difficultyRatio: { easy: 30, medium: 50, hard: 20 },
    excludeRecentCount: 0,
    minAuthorCount: 4,
    similarityThreshold: 90,
    blueprint: [
      { type: "single", count: 4, score: 2 },
      { type: "multiple", count: 4, score: 4 },
      { type: "judge", count: 4, score: 2 },
      { type: "fill", count: 4, score: 4 },
      { type: "short", count: 3, score: 8 },
      { type: "comprehensive", count: 2, score: 14 }
    ]
  };
}

function hashText(value: string) {
  let hash = 2166136261;
  for (let i = 0; i < value.length; i += 1) {
    hash ^= value.charCodeAt(i);
    hash = Math.imul(hash, 16777619);
  }
  return Math.abs(hash >>> 0)
    .toString(16)
    .toUpperCase()
    .padStart(8, "0");
}

function samplePaper(
  questions: ExamQuestion[],
  config: PaperGenerateConfig,
  versionIndex: number
) {
  const selected: PaperQuestion[] = [];
  let order = 1;
  config.blueprint.forEach((rule, sectionOrder) => {
    const candidates = questions
      .filter(item => item.course === config.course && item.type === rule.type)
      .sort((a, b) => a.code.localeCompare(b.code));
    const rotated = candidates
      .slice(versionIndex)
      .concat(candidates.slice(0, versionIndex));
    rotated.slice(0, rule.count).forEach(question => {
      selected.push({
        ...question,
        options: [...question.options],
        answer: [...question.answer],
        tags: [...question.tags],
        order,
        assignedScore: rule.score,
        sectionOrder
      });
      order += 1;
    });
  });
  return selected;
}

export function createSeedTasks(questions: ExamQuestion[]): PaperTask[] {
  const config = createDefaultConfig();
  const generatedAt = "2026-09-27 15:36";
  const papers = [0, 1].map(versionIndex => {
    const version = String.fromCharCode(65 + versionIndex);
    const selected = samplePaper(questions, config, versionIndex);
    return {
      id: `PAPER-DEMO-${version}`,
      version,
      code: `SJ-20260927-${version}`,
      title: `${config.name}（${version}卷）`,
      questions: selected,
      totalScore: selected.reduce((sum, item) => sum + item.assignedScore, 0),
      fingerprint: `SHA-${hashText(selected.map(item => item.id).join("|"))}`,
      generatedAt
    };
  });
  return [
    {
      id: "TASK-DEMO-001",
      code: "ZJ-20260927-001",
      name: config.name,
      config,
      status: "sealed",
      papers,
      securityChecks: [
        {
          key: "score",
          name: "分值校验",
          passed: true,
          value: "100 / 100 分",
          detail: "所有版本总分均与组卷规则一致。"
        },
        {
          key: "author",
          name: "出题人分散度",
          passed: true,
          value: "8 位教师",
          detail: "达到至少 4 位出题教师的安全要求。"
        },
        {
          key: "similarity",
          name: "相似题风险",
          passed: true,
          value: "最高 88%",
          detail: "未超过当前规则阈值 90%。"
        },
        {
          key: "coverage",
          name: "知识点覆盖",
          passed: true,
          value: "5 / 5 章节",
          detail: "已覆盖所选全部章节。"
        },
        {
          key: "version",
          name: "多卷差异度",
          passed: true,
          value: "替换 6 道",
          detail: "A/B 卷保持同一蓝图并使用不同随机种子。"
        }
      ],
      riskLevel: "low",
      creatorId: "academic_office",
      creatorName: "教务科·刘老师",
      generationRound: 1,
      createdAt: "2026-09-27 15:32",
      generatedAt,
      sealedAt: "2026-09-27 16:05",
      deliveredAt: ""
    }
  ];
}

export function createSeedLogs(): SecurityLog[] {
  return [
    {
      id: "LOG-DEMO-003",
      taskId: "TASK-DEMO-001",
      taskCode: "ZJ-20260927-001",
      paperVersion: "A",
      action: "preview_paper",
      operatorId: "academic_office",
      operatorName: "教务科·刘老师",
      roleName: "教务科",
      operatedAt: "2026-09-27 16:01",
      ip: "10.20.8.16",
      result: "success",
      detail: "完成二次确认后预览 A 卷，页面已添加动态水印。"
    },
    {
      id: "LOG-DEMO-002",
      taskId: "TASK-DEMO-001",
      taskCode: "ZJ-20260927-001",
      paperVersion: "",
      action: "seal",
      operatorId: "academic_office",
      operatorName: "教务科·刘老师",
      roleName: "教务科",
      operatedAt: "2026-09-27 16:05",
      ip: "10.20.8.16",
      result: "success",
      detail: "确认所有安全检查通过，任务已密封。"
    },
    {
      id: "LOG-DEMO-001",
      taskId: "TASK-DEMO-001",
      taskCode: "ZJ-20260927-001",
      paperVersion: "A/B",
      action: "generate",
      operatorId: "academic_office",
      operatorName: "教务科·刘老师",
      roleName: "教务科",
      operatedAt: "2026-09-27 15:36",
      ip: "10.20.8.16",
      result: "success",
      detail: "依据组卷规则生成 2 套试卷，完整性校验通过。"
    }
  ];
}
