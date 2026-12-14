import type { OrganizationTreeNode } from "@/api/organizationStructure";
import type { DictionaryOption } from "@/api/systemDictionary";
import type { OrgOption } from "./types";

export function structureTypes(
  items?: Pick<DictionaryOption, "item_code" | "item_name">[]
): Record<string, string> {
  const types = items?.length
    ? Object.fromEntries(items.map(item => [item.item_code, item.item_name]))
    : { group: "集团", organization: "组织" };
  return { ...types, department: "部门" };
}

// 用完整路径区分不同上级下的同名组织，筛选仍使用节点 ID。
export function flattenOrgs(
  nodes: OrganizationTreeNode[],
  parentPath = ""
): OrgOption[] {
  return nodes.flatMap(node => {
    const path = parentPath ? `${parentPath} / ${node.org_name}` : node.org_name;
    return [
      { id: node.id, org_name: node.org_name, path_label: path },
      ...flattenOrgs(node.children ?? [], path)
    ];
  });
}
