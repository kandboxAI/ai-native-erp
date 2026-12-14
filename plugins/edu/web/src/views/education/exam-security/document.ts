import { questionTypeOptions } from "@plugins/edu/web/src/views/education/exam-security/mock";
import type {
  OperatorInfo,
  PaperTask,
  PaperVersion,
  QuestionType
} from "@plugins/edu/web/src/views/education/exam-security/types";

export type PrintLayout = "a3-landscape" | "a4-landscape" | "a4-portrait";

const printLayoutMeta: Record<
  PrintLayout,
  { pageSize: string; pageMargin: string; columns: number; label: string }
> = {
  "a3-landscape": {
    pageSize: "A3 landscape",
    pageMargin: "14mm 16mm",
    columns: 2,
    label: "A3 横向双栏"
  },
  "a4-landscape": {
    pageSize: "A4 landscape",
    pageMargin: "12mm 14mm",
    columns: 2,
    label: "A4 横向双栏"
  },
  "a4-portrait": {
    pageSize: "A4 portrait",
    pageMargin: "18mm 16mm",
    columns: 1,
    label: "A4 纵向单栏"
  }
};

function escapeHtml(value: unknown) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function optionLabel(index: number) {
  return String.fromCharCode(65 + index);
}

function buildSections(paper: PaperVersion, withAnswer: boolean) {
  return questionTypeOptions
    .map(({ label, value }, sectionIndex) => {
      const questions = paper.questions.filter(item => item.type === value);
      if (!questions.length) return "";
      const score = questions.reduce(
        (sum, item) => sum + item.assignedScore,
        0
      );
      const items = questions
        .map((question, index) => {
          const options = question.options.length
            ? `<ol class="options">${question.options
                .map(
                  (option, optionIndex) =>
                    `<li><b>${optionLabel(optionIndex)}.</b> ${escapeHtml(option)}</li>`
                )
                .join("")}</ol>`
            : "";
          const answer = withAnswer
            ? `<div class="answer"><b>参考答案：</b>${escapeHtml(
                question.answer.join("；")
              )}<br/><b>解析与评分要点：</b>${escapeHtml(question.analysis)}</div>`
            : "";
          return `<article class="question"><div class="stem"><b>${index + 1}.</b> ${escapeHtml(
            question.stem
          )} <span>（${question.assignedScore} 分）</span></div>${options}${answer}</article>`;
        })
        .join("");
      return `<section><h2>${sectionIndex + 1}、${label}（共 ${questions.length} 题，${score} 分）</h2>${items}</section>`;
    })
    .join("");
}

