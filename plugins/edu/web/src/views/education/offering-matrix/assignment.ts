import type { MatrixRecord } from "../../../api/educationOfferingMatrix";

export function assignmentRows(
  document: MatrixRecord,
  choices: MatrixRecord,
): MatrixRecord[] {
  const classes = new Map(
    (choices.classes || []).map((c: MatrixRecord) => [c.id, c]),
  );
  return (document.classes || []).flatMap((row: MatrixRecord) =>
    row.cells
      .filter((cell: MatrixRecord) => cell.weekly_periods > 0)
      .map((cell: MatrixRecord) => {
        const klass = classes.get(row.class_id) as MatrixRecord | undefined;
        return {
          key: `${row.row_no}:${cell.column_no}`,
          row,
          cell,
          class_name: klass?.name || row.source_class_name,
          grade_level: klass?.grade_level,
        };
      }),
  );
}

export function assignmentLoads(
  document: MatrixRecord,
  choices: MatrixRecord,
): Map<string, number> {
  const rows = assignmentRows(document, choices),
    totals = new Map<string, number>();
  const keys = new Set(
    (document.classes || []).flatMap((row: MatrixRecord) =>
      row.cells.map(
        (cell: MatrixRecord) =>
          `${row.class_id}:${cell.course_id}:${cell.class_major_id || ""}`,
      ),
    ),
  );
  for (const item of choices.existing_offerings || []) {
    if (
      item.teacher_id &&
      !keys.has(
        `${item.class_id}:${item.course_id}:${item.class_major_id || ""}`,
      )
    )
      totals.set(
        item.teacher_id,
        (totals.get(item.teacher_id) || 0) + Number(item.weekly_periods),
      );
  }
  for (const { cell } of rows)
    if (cell.teacher_id)
      totals.set(
        cell.teacher_id,
        (totals.get(cell.teacher_id) || 0) + Number(cell.weekly_periods),
      );
  return totals;
}

/** 一个授课对象只有一个主讲；调整某教师时，取消的班级回到待分配。 */
export function applyAssignment(
  rows: MatrixRecord[],
  teacherId: string,
  keys: string[],
  editingTeacherId = "",
) {
  const selected = new Set(keys);
  for (const item of rows) {
    if (selected.has(item.key)) item.cell.teacher_id = teacherId;
    else if (editingTeacherId && item.cell.teacher_id === editingTeacherId)
      item.cell.teacher_id = null;
  }
}
