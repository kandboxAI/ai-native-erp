<script setup lang="ts">
import { computed, ref, watch } from "vue";
import SubstituteTeacherList from "./SubstituteTeacherList.vue";
type Candidate = { teacher_id: string; teacher_name: string; tags: string[] };
const props = withDefaults(defineProps<{
  modelValue: string;
  candidates: Candidate[];
  allowUnassigned?: boolean;
  disabled?: boolean;
  loading?: boolean;
  contextKey?: string;
}>(), { allowUnassigned: false, disabled: false, loading: false, contextKey: "" });
const emit = defineEmits<{ "update:modelValue": [value: string] }>();
const opened = ref(false);
const selected = computed(() => props.candidates.find(c => c.teacher_id === props.modelValue));
function choose(value: string) { emit("update:modelValue", value); opened.value = false; }
watch(() => props.contextKey, () => { opened.value = false; });
</script>

<template>
  <view class="teacher-picker" @tap="!disabled && !loading && (opened = true)">
    <view><text>{{ loading ? '正在读取空闲教师…' : selected?.teacher_name || (allowUnassigned ? '听从安排（由教务处指定）' : '搜索并选择代课教师') }}</text>
      <view v-if="selected" class="picked-tags"><text v-for="tag in selected.tags" :key="tag">{{ tag }}</text></view>
    </view><text class="picker-arrow">›</text>
  </view>
  <view v-if="opened" class="picker-mask" @tap="opened = false">
    <view class="picker-panel" @tap.stop>
      <view class="picker-heading"><text>选择代课教师</text><text class="picker-close" @tap="opened = false">关闭</text></view>
      <scroll-view scroll-y class="picker-scroll">
        <button v-if="allowUnassigned" class="unassigned" @tap="choose('')">听从安排（由教务处指定）</button>
        <SubstituteTeacherList :candidates="candidates" :selected-id="modelValue" :disabled="disabled" :context-key="contextKey" @select="choose($event.teacher_id)" />
      </scroll-view>
    </view>
  </view>
</template>

<style scoped>
.teacher-picker { display:flex; align-items:center; justify-content:space-between; gap:18rpx; padding:22rpx; background:#f5f7fb; border:1rpx solid #dce4ef; border-radius:14rpx; font-size:28rpx; }
.picker-arrow { flex-shrink:0; font-size:38rpx; color:#94a3b8; }
.picked-tags { display:flex; flex-wrap:wrap; gap:8rpx; margin-top:10rpx; }
.picked-tags text { font-size:22rpx; color:#2563a7; background:#e5efff; padding:3rpx 10rpx; border-radius:6rpx; }
.picker-mask { position:fixed; inset:0; z-index:1200; background:rgba(15,23,42,.45); display:flex; align-items:flex-end; }
.picker-panel { width:100%; box-sizing:border-box; background:white; padding:28rpx 28rpx calc(28rpx + env(safe-area-inset-bottom)); border-radius:28rpx 28rpx 0 0; max-height:90vh; }
.picker-heading { display:flex; justify-content:space-between; align-items:center; font-size:30rpx; font-weight:600; margin-bottom:24rpx; }
.picker-close { color:#64748b; font-size:26rpx; font-weight:400; }
.picker-scroll { max-height:70vh; }
.unassigned { margin:0 0 20rpx; font-size:27rpx; color:#2563a7; background:#edf5ff; }
</style>
