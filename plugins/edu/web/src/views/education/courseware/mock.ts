import { reactive } from "vue";

export type CoursewareFileType = "ppt" | "pdf" | "word" | "image" | "video";

export interface CoursewareSlide {
  eyebrow: string;
  title: string;
  body: string;
  points: string[];
}

export interface CoursewareClassOption {
  id: string;
  name: string;
  grade: string;
  teacherIds: string[];
}

export interface CoursewareItem {
  id: string;
  name: string;
  fileName: string;
  fileType: CoursewareFileType;
  extension: string;
  size: number;
  courseName: string;
  description: string;
  uploaderId: string;
  uploaderName: string;
  uploadedAt: string;
  sharedClassIds: string[];
  pageCount: number;
  slides: CoursewareSlide[];
}

export const coursewareClasses: CoursewareClassOption[] = [
  {
    id: "2024-CBEC-01",
    name: "2024级跨境电子商务1班",
    grade: "2024级",
    teacherIds: ["current-teacher", "zhangmin", "liuqian"]
  },
  {
    id: "2024-CBEC-02",
    name: "2024级跨境电子商务2班",
    grade: "2024级",
    teacherIds: ["current-teacher", "liuqian"]
  },
  {
    id: "2025-DM-01",
    name: "2025级数字媒体1班",
    grade: "2025级",
    teacherIds: ["wangfang"]
  },
  {
    id: "2025-ACC-01",
    name: "2025级会计事务1班",
    grade: "2025级",
    teacherIds: ["chenxiaofeng"]
  }
];

const languageSlides: CoursewareSlide[] = [
  {
    eyebrow: "语文 · 第一单元",
    title: "走近诗歌：在意象中读懂情感",
    body: "诗歌用高度凝练的语言，借助意象、节奏和留白构建独特的情感世界。",
    points: ["从题目和作者切入", "圈画反复出现的意象", "结合语境体会情感变化"]
  },
  {
    eyebrow: "课堂导入",
    title: "同一个“月”，为什么表达不同？",
    body: "月亮既可以指向思乡，也可以承载团圆、孤独和时间流逝等多重含义。",
    points: ["海上生明月", "举头望明月", "明月松间照"]
  },
  {
    eyebrow: "方法指导",
    title: "意象分析三步法",
    body: "先识别具体物象，再观察修饰语与动作，最后回到全诗判断它承载的情感。",
    points: ["找：核心物象", "品：语言色彩", "联：整体情境"]
  },
  {
    eyebrow: "合作探究",
    title: "小组任务：绘制情感曲线",
    body: "以诗句顺序为横轴，以情感强度为纵轴，标注情感发生变化的关键位置。",
    points: ["4人一组", "8分钟完成", "每组1位代表分享"]
  },
  {
    eyebrow: "课堂小结",
    title: "让意象成为理解诗歌的入口",
    body: "读懂意象不是寻找唯一答案，而是用文本证据建立合理、完整的解释。",
    points: ["关注语言", "尊重文本", "表达有据"]
  }
];

