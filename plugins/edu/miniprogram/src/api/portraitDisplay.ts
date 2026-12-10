import { computed } from "vue";
import type { ArchiveRow, PortraitDetail, PortraitVersion } from "./studentPortrait";

type ArchiveCard = {
  title: string;
  empty?: string;
  rows: { title: string | number | null | undefined; meta: string; failed?: boolean }[];
};

function formatMoney(value: unknown) {
  return Number(value || 0).toLocaleString("zh-CN", {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

function feeDate(value: unknown) {
  if (value == null || value === "") return "";
  const text = String(value);
  return text.length >= 10 ? text.slice(0, 10) : text;
}

export function usePortraitArchive(readDetail: () => PortraitDetail | undefined, full = false) {
  const student = computed(() => readDetail()?.student);
  const archive = computed(() => readDetail()?.sections ?? {});
  const canViewFees = computed(() => Boolean(readDetail()?.can_view_fees));
  const studentFacts = computed(() => {
    const value = student.value;
    if (!value) return [];
    return [
      { label: "年级", value: value.cohort ? `${value.cohort}级` : "" },
      { label: "入学日期", value: value.joining_date },
      { label: "住宿类型", value: value.residence_type },
      { label: "班主任", value: value.head_teacher_name },
      { label: "监护人", value: value.guardians?.filter(Boolean).join("、") },
      { label: "联系电话", value: value.student_mobile_number },
    ].filter(fact => fact.value);
  });
  function rowText(row: ArchiveRow, keys: string[]) {
    return keys.map(key => row[key]).filter(value => value != null && value !== "").join(" · ");
  }

  const metrics = computed(() => {
    const { attendance = [], grades = [], certificates = [], skills = [], employment = [] } = archive.value;
    const scores = grades.slice(0, 6).map(row => row.total_score == null ? NaN : Number(row.total_score)).filter(Number.isFinite);
    return [
      { title: "出勤率", value: attendance.length ? `${Math.round(attendance.filter(row => row.status === "出勤").length / attendance.length * 100)}%` : "—" },
      { title: "学业均分", value: scores.length ? `${Math.round(scores.reduce((sum, score) => sum + score, 0) / scores.length)} 分` : "—" },
      { title: "证书技能", value: `${certificates.length + skills.length} 项` },
      { title: "就业状态", value: employment[0]?.status || "未登记" },
    ];
  });
  const activities = computed(() => {
    const { recent_interviews = [], attendance = [], leaves = [], certificates = [], employment = [] } = archive.value;
    return [
      ...recent_interviews.map(row => ({ title: row.title, date: row.date, meta: "访谈 · 班务日志" })),
      ...attendance.filter(row => row.status !== "出勤").map(row => ({ title: row.status, date: row.date, meta: rowText(row, ["student_group", "remark"]) })),
      ...leaves.map(row => ({ title: row.reason || "请假", date: row.from_date, meta: rowText(row, ["status", "to_date"]) })),
      ...certificates.map(row => ({ title: row.title, date: row.issue_date, meta: rowText(row, ["issuer", "level"]) })),
      ...employment.map(row => ({ title: rowText(row, ["company", "position"]), date: row.start_date, meta: String(row.status || "") })),
    ].sort((a, b) => String(b.date || "").localeCompare(String(a.date || ""))).slice(0, 10);
  });
  const spendings = computed(() => {
    if (!canViewFees.value) return [];
    return (archive.value.fees || [])
      .map(row => {
        const outstanding = Number(row.outstanding_amount || 0);
        const paid = outstanding <= 0;
        const total = Number(row.grand_total || 0);
        return {
          title: `${row.item_name || "学费"} · ${formatMoney(total)} · ${
            paid ? "已缴清" : `欠费 ${formatMoney(outstanding)}`
          }`,
          date: feeDate(row.bill_date),
          meta: [
            row.period_label,
            row.bill_no,
            `实收 ${formatMoney(row.paid_amount)}`,
          ]
            .filter(value => value != null && value !== "")
            .join(" · "),
        };
      })
      .sort((a, b) => String(b.date || "").localeCompare(String(a.date || "")))
      .slice(0, 10);
  });

  const archiveCards = computed<ArchiveCard[]>(() => {
    const { grades = [], dormChecks = [], disciplines = [], honors = [], certificates = [], skills = [], posts = [],
      attendance = [], leaves = [], employment = [], recent_interviews = [] } = archive.value;
    const entries = (rows: ArchiveRow[], title: string, fields: string[]) => rows.map(row => ({ title: row[title], meta: rowText(row, fields) }));
    const spendingCard = {
      title: "最近花销",
      empty: canViewFees.value ? "暂无花销记录" : "暂无收费查看权限",
      rows: spendings.value.map(row => ({
        title: row.title,
        meta: [row.date, row.meta].filter(Boolean).join(" · "),
      })),
    };
    return [
      { title: "最近成绩", rows: (full ? grades : grades.slice(0, 6)).map(row => {
        const score = row.total_score == null || String(row.total_score).trim() === "" ? NaN : Number(row.total_score);
        const fullScore = Number(row.maximum_score) || 100;
        return { title: row.course, meta: rowText(row, ["assessment_group", "total_score"]),
          failed: Number.isFinite(score) && score < fullScore * 0.6 };
      }) },
      ...(full ? [
        { title: "考勤", rows: entries(attendance, "status", ["date", "student_group", "remark"]) },
        { title: "请假", rows: entries(leaves, "reason", ["from_date", "to_date", "status"]) },
        { title: "访谈记录", rows: entries(recent_interviews, "title", ["date"]) },
        { title: "就业记录", rows: entries(employment, "company", ["position", "start_date", "status"]) },
        spendingCard,
      ] : [
        { title: "最近动态", rows: activities.value.map(row => ({ title: row.title, meta: [row.date, row.meta].filter(Boolean).join(" · ") })) },
        spendingCard,
      ]),
      { title: "查寝", rows: entries(dormChecks, "status", ["date", "building", "room", "bed_no", "inspector", "note"]) },
      { title: "违纪", rows: entries(disciplines, "title", ["level", "date", "status", "note"]) },
      { title: "荣誉", rows: entries(honors, "title", ["honor_level", "awarded_date", "issuer", "note"]) },
      { title: "证书与技能", rows: [...entries(certificates, "title", ["category", "issue_date", "status", "level", "issuer"]), ...entries(skills, "title", ["assessment_date", "level", "note"])] },
      { title: "班级职位", rows: entries(posts.filter(row => row.post_kind === "class"), "title", ["org_name", "valid_from", "valid_to", "note"]) },
      { title: "学校部门职位", rows: entries(posts.filter(row => row.post_kind === "department"), "title", ["org_name", "valid_from", "valid_to", "note"]) },
    ];
  });
  return { studentFacts, metrics, archiveCards };
}

export function portraitGrowthSections(version: PortraitVersion | null | undefined) {
  return [
    { title: "已形成优势", kind: "strength", itemKind: "strength", empty: "暂无优势评价" },
    { title: "下一步成长建议", kind: "plan", itemKind: "task", empty: "暂无成长建议" },
  ].map(section => ({
    ...section,
    items: (version?.items ?? []).filter(item => item.item_kind_key === section.itemKind)
      .sort((a, b) => a.sort_no - b.sort_no).map(item => item.content),
  }));
}
