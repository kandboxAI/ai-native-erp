import type { SolveResult } from "@plugins/edu/web/src/api/educationScheduling";

export type SolveProblem = {
  offering_no: string;
  class_name?: string;
  course_name?: string;
  reason: string;
  detail?: string;
};

type Solution = { explanation: string; steps: string[]; entries: string[] };
const offerings = "开课计划";
const rooms = "教室场地";
const profiles = "教师排课配置";
const timetable = "课表编制";
const slots = "作息节次";

export const solutionEntries: Record<string, string> = {
  [offerings]: "/education/course-offerings",
  [rooms]: "/education/rooms",
  [profiles]: "/education/teacher-schedule-profiles",
  [timetable]: "/education/timetable",
  [slots]: "/education/time-slots",
};

const solutions: Record<string, Solution> = {
  "没有满足条件的场地（类型或容量）": {
    explanation:
      "系统找不到同时满足固定场地、启用状态、场地类型和人数要求的场地。线下合班还必须共用能容纳合班总人数的同一场地。",
    steps: [
      "在开课计划中检查“固定场地”和“是否需要上机/实训场地”。指定固定场地后，系统不会自行改选其他场地。",
      "在教室场地中核对该场地是否启用、类型是否符合课程要求、容量是否足够；需要上机/实训的课程使用机房或实训室。",
      "线下合班按各授课对象合计人数检查容量，并确保组内各计划可使用同一场地；不需要合班时再调整联班配置。",
      "按实际情况选择合适场地或修正资料，保存后返回课表编制重新试算。",
    ],
    entries: [offerings, rooms],
  },
  没有满足硬约束的时段: {
    explanation:
      "本轮试算未找到同时满足班级、教师、场地、可用时间及连排要求的位置，不等于已经证明无法排出完整课表。",
    steps: [
      "先查看下方本课程的拦截线索和相关诊断，优先处理已指出的资源缺口。",
      "在课表编制中切换班级、教师和场地视图，核对已有课程占用；手工课块不会被自动移动。",
      "在教师排课配置中核对每周最多课时，并通过操作栏查看教师不可排时间。",
      "核对开课计划的连排节数，以及作息节次是否有足够的连续教学时段；普通课程不能使用早读或活动节次补足课时。",
      "调整实际存在的冲突后重新试算；如需替换旧自动条目，先核对试算范围和替换选项。",
    ],
    entries: [timetable, profiles, offerings, slots],
  },
  "联班组的课程、教师、周课时或协助教师配置冲突": {
    explanation:
      "同一联班组中的计划存在不一致或教师角色冲突，不能作为同一个课块安排。",
    steps: [
      "在开课计划中按联班组编号查找组内全部计划，核对课程、主讲教师、周课时和授课方式是否一致。",
      "线上联班中，各班的协助教师不能重复，主讲教师也不能同时担任组内协助教师。",
      "如果这些课程本来就需要分别上课，应调整联班组编号或授课方式；保存后重新试算。",
    ],
    entries: [offerings],
  },
  联班数量超过教师配置上限: {
    explanation: "线上联班组的计划数量超过了主讲教师配置的“最多线上班级数”。",
    steps: [
      "在开课计划中按联班组编号核对参与线上联班的班级数量和主讲教师。",
      "在教师排课配置中找到该教师，核对“最多线上班级数”。",
      "根据实际教学安排修正上限或拆分联班组、调整任课教师，再重新试算。",
    ],
    entries: [offerings, profiles],
  },
  "剩余上机课时不足两节，无法满足连排要求": {
    explanation:
      "上机/实训课程要求至少两节连排，但本次尚未排入的课时只剩一节。",
    steps: [
      "在开课计划中核对周课时、上机/实训要求和连排节数，确认录入符合实际教学安排。",
      "在课表编制中检查该课程已有课块，必要时调整已有课块组合，避免最后只剩一节。",
      "保存后重新试算；不要为了通过校验随意增加教学课时。",
    ],
    entries: [offerings, timetable],
  },
  开课计划未确认: {
    explanation: "该计划尚未处于“已确认”状态，本次跳过，没有参与自动排课。",
    steps: [
      "进入开课计划，核对班级、课程、任课教师和课时等资料。",
      "确认资料正确后，将状态设为“已确认”，保存并重新试算。",
    ],
    entries: [offerings],
  },
  未填写周课时: {
    explanation:
      "该计划未填写周课时，系统无法确定每周需要安排多少节，因此跳过。",
    steps: [
      "进入开课计划，按教学安排填写周课时，注意区分周课时与总课时。",
      "核对连排要求和任课信息，保存后重新试算。",
    ],
    entries: [offerings],
  },
  尚未指定主讲教师: {
    explanation:
      "系统没有找到该计划在本次排课计算日期有效的主讲任课关系，因此跳过。",
    steps: [
      "进入开课计划，为该课程指定主讲教师。",
      "若已配置教师，请核对任课关系的有效日期是否覆盖排课计算日期，保存后重新试算。",
    ],
    entries: [offerings],
  },
};

const clues: Array<[string, string]> = [
  [
    "班级时间冲突",
    "班级冲突：检查本班已有课程；整班课程也会占用班内各专业分组的时间。",
  ],
  [
    "教师时间冲突",
    "教师冲突：核对主讲及协助教师在其他班级的课程，必要时调整任课或已有课块。",
  ],
  ["场地时间冲突", "场地冲突：检查固定场地或可用场地在同一时段的占用情况。"],
  [
    "教师该时段不可排课",
    "不可排时间：在教师排课配置的操作栏进入教师不可排时间，核对所属学期和节次。",
  ],
  [
    "教师周课时超过配置上限",
    "周课时上限：核对教师每周最多课时和任课总量；调高上限不会增加实际可用教学时段。",
  ],
  [
    "普通课程不能占用早读或活动节次",
    "节次限制：核对作息中真正的教学节次，不能将早读或活动时段直接当作普通课程空位。",
  ],
  [
    "场地类型不匹配",
    "场地类型：核对场地是否有效启用；上机/实训课程需要机房或实训室。",
  ],
  [
    "场地容量不足",
    "容量不足：核对实际授课人数；线下合班使用合班总人数，不能只看单个班的人数。",
  ],
];

export function buildSolveSolution(
  problem: SolveProblem,
  diagnostics: SolveResult["diagnostics"] = [],
) {
  const solution = solutions[problem.reason] || {
    explanation:
      "请根据本次试算返回的原因和诊断，核对该计划的教学资料及资源安排。",
    steps: [
      "先核对开课计划的状态、课时、任课、联班及固定场地配置。",
      "结合课表中的已有占用和教师排课配置排查；资料修改后重新试算。",
    ],
    entries: [offerings, timetable, profiles],
  };
  return {
    ...solution,
    clues: clues
      .filter(([text]) => problem.detail?.includes(text))
      .map(([, advice]) => advice),
    diagnostics: diagnostics.filter((issue) =>
      issue.offering_nos?.includes(problem.offering_no),
    ),
    generalDiagnostics: diagnostics.filter(
      (issue) => !issue.offering_nos?.length,
    ),
  };
}
