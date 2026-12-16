import type { getMesWorkOrder } from "@plugins/mes/web/src/api/mes";

type CardData = Awaited<ReturnType<typeof getMesWorkOrder>>["data"];

function text(value: unknown) {
  return String(value ?? "").replace(
    /[&<>"']/g,
    (ch) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[ch],
  );
}

const dateFormat = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Asia/Shanghai",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
});

function date(value?: string | null) {
  if (!value) return "";
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? "" : dateFormat.format(parsed);
}

function releaseDate(data: CardData) {
  // 旧版详情未提供 released_at 时，只接受明确的下单事件。
  if (data.released_at !== undefined) return date(data.released_at);
  if (data.status_code === "draft") return "";
  const event = [...(data.events ?? [])].reverse().find(
    (e) => ["published", "withdrawn"].includes(e.event_type_code) ||
      (e.event_type_code === "created" && e.to_status_code === "released"),
  );
  return event?.event_type_code === "withdrawn" ? "" : date(event?.created_at);
}

function field(label: string, value: unknown, style = "") {
  return `<div class="field ${style}"><span>${label}：</span><div>${text(value)}</div></div>`;
}

export function renderWorkOrderCard(data: CardData, qr: string, company: string) {
  return renderCardDocument(data.work_order_no, [renderCardPage(data, qr, company)]);
}

export function renderCardPage(data: CardData, qr: string, company: string) {
  // 外部货品编码为产品工单号。项目自动编号形如 项目号-003。
  const sequence = data.production_order_id
    ? data.work_order_no.match(/-0*([1-9]\d*)$/)?.[1]
    : undefined;
  const rows = data.operations.map((row) => {
    const pair = (a?: string | null, b?: string | null) =>
      text([a, b].filter(Boolean).join(" / "));
    return `<tr>
      <td>${text(row.sequence_no)}</td>
      <td>${pair(row.operation_no, row.operation_name)}</td>
      <td>${pair(row.work_center_name, row.workstation_name)}</td>
      <td>${text(row.planned_quantity)} ${text(row.unit_name)}</td>
      <td>${text(row.operation_description)}</td>
    </tr>`;
  });
  return `<main>
<header>
<img alt="工单二维码" src="${text(qr)}">
<h1>${text(company)}</h1>
<div class="summary">
${field("货品编码", data.work_order_no)}
${field("货品序号", sequence)}
${field("下单数量", data.planned_quantity, "quantity")}
${field("下单时间", releaseDate(data))}
${field("货品交期", date(data.due_at))}
${field("货品名称", data.product_item_name, "wide")}
${field("货品材料", data.material_name_snapshot, "wide")}
</div>
${field("热处理", data.heat_treatment_snapshot)}
${field("表面处理", data.surface_treatment_snapshot)}
</header>
${field("货品备注", data.product_note, "remark")}
<table>
<colgroup><col style="width:7%"><col style="width:23%"><col style="width:22%"><col style="width:13%"><col></colgroup>
<thead><tr><th>顺序</th><th>工序号 / 名称</th><th>工作中心 / 站</th><th>计划</th><th>工艺说明</th></tr></thead>
<tbody>${rows.join("")}</tbody></table>
</main>`;
}

export function renderCardDocument(title: string, pages: string[]) {
  return `<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>${text(title)} 工单卡</title>
<style>
@page { size: A4 portrait; margin: 7mm 12mm; }
* { box-sizing: border-box; }
body { margin: 0; background: white; color: #000; font: 10pt/1.45 Arial, "Microsoft YaHei", sans-serif; overflow-wrap: anywhere; }
main { max-width: 186mm; margin: auto; padding-top: 2mm; }
main + main { break-before: page; }
h1 { margin: 0 34mm 4mm; text-align: center; font-size: 16pt; line-height: 1.35; }
img { float: right; width: 35mm; height: 35mm; margin: -3mm -3mm 1mm 2mm; }
header { display: flow-root; break-inside: avoid; }
.summary { display: grid; grid-template-columns: 42% 33% 25%; margin-right: 34mm; }
.field { display: flex; align-items: baseline; min-width: 0; min-height: 7mm; padding-right: 1mm; break-inside: avoid; }
.field span { white-space: nowrap; text-align: right; flex: none; width: 5.5em; margin-right: .6em; }
.field div, td { white-space: pre-wrap; min-width: 0; }
.quantity span { margin-right: .15em; width: auto; }
.wide { grid-column: 1 / -1; }
.remark { margin-top: 2mm; min-height: 10mm; }
table { width: 100%; table-layout: fixed; border-collapse: collapse; font-size: 9pt; }
thead { display: table-header-group; }
tr { break-inside: avoid; }
th, td { border: .25mm solid black; padding: 2mm 1.4mm; text-align: left; }
td:first-child, th { text-align: center; }
@media screen { body { padding: 7mm 12mm; min-width: 210mm; } }
</style></head><body>${pages.join("")}</body></html>`;
}
