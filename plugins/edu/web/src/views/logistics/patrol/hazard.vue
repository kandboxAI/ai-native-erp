<script setup lang="ts">
import { onMounted, reactive, ref } from "vue";
import { ElMessage } from "element-plus";
import DetailDialog from "./DetailDialog.vue";
import DetailPhotoGallery from "./DetailPhotoGallery.vue";
import { useRoute } from "vue-router";
import { useMenuNavigation } from "@/utils/menuView";
import { useUserStoreHook } from "@/store/modules/user";
import { getHttpErrorMessage } from "@/utils/http";
import {
  getElevatorHazard,
  getHazardFilters,
  type InspectionOption,
  listElevatorHazards,
  type ElevatorHazard,
} from "@plugins/edu/web/src/api/eduPatrol";
defineOptions({ name: "LogisticsElevatorHazards" });
const route = useRoute();
const navigateMenu = useMenuNavigation();
const userStore = useUserStoreHook();
const kinds: Record<string, string> = {
  daily: "日管控",
  weekly: "周排查",
  monthly: "月调度",
};
const elevators = ref<InspectionOption[]>([]);
const risks = {
  unassessed: "待核定",
  general: "一般",
  larger: "较大",
  major: "重大",
};
const rows = ref<ElevatorHazard[]>([]),
  total = ref(0),
  loading = ref(false);
const query = reactive({
  page: 1,
  page_size: 20,
  keyword: "",
  risk_level_code: "",
  dates: [] as string[],
  elevator_id: "",
  inspection_kind:
    typeof route.query.inspection_kind === "string" &&
    route.query.inspection_kind in kinds
      ? route.query.inspection_kind
      : "",
  source_record_id:
    typeof route.query.source_record_id === "string"
      ? route.query.source_record_id
      : "",
});
const visible = ref(false),
  detail = ref<ElevatorHazard>();
