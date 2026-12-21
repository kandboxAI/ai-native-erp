import assert from "node:assert/strict";
import { test } from "node:test";
import { dayOf, dateOf } from "../src/views/mini/components/ganttTimeline.ts";
import {
  adjacent, calendarDays, calendarEntries, calendarItems, dayLabel,
} from "../src/views/mini/components/projectCalendar.ts";

test("自然周从周一开始，月末翻页不会跳过二月", () => {
  const jan = dayOf("2028-01-31");
  const feb = adjacent(jan, "month", 1);
  assert.equal(dateOf(feb), "2028-02-01");
  const days = calendarDays(feb, "month");
  assert.equal(dateOf(days[0]), "2028-01-31");
  assert.equal(dateOf(days.at(-1)), "2028-03-05");
  assert.equal(days.length, 35);
  assert.ok(days.includes(dayOf("2028-02-29")));
  assert.equal(calendarDays(dayOf("2026-08-01"), "month").length, 42);
  const week = calendarDays(dayOf("2027-01-03"), "week");
  assert.equal(dateOf(week[0]), "2026-12-28");
  assert.equal(dateOf(week[6]), "2027-01-03");
  assert.equal(dateOf(adjacent(week[6], "week", 1)), "2027-01-10");
});

function fixture() {
  const leaf = (id, status_code = "todo") => ({
    id, status_code, number: id, task_name: id, assignee_employee_id: null, children: [],
  });
  return {
    items: [{ ...leaf("root"), children: [
      { ...leaf("span"), assignee_employee_id: "A" }, leaf("start"), leaf("due"),
      leaf("done", "done"), leaf("cancelled", "cancelled"), leaf("unscheduled"),
    ] }],
    schedule: {
      span: { planned_start_at: "2028-02-27T16:00:00Z", planned_end_at: "2028-03-01T09:00:00+08:00" },
      start: { planned_start_at: "2028-02-29T12:00:00Z" },
      due: { planned_end_at: "2028-02-29T13:00:00Z" },
      done: { planned_end_at: "2028-02-27T10:00:00Z" },
      cancelled: { planned_end_at: "2028-02-27T10:00:00Z" },
      unscheduled: {},
    },
    milestones: ["active", "submitted", "accepted"].map(status_code => ({
      id: status_code, title: status_code, status_code, due_date: "2028-02-29",
    })),
  };
}

test("按北京时间展开最末级任务，保留单边日期及里程碑，不重复统计父任务", () => {
  const items = calendarItems(fixture(), Date.parse("2028-02-29T14:00:00Z"));
  assert.equal(items.length, 9);
  assert.deepEqual(items.filter(i => i.late).map(i => i.id), ["due"]);
  assert.equal(items.find(i => i.id === "span").owner, "A");
  const cells = calendarEntries(calendarDays(dayOf("2028-02-29"), "week"), items);
  assert.deepEqual(cells[0].items.map(i => i.id), ["span"]);
  assert.deepEqual(cells[1].items.map(i => i.id), ["active", "submitted", "accepted", "due", "start", "span"]);
  assert.deepEqual(cells[1].items.map(i => dayLabel(i, cells[1].day)), ["◆", "◆", "◆", "截止", "开始", "跨日"]);
  assert.equal(dayLabel(cells[2].items[0], cells[2].day), "截止");
  assert.equal(cells[3].items.length, 0);
  assert.ok(cells.every(c => c.items.every(i => i.id !== "unscheduled")));
});

test("截止当天按时刻判断任务延期，里程碑只对仍进行中的节点按日期提醒", () => {
  const items = calendarItems(fixture(), Date.parse("2028-02-29T16:00:00Z"));
  assert.deepEqual(items.filter(i => i.late).map(i => i.id), ["active", "due"]);
  const day = dayOf("2028-02-29");
  const one = { ...items[3], start: day, end: day };
  const long = { ...items[3], start: day - 10000, end: day + 10000 };
  const cells = calendarEntries(calendarDays(day, "week"), [long, one]);
  assert.equal(dayLabel(one, day), "当天");
  assert.equal(cells.flatMap(c => c.items).length, 8);
});
