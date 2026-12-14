import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";
import { parse } from "@vue/compiler-sfc";
import ts from "typescript";
import * as vue from "vue";

function setup(api, position = {}) {
  const source = parse(readFileSync(new URL(
    "../../../knowledge/web/src/views/knowledge/components/PositionResponsibilities.vue", import.meta.url
  ), "utf8")).descriptor.scriptSetup.content;
  const exports = {};
  const errors = [];
  const confirmations = [];
  const dependencies = {
    vue: { ...vue, onMounted() {} },
    "vue-router": { useRouter: () => ({}) },
    "element-plus": {
      ElMessage: { success() {}, warning() {}, error: text => errors.push(text) },
      ElMessageBox: { confirm: async (...args) => {
        confirmations.push(args);
        if (!confirmations.accept) throw new Error("cancel");
      } }
    },
    "@/utils/http": { getHttpErrorMessage: cause => cause.message },
    "@plugins/knowledge/web/src/api/knowledge": api
  };
  runInNewContext(ts.transpileModule(`${source}\nexport { load, reload, save, editor, loaded, editable, error, document, versions };`, {
    compilerOptions: { module: ts.ModuleKind.CommonJS }
  }).outputText, {
    exports,
    defineProps: () => ({ position: { knowledge_base_id: "base", overview_document_id: null, can_contribute: true, ...position } }),
    require: name => {
      if (name.endsWith(".vue")) return {};
      if (!(name in dependencies)) throw new Error(name);
      return dependencies[name];
    }
  });
  return { ...exports, errors, confirmations };
}

test("岗位职责读取完整原文并携带版本标记保存，失败保留输入", async () => {
  const content = "完整正文".repeat(1000);
  const saved = [];
  let fail = false;
  const page = setup({
    listDocumentPage: async params => {
      assert.equal(params.knowledge_base_id, "base");
      return { code: 0, data: { items: [{ id: "responsibilities", document_name: "岗位职责.md" }] } };
    },
    getDocumentEditor: async id => {
      assert.equal(id, "responsibilities");
      return { code: 0, data: { document_name: "岗位职责.md", content, source_hash_snapshot: "token" } };
    },
    saveDocumentEditor: async (id, data) => {
      if (fail) throw new Error("版本冲突");
      saved.push({ id, ...data });
      return { code: 0, data: { version_id: "v2" } };
    }
  });
  let opened;
  page.versions.value = { open: (...args) => { opened = args; } };
  await page.load();
  assert.equal(page.editor.content, content);
  await page.save();
  assert.equal(saved[0].content.length, 4000);
  assert.equal(saved[0].source_hash_snapshot, "token");
  assert.equal(opened[2], "v2");
  fail = true;
  page.editor.content = "未保存的修改";
  await page.save();
  assert.equal(page.editor.content, "未保存的修改");
  assert.equal(page.errors[0], "版本冲突");
  assert.equal(page.editable.value, false);
  assert.match(page.error.value, /重新读取核对.*已保留编辑内容/);
});

test("无职责文件时留空，填写后创建岗位职责.md，创建失败保留输入", async () => {
  let created;
  let fail = true;
  let opened;
  const page = setup({
    listDocumentPage: async () => ({ code: 0, data: { items: created ? [created] : [] } }),
    getKnowledgeDocument: () => assert.fail("不能回退到默认岗位说明"),
    getDocumentEditor: async () => ({ code: 0, data: {
      document_name: created.document_name, content: created.content, source_hash_snapshot: "token"
    } }),
    createManualDocument: async (baseId, data) => {
      assert.equal(baseId, "base");
      assert.equal(data.document_name, "岗位职责.md");
      if (fail) throw new Error("创建失败");
      created = { id: "new-document", latest_version_id: "v1", ...data };
      return { code: 0, data: created };
    },
    saveDocumentEditor: () => assert.fail("首次保存应新建文档")
  });
  page.versions.value = { open: (...args) => { opened = args; } };
  await page.load();
  assert.equal(page.loaded.value, true);
  assert.equal(page.editor.content, "");
  assert.equal(page.editor.document_name, "岗位职责.md");
  await page.save();
  assert.equal(created, undefined);
  page.editor.content = "用户手动填写的岗位职责";
  await page.save();
  assert.equal(page.editor.content, "用户手动填写的岗位职责");
  assert.equal(page.errors[0], "创建失败");
  fail = false;
  await page.save();
  assert.equal(created.content, "用户手动填写的岗位职责");
  assert.equal(page.document.value.id, "new-document");
  assert.equal(opened[2], "v1");
});

