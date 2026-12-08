import type { AiPresetQuestion } from "@/utils/aiPageContext";

export const studentQuestions: readonly AiPresetQuestion[] = [
  {
    key: "student_insurance",
    label: "购买了学平险的学生多少个？没有购买的多少个？",
    prompt:
      "请通过有权限的受控接口，统计学生档案中购买了学平险和没有购买学平险的学生各多少人，说明查询范围和统计口径。未填写或无法确认的记录单独说明，不直接算作未购买；无法查询时明确说明，不根据当前页记录推算总人数。"
  },
  {
    key: "student_without_registration",
    label: "哪些学生还没有学籍？",
    prompt:
      "请通过有权限的受控接口，查询学生档案中哪些学生还没有学籍，列出有权限查看的学生及所在班级，并说明判断依据、查询范围和总人数。先核实学籍字段的业务含义，不将未填写或未知状态直接认定为没有学籍；无法查询时明确说明。"
  }
];
