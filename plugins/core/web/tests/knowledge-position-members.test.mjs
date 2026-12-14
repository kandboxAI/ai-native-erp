import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import { parse } from "@vue/compiler-sfc";
import ts from "typescript";
import * as vue from "vue";

test("整库读取和编辑名单显示岗位继承账号，管理权限不列入岗位成员", async () => {
  const source = parse(
    readFileSync(
      new URL(
        "../../../knowledge/web/src/views/knowledge/components/ReadAuthorization.vue",
        import.meta.url
      ),
      "utf8"
    )
  ).descriptor.scriptSetup.content;
  const member = { user_id: "u1", display_name: "账号一", position_name: "质检员" };
  const calls = [];
  const exports = {};
  const api = {
    listSubjects: async () => ({
      data: { users: [], roles: [], departments: [] }
    }),
    listGrants: async () => ({ data: [] }),
    getBaseGovernance: async () => ({ data: { grants: [] } }),
    listPositionKnowledgeMembers: async baseId => {
      calls.push(baseId);
      return { data: [member] };
    }
  };
  runInNewContext(
    ts.transpileModule(
      `${source}\nexport { open, permission, changePermission, positionMembers, displayedGrants };`,
      {
        compilerOptions: { module: ts.ModuleKind.CommonJS }
      }
    ).outputText,
    {
      exports,
      defineEmits: () => () => {},
      defineExpose() {},
      require: name => {
        if (name === "vue") return vue;
        if (name === "element-plus")
          return {
            ElMessage: {
              error(error) {
                throw error;
              }
            }
          };
        if (name === "@/utils/http")
          return { getHttpErrorMessage: error => error.message };
        if (name === "@plugins/knowledge/web/src/api/knowledge") return api;
        throw new Error(name);
      }
    }
  );
  await exports.open({
    base: { id: "b1", knowledge_base_name: "质检员岗位库" }
  });
  assert.equal(exports.positionMembers.value[0].user_id, "u1");
  assert.equal(exports.displayedGrants.value.length, 0);
  exports.permission.value = "contribute";
  await exports.changePermission();
  assert.equal(exports.positionMembers.value[0].display_name, "账号一");
  exports.permission.value = "manage";
  await exports.changePermission();
  assert.equal(exports.positionMembers.value.length, 0);
  assert.deepEqual(calls, ["b1", "b1"]);
});
