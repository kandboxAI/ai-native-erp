import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import ts from "typescript";

const calls = [];
const exports = {};
class LinkTarget {
  constructor(address) {
    this.address = address;
  }
  closest(selector) {
    assert.equal(selector, ".agent-runtime-widget-host .assistant-markdown a");
    return { getAttribute: () => this.address };
  }
}
runInNewContext(
  ts.transpileModule(
    readFileSync(
      new URL("../src/utils/knowledgeCitation.ts", import.meta.url),
      "utf8"
    ),
    { compilerOptions: { module: ts.ModuleKind.CommonJS } }
  ).outputText,
  {
    exports,
    Element: LinkTarget,
    require: () => ({
      http: {
        async request(...args) {
          calls.push(args);
          return { code: 0, data: { chunks: [] } };
        }
      }
    })
  }
);
const address = `dsh-resource://knowledge/01900000-0000-7000-8000-000000000001/${"a".repeat(64)}/chunk-a`;

test("分块预览与分页正文始终携带原引用快照", async () => {
  const source = exports.parseKnowledgeCitation(address);
  assert.equal(source.chunk_no, "chunk-a");
  assert.equal(exports.parseKnowledgeCitation(`${address}/extra`), null);
  assert.equal(exports.parseKnowledgeCitation("https://example.com"), null);
  await exports.readKnowledgeCitation(source);
  await exports.readKnowledgeCitation(source, 2);
  assert.equal(calls[0][1], "/api/knowledge/read");
  assert.equal(calls[0][2].data.chunk_no, "chunk-a");
  assert.equal(calls[1][2].data.chunk_no, undefined);
  assert.equal(calls[1][2].data.page, 2);
  assert.equal(
    calls[1][2].data.source_hash_snapshot,
    source.source_hash_snapshot
  );
});

test("Widget 来源点击由宿主预览接管，普通外链保留原行为", () => {
  let prevented = 0;
  let opened;
  const click = href =>
    exports.handleKnowledgeCitationClick(
      {
        target: new LinkTarget(href),
        preventDefault() {
          prevented++;
        },
        stopPropagation() {}
      },
      value => {
        opened = value;
      }
    );
  click(address);
  assert.equal(opened, address);
  assert.equal(prevented, 1);
  click("https://example.com");
  assert.equal(prevented, 1);
  opened = undefined;
  click(`${address}/extra`);
  assert.equal(prevented, 2);
  assert.equal(opened, undefined);
});
