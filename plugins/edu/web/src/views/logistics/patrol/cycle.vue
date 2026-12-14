<script setup lang="ts">
import { computed, ref } from "vue";
import DetailDialog from "./DetailDialog.vue";
import DetailPhotoGallery from "./DetailPhotoGallery.vue";
import { ElMessage, ElMessageBox } from "element-plus";
import { useUserStoreHook } from "@/store/modules/user";
import { getHttpErrorMessage } from "@/utils/http";
import {
  actElevatorCycle,
  getElevatorCycle,
  type ElevatorCycle,
  type ElevatorCycleItem,
} from "@plugins/edu/web/src/api/eduPatrol";
const emit = defineEmits<{ changed: [] }>();
const permissions = useUserStoreHook().permissions;
const busy = ref(false);
const visible = ref(false);
const detail = ref<ElevatorCycle>();
let detailSeq = 0;
async function open(id: string) {
  const request = ++detailSeq;
  try {
    const { data } = await getElevatorCycle(id);
    if (request !== detailSeq) return;
    detail.value = data;
    visible.value = true;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error));
  }
}
defineExpose({ open });
async function act(action: "void") {
  const row = detail.value;
  if (!row || busy.value) return;
  try {
    const { value } = await ElMessageBox.prompt(
      "请填写作废原因",
      "作废巡查记录",
      {
        inputType: "textarea",
        inputValidator: (value) =>
          (!!value?.trim() && value.trim().length <= 2000) ||
          "请填写意见，最多2000字",
      },
    );
    busy.value = true;
    await actElevatorCycle(row, action, value.trim());
    ElMessage.success("处理成功");
    await open(row.id);
    emit("changed");
  } catch (error) {
    if (error !== "cancel" && error !== "close")
      ElMessage.error(getHttpErrorMessage(error));
  } finally {
    busy.value = false;
  }
}
const title = computed(() =>
  detail.value?.inspection_type_code === "monthly"
    ? "月调度记录详情"
    : "周排查记录详情",
);
const evidence = computed(() =>
  (detail.value?.events || []).filter((event) => event.photos?.length),
);
function notes(item: ElevatorCycleItem) {
  return [
    { label: "问题", value: item.issue_description },
    { label: "措施", value: item.action_taken },
    { label: "备注", value: item.remark },
  ].filter((note) => !!note.value);
}
const hasNotes = computed(() =>
  detail.value?.items?.some((item) => notes(item).length),
);
function resultType(code: string | null) {
  return code === "qualified"
    ? "success"
    : code === "unqualified"
      ? "danger"
      : "info";
}
</script>

<template>
  <DetailDialog v-model="visible" :title="title">
    <template v-if="detail">
      <section class="patrol-detail-section">
        <div class="patrol-section-heading"><h3>基本信息</h3></div>
        <dl class="patrol-detail-meta">
          <div>
            <dt>电梯名称</dt>
            <dd>{{ detail.elevator_name }}</dd>
          </div>
          <div>
            <dt>检查日期</dt>
            <dd>{{ detail.inspection_date }}</dd>
          </div>
          <div>
            <dt>记录状态</dt>
            <dd>
              <el-tag
                :type="detail.status_code === 'recorded' ? 'success' : 'info'"
                >{{ detail.status_label }}</el-tag
              >
            </dd>
          </div>
          <div>
            <dt>检查人员</dt>
            <dd>{{ detail.inspector_name }}</dd>
          </div>
          <div>
            <dt>检查周期</dt>
            <dd>
              {{ detail.period_start || "—" }} 至 {{ detail.period_end || "—" }}
            </dd>
          </div>
          <div>
            <dt>复核人员</dt>
            <dd>—</dd>
          </div>
        </dl>
      </section>
      <section class="patrol-detail-section">
        <div class="patrol-section-heading">
          <h3>
            检查项目 <small>共 {{ detail.items?.length || 0 }} 项</small>
          </h3>
        </div>
        <el-table
          :data="detail.items"
          class="patrol-detail-table patrol-check-table"
          border
        >
          <el-table-column type="index" label="序号" width="58" />
          <el-table-column prop="category" label="检查分类" min-width="140" />
          <el-table-column prop="item_name" label="检查项目" min-width="130" />
          <el-table-column prop="content" label="检查内容" min-width="300" />
          <el-table-column label="检查结果" width="104"
            ><template #default="{ row }"
              ><el-tag :type="resultType(row.result_code)">{{
                row.result_label || "未填写"
              }}</el-tag></template
            ></el-table-column
          >
          <el-table-column v-if="hasNotes" label="检查说明" min-width="240"
            ><template #default="{ row }">
              <p
                v-for="note in notes(row as ElevatorCycleItem)"
                :key="note.label"
                class="patrol-item-note"
              >
                <span>{{ note.label }}：</span>{{ note.value }}
              </p>
              <span
                v-if="!notes(row as ElevatorCycleItem).length"
                class="patrol-empty"
                >—</span
              >
            </template></el-table-column
          >
        </el-table>
        <div class="patrol-check-cards">
          <article
            v-for="(item, index) in detail.items"
            :key="item.id"
            class="patrol-check-card"
          >
            <header>
              <strong>{{ index + 1 }}. {{ item.item_name }}</strong
              ><el-tag :type="resultType(item.result_code)">{{
                item.result_label || "未填写"
              }}</el-tag>
            </header>
            <p class="patrol-empty">{{ item.category }}</p>
            <p class="patrol-check-content">{{ item.content }}</p>
            <p
              v-for="note in notes(item)"
              :key="note.label"
              class="patrol-item-note"
            >
              <span>{{ note.label }}：</span>{{ note.value }}
            </p>
          </article>
        </div>
      </section>
      <section class="patrol-detail-section">
        <div class="patrol-section-heading"><h3>现场照片</h3></div>
        <article
          v-for="event in evidence"
          :key="event.id"
          class="patrol-evidence-card"
        >
          <div class="patrol-evidence-heading">
            <p>{{ event.actor_name }}</p>
            <time>{{ event.created_at }}</time>
          </div>
          <DetailPhotoGallery :photos="event.photos" />
        </article>
        <p v-if="!evidence.length" class="patrol-empty">暂无可查看的现场照片</p>
      </section>
      <section class="patrol-detail-section">
        <div class="patrol-section-heading"><h3>操作记录</h3></div>
        <el-timeline v-if="detail.events?.length" class="patrol-timeline">
          <el-timeline-item
            v-for="event in detail.events"
            :key="event.id"
            :timestamp="event.created_at"
            placement="top"
          >
            <strong>{{ event.actor_name }}</strong>
            <p class="patrol-event-note">{{ event.note }}</p>
          </el-timeline-item>
        </el-timeline>
        <p v-else class="patrol-empty">暂无操作记录</p>
      </section>
    </template>
    <template #footer>
      <el-button :disabled="busy" data-action="neutral" @click="visible = false"
        >关闭</el-button
      >
      <el-button
        v-if="
          detail &&
          permissions.includes('patrol_record:delete') &&
          detail.status_code !== 'voided'
        "
        type="danger"
        data-action="void"
        :loading="busy"
        @click="act('void')"
        >作废</el-button
      >
    </template>
  </DetailDialog>
</template>
