import type { MesOrderDefinition, MesCuttingLine } from "@plugins/mes/web/src/api/mes";

export type OperationDefinition = MesOrderDefinition["operations"][number];
let nextKey = 0;
export function operation(index: number) {
  return {
    key: ++nextKey,
    process_id: null as string | null,
    equipment_id: null as string | null,
    requirement_id: null as string | null,
    operation_no: String(index * 10),
    operation_name: "",
    work_center_name: "",
    workstation_name: "",
    assigned_user_id: "",
    planned_quantity: undefined as number | undefined,
    standard_minutes_per_unit: undefined as number | null | undefined,
    operation_description: "",
    assigned_user_name: "",
    purchase_kind_key: null as "semi" | "blank" | null,
    purchase_lines: [] as MesCuttingLine[],
    purchase_source_key: null as string | null,
    purchase_usage: null as number | null,
    purchase_unit_code: null as string | null,
    purchase_material: null as string | null,
    purchase_specification: null as string | null,
    is_quality_required: false,
  };
}

export type OperationDraft = ReturnType<typeof operation>;
export type OperationForm = {
  material_name_snapshot?: string | null;
  org_id: string;
  product_item_id: string;
  planned_quantity: number;
  process_template_id: string | null;
  process_template_version_snapshot: number | null;
  operations: OperationDraft[];
};
export function operationDrafts(rows: OperationDefinition[]) {
  return rows.map((row, index) => ({
    ...operation(index + 1),
    ...row,
    assigned_user_id: row.assigned_user_id || "",
    assigned_user_name: row.assigned_user_name || "",
    work_center_name: row.work_center_name || "",
    workstation_name: row.workstation_name || "",
    operation_description: row.operation_description || "",
  }));
}
export function operationPayload(
  rows: OperationDefinition[],
): OperationDefinition[] {
  const numbers = new Set<string>();
  return rows.map((row, index) => {
    const no = row.operation_no.trim(),
      name = row.operation_name.trim();
    if (!no || !name) throw Error(`请补全第 ${index + 1} 道工序的编号和名称`);
    if (numbers.has(no)) throw Error("工序编号不能重复");
    numbers.add(no);
    if (row.purchase_kind_key && row.purchase_lines?.length) {
      for (const [i, line] of row.purchase_lines.entries()) {
        if (!line.material?.trim() || !line.usage || !line.unit_code)
          throw Error(`请补全第 ${i + 1} 行下料材料、单件用量和单位`);
      }
    } else if (row.purchase_kind_key && row.purchase_source_key) {
      if (!row.purchase_unit_code || !row.purchase_usage)
        throw Error(`请补全第 ${index + 1} 道工序的单件用量和下料单位`);
      if (row.purchase_source_key !== "main" && !row.purchase_material?.trim())
        throw Error(`请补全第 ${index + 1} 道工序的下料材料`);
    }
    if (
      row.planned_quantity != null &&
      (!Number.isFinite(row.planned_quantity) || row.planned_quantity <= 0)
    )
      throw Error("工序计划数量须为正数");
    if (
      row.standard_minutes_per_unit != null &&
      (!Number.isFinite(row.standard_minutes_per_unit) ||
        row.standard_minutes_per_unit <= 0)
    )
      throw Error("单件工时须为正数");
    return {
      operation_no: no,
      operation_name: name,
      process_id: row.process_id || null,
      equipment_id: row.equipment_id || null,
      requirement_id: row.requirement_id || null,
      planned_quantity: row.planned_quantity || undefined,
      standard_minutes_per_unit: row.standard_minutes_per_unit ?? null,
      work_center_name: row.work_center_name?.trim() || undefined,
      workstation_name: row.workstation_name?.trim() || undefined,
      assigned_user_id: row.assigned_user_id || undefined,
      assigned_user_name: row.assigned_user_id
        ? row.assigned_user_name || undefined
        : undefined,
      purchase_kind_key: row.purchase_kind_key || null,
      purchase_lines: row.purchase_kind_key ? row.purchase_lines?.map(line => ({
        ...line, material: line.material?.trim() || null,
        specification: line.specification?.trim() || null,
      })) : [],
      purchase_material: row.purchase_kind_key ? row.purchase_material?.trim() || null : null,
      purchase_source_key: row.purchase_kind_key ? row.purchase_source_key || null : null,
      purchase_usage: row.purchase_kind_key ? row.purchase_usage ?? null : null,
      purchase_unit_code: row.purchase_kind_key ? row.purchase_unit_code || null : null,
      purchase_specification: row.purchase_kind_key ? row.purchase_specification?.trim() || null : null,
      is_quality_required: row.purchase_kind_key
        ? row.purchase_lines?.length ? row.purchase_lines.some(m => m.is_quality_required) : row.purchase_kind_key === "semi"
        : (row.is_quality_required ?? false),
      operation_description: row.operation_description?.trim() || undefined,
    };
  });
}
