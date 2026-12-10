<script setup lang="ts">
import { ref, computed } from "vue";
import { onLoad } from "@dcloudio/uni-app";
import {
  classResults,
  type Detail,
  type Row,
} from "@plugins/edu/miniprogram/src/api/eduExamRegister";
const data = ref<Detail>(),
  loading = ref(false),
  error = ref(""),
  classId = ref(""),
  keyword = ref(""),
  page = ref(1),
  selected = ref<Row>();
const selectedSubjects = computed(
  () => data.value?.subjects.filter((s) => selected.value?.scores[s.id]) || [],
);
let examId = "",
  sequence = 0;
const classes = computed(() => [
  { id: "", name: "全部授权班级" },
  ...(data.value?.classes || []),
]);
const classIndex = computed(() =>
  Math.max(
    0,
    classes.value.findIndex((c) => c.id === classId.value),
  ),
);
async function load() {
  const request = ++sequence;
  loading.value = true;
  error.value = "";
  try {
    const result = await classResults(examId, {
      class_id: classId.value || undefined,
      page: page.value,
      page_size: 20,
      keyword: keyword.value,
    });
    if (request === sequence) data.value = result;
  } catch (e) {
    if (request === sequence)
      error.value = e instanceof Error ? e.message : "成绩读取失败";
  } finally {
    if (request === sequence) loading.value = false;
  }
}
function changeClass(e: { detail: { value: string } }) {
  classId.value = classes.value[Number(e.detail.value)]?.id || "";
  page.value = 1;
  void load();
}
function search() {
  page.value = 1;
  void load();
}
function next(step: number) {
  page.value += step;
  void load();
}
onLoad((q) => {
  examId = String(q?.id || "");
  void load();
});
</script>
<template>
  <view class="page"
    ><view class="hero"
      ><text class="status">已发布考试</text
      ><text class="title">{{ data?.exam.exam_name || "考试成绩" }}</text
      ><text class="sub">学生为行，各科成绩为列</text></view
    ><view class="filters"
      ><picker
        :range="classes"
        range-key="name"
        :value="classIndex"
        @change="changeClass"
        ><view class="picker"
          >{{ classes[classIndex]?.name }}<text>⌄</text></view
        ></picker
      ><view class="search"
        ><input
          v-model="keyword"
          placeholder="学生姓名或学号"
          confirm-type="search"
          @confirm="search"
        /><button @tap="search">查询</button></view
      ></view
    >
    <view v-if="loading" class="state">正在读取成绩…</view
    ><view v-else-if="error" class="state" @tap="load"
      >{{ error }} · 点击重试</view
    ><template v-else-if="data"
      ><scroll-view scroll-x class="table-scroll"
        ><view class="table"
          ><view class="tr th"
            ><text class="student">学生</text
            ><text v-for="s in data.subjects" :key="s.id" class="cell">{{
              s.name
            }}</text
            ><text class="cell">总分</text></view
          ><view
            v-for="r in data.rows"
            :key="r.id"
            class="tr"
            @tap="selected = r"
            ><view class="student"
              ><text>{{ r.student_name }}</text
              ><text class="sub">{{ r.class_name }}</text></view
            ><text v-for="s in data.subjects" :key="s.id" class="cell">{{
              r.scores[s.id]?.is_absent
                ? "缺考"
                : (r.scores[s.id]?.score_value ?? "—")
            }}</text
            ><text class="cell total">{{ r.total_score ?? "—" }}</text></view
          ></view
        ></scroll-view
      ><view v-if="!data.rows.length" class="state">暂无符合条件的成绩</view
      ><view class="pagination"
        ><button :disabled="page === 1" @tap="next(-1)">上一页</button
        ><text
          >{{ page }} / {{ Math.max(1, Math.ceil(data.total / 20)) }} · 共{{
            data.total
          }}人</text
        ><button :disabled="page * 20 >= data.total" @tap="next(1)">
          下一页
        </button></view
      ></template
    >
    <view v-if="selected" class="mask" @tap="selected = undefined"
      ><view class="modal" @tap.stop
        ><view class="modal-heading"
          ><text>{{ selected.student_name }} · 成绩详情</text
          ><text @tap="selected = undefined">关闭</text></view
        ><scroll-view scroll-y class="detail-scroll"
          ><view v-for="s in selectedSubjects" :key="s.id" class="subject"
            ><view class="subject-title"
              ><text>{{ s.name }}</text
              ><text>{{
                selected.scores[s.id]?.is_absent
                  ? "缺考"
                  : (selected.scores[s.id]?.score_value ?? "—")
              }}</text></view
            ><view
              v-for="i in selected.scores[s.id]?.items"
              :key="i.id"
              class="item"
              ><view
                ><text>{{ i.item_name }}</text
                ><text class="sub"
                  >满分{{ i.full_score }} · 占{{ i.weight_ratio }}%</text
                ></view
              ><text>{{ i.score_value ?? "—" }}</text></view
            ><view
              v-for="f in selected.scores[s.id]?.followups"
              :key="f.id"
              class="follow"
              ><text
                >{{ f.kind_key === "makeup" ? "补考" : "重修" }} ·
                {{ f.attempt_date }} · {{ f.score_value }} /
                {{ f.full_score }}分</text
              ><text class="sub">{{ f.explanation }}</text></view
            ></view
          ></scroll-view
        ></view
      ></view
    >
  </view>
