<script setup lang="ts">
import { computed, ref, watch } from "vue";

type Candidate = { teacher_id: string; teacher_name: string; tags: string[] };
const props = withDefaults(defineProps<{
  candidates: Candidate[];
  disabled?: boolean;
  selectedId?: string;
  contextKey?: string;
}>(), { disabled: false, selectedId: "", contextKey: "" });
const emit = defineEmits<{ select: [teacher: Candidate] }>();
const keyword = ref("");
const page = ref(1);
const pageSize = 5;
const filtered = computed(() => {
  const key = keyword.value.trim().toLocaleLowerCase();
  return props.candidates.filter(row => !key || [row.teacher_name, ...row.tags].join(" ").toLocaleLowerCase().includes(key));
});
const pageCount = computed(() => Math.max(1, Math.ceil(filtered.value.length / pageSize)));
const currentPage = computed(() => Math.min(page.value, pageCount.value));
const visible = computed(() => filtered.value.slice((currentPage.value - 1) * pageSize, currentPage.value * pageSize));
watch(keyword, () => { page.value = 1; });
watch(() => [props.contextKey, props.candidates], () => { keyword.value = ""; page.value = 1; });
</script>

<template>
  <view class="teacher-list">
    <view class="teacher-search">
      <input v-model="keyword" class="teacher-input" placeholder="搜索教师姓名或标签" confirm-type="search" :disabled="disabled" />
      <text v-if="keyword" class="clear-search" @tap="keyword = ''">清空</text>
    </view>
    <text class="teacher-total">共 {{ filtered.length }} 位教师</text>
    <view v-for="teacher in visible" :key="teacher.teacher_id" class="teacher-row" :class="{ selected: teacher.teacher_id === selectedId }">
      <view class="teacher-identity"><text class="teacher-name">{{ teacher.teacher_name }}</text>
        <view class="teacher-tags"><text v-for="tag in teacher.tags" :key="tag" class="teacher-tag">{{ tag }}</text></view>
      </view>
      <button size="mini" class="choose-teacher" :disabled="disabled" @tap="emit('select', teacher)">选用</button>
    </view>
    <view v-if="!visible.length" class="teacher-empty">{{ keyword.trim() ? '未找到匹配的教师' : '暂无可安排教师' }}</view>
    <view v-if="pageCount > 1" class="teacher-pagination">
      <button size="mini" :disabled="disabled || currentPage <= 1" @tap="page = currentPage - 1">上一页</button>
      <text>{{ currentPage }} / {{ pageCount }}</text>
      <button size="mini" :disabled="disabled || currentPage >= pageCount" @tap="page = currentPage + 1">下一页</button>
    </view>
  </view>
</template>

<style scoped>
.teacher-list { display:flex; flex-direction:column; gap:16rpx; min-width:0; }
.teacher-search { display:flex; align-items:center; gap:16rpx; padding:18rpx 22rpx; border:1rpx solid #dce4ef; background:#f5f7fb; border-radius:14rpx; }
.teacher-input { flex:1; min-width:0; font-size:27rpx; }
.clear-search { color:#2563a7; font-size:24rpx; flex-shrink:0; }
.teacher-total { color:#738094; font-size:24rpx; }
.teacher-row { display:flex; align-items:center; justify-content:space-between; gap:18rpx; padding:20rpx; background:#f6f8fc; border:1rpx solid transparent; border-radius:14rpx; }
.teacher-row.selected { border-color:#93b9ef; background:#edf5ff; }
.teacher-identity { flex:1; min-width:0; }
.teacher-name { font-size:28rpx; font-weight:600; overflow-wrap:anywhere; }
.teacher-tags { display:flex; flex-wrap:wrap; gap:8rpx; margin-top:8rpx; }
.teacher-tag { padding:3rpx 10rpx; color:#2563a7; background:#e8effb; border-radius:6rpx; font-size:22rpx; }
.choose-teacher { flex-shrink:0; margin:0; color:#2563a7; background:#e5efff; }
.teacher-empty { padding:32rpx 10rpx; color:#738094; font-size:26rpx; text-align:center; }
.teacher-pagination { display:flex; justify-content:space-between; align-items:center; gap:12rpx; font-size:24rpx; color:#64748b; }
.teacher-pagination button { margin:0; font-size:24rpx; }
</style>
