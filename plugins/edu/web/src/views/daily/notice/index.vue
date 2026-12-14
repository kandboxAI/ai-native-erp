<script setup lang="ts">
import { computed, onMounted, reactive, ref } from "vue";
import { message } from "@/utils/message";
import {
  executeDailyAction,
  getDailyList,
  saveDailyRow
} from "@plugins/edu/web/src/api/eduDailyManagement";
import { statusTagType } from "@plugins/edu/web/src/views/daily/schemas";

defineOptions({ name: "DailyNotice" });

const loading = ref(false);
const rows = ref<Record<string, any>[]>([]);
const keyword = ref("");
const status = ref("");
const dialogVisible = ref(false);
const detailVisible = ref(false);
const currentNotice = ref<Record<string, any>>({});
const form = reactive<Record<string, any>>({});

const filteredRows = computed(() =>
  rows.value.filter(row => {
    return (
      (!keyword.value ||
        `${row.title}${row.category}${row.publisher}`.includes(
          keyword.value
        )) &&
      (!status.value || row.status === status.value)
    );
  })
);

async function loadData() {
  loading.value = true;
  try {
    const { data } = await getDailyList({
      entity: "notice",
      page: 1,
      pageSize: 200
    });
    rows.value = data.list;
  } finally {
    loading.value = false;
  }
}

function openForm(row?: Record<string, any>) {
  Object.keys(form).forEach(key => delete form[key]);
  Object.assign(
    form,
    row || {
      title: "",
      category: "校务通知",
      audience: "全校师生",
      publisher: "学生工作处",
      publish_time: "",
      confirm_required: "否",
      content: "",
      recipient_count: 0,
      read_count: 0,
      confirm_count: 0,
      status: "草稿"
    }
  );
  dialogVisible.value = true;
}

async function submitForm(publish = false) {
  if (!form.title || !form.content || !form.audience) {
    message("请完整填写标题、发布范围和正文", { type: "warning" });
    return;
  }
  const result = await saveDailyRow({ entity: "notice", ...form });
  if (!result.success) {
    message(result.message || "通知保存失败", { type: "warning" });
    return;
  }
  if (publish) {
    const publishResult = await executeDailyAction({
      entity: "notice",
      name: result.data.name,
      action: "publish"
    });
    if (!publishResult.success) {
      message(publishResult.message || "通知发布失败", { type: "warning" });
      return;
    }
  }
  message(publish ? "通知已发布并生成阅读回执" : "草稿已保存", {
    type: "success"
  });
  dialogVisible.value = false;
  await loadData();
}

async function publishNotice(row: Record<string, any>) {
  const result = await executeDailyAction({
    entity: "notice",
    name: row.name,
    action: "publish"
  });
  if (!result.success) {
    message(result.message || "通知发布失败", { type: "warning" });
    return;
  }
  message("通知已发布", { type: "success" });
  await loadData();
}

function openDetail(row: Record<string, any>) {
  currentNotice.value = row;
  detailVisible.value = true;
}

function readRate(row: Record<string, any>) {
  return row.recipient_count
    ? Math.round((row.read_count / row.recipient_count) * 100)
    : 0;
}

onMounted(loadData);
</script>

