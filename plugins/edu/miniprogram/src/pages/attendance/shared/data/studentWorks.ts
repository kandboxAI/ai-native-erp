export type LinkedStudent = {
  id: string;
  name: string;
  className: string;
  major: string;
  avatarColor: string;
};

export type StudentWorkMaterial = {
  id: string;
  name: string;
  type: string;
  sizeLabel: string;
};

export type PublishedStudentWork = {
  id: string;
  title: string;
  studentId: string;
  studentName: string;
  className: string;
  major: string;
  instructor: string;
  publishedAt: string;
  description: string;
  score: number;
  comment: string;
  coverTitle: string;
  coverSubtitle: string;
  coverMark: string;
  coverGradient: string;
  materials: StudentWorkMaterial[];
};

/** 当前 mock 家长“演示人员48”绑定的两名学生。 */
export const linkedStudents: LinkedStudent[] = [
  {
    id: "EDU-STU-0001",
    name: "演示人员42",
    className: "2024级跨境电子商务1班",
    major: "跨境电子商务",
    avatarColor: "#8158e6",
  },
  {
    id: "EDU-STU-0002",
    name: "林浩然",
    className: "2024级跨境电子商务1班",
    major: "跨境电子商务",
    avatarColor: "#1769e0",
  },
];

/** 与 PC 端预置已发布数据保持内容一致；本阶段不做跨端实时同步。 */
export const publishedStudentWorks: PublishedStudentWork[] = [
  {
    id: "WORK-202609-001",
    title: "国潮茶礼跨境视觉方案",
    studentId: "EDU-STU-0001",
    studentName: "演示人员42",
    className: "2024级跨境电子商务1班",
    major: "跨境电子商务",
    instructor: "班主任演示",
    publishedAt: "2026-09-18 15:20",
    description:
      "围绕中国茶礼文化完成品牌定位、礼盒视觉和海外电商详情页设计，突出东方审美与年轻化表达。",
    score: 95,
    comment:
      "主题完整，色彩和信息层级处理成熟，能够结合目标市场调整视觉表达。建议继续补充海外用户测试结果。",
    coverTitle: "国潮茶礼",
    coverSubtitle: "品牌视觉与跨境详情页设计",
    coverMark: "茶",
    coverGradient: "linear-gradient(135deg, #8158e6 0%, #eb7395 100%)",
    materials: [
      { id: "M-001", name: "商品主图.zip", type: "图片", sizeLabel: "18.6 MB" },
      {
        id: "M-002",
        name: "海外详情页.pdf",
        type: "文档",
        sizeLabel: "6.2 MB",
      },
      { id: "M-003", name: "推广文案.docx", type: "文档", sizeLabel: "820 KB" },
    ],
  },
  {
    id: "WORK-202609-002",
    title: "秋日校园商品摄影",
    studentId: "EDU-STU-0001",
    studentName: "演示人员42",
    className: "2024级跨境电子商务1班",
    major: "跨境电子商务",
    instructor: "周晓敏",
    publishedAt: "2026-09-10 10:05",
    description:
      "选取校园文创产品完成自然光商品拍摄，并制作适用于移动端商城的系列陈列图。",
    score: 89,
    comment: "画面氛围自然，构图稳定。部分产品细节还可通过补光进一步强化。",
    coverTitle: "秋日校园",
    coverSubtitle: "商品摄影与场景化陈列",
    coverMark: "摄",
    coverGradient: "linear-gradient(135deg, #dc8b38 0%, #f1c453 100%)",
    materials: [
      { id: "M-004", name: "精修主图.zip", type: "图片", sizeLabel: "25.1 MB" },
      { id: "M-005", name: "拍摄清单.xlsx", type: "表格", sizeLabel: "96 KB" },
    ],
  },
  {
    id: "WORK-202609-003",
    title: "直播间智能补光装置",
    studentId: "EDU-STU-0002",
    studentName: "林浩然",
    className: "2024级跨境电子商务1班",
    major: "跨境电子商务",
    instructor: "王志远",
    publishedAt: "2026-09-16 09:40",
    description:
      "针对小型直播间光线不稳定的问题，设计可调色温补光装置并完成商品展示效果对比。",
    score: 92,
    comment:
      "问题定位准确，原型完成度高，测试数据清晰。可进一步优化设备走线和便携性。",
    coverTitle: "智能补光",
    coverSubtitle: "直播设备改造与商品展示",
    coverMark: "光",
    coverGradient: "linear-gradient(135deg, #1769e0 0%, #20b9ad 100%)",
    materials: [
      { id: "M-006", name: "装置演示.mp4", type: "视频", sizeLabel: "42.8 MB" },
      { id: "M-007", name: "结构说明.pdf", type: "文档", sizeLabel: "3.4 MB" },
    ],
  },
  {
    id: "WORK-202609-004",
    title: "校园文创直播策划",
    studentId: "EDU-STU-0002",
    studentName: "林浩然",
    className: "2024级跨境电子商务1班",
    major: "跨境电子商务",
    instructor: "班主任演示",
    publishedAt: "2026-09-08 16:10",
    description:
      "为校园开放日策划文创产品直播活动，完成选品、脚本、场景布置及复盘。",
    score: 90,
    comment:
      "流程组织完整，直播节奏和产品卖点结合较好。复盘部分可增加转化漏斗分析。",
    coverTitle: "文创直播",
    coverSubtitle: "直播脚本与商品转化设计",
    coverMark: "播",
    coverGradient: "linear-gradient(135deg, #ef6c56 0%, #f39b43 100%)",
    materials: [
      { id: "M-008", name: "直播脚本.docx", type: "文档", sizeLabel: "1.1 MB" },
      { id: "M-009", name: "复盘数据.xlsx", type: "表格", sizeLabel: "126 KB" },
    ],
  },
];

export function worksOfStudent(studentId: string) {
  return publishedStudentWorks.filter((item) => item.studentId === studentId);
}

export function studentWorkById(id: string) {
  return publishedStudentWorks.find((item) => item.id === id);
}