</template>
<style scoped>
.page {
  min-height: 100vh;
  background: #f5f7fb;
  padding: 26rpx;
  box-sizing: border-box;
  color: #23344a;
}
.hero {
  padding: 32rpx;
  background: linear-gradient(130deg, #e9f1ff, #f0f5fd);
  border-radius: 24rpx;
  margin-bottom: 22rpx;
}
.status {
  font-size: 22rpx;
  color: #597495;
}
.title {
  display: block;
  font-size: 40rpx;
  font-weight: 700;
  margin: 12rpx 0;
}
.sub {
  display: block;
  color: #8190a2;
  font-size: 22rpx;
  line-height: 1.6;
  overflow-wrap: anywhere;
}
.filters {
  background: #fff;
  padding: 22rpx;
  border-radius: 18rpx;
  margin-bottom: 22rpx;
}
.picker {
  display: flex;
  justify-content: space-between;
  font-size: 26rpx;
  padding: 14rpx 0;
}
.search {
  display: flex;
  gap: 16rpx;
  margin-top: 12rpx;
  align-items: center;
}
.search input {
  flex: 1;
  min-width: 0;
  font-size: 26rpx;
  background: #f5f7fb;
  padding: 18rpx;
  border-radius: 12rpx;
}
.search button,
.pagination button {
  margin: 0;
  padding: 0 22rpx;
  font-size: 24rpx;
  line-height: 64rpx;
}
.table-scroll {
  background: #fff;
  border-radius: 18rpx;
}
.table {
  display: table;
  min-width: 100%;
  width: max-content;
}
.tr {
  display: flex;
  align-items: stretch;
  border-bottom: 1rpx solid #edf0f5;
}
.th {
  background: #edf3fb;
  font-weight: 600;
}
.student {
  width: 240rpx;
  flex-shrink: 0;
  padding: 24rpx 18rpx;
  box-sizing: border-box;
  font-size: 26rpx;
}
.cell {
  width: 130rpx;
  flex-shrink: 0;
  text-align: center;
  box-sizing: border-box;
  padding: 24rpx 14rpx;
  font-size: 28rpx;
  display: flex;
  align-items: center;
  justify-content: center;
}
.total {
  color: #2e5d9f;
  font-weight: 700;
}
.pagination {
  display: flex;
  justify-content: space-between;
  align-items: center;
  gap: 12rpx;
  margin-top: 26rpx;
  font-size: 22rpx;
  color: #8190a2;
}
.state {
  padding: 70rpx 24rpx;
  text-align: center;
  color: #8190a2;
  font-size: 26rpx;
}
.mask {
  position: fixed;
  inset: 0;
  background: #10243e80;
  display: flex;
  align-items: flex-end;
  z-index: 50;
}
.modal {
  width: 100%;
  background: #fff;
  border-radius: 28rpx 28rpx 0 0;
  padding-bottom: env(safe-area-inset-bottom);
}
.modal-heading {
  display: flex;
  justify-content: space-between;
  padding: 30rpx;
  font-size: 30rpx;
  font-weight: 600;
}
.detail-scroll {
  height: 65vh;
}
.subject {
  padding: 28rpx;
  border-top: 12rpx solid #f5f7fb;
}
.subject-title,
.item {
  display: flex;
  justify-content: space-between;
  gap: 18rpx;
  font-size: 28rpx;
}
.subject-title {
  font-weight: 700;
  margin-bottom: 14rpx;
}
.item {
  padding: 16rpx 0;
}
.follow {
  background: #f5f7fb;
  padding: 18rpx;
  border-radius: 12rpx;
  margin-top: 14rpx;
  font-size: 24rpx;
}
</style>
