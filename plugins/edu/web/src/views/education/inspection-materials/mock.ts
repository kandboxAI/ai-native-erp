/**
 * 迎检资料模块的静态选项常量。
 *
 * 说明：本文件原承载 Mock 种子数据，现已接入后端真实接口（`@/api/inspectionMaterials`），
 * 仅保留与业务无关的静态下拉选项，供页面直接引用。
 */
import type { InspectionType } from "./types";

export const inspectionTypeOptions: Array<{
  label: string;
  value: InspectionType;
  description: string;
}> = [
  {
    label: "开学工作检查",
    value: "opening",
    description: "围绕开学条件、教学秩序、安全后勤等材料开展检查"
  },
  {
    label: "期末年度考核",
    value: "annual",
    description: "汇总年度制度、过程台账、总结和成效材料"
  },
  {
    label: "专项督导",
    value: "special",
    description: "按专项要求灵活配置指标和资料目录"
  },
  {
    label: "办学质量检查",
    value: "quality",
    description: "聚焦规范办学、人才培养质量与治理能力"
  }
];

export const departmentOptions = [
  "校长办公室",
  "教务科",
  "学生科",
  "安全保卫科",
  "总务科",
  "财务科",
  "党支部",
  "招生就业科"
];
