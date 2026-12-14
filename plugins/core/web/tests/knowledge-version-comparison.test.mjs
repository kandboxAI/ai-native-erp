import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

const source = readFileSync(
  new URL("../../../knowledge/web/src/views/knowledge/components/DocumentVersions.vue", import.meta.url),
  "utf8",
);
const direction = source.match(/const isHistoricalSelection = computed\(([\s\S]*?)\n\);/)[1];

function compare(current, published) {
  const isHistoricalSelection = runInNewContext(`computed(${direction})`, {
    computed: getter => getter(),
    current: { value: current }, published: { value: published },
  });
  const context = {
    current, published, isHistoricalSelection,
    previousContent: published ? published.content : current.version_no === 1 ? "" : null,
    stateLabels: { draft: "草稿", published: "已发布" },
  };
  return Object.fromEntries(["old-content", "new-content", "old-label", "new-label"].map(key => [
    key,
    runInNewContext(source.match(new RegExp(`:${key}="([^"]+)"`))[1], context),
  ]));
}

test("历史版本在左，当前生效版在右，新增内容属于当前版本", () => {
  const result = compare(
    { version_no: 5, content: "旧正文", status_code: "superseded" },
    { version_no: 8, content: "旧正文\n新增来源", status_code: "published" },
  );
  assert.equal(result["old-content"], "旧正文");
  assert.equal(result["new-content"], "旧正文\n新增来源");
  assert.equal(result["old-label"], "所选历史版本 v5");
  assert.equal(result["new-label"], "当前生效版本 v8");
});

test("较新草稿仍与生效版对比，首版使用空基准，缺失正文保留 null", () => {
  const draft = { version_no: 9, content: "草稿正文", status_code: "draft" };
  const result = compare(draft, { version_no: 8, content: "生效正文" });
  assert.equal(result["old-content"], "生效正文");
  assert.equal(result["new-content"], "草稿正文");
  assert.equal(result["new-label"], "所选版本 v9 · 草稿");
  assert.equal(compare({ ...draft, version_no: 1 }, undefined)["old-content"], "");
  assert.equal(compare(draft, undefined)["old-content"], null);
  assert.equal(compare({ version_no: 5, content: null }, { version_no: 8, content: "当前" })["old-content"], null);
});

test("版本与发布支持为已保存原件的历史文件版本显示恢复操作", () => {
  assert.match(source, /row\.source_kind_key === 'file' &&[\s\S]*!!row\.file_id &&[\s\S]*!!row\.file_hash_snapshot/);
  assert.match(source, /恢复历史文件/);
});
