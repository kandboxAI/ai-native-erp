export const priceHeaders = ["适用范围", "年级", "专业", "班级", "金额"];
export const templateScopes = [
  { value: "grade", label: "年级" },
  { value: "major", label: "专业" },
  { value: "grade_major", label: "年级与专业" },
  { value: "class", label: "班级" },
];
export function buildPriceTemplate(scope: string, options: any) {
  const label = templateScopes.find((s) => s.value === scope)?.label;
  if (!label) throw Error("请选择模板适用范围");
  const name = (item: any, list: any[]) =>
    list.filter((v) => v.label === item.label).length === 1
      ? item.label
      : String(item.value);
  const majors = options.majors || [],
    classes = options.classes || [];
  let rows: unknown[][] = [];
  if (scope === "grade")
    rows = [1, 2, 3].map((g) => [label, `${g}年级`, "", "", ""]);
  if (scope === "major")
    rows = majors.map((m: any) => [label, "", name(m, majors), "", ""]);
  if (scope === "grade_major")
    rows = [1, 2, 3].flatMap((g) =>
      majors.map((m: any) => [label, `${g}年级`, name(m, majors), "", ""]),
    );
  if (scope === "class")
    rows = classes.map((c: any) => [label, "", "", name(c, classes), ""]);
  if (!rows.length) throw Error("当前没有可用的专业或班级，请先维护基础资料");
  return [priceHeaders, ...rows];
}
export function parsePriceRows(
  rows: unknown[][],
  options: any,
  _method?: string,
) {
  if (
    !rows.length ||
    rows[0].length !== priceHeaders.length ||
    priceHeaders.some((h, i) => rows[0][i] !== h)
  )
    throw Error("表头不正确，请重新下载价格导入模板");
  const result: any[] = [];
  for (const [index, cells] of rows.slice(1).entries()) {
    if (cells.every((v) => v == null || String(v).trim() === "")) continue;
    const text = (i: number) => String(cells[i] ?? "").trim();
    const fail = (reason: string): never => {
      throw Error(`第${index + 2}行：${reason}`);
    };
    const scope = templateScopes.find((v) => v.label === text(0))?.value;
    if (!scope)
      fail("导入仅支持年级、专业、年级与专业、班级，其他范围请手动录入");
    if (!text(4)) fail("请填写金额；不收费请填0，不使用的行请删除");
    if (!/^\d+(\.\d{1,2})?$/.test(text(4)))
      fail("金额须为非负数字，最多两位小数");
    const amount = Number(text(4));
    if (!Number.isFinite(amount) || amount > 999999999999.99)
      fail("金额超出范围");
    const row: any = {
      scope_type_key: scope,
      amount,
      second_amount: null,
      first_installment: null,
    };
    if (["grade", "grade_major"].includes(scope!)) {
      const grade = text(1).replace(/年级$/, "");
      if (!/^[123]$/.test(grade)) fail("年级只支持1年级、2年级、3年级");
      row.grade_level = Number(grade);
    } else if (text(1)) fail("年级与适用范围不一致");
    for (const [i, key, list, allowed] of [
      [2, "major_id", "majors", ["major", "grade_major"]],
      [3, "class_id", "classes", ["class"]],
    ] as [number, string, string, string[]][]) {
      if (!allowed.includes(scope!)) {
        if (text(i)) fail(`${priceHeaders[i]}与适用范围不一致`);
        continue;
      }
      const found = (options[list] || []).filter(
        (v: any) => String(v.value) === text(i) || String(v.label) === text(i),
      );
      if (found.length !== 1)
        fail(`${priceHeaders[i]}不存在或不唯一，请重新下载模板`);
      row[key] = found[0].value;
    }
    result.push(row);
  }
  if (!result.length || result.length > 200)
    throw Error("每次导入1至200条价格");
  checkPriceDuplicates(result);
  return result;
}
export function checkPriceDuplicates(rows: any[]) {
  const seen = new Set<string>();
  for (const row of rows) {
    const key = JSON.stringify([
      row.scope_type_key,
      row.grade_level ?? null,
      row.major_id ?? null,
      row.class_id ?? null,
      row.treatment_group_id ?? null,
      row.student_id ?? null,
      row.cohort ?? null,
    ]);
    if (seen.has(key)) throw Error("存在相同适用范围的重复价格，请修改后导入");
    seen.add(key);
  }
  if (rows.length > 200) throw Error("价格总数不能超过200条");
}