const initialCourseware = (): CoursewareItem[] => [
  {
    id: "CW-202609-001",
    name: "古诗词鉴赏：意象与情感",
    fileName: "古诗词鉴赏_意象与情感.pptx",
    fileType: "ppt",
    extension: "PPTX",
    size: 12.8 * 1024 * 1024,
    courseName: "语文",
    description:
      "第一单元古诗词鉴赏课堂课件，包含导入、方法讲解和小组探究任务。",
    uploaderId: "current-teacher",
    uploaderName: "班主任演示",
    uploadedAt: "2026-09-26 15:32",
    sharedClassIds: ["2024-CBEC-01"],
    pageCount: 24,
    slides: languageSlides
  },
  {
    id: "CW-202609-002",
    name: "直播电商项目实训任务书",
    fileName: "直播电商项目实训任务书.pdf",
    fileType: "pdf",
    extension: "PDF",
    size: 4.6 * 1024 * 1024,
    courseName: "电子商务实务",
    description: "直播项目分组、岗位职责、实施流程与过程性评价说明。",
    uploaderId: "current-teacher",
    uploaderName: "班主任演示",
    uploadedAt: "2026-09-25 10:18",
    sharedClassIds: ["2024-CBEC-01", "2024-CBEC-02"],
    pageCount: 18,
    slides: [
      {
        eyebrow: "电子商务实务 · 项目任务",
        title: "直播电商项目实训",
        body: "以真实商品为载体，完成直播策划、脚本设计、现场执行和数据复盘。",
        points: [
          "项目周期：2周",
          "团队规模：5—6人",
          "成果：策划书、直播回放、复盘报告"
        ]
      },
      {
        eyebrow: "任务分工",
        title: "明确角色，协同完成项目",
        body: "每位成员承担明确岗位，同时建立交叉检查机制，保证项目按计划推进。",
        points: ["主播与助播", "运营与场控", "视觉与数据分析"]
      },
      {
        eyebrow: "评价标准",
        title: "过程与结果并重",
        body: "评价覆盖准备质量、协作表现、直播执行和数据复盘四个方面。",
        points: ["过程记录 30%", "现场执行 40%", "成果复盘 30%"]
      }
    ]
  },
  {
    id: "CW-202609-003",
    name: "短视频分镜设计基础",
    fileName: "短视频分镜设计基础.pptx",
    fileType: "ppt",
    extension: "PPTX",
    size: 18.2 * 1024 * 1024,
    courseName: "数字媒体设计",
    description: "分镜头脚本构成、景别设计和镜头衔接案例。",
    uploaderId: "wangfang",
    uploaderName: "演示人员29",
    uploadedAt: "2026-09-24 16:05",
    sharedClassIds: ["2025-DM-01"],
    pageCount: 32,
    slides: [
      {
        eyebrow: "数字媒体设计",
        title: "用分镜讲好一个故事",
        body: "分镜是连接创意与拍摄的可视化语言，它决定信息如何被观众感知。",
        points: ["画面内容", "镜头运动", "声音与时长"]
      },
      {
        eyebrow: "镜头语言",
        title: "景别决定观众看见什么",
        body: "全景交代环境，中景呈现关系，近景与特写强调人物情绪和关键细节。",
        points: ["全景：空间", "中景：动作", "特写：情绪"]
      }
    ]
  },
  {
    id: "CW-202609-004",
    name: "函数与生活中的变化关系",
    fileName: "函数与生活中的变化关系.pdf",
    fileType: "pdf",
    extension: "PDF",
    size: 6.3 * 1024 * 1024,
    courseName: "数学",
    description: "函数概念导入及生活化案例练习。",
    uploaderId: "chenxiaofeng",
    uploaderName: "演示人员44",
    uploadedAt: "2026-09-23 09:40",
    sharedClassIds: [],
    pageCount: 16,
    slides: [
      {
        eyebrow: "数学 · 函数",
        title: "变化的世界与不变的规律",
        body: "当一个量变化时，另一个量按照确定规则随之变化，我们就看到了函数关系。",
        points: ["变量", "对应关系", "定义域"]
      }
    ]
  }
];

export const coursewareSession = reactive({
  items: initialCourseware(),
  localFiles: new Map<string, File>()
});

export function ensureCurrentTeacher(username: string, nickname: string) {
  const demoItems = coursewareSession.items.filter(
    item => item.uploaderId === "current-teacher"
  );
  demoItems.forEach(item => {
    item.uploaderId = username || "current-teacher";
    item.uploaderName = nickname || "当前教师";
  });
}

export function resolveFileType(fileName: string): CoursewareFileType {
  const extension = fileName.split(".").pop()?.toLowerCase() || "";
  if (["ppt", "pptx"].includes(extension)) return "ppt";
  if (extension === "pdf") return "pdf";
  if (["doc", "docx"].includes(extension)) return "word";
  if (["png", "jpg", "jpeg", "webp", "gif"].includes(extension)) return "image";
  return "video";
}

export function createSlides(
  name: string,
  courseName: string
): CoursewareSlide[] {
  return [
    {
      eyebrow: courseName + " · 课堂课件",
      title: name,
      body: "这是本次上传课件的授课预览页。第一阶段使用模拟内容展示授课流程。",
      points: ["明确学习目标", "结合案例讲解", "完成课堂练习"]
    },
    {
      eyebrow: "核心内容",
      title: "知识要点与示例",
      body: "教师可以在一体机上使用上一页、下一页及全屏功能组织课堂教学。",
      points: ["重点概念", "典型案例", "易错提醒"]
    },
    {
      eyebrow: "课堂小结",
      title: "回顾、练习与拓展",
      body: "课后学生可在手机端的课堂课件模块查看教师分享的内容。",
      points: ["回顾关键知识", "完成巩固任务", "准备下节课内容"]
    }
  ];
}

export function formatCoursewareSize(size: number) {
  if (size < 1024 * 1024) return (size / 1024).toFixed(1) + " KB";
  return (size / 1024 / 1024).toFixed(1) + " MB";
}
