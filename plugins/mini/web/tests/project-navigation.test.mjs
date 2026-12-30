import assert from "node:assert/strict";
import { test } from "node:test";
import { projectLocation, projectSection, projectViews } from "../src/views/mini/components/projectNavigation.ts";

test("项目内十一种视图分为八个栏目，深链接保留任务与筛选条件", () => {
  assert.equal(new Set(projectViews.map(projectSection)).size, 8);
  assert.ok(!projectViews.includes("progress"));
  assert.equal(projectSection("wbs"), "list");
  assert.equal(projectSection("board"), "list");
  assert.equal(projectSection("calendar"), "gantt");
  const target = projectLocation({ hasRoute: () => true }, "p", "list", { project_id: "old", task_id: "t", status: "blocked" });
  assert.equal(target.name, "MiniProjectSpace");
  assert.equal(target.params.project_id, "p");
  assert.equal(target.query.project_id, undefined);
  assert.equal(target.query.task_id, "t");
  assert.equal(target.query.status, "blocked");
});

test("无项目中心权限或未同步项目空间时保留任务入口", () => {
  for (const missing of ["MiniProject", "MiniProjectSpace"]) {
    const router = { hasRoute: name => name !== missing };
    assert.deepEqual(projectLocation(router, "p", "overview"), {
      name: "MiniTask", query: { project_id: "p", view: "overview" },
    });
  }
});