test("读取失败禁止保存，不能将请求失败当作文件不存在", async () => {
  let fail = false;
  const page = setup({
    listDocumentPage: async () => {
      if (fail) throw new Error("无权编辑");
      return { code: 0, data: { items: [] } };
    },
    createManualDocument: () => assert.fail("加载失败不能新建"),
    saveDocumentEditor: () => assert.fail("加载失败不能保存")
  });
  await page.load();
  assert.equal(page.editor.content, "");
  fail = true;
  await page.load();
  assert.equal(page.loaded.value, false);
  await page.save();
});


test("已有绑定岗位说明时直接读取该文档，不另建同名职责文件", async () => {
  const page = setup({
    getKnowledgeDocument: async id => {
      assert.equal(id, "overview");
      return { code: 0, data: { id, document_name: "质检员工作职责.md" } };
    },
    getDocumentEditor: async id => {
      assert.equal(id, "overview");
      return { code: 0, data: { document_name: "质检员工作职责.md", content: "完整岗位职责", source_hash_snapshot: "v1" } };
    },
    listDocumentPage: () => assert.fail("已有绑定不按固定文件名搜索"),
    createManualDocument: () => assert.fail("不能重复创建职责")
  }, { overview_document_id: "overview" });
  await page.load();
  assert.equal(page.document.value.id, "overview");
  assert.equal(page.editor.content, "完整岗位职责");
});

test("只读岗位成员读取完整正式 Markdown，不使用上下文摘要或编辑接口", async () => {
  const content = "完整正文".repeat(2000);
  const page = setup({
    readPublishedMarkdown: async id => {
      assert.equal(id, "overview");
      return { code: 0, data: { document_name: "质检员职责.md", content } };
    },
    getDocumentEditor: () => assert.fail("只读成员不调用编辑接口")
  }, { overview_document_id: "overview", can_contribute: false, summary: "截断摘要" });
  await page.load();
  assert.equal(page.loaded.value, true);
  assert.equal(page.editor.content, content);
});

test("他人待处理版本不影响展示正式正文，且不能编辑保存", async () => {
  const page = setup({
    getKnowledgeDocument: async id => ({ code: 0, data: { id } }),
    getDocumentEditor: async () => { throw new Error("该文档已有其他人员的待处理版本"); },
    readPublishedMarkdown: async id => {
      assert.equal(id, "overview");
      return { code: 0, data: { document_name: "岗位工作.md", content: "完整正式正文" } };
    },
    saveDocumentEditor: () => assert.fail("待处理期间不能保存")
  }, { overview_document_id: "overview" });
  await page.load();
  assert.equal(page.loaded.value, true);
  assert.equal(page.editable.value, false);
  assert.equal(page.editor.content, "完整正式正文");
  assert.equal(page.editor.source_hash_snapshot, "");
  assert.match(page.error.value, /其他人员的待处理版本.*当前展示已发布正文/);
  await page.save();
});

test("编辑受限且正式正文不可读取时仍禁止保存", async () => {
  const page = setup({
    getKnowledgeDocument: async id => ({ code: 0, data: { id } }),
    getDocumentEditor: async () => ({ code: 409, message: "版本正在发布" }),
    readPublishedMarkdown: async () => ({ code: 404, message: "暂无可读的正式正文" }),
    saveDocumentEditor: () => assert.fail("读取失败不能保存")
  }, { overview_document_id: "overview" });
  await page.load();
  assert.equal(page.loaded.value, false);
  assert.equal(page.editable.value, false);
  assert.equal(page.error.value, "暂无可读的正式正文");
  await page.save();
});

for (const state of ["新版已发布", "新版正在发布", "检查请求失败"]) {
  test(`保存前发现${state}时停止提交并保留输入，重新读取须确认`, async () => {
    let changed = false;
    const page = setup({
      getKnowledgeDocument: async id => ({ code: 0, data: { id } }),
      getDocumentEditor: async () => {
        if (changed && state === "新版正在发布") return { code: 409, message: "版本已冻结，请等待发布" };
        if (changed && state === "检查请求失败") throw new Error("网络异常");
        return { code: 0, data: {
          document_name: "岗位工作.md", content: changed ? "新版正文" : "旧版正文",
          source_hash_snapshot: changed ? "new" : "old"
        } };
      },
      saveDocumentEditor: () => assert.fail("版本检查未通过不能提交")
    }, { overview_document_id: "overview" });
    await page.load();
    page.editor.content = "我的未保存修改";
    changed = true;
    await page.save();
    assert.equal(page.editable.value, false);
    assert.equal(page.editor.content, "我的未保存修改");
    assert.equal(page.editor.source_hash_snapshot, "old");
    assert.match(page.error.value, /重新读取核对.*已保留编辑内容/);
    await page.reload();
    assert.equal(page.confirmations.length, 1);
    assert.equal(page.editor.content, "我的未保存修改");
    if (state === "新版已发布") {
      page.confirmations.accept = true;
      await page.reload();
      assert.equal(page.editor.content, "新版正文");
      assert.equal(page.editor.source_hash_snapshot, "new");
      assert.equal(page.editable.value, true);
      assert.equal(page.error.value, "");
    }
  });
}