<template>
  <div v-loading="loading" class="daily-page">
    <el-card shadow="never">
      <div class="toolbar">
        <el-input
          v-model="keyword"
          clearable
          placeholder="搜索通知标题"
          class="w-57.5!"
        />
        <el-select
          v-model="status"
          clearable
          placeholder="发布状态"
          class="w-35!"
        >
          <el-option
            v-for="item in ['草稿', '已发布', '已撤回']"
            :key="item"
            :label="item"
            :value="item"
          />
        </el-select>
        <div class="toolbar-spacer" />
        <el-button
          data-action="primary"
          v-perms="['daily:notice:create']"
          type="primary"
          @click="openForm()"
          >新建通知</el-button
        >
      </div>

      <el-table :data="filteredRows" stripe class="mt-4">
        <el-table-column prop="title" label="通知标题" min-width="230" />
        <el-table-column prop="category" label="分类" width="110" />
        <el-table-column prop="audience" label="发布范围" min-width="130" />
        <el-table-column prop="publisher" label="发布单位" width="120" />
        <el-table-column prop="publish_time" label="发布时间" min-width="150" />
        <el-table-column label="需要确认" width="90">
          <template #default="{ row }">
            <el-tag
              :type="row.confirm_required === '是' ? 'warning' : 'info'"
              effect="plain"
            >
              {{ row.confirm_required }}
            </el-tag>
          </template>
        </el-table-column>
        <el-table-column label="阅读进度" min-width="210">
          <template #default="{ row }">
            <el-progress
              :percentage="readRate(row)"
              :format="() => `${row.read_count}/${row.recipient_count}`"
            />
          </template>
        </el-table-column>
        <el-table-column label="状态" width="90">
          <template #default="{ row }">
            <el-tag :type="statusTagType(row.status)" effect="plain">{{
              row.status
            }}</el-tag>
          </template>
        </el-table-column>
        <el-table-column label="操作" fixed="right" width="180">
          <template #default="{ row }">
            <el-button data-action="view" link type="primary" @click="openDetail(row)"
              >详情</el-button
            >
            <el-button
              data-action="edit"
              v-if="row.status === '草稿'"
              v-perms="['daily:notice:create']"
              link
              type="primary"
              @click="openForm(row)"
            >
              编辑
            </el-button>
            <el-button
              data-action="success"
              v-if="row.status === '草稿'"
              v-perms="['daily:notice:publish']"
              link
              type="success"
              @click="publishNotice(row)"
            >
              发布
            </el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-card>

    <el-dialog v-model="dialogVisible" title="通知编辑" width="640px">
      <el-form label-width="100px">
        <el-form-item label="通知标题" required
          ><el-input v-model="form.title"
        /></el-form-item>
        <el-form-item label="通知分类"
          ><el-select v-model="form.category" class="w-full"
            ><el-option
              v-for="item in ['校务通知', '教学通知', '安全通知', '班级通知']"
              :key="item"
              :label="item"
              :value="item" /></el-select
        ></el-form-item>
        <el-form-item label="发布范围" required
          ><el-select
            v-model="form.audience"
            filterable
            allow-create
            class="w-full"
            ><el-option
              v-for="item in [
                '全校师生',
                '全体住宿生',
                '2026级',
                '2025级',
                '计算机应用2601班',
                '计算机应用2602班'
              ]"
              :key="item"
              :label="item"
              :value="item" /></el-select
        ></el-form-item>
        <el-form-item label="发布时间"
          ><el-date-picker
            v-model="form.publish_time"
            type="datetime"
            value-format="YYYY-MM-DD HH:mm"
            placeholder="留空则立即发布"
            class="w-full!"
        /></el-form-item>
        <el-form-item label="强制确认"
          ><el-radio-group v-model="form.confirm_required"
            ><el-radio value="是">是</el-radio
            ><el-radio value="否">否</el-radio></el-radio-group
          ></el-form-item
        >
        <el-form-item label="通知正文" required
          ><el-input v-model="form.content" type="textarea" :rows="7"
        /></el-form-item>
        <el-form-item label="附件"
          ><el-upload action="#" :auto-upload="false"
            ><el-button data-action="neutral">选择附件</el-button></el-upload
          ></el-form-item
        >
      </el-form>
      <template #footer>
        <el-button data-action="neutral" @click="dialogVisible = false">取消</el-button>
        <el-button data-action="primary" v-perms="['daily:notice:create']" @click="submitForm(false)"
          >保存草稿</el-button
        >
        <el-button
          data-action="success"
          v-perms="['daily:notice:publish']"
          type="primary"
          @click="submitForm(true)"
          >立即发布</el-button
        >
      </template>
    </el-dialog>

    <el-drawer v-model="detailVisible" title="通知详情与回执" size="520px">
      <el-descriptions :column="1" border>
        <el-descriptions-item label="标题">{{
          currentNotice.title
        }}</el-descriptions-item>
        <el-descriptions-item label="范围">{{
          currentNotice.audience
        }}</el-descriptions-item>
        <el-descriptions-item label="发布单位">{{
          currentNotice.publisher
        }}</el-descriptions-item>
        <el-descriptions-item label="阅读情况"
          >{{ currentNotice.read_count }}/{{
            currentNotice.recipient_count
          }}</el-descriptions-item
        >
        <el-descriptions-item label="确认情况"
          >{{ currentNotice.confirm_count }}/{{
            currentNotice.recipient_count
          }}</el-descriptions-item
        >
        <el-descriptions-item label="正文"
          ><div class="notice-content">
            {{ currentNotice.content }}
          </div></el-descriptions-item
        >
      </el-descriptions>
      <h4 class="mt-6 mb-3">阅读回执摘要</h4>
      <el-table
        :data="[
          { group: '已读', count: currentNotice.read_count },
          {
            group: '未读',
            count: Math.max(
              0,
              (currentNotice.recipient_count || 0) -
                (currentNotice.read_count || 0)
            )
          },
          { group: '已确认', count: currentNotice.confirm_count }
        ]"
      >
        <el-table-column prop="group" label="回执状态" />
        <el-table-column prop="count" label="人数" />
      </el-table>
    </el-drawer>
  </div>
</template>

<style scoped>
.daily-page {
  padding: 18px;
}

.toolbar {
  display: flex;
  gap: 10px;
  align-items: center;
}

.toolbar-spacer {
  flex: 1;
}

.notice-content {
  line-height: 1.8;
  white-space: pre-wrap;
}

.receipt-actions {
  display: flex;
  gap: 12px;
  align-items: center;
  margin-top: 18px;
  font-size: 12px;
  color: var(--el-text-color-secondary);
}
</style>
