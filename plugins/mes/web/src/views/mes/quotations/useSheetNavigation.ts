import { onBeforeUnmount, watch, type Ref } from "vue";
import { ElMessage } from "element-plus";
import { cellKey, readCell, writeCell, pasteSheet, type CostDraft, type Header } from "./costSheet";

type Cell = HTMLTableCellElement;
function cellOf(event: Event) {
  return (event.target as HTMLElement).closest<Cell>("tbody:not(.parts) td");
}
function rowOf(cell: Cell) {
  return cell.parentElement as HTMLTableRowElement;
}
function tableOf(cell: Cell) {
  return cell.closest("table")!;
}
// 附加材料是主货品的编辑区，不占用 Excel 数量档的行号。
function sheetRows(cell: Cell) {
  return Array.from(tableOf(cell).rows).filter(row => !row.parentElement?.classList.contains("parts"));
}
function sheetIndex(cell: Cell) {
  return sheetRows(cell).indexOf(rowOf(cell));
}
function valueOf(cell: Cell) {
  const input = cell.querySelector("input");
  return input ? input.dataset.exact ?? input.value : cell.textContent?.trim() ?? "";
}

export function useSheetNavigation(
  scroll: Ref<HTMLElement | undefined>,
  drafts: () => CostDraft[] | undefined,
  headers: Ref<Header[]>
) {
  let anchor: Cell | undefined;
  let selection: Cell[][] = [];
  let corner: Cell | undefined;
  let active: Cell | undefined;
  let fillStart = 0;
  let fillEnd = 0;
  let highlights: Element[] = [];
  const inputSelector = ".cell, .el-input-number input";
  function markCorner(cell?: Cell) {
    corner?.classList.remove("fill-corner");
    corner = cell;
    corner?.classList.add("fill-corner");
  }
  function highlight(cell?: Cell) {
    if (cell === active) return;
    highlights.forEach(el => el.classList.remove("axis"));
    highlights = [];
    active = cell;
    if (!cell) return;
    highlights.push(rowOf(cell), tableOf(cell).tHead!.rows[0].cells[cell.cellIndex]);
    for (const tr of sheetRows(cell).slice(1))
      if (tr.cells[cell.cellIndex]) highlights.push(tr.cells[cell.cellIndex]);
    highlights.forEach(el => el.classList.add("axis"));
  }
  function focusin(event: FocusEvent) {
    const cell = cellOf(event);
    highlight(cell);
    if (cell && cell !== anchor) {
      clear();
      anchor = cell.querySelector(inputSelector) ? cell : undefined;
      markCorner(anchor);
    }
  }
  function clear() {
    markCorner();
    for (const row of selection) for (const cell of row) cell.classList.remove("selected");
    selection = [];
  }
  // 增删或筛选后，旧选区不能再用于复制。
  watch([() => drafts()?.map(d => d.line.id).join(","), headers], () => {
    anchor = undefined;
    highlight();
    cancelFill();
    clear();
  });
  function select(end: Cell) {
    if (!anchor || !anchor.isConnected || tableOf(anchor) !== tableOf(end)) return;
    clear();
    if (anchor === end) return markCorner(anchor);
    const from = Math.min(anchor.cellIndex, end.cellIndex);
    const to = Math.max(anchor.cellIndex, end.cellIndex);
    const start = sheetIndex(anchor), stop = sheetIndex(end);
    const rows = sheetRows(end);
    for (let i = Math.min(start, stop); i <= Math.max(start, stop); i++) {
      const cells = Array.from(rows[i].cells).slice(from, to + 1);
      cells.forEach(c => c.classList.add("selected"));
      selection.push(cells);
    }
    const last = selection.at(-1)?.at(-1);
    if (last?.querySelector(inputSelector)) markCorner(last);
  }
  // 只操作当前可见的数值列，不将辅助档的空白或方料宽度写入圆棒直径。
  function fill(start: number, stop: number, erase = false) {
    const groups = drafts();
    if (!anchor || !groups) return;
    const lines = groups.flatMap(draft => draft.breakdown.map((_, tier) => ({ draft, tier })));
    const from = selection[0]?.[0].cellIndex ?? anchor.cellIndex;
    const to = selection[0]?.at(-1)?.cellIndex ?? from;
    const writes: (() => void)[] = [];
    for (let column = from; column <= to; column++) {
      const key = headers.value[column][0];
      const source = lines[start - 1];
      const first = source && cellKey(source, key);
      if (!first && !erase) continue;
      const value = erase ? undefined : readCell(source, first!.field);
      if (!erase && value == null) continue;
      for (let i = erase ? start : start + 1; i <= stop; ++i) {
        const line = lines[i - 1];
        const dest = cellKey(line, key);
        if (!dest || (!erase && first?.field !== dest.field)) continue;
        writes.push(() => writeCell(line, dest.field, value));
      }
    }
    writes.forEach(write => write());
    if (!writes.length && !erase) ElMessage.warning("请从已填写的数值格向下填充");
  }
  function cancelFill() {
    if (!fillStart) return;
    window.removeEventListener("mouseup", finishFill);
    window.removeEventListener("blur", cancelFill);
    scroll.value?.querySelectorAll(".filling").forEach(el => el.classList.remove("filling"));
    fillStart = fillEnd = 0;
  }
  function finishFill() {
    if (fillEnd > fillStart && anchor?.isConnected) fill(fillStart, fillEnd);
    cancelFill();
  }
  onBeforeUnmount(cancelFill);

  function down(event: MouseEvent) {
    const cell = cellOf(event);
    if (event.button || !cell) return;
    if (cell === corner && anchor) {
      const rect = cell.getBoundingClientRect();
      if (event.clientX >= rect.right - 10 && event.clientY >= rect.bottom - 10) {
        event.preventDefault();
        fillStart = sheetIndex(selection[0]?.[0] ?? anchor);
        fillEnd = fillStart;
        window.addEventListener("mouseup", finishFill);
        window.addEventListener("blur", cancelFill);
        return;
      }
    }
    if (event.shiftKey && anchor && cell.querySelector(inputSelector)) {
      event.preventDefault();
      select(cell);
      return;
    }
    clear();
    highlight(cell);
    anchor = cell.querySelector(inputSelector) ? cell : undefined;
    markCorner(anchor);
  }
  function over(event: MouseEvent) {
    if (event.buttons !== 1 || !anchor) return;
    const cell = cellOf(event);
    if (!cell) return;
    if (!fillStart) return select(cell);
    const end = sheetIndex(cell);
    if (end === fillEnd) return;
    const rows = sheetRows(cell);
    const left = selection[0]?.[0].cellIndex ?? anchor.cellIndex;
    const right = selection[0]?.at(-1)?.cellIndex ?? left;
    for (let i = Math.min(end, fillEnd) + 1; i <= Math.max(end, fillEnd); i++)
      for (let j = left; j <= right; j++)
        rows[i].cells[j].classList.toggle("filling", i > fillStart && i <= end);
    fillEnd = end;
    rowOf(cell).scrollIntoView({ block: "nearest", inline: "nearest" });
  }
  function copy(event: ClipboardEvent) {
    if (!selection.length || !cellOf(event) || !event.clipboardData) return;
    event.preventDefault();
    event.clipboardData.setData("text/plain", selection.map(row => row.map(valueOf).join("\t")).join("\n"));
  }
  function paste(event: ClipboardEvent) {
    const cell = cellOf(event);
    const text = event.clipboardData?.getData("text/plain");
    const groups = drafts();
    if (event.defaultPrevented || !groups || !cell || !text) return;
    if (!cell.querySelector(".cell") && !(cell.dataset.key === "name" && /[\t\n\r]/.test(text))) return;
    event.preventDefault();
    const lines = groups.flatMap(draft => draft.breakdown.map((_, tier) => ({ draft, tier })));
    const start = sheetIndex(cell) - tableOf(cell).tHead!.rows.length;
    try {
      const count = pasteSheet(text, lines.slice(start), headers.value.slice(cell.cellIndex));
      clear();
      markCorner(anchor);
      if (count > 1) ElMessage.success("已填入 " + count + " 格，请核对后保存");
    } catch (e) {
      ElMessage.warning((e as Error).message);
    }
  }
  function keydown(event: KeyboardEvent) {
    if (event.isComposing || event.altKey) return;
    const cell = cellOf(event);
    if (!cell?.querySelector(inputSelector)) return;
    if (event.key === "Escape") {
      if (selection.length || fillStart) event.stopPropagation();
      cancelFill();
      clear();
      markCorner(anchor);
      return;
    }
    const ctrl = event.ctrlKey || event.metaKey;
    const erase = event.key === "Delete" || (selection.length && event.key === "Backspace");
    if (erase || (ctrl && event.key.toLowerCase() === "d")) {
      event.preventDefault();
      anchor ??= cell;
      const top = sheetIndex(selection[0]?.[0] ?? cell);
      const bottom = sheetIndex(selection.at(-1)?.[0] ?? cell);
      if (top === bottom && !erase && top === 1) return ElMessage.warning("当前格上方没有可复制的数量档");
      fill(top === bottom && !erase ? top - 1 : top, bottom, !!erase);
      return;
    }
    const horizontal = event.key === "ArrowLeft" || event.key === "ArrowRight";
    const arrow = horizontal || event.key === "ArrowUp" || event.key === "ArrowDown";
    if (arrow) {
      event.preventDefault();
      event.stopPropagation();
    }
    if (ctrl) return;
    const tab = event.key === "Tab";
    if (!tab && !arrow && event.key !== "Enter") return;
    if (event.shiftKey && arrow && !horizontal && anchor) {
      event.preventDefault();
      const edge = selection.length ? selection[event.key === "ArrowDown" ? selection.length - 1 : 0][0] : anchor;
      const row = sheetRows(cell)[sheetIndex(edge) + (event.key === "ArrowDown" ? 1 : -1)];
      if (row?.closest("tbody")) select(row.cells[anchor.cellIndex]);
      return;
    }
    clear();
    anchor = undefined;
    const rows = sheetRows(cell);
    const width = rowOf(cell).cells.length;
    const backwards = arrow ? ["ArrowUp", "ArrowLeft"].includes(event.key) : event.shiftKey;
    const step = (backwards ? -1 : 1) * (tab || horizontal ? 1 : width);
    const start = sheetIndex(cell) * width + cell.cellIndex;
    for (let pos = start + step; pos >= width && pos < rows.length * width; pos += step) {
      const row = rows[Math.floor(pos / width)];
      if (horizontal && row !== rowOf(cell)) break;
      const next = row.cells[pos % width]?.querySelector<HTMLInputElement>(inputSelector + ", .sheet-note");
      if (next?.disabled) continue;
      if (!next) continue;
      event.preventDefault();
      next.focus({ preventScroll: true });
      next.scrollIntoView({ block: "nearest", inline: "nearest" });
      next.select();
      return;
    }
    if (!tab) event.preventDefault();
  }
  function revealCurrent() {
    const container = scroll.value;
    const tr = container?.querySelector<HTMLElement>("tbody.active tr");
    if (!container || !tr) return;
    const head = container.querySelector("thead")?.clientHeight ?? 0;
    const top = tr.getBoundingClientRect().top - container.getBoundingClientRect().top;
    if (top < head || top + tr.offsetHeight > container.clientHeight) container.scrollTop += top - head;
  }
  return { handlers: { focusin, mousedown: down, mouseover: over, copy, paste }, keydown, revealCurrent };
}
