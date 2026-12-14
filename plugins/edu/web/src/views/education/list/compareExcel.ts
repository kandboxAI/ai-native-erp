export async function readRegistrationExcel(file: File) {
  if (!/\.xlsx?$/i.test(file.name)) throw new Error("请选择 .xls 或 .xlsx 格式的 Excel");
  if (file.size > 5 * 1024 * 1024) throw new Error("Excel 文件不能超过 5 MB");
  const XLSX = await import("xlsx");
  const workbook = XLSX.read(await file.arrayBuffer(), { type: "array", sheetRows: 20061 });
  const columns = {
    full_name: "姓名",
    identity_no: "身份证件号",
    identity_type: "身份证件类型",
    student_no: "学号",
    registration_no: "学籍号",
    class_name: "班级"
  } as const;
  for (const name of workbook.SheetNames) {
    const sheet = workbook.Sheets[name];
    if (!sheet["!ref"]) continue;
    const range = XLSX.utils.decode_range(sheet["!fullref"] || sheet["!ref"]);
    if (range.e.c >= 128 || range.e.r >= 20060) {
      throw new Error("工作表范围过大，请上传不超过 20000 条的在校学生名单");
    }
    const cell = (row: number, col: number) =>
      col < 0 ? undefined : sheet[XLSX.utils.encode_cell({ r: row, c: col })];
    for (let header = range.s.r; header <= Math.min(range.e.r, 59); header++) {
      const labels = Array.from({ length: range.e.c + 1 }, (_, col) =>
        String(cell(header, col)?.v ?? "").trim()
      );
      if (!labels.includes(columns.full_name) || !labels.includes(columns.identity_no)) continue;
      const indexes = Object.fromEntries(
        Object.entries(columns).map(([key, label]) => [key, labels.indexOf(label)])
      ) as Record<keyof typeof columns, number>;
      const rows = [];
      for (let row = header + 1; row <= range.e.r; row++) {
        const read = (key: keyof typeof columns) => {
          const value = cell(row, indexes[key]);
          // Excel 数字单元格可能已截断身份证号，不能作为匹配依据。
          if (key === "identity_no" && value && (value.t === "n" || value.f)) return "无效号码";
          return String(value?.w ?? value?.v ?? "").trim();
        };
        const student = {
          excel_row_no: row + 1,
          full_name: read("full_name"),
          identity_no: read("identity_no"),
          identity_type: read("identity_type"),
          student_no: read("student_no"),
          registration_no: read("registration_no"),
          class_name: read("class_name")
        };
        if (student.full_name || student.identity_no || student.student_no || student.registration_no) rows.push(student);
      }
      if (!rows.length) throw new Error("Excel 中没有学生数据");
      if (rows.length > 20000) throw new Error("名单不能超过 20000 条");
      return rows;
    }
  }
  throw new Error("未找到「姓名」和「身份证件号」表头，请上传在校学生信息查看模板");
}
