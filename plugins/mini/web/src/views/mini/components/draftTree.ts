import type { DraftTask } from "@plugins/mini/web/src/api/mini";

export type DraftNode = DraftTask & { children: DraftNode[] };

// 校验未通过的计划也要能预览。断链、循环或超深时平铺，避免树形控件递归失败。
export function draftTree(tasks: DraftTask[]): DraftNode[] {
  const nodes = new Map<string, DraftNode>(tasks.map(t => [t.ref, { ...t, children: [] }]));
  for (const task of tasks) {
    let parent = task.parent_ref;
    let depth = 1;
    while (parent) {
      const node = nodes.get(parent);
      if (!node || ++depth > 5) return [...nodes.values()];
      parent = node.parent_ref;
    }
  }
  const roots: DraftNode[] = [];
  for (const task of nodes.values()) {
    const parent = task.parent_ref && nodes.get(task.parent_ref);
    (parent ? parent.children : roots).push(task);
  }
  return roots;
}