test("文档查看读取完整 Markdown，失败不回退到分块", async () => {
  const source = parse(readFileSync(new URL(
    "../../../knowledge/web/src/views/knowledge/components/DocumentValidation.vue", import.meta.url
  ), "utf8")).descriptor.scriptSetup.content;
  const exports = {};
  const content = "# 完整原文件\n".repeat(1000);
  let fail = false;
  const errors = [];
  runInNewContext(ts.transpileModule(`${source}\nexport { openReader, markdown, dialog };`, {
    compilerOptions: { module: ts.ModuleKind.CommonJS }
  }).outputText, {
    exports, defineOptions() {}, defineExpose() {},
    require: name => {
      if (name === "vue") return vue;
      if (name === "element-plus") return { ElMessage: { error: message => errors.push(message) } };
      if (name === "@/utils/http") return { getHttpErrorMessage: cause => cause.message };
      if (name.endsWith(".vue")) return {};
      return {
        readPublishedMarkdown: async id => {
          assert.equal(id, "md");
          if (fail) throw new Error("无权读取");
          return { code: 0, data: { content, document_name: "职责.md" } };
        },
        readKnowledgeDocument: () => assert.fail("Markdown 查看不能调用分块接口")
      };
    }
  });
  await exports.openReader({ id: "md", document_name: "职责.md", document_type: "manual" });
  assert.equal(exports.markdown.value.content, content);
  assert.equal(exports.dialog.value, true);
  exports.dialog.value = false;
  fail = true;
  await exports.openReader({ id: "md", document_name: "职责.md", document_type: "manual" });
  assert.equal(exports.markdown.value, undefined);
  assert.equal(exports.dialog.value, false);
  assert.deepEqual(errors, ["无权读取"]);
});


test("图片文档查看直接签发原图链接，缺失原件时才回退到分块", async () => {
  const source = parse(readFileSync(new URL(
    "../../../knowledge/web/src/views/knowledge/components/DocumentValidation.vue", import.meta.url
  ), "utf8")).descriptor.scriptSetup.content;
  const exports = {};
  let mode = "ok";
  let chunkCalls = 0;
  const errors = [];
  runInNewContext(ts.transpileModule(`${source}\nexport { openReader, image, document, dialog };`, {
    compilerOptions: { module: ts.ModuleKind.CommonJS }
  }).outputText, {
    exports, defineOptions() {}, defineExpose() {},
    require: name => {
      if (name === "vue") return vue;
      if (name === "element-plus") return { ElMessage: { error: message => errors.push(message) } };
      if (name === "@/utils/http") return {
        getHttpErrorMessage: cause => cause?.response?.data?.message || cause?.message || "失败"
      };
      if (name.endsWith(".vue")) return {};
      return {
        readPublishedImageLink: async id => {
          assert.equal(id, "img-1");
          if (mode === "missing-original") {
            throw { response: { status: 404, data: { message: "暂无可预览的正式原件" } } };
          }
          if (mode === "denied") {
            throw { response: { status: 404, data: { message: "文档不存在或无权访问" } } };
          }
          return { code: 0, data: { file_name: "photo.jpg", url: "https://cdn.example.com/photo.jpg" } };
        },
        readKnowledgeDocument: async id => {
          chunkCalls += 1;
          return { data: { document_name: "photo.jpg", page: 1, page_size: 10, total_chunks: 1, chunks: [{ chunk_index: 0, content: `chunk:${id}`, truncated: false }] } };
        }
      };
    }
  });

  await exports.openReader({ id: "img-1", document_name: "tmp_abc.JPG", document_type: "file" });
  assert.equal(exports.image.value.document_name, "photo.jpg");
  assert.equal(exports.image.value.url, "https://cdn.example.com/photo.jpg");
  assert.equal(exports.dialog.value, true);
  assert.equal(chunkCalls, 0);

  exports.dialog.value = false;
  mode = "denied";
  await exports.openReader({ id: "img-1", document_name: "tmp_abc.JPG", document_type: "file" });
  assert.equal(exports.image.value, undefined);
  assert.equal(exports.dialog.value, false);
  assert.equal(chunkCalls, 0);
  assert.deepEqual(errors, ["文档不存在或无权访问"]);

  mode = "missing-original";
  await exports.openReader({ id: "img-1", document_name: "tmp_abc.JPG", document_type: "file" });
  assert.equal(exports.image.value, undefined);
  assert.equal(exports.document.value.chunks[0].content, "chunk:img-1");
  assert.equal(exports.dialog.value, true);
  assert.equal(chunkCalls, 1);
});