export function buildPaperHtml(
  task: PaperTask,
  paper: PaperVersion,
  withAnswer: boolean,
  operator: OperatorInfo,
  printLayout: PrintLayout = "a4-portrait"
) {
  const layout = printLayoutMeta[printLayout];
  const time = new Intl.DateTimeFormat("zh-CN", {
    dateStyle: "medium",
    timeStyle: "medium",
    hour12: false
  }).format(new Date());
  const watermark = `${operator.name} · ${operator.roleName} · ${task.code} · ${time}`;
  const title = withAnswer ? `${paper.title}—答案与解析` : paper.title;
  return `<!doctype html>
<html lang="zh-CN" xmlns:v="urn:schemas-microsoft-com:vml" xmlns:o="urn:schemas-microsoft-com:office:office" xmlns:w="urn:schemas-microsoft-com:office:word"><head><meta charset="utf-8"><title>${escapeHtml(title)}</title>
<style>
@page { size: ${layout.pageSize}; margin: ${layout.pageMargin}; mso-header: watermarkHeader; }
* { box-sizing: border-box; }
body { color: #1f2937; font-family: "Microsoft YaHei", "SimSun", sans-serif; font-size: 14px; line-height: 1.75; margin: 0; }
.watermark { position: fixed; inset: 0; z-index: -1; display: grid; grid-template-columns: repeat(2, 1fr); gap: 100px 40px; transform: rotate(-22deg) scale(1.15); opacity: .08; color: #334155; font-size: 16px; overflow: hidden; }
.watermark span { white-space: nowrap; }
h1 { margin: 0; text-align: center; font-size: 24px; color: #111827; }
.subtitle { margin: 8px 0 18px; text-align: center; color: #64748b; }
.info { display: grid; grid-template-columns: repeat(4, 1fr); border: 1px solid #cbd5e1; margin-bottom: 20px; }
.info div { padding: 8px 10px; border-right: 1px solid #cbd5e1; }
.info div:last-child { border-right: 0; }
h2 { margin: 20px 0 10px; padding: 8px 12px; border-left: 4px solid #2563eb; background: #eff6ff; font-size: 17px; }
.paper-content { column-count: ${layout.columns}; column-gap: 16mm; column-fill: auto; ${layout.columns > 1 ? "column-rule: 1px dashed #cbd5e1;" : ""} }
.paper-content section { display: block; break-inside: auto; }
.paper-content h2 { break-after: avoid; break-inside: avoid; }
.question { margin: 12px 2px 18px; break-inside: avoid; }
.stem span { color: #64748b; }
.options { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); list-style: none; gap: 4px 18px; margin: 7px 0 0; padding: 0 0 0 18px; }
.answer { margin-top: 8px; padding: 9px 12px; border: 1px solid #bbf7d0; border-radius: 5px; background: #f0fdf4; color: #166534; }
.footer { margin-top: 28px; padding-top: 10px; border-top: 1px solid #cbd5e1; color: #64748b; font-size: 12px; text-align: center; }
@media print { .watermark { position: fixed; } }
.word-watermark { display: none; }
</style></head><body>
<!--[if gte mso 9]><div style="mso-element:header" id="watermarkHeader"><v:rect style="position:absolute;width:480pt;height:60pt;rotation:315;z-index:-251654144;mso-position-horizontal:center;mso-position-vertical:center" filled="f" stroked="f"><v:textbox><div style="font-family:Microsoft YaHei;font-size:16pt;color:#eeeeee;text-align:center">${escapeHtml(watermark)}</div></v:textbox></v:rect></div><![endif]-->
<!--[if !mso]><!--><div class="watermark">${Array.from({ length: 24 }, () => `<span>${escapeHtml(watermark)}</span>`).join("")}</div><!--<![endif]-->
<h1>${escapeHtml(title)}</h1>
<p class="subtitle">密级：内部考试资料　|　试卷指纹：${escapeHtml(paper.fingerprint)}　|　打印版式：${layout.label}</p>
<div class="info"><div>课程：${escapeHtml(task.config.course)}</div><div>考试时间：${task.config.duration} 分钟</div><div>满分：${paper.totalScore} 分</div><div>试卷版本：${paper.version} 卷</div></div>
<main class="paper-content">${buildSections(paper, withAnswer)}</main>
<div class="footer">本文件包含考试敏感信息，仅限授权人员使用。操作追踪：${escapeHtml(watermark)}</div>
</body></html>`;
}

export function downloadPaperDocument(
  task: PaperTask,
  paper: PaperVersion,
  withAnswer: boolean,
  operator: OperatorInfo
) {
  const html = buildPaperHtml(task, paper, withAnswer, operator);
  const blob = new Blob(["\ufeff", html], {
    type: "application/msword;charset=utf-8"
  });
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = `${paper.code}-${withAnswer ? "答案与解析" : "试卷"}.doc`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function printPaperDocument(
  task: PaperTask,
  paper: PaperVersion,
  withAnswer: boolean,
  operator: OperatorInfo,
  printLayout: PrintLayout = "a3-landscape"
) {
  const printWindow = window.open("", "_blank");
  if (!printWindow) return false;
  printWindow.opener = null;
  printWindow.document.open();
  printWindow.document.write(
    buildPaperHtml(task, paper, withAnswer, operator, printLayout)
  );
  printWindow.document.close();
  printWindow.focus();
  window.setTimeout(() => printWindow.print(), 250);
  return true;
}

export function typeLabel(type: QuestionType) {
  return questionTypeOptions.find(item => item.value === type)?.label || type;
}
