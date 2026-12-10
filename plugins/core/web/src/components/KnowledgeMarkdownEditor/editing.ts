/** Markdown 编辑操作只修改源码，不读取业务数据或访问引擎。 */
export type Selection = { value: string; start: number; end: number };

export function wrapSelection(
  state: Selection,
  before: string,
  after: string,
  placeholder = "文字"
): Selection {
  const text = state.value.slice(state.start, state.end) || placeholder;
  const start = state.start + before.length;
  return {
    value:
      state.value.slice(0, state.start) +
      before +
      text +
      after +
      state.value.slice(state.end),
    start,
    end: start + text.length
  };
}

export function mapLines(
  state: Selection,
  transform: (line: string, index: number) => string
): Selection {
  const start =
    state.start === 0 ? 0 : state.value.lastIndexOf("\n", state.start - 1) + 1;
  // 选区的结束是开区间，不把下一行也算入工具栏操作。
  const last =
    state.end > state.start && state.value[state.end - 1] === "\n"
      ? state.end - 1
      : state.end;
  const next = state.value.indexOf("\n", last);
  const end = next < 0 ? state.value.length : next;
  const text = state.value
    .slice(start, end)
    .split("\n")
    .map(transform)
    .join("\n");
  return {
    value: state.value.slice(0, start) + text + state.value.slice(end),
    start,
    end: start + text.length
  };
}

export function continueList(state: Selection): Selection | null {
  if (state.start !== state.end) return null;
  const start =
    state.start === 0 ? 0 : state.value.lastIndexOf("\n", state.start - 1) + 1;
  const match = /^(\s*)([-*+]|\d+[.)]) +(?:\[[ xX]\] +)?(.*)$/.exec(
    state.value.slice(start, state.start)
  );
  if (!match) return null;
  const lineEnd = state.value.indexOf("\n", state.start);
  const tail = state.value.slice(
    state.start,
    lineEnd < 0 ? state.value.length : lineEnd
  );
  if (!match[3].trim() && !tail.trim()) {
    return {
      value: state.value.slice(0, start) + state.value.slice(state.start),
      start,
      end: start
    };
  }
  const marker = /^\d/.test(match[2])
    ? `${Number.parseInt(match[2], 10) + 1}${match[2].slice(-1)}`
    : match[2];
  const task = /^\s*[-*+] +\[[ xX]\]/.test(match[0]) ? "[ ] " : "";
  const prefix = `\n${match[1]}${marker} ${task}`;
  const caret = state.start + prefix.length;
  return {
    value:
      state.value.slice(0, state.start) + prefix + state.value.slice(state.end),
    start: caret,
    end: caret
  };
}

export function indentLines(
  state: Selection,
  outdent: boolean
): Selection | null {
  const start =
    state.start === 0 ? 0 : state.value.lastIndexOf("\n", state.start - 1) + 1;
  const line = state.value.slice(start).split("\n", 1)[0];
  if (
    !state.value.slice(state.start, state.end).includes("\n") &&
    !/^\s*(?:[-*+]|\d+[.)]) +/.test(line)
  )
    return null;
  const patch = mapLines(state, line =>
    outdent ? line.replace(/^(?: {1,2}|\t)/, "") : `  ${line}`
  );
  if (state.start === state.end) {
    const caret = Math.max(
      start,
      state.start + patch.value.length - state.value.length
    );
    patch.start = patch.end = caret;
  }
  return patch;
}