let listSeq = 0;
async function load() {
  const request = ++listSeq;
  loading.value = true;
  try {
    const { data } = await listElevatorHazards({
      page: query.page,
      page_size: query.page_size,
      keyword: query.keyword || undefined,
      elevator_id: query.elevator_id || undefined,
      inspection_kind: query.inspection_kind || undefined,
      source_record_id: query.source_record_id || undefined,
      risk_level_code: query.risk_level_code || undefined,
      date_from: query.dates?.[0],
      date_to: query.dates?.[1],
    });
    if (request === listSeq) {
      rows.value = data.list;
      total.value = data.total;
    }
  } catch (error) {
    if (request === listSeq) ElMessage.error(getHttpErrorMessage(error));
  } finally {
    if (request === listSeq) loading.value = false;
  }
}
function search() {
  query.page = 1;
  load();
}
function reset() {
  Object.assign(query, {
    keyword: "",
    risk_level_code: "",
    dates: [],
    elevator_id: "",
    inspection_kind: "",
    source_record_id: "",
  });
  search();
}
async function open(row: ElevatorHazard) {
  try {
    detail.value = (await getElevatorHazard(row.id)).data;
    visible.value = true;
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error));
  }
}
function viewSource(source: NonNullable<ElevatorHazard["sources"]>[number]) {
  try {
    if (
      !navigateMenu("records", {
        record_id: source.record_id,
        inspection_kind: source.inspection_type_code,
      })
    )
      ElMessage.warning("请先同步巡查菜单并重新登录");
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error));
  }
}
function canViewSource(kind: string) {
  return (
    userStore.permissions.includes("patrol_record:list") &&
    (kind !== "daily" || userStore.permissions.includes("patrol_record:detail"))
  );
}
onMounted(async () => {
  await Promise.all([
    load(),
    (async () => {
      try {
        elevators.value = (await getHazardFilters()).data.elevators;
      } catch (error) {
        ElMessage.error(getHttpErrorMessage(error));
      }
    })(),
  ]);
});
</script>
<template>
  <ReListPresentation>
    <div class="list-page list-presentation-container">
      <ReListHeading data-list-key="elevator-hazards-v2" />
      <section class="list-query-panel">
        <el-form inline class="list-filters" @submit.prevent="search">
          <el-form-item v-if="query.source_record_id" label="来源巡查"
            ><el-tag
              closable
              @close="
                query.source_record_id = '';
                search();
              "
              >{{ route.query.source_name || "已关联巡查" }}</el-tag
            ></el-form-item
          >
          <el-form-item label="关键词"
            ><el-input
              v-model="query.keyword"
              clearable
              placeholder="请输入问题 / 电梯 / 人员"
          /></el-form-item>
          <el-form-item label="电梯"
            ><el-select
              v-model="query.elevator_id"
              clearable
              filterable
              placeholder="请选择电梯"
              ><el-option
                v-for="item in elevators"
                :key="item.id"
                :value="item.id"
                :label="item.name" /></el-select
          ></el-form-item>
          <el-form-item label="来源类型"
            ><el-select
              v-model="query.inspection_kind"
              clearable
              placeholder="请选择来源类型"
              ><el-option
                v-for="(label, key) in kinds"
                :key="key"
                :value="key"
                :label="label" /></el-select
          ></el-form-item>
          <el-form-item label="风险等级"
            ><el-select
              v-model="query.risk_level_code"
              clearable
              placeholder="请选择风险等级"
              ><el-option
                v-for="(label, key) in risks"
                :key="key"
                :label="label"
                :value="key" /></el-select
          ></el-form-item>
          <el-form-item label="发现日期"
            ><el-date-picker
              v-model="query.dates"
              type="daterange"
              value-format="YYYY-MM-DD"
              start-placeholder="开始日期"
              end-placeholder="结束日期"
          /></el-form-item>
          <el-form-item
            ><div class="list-query-actions">
              <el-button
                data-list-query="search"
                type="primary"
                native-type="submit"
                :loading="loading"
                >查询</el-button
              ><el-button data-list-query="reset" @click="reset"
                >重置</el-button
              >
            </div></el-form-item
          >
        </el-form>
        <ReListTable
          v-loading="loading"
          :data="rows"
          :list-heading="false"
          list-key="elevator-hazards-v2"
          :list-refresh="load"
        >
          <el-table-column
            prop="discovered_on"
            label="发现日期"
            min-width="120"
          />
          <el-table-column
            prop="elevator_name"
            label="电梯"
            min-width="160"
            show-overflow-tooltip
          />
          <el-table-column
            prop="description"
            label="隐患描述"
            min-width="260"
            show-overflow-tooltip
          />
          <el-table-column
            prop="risk_level_code"
            label="风险等级"
            min-width="110"
            ><template #default="{ row }">{{
              row.risk_level_label
            }}</template></el-table-column
          >
          <el-table-column
            prop="responsible_name"
            label="责任人员"
            min-width="120"
            ><template #default="{ row }">{{
              row.responsible_name || "—"
            }}</template></el-table-column
          >
          <el-table-column label="来源巡查" min-width="160"
            ><template #default="{ row }">{{
              [
                ...new Set(
                  (row.sources || []).map(
                    (source) => kinds[source.inspection_type_code],
                  ),
                ),
              ].join("、") || "—"
            }}</template></el-table-column
          >
          <el-table-column
            prop="created_at"
            label="登记时间"
            min-width="170"
            list-hidden
          />
          <el-table-column label="操作" width="90" fixed="right"
            ><template #default="{ row }"
              ><el-button
                data-action="view"
                link
                type="primary"
                @click="open(row as ElevatorHazard)"
                >详情</el-button
              ></template
            ></el-table-column
          >
          <template #list-pagination
            ><ReListPagination
              v-model:current-page="query.page"
              v-model:page-size="query.page_size"
              :total="total"
              @change="load"
          /></template>
        </ReListTable>
      </section>
    </div>
    <DetailDialog v-model="visible" title="隐患登记详情" width="920px">
      <template v-if="detail">
        <section class="patrol-detail-section">
          <div class="patrol-section-heading"><h3>基本信息</h3></div>
          <dl class="patrol-detail-meta">
            <div>
              <dt>电梯名称</dt>
              <dd>{{ detail.elevator_name }}</dd>
            </div>
            <div>
              <dt>风险等级</dt>
              <dd>
                <el-tag
                  :type="
                    detail.risk_level_code === 'major'
                      ? 'danger'
                      : detail.risk_level_code === 'larger'
                        ? 'warning'
                        : 'info'
                  "
                  >{{ detail.risk_level_label }}</el-tag
                >
              </dd>
            </div>
            <div>
              <dt>发现日期</dt>
              <dd>{{ detail.discovered_on }}</dd>
            </div>
            <div>
              <dt>责任人员</dt>
              <dd>
                {{
                  detail.responsible_name || detail.discoverer_name || "未记录"
                }}
              </dd>
            </div>
            <div>
              <dt>登记时间</dt>
              <dd>{{ detail.created_at || "—" }}</dd>
            </div>
          </dl>
        </section>
        <section class="patrol-detail-section">
          <div class="patrol-section-heading"><h3>隐患描述</h3></div>
          <p class="patrol-note">{{ detail.description }}</p>
        </section>
        <section class="patrol-detail-section">
          <div class="patrol-section-heading">
            <h3>
              来源巡查与现场照片
              <small>共 {{ detail.sources?.length || 0 }} 项</small>
            </h3>
          </div>
          <article
            v-for="source in detail.sources"
            :key="source.record_id + source.item_name"
            class="patrol-evidence-card"
          >
            <div class="patrol-evidence-heading">
              <div>
                <p>
                  <el-tag size="small" effect="plain">{{
                    kinds[source.inspection_type_code] || "巡查"
                  }}</el-tag>
                  {{ source.item_name }}
                </p>
                <time>检查日期：{{ source.inspection_date }}</time>
              </div>
              <el-button
                v-if="canViewSource(source.inspection_type_code)"
                data-action="view"
                link
                type="primary"
                @click="viewSource(source)"
                >查看来源巡查</el-button
              >
            </div>
            <DetailPhotoGallery :photos="source.photos || []" />
          </article>
          <p v-if="!detail.sources?.length" class="patrol-empty">
            暂无关联巡查
          </p>
        </section>
        <section class="patrol-detail-section">
          <div class="patrol-section-heading"><h3>登记记录</h3></div>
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
          <p v-else class="patrol-empty">暂无登记记录</p>
        </section>
      </template>
    </DetailDialog>
  </ReListPresentation>
</template>
