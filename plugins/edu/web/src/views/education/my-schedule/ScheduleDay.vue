<script setup lang="ts">
import { computed } from "vue";
import type { MyScheduleResult, MyLesson } from "@plugins/edu/web/src/api/educationScheduling";
const props = withDefaults(defineProps<{
  pane: { date: string; weekdayLabel: string; lessons: MyLesson[]; changes: NonNullable<MyScheduleResult["changes"]>;
    leaves: NonNullable<MyScheduleResult["leaves"]>; error: string; calendarNote: string };
  expanded?: boolean;
  today?: boolean;
}>(), { expanded: false, today: false });
const emit = defineEmits<{ retry: [] }>();
const teachingPeriods = computed(() => props.pane.lessons.filter(l => l.is_teaching !== false).reduce((n,l) => n + (l.periods || 1), 0));
</script>

<template>
  <article class="schedule-day" :class="{ expanded, today }">
    <header class="day-heading">
      <div><strong>{{ pane.weekdayLabel }}</strong><span>{{ pane.date.slice(5).replace('-', '/') }}<small v-if="today">今天</small></span></div>
      <span class="period-count">{{ pane.error ? '待核对' : `${teachingPeriods} 课时` }}</span>
    </header>
    <div class="day-content">
      <div v-for="leave in pane.leaves" :key="`${leave.from_at}-${leave.to_at}`" class="leave-note">
        <strong>{{ leave.leave_type }} · 已批准</strong>
        <span>{{ leave.from_at.slice(0,16).replace('T',' ') }} 至 {{ leave.to_at.slice(0,16).replace('T',' ') }}</span>
      </div>
      <div v-for="change in pane.changes" :key="`${change.entry_id}-${change.change_type_code}`" class="leave-note">
        <strong>{{ change.label }} · {{ change.periods }} 节</strong><span>{{ change.course_name }}{{ change.reason ? `：${change.reason}` : '' }}</span>
      </div>
      <el-alert v-if="pane.calendarNote" :title="pane.calendarNote" type="info" :closable="false" />
      <div v-if="pane.error" class="day-error"><span>{{ pane.error }}</span><el-button link type="primary" @click="emit('retry')">重新读取</el-button></div>
      <div v-else-if="!pane.lessons.length" class="day-empty"><span class="empty-line" /><span>当天无授课安排</span></div>
      <article v-for="lesson in pane.lessons" :key="`${lesson.schedule_entry_id}:${lesson.start_slot_id}`" class="course-card"
        :class="{ substitute: lesson.role_code === 'substitute', inactive: lesson.is_teaching === false && !lesson.is_fixed_duty }">
        <div class="course-time"><strong>{{ lesson.start_time || '—' }}<span v-if="lesson.end_time">–{{ lesson.end_time }}</span></strong><span>{{ lesson.start_slot_name }}</span></div>
        <div class="course-info"><h3>{{ lesson.course_name || '未命名课程' }}</h3><p>{{ lesson.class_name }}</p>
          <div class="course-meta"><span>{{ lesson.room_name || '未定场地' }}</span><span>{{ lesson.is_fixed_duty ? '不计授课课时' : `${lesson.periods || 1} 节` }}</span></div>
          <div class="course-tags"><el-tag size="small" :type="lesson.is_teaching === false ? 'info' : lesson.role_code === 'substitute' ? 'success' : 'primary'">
            {{ lesson.is_fixed_duty ? '班主任值班' : lesson.is_teaching === false ? '无需授课' : lesson.role_label }}</el-tag>
            <span v-if="lesson.is_changed && lesson.change_label !== lesson.role_label" class="change-text">{{ lesson.change_label || '调代课' }}</span>
          </div>
        </div>
      </article>
    </div>
  </article>
</template>

<style scoped>
.schedule-day { min-width:0;border:1px solid var(--el-border-color-lighter);border-radius:14px;background:var(--el-bg-color);overflow:hidden; }
.schedule-day.today { border-color:var(--el-color-primary-light-5); }.day-heading { padding:16px 12px;display:flex;align-items:center;justify-content:space-between;gap:6px;background:var(--el-fill-color-extra-light);border-bottom:1px solid var(--el-border-color-lighter); }
.day-heading>div { display:flex;flex-direction:column;gap:6px; }.day-heading strong { font-size:14px; }.day-heading span { font-size:12px;color:var(--el-text-color-secondary); }.day-heading small { margin-left:6px;color:var(--el-color-primary);font-size:11px; }
.day-heading .period-count { font-size:12px;color:var(--el-color-primary);white-space:nowrap; }.day-content { padding:10px;display:flex;flex-direction:column;gap:10px;min-height:200px; }
.course-card { border:1px solid var(--el-border-color-lighter);border-left:3px solid var(--el-color-primary-light-3);border-radius:9px;background:var(--el-bg-color);padding:12px 10px; }
.course-card.substitute { border-left-color:var(--el-color-success); }.course-card.inactive { border-left-color:var(--el-border-color);background:var(--el-fill-color-extra-light); }
.course-time { display:flex;flex-wrap:wrap;gap:6px;align-items:center;justify-content:space-between;margin-bottom:10px; }.course-time strong { font-size:13px;letter-spacing:.1px; }.course-time>span { color:var(--el-text-color-placeholder);font-size:11px; }
.course-info h3 { margin:0 0 6px;font-size:14px;line-height:1.5;overflow-wrap:anywhere; }.course-info p { margin:0;font-size:12px;color:var(--el-text-color-secondary);line-height:1.6;overflow-wrap:anywhere; }
.course-meta { display:flex;gap:8px;flex-wrap:wrap;color:var(--el-text-color-placeholder);font-size:11px;margin-top:8px; }.course-tags { display:flex;gap:7px;align-items:center;flex-wrap:wrap;margin-top:10px; }.change-text { font-size:11px;color:var(--el-color-warning-dark-2);line-height:1.6; }
.leave-note { padding:10px;border-radius:8px;background:var(--el-color-warning-light-9);display:flex;flex-direction:column;gap:6px;font-size:12px;line-height:1.5;overflow-wrap:anywhere; }.leave-note strong { color:var(--el-color-warning-dark-2); }.leave-note span { color:var(--el-text-color-secondary); }
.day-empty { padding:40px 0;display:flex;align-items:center;flex-direction:column;gap:14px;color:var(--el-text-color-placeholder);font-size:12px; }.empty-line { width:25px;height:3px;background:var(--el-border-color);border-radius:3px; }.day-error { padding:20px 5px;font-size:12px;color:var(--el-color-danger);overflow-wrap:anywhere; }
.expanded { border:0; }.expanded .day-heading { padding:4px 0 16px;background:none; }.expanded .day-heading>div { flex-direction:row;gap:14px;align-items:center; }.expanded .day-content { padding:18px 0 0;min-height:100px; }.expanded .course-card { display:grid;grid-template-columns:150px 1fr;gap:20px;padding:18px; }.expanded .course-time { display:flex;flex-direction:column;align-items:flex-start;justify-content:flex-start;gap:8px;margin:0; }.expanded .course-time strong { font-size:16px; }.expanded .course-info h3 { font-size:16px; }
@media(max-width:600px) { .expanded .course-card { grid-template-columns:1fr;gap:10px; }.expanded .course-time { flex-direction:row;align-items:center; } }
</style>
