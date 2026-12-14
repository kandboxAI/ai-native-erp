import assert from "node:assert/strict";
import { test } from "node:test";
import { flattenOrgs, structureTypes } from "../src/views/system/dept/utils/structure.ts";

test("组织架构使用通用默认类型，并支持租户字典中的组织类型", () => {
  assert.deepEqual(structureTypes(), {
    group: "集团", organization: "组织", department: "部门"
  });
  assert.deepEqual(structureTypes([
    { item_code: "organization", item_name: "单位" },
    { item_code: "branch", item_name: "分支机构" }
  ]), { organization: "单位", branch: "分支机构", department: "部门" });
});

test("所属组织包含根组织和下级组织，用完整路径区分同名节点", () => {
  const nodes = ["甲", "乙"].map(id => ({
    id, org_name: id, org_type_code: "organization",
    children: [{ id: id + "1", org_name: "分部", children: [] }]
  }));
  const options = flattenOrgs(nodes);
  assert.deepEqual(options.map(o => [o.id, o.path_label]), [
    ["甲", "甲"], ["甲1", "甲 / 分部"], ["乙", "乙"], ["乙1", "乙 / 分部"]
  ]);
});
