import type { AiPresetQuestion } from "@/utils/aiPageContext";

export const tuitionQuestions: readonly AiPresetQuestion[] = [
  {
    key: "tuition_collection",
    label: "分析学费实收情况",
    prompt:
      "请根据学费实收卡片快照中的统计范围、实收金额和更新时间，分析当前学费实收情况并说明统计口径。仅依据已有数据作出结论；如需进一步核验，通过有权限的受控接口查询，数据不足时明确说明。",
  },
  {
    key: "tuition_received_trend",
    label: "学费实收的变化趋势如何？",
    prompt:
      "请分析当前统计范围内学费实收的变化趋势。卡片快照只包含一个时点的实收汇总，趋势需要通过有权限的受控接口查询分期实收数据；不能根据单一金额推断增长或下降，无法取得数据时明确说明。",
  },
  {
    key: "tuition_received_scope",
    label: "这个实收金额的统计口径是什么？",
    prompt:
      "请说明学费实收卡片金额的统计范围、单位及更新时间，必要时通过有权限的受控接口核验统计定义。不根据实收金额推算应收、未收、收缴率或学费单数，缺少依据时明确说明。",
  },
];
