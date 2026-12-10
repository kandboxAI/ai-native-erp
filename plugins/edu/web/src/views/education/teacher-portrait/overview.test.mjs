import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import { test } from "node:test";
import ts from "typescript";
import * as vue from "vue";
import { parse } from "@vue/compiler-sfc";

function evaluate(source, dependencies, globals = {}) {
  const exports = {};
  const code = ts.transpileModule(source, {
    compilerOptions: {
      module: ts.ModuleKind.CommonJS,
      target: ts.ScriptTarget.ES2022
    }
  }).outputText;
  runInNewContext(code, {
    exports,
    ...globals,
    require(key) {
      if (key in dependencies) return dependencies[key];
      if (key.endsWith(".vue")) return {};
      throw new Error(`Unexpected dependency: ${key}`);
    }
  });
  return exports;
}

const source = readFileSync(new URL("./index.vue", import.meta.url), "utf8");
const script = parse(source).descriptor.scriptSetup.content;

function page(getOverview, { own = false, id = "INS-001", getTeachers, getGrowths = async () => [], myPortrait = null } = {}) {
  const hooks = [];
  const calls = [];
  const route = vue.reactive({ params: { id } });
  const mock = evaluate(
    readFileSync(new URL("../teacher-config/mock.ts", import.meta.url), "utf8"),
    { vue }
  );
  const scope = vue.effectScope();
  const state = scope.run(() =>
    evaluate(
      script +
        `
    export { loadOverview, loadOverviewTeachers, overview, overviewError, overviewLoading,
      activeTeacherId, factName, factFields, factEvaluationNote, factPreparationNote,
      factWorkloadNote, teacher, teacherCourses, teacherTasks, overviewTeachers, overviewTeachersError,
      selectedScheduleDate, scheduleDays, visibleTeacherCourses };
  `,
      {
        vue: { ...vue, onMounted: fn => hooks.push(fn) },
        "vue-router": {
          useRoute: () => route,
          useRouter: () => ({ push() {}, replace() {} })
        },
        "@/store/modules/user": {
          useUserStoreHook: () => ({ nickname: "测试账号" })
        },
        "@/utils/auth": {
          hasPerms: permission =>
            !own && permission === "education:portrait:summary"
        },
        "@element-plus/icons-vue": {},
        "@/utils/message": { message() {} },
        "@/utils/http": { getHttpErrorMessage: (error, fallback) => error?.message || fallback },
        "@plugins/edu/web/src/api/education": {},
        "@plugins/edu/web/src/api/educationPortrait": {
          getPortraitOverview: async teacherId => {
            calls.push(teacherId);
            return { data: await getOverview(teacherId) };
          },
          getPortraitOverviewTeachers: async () => ({
            data: { items: getTeachers ? await getTeachers() : [] }
          })
        },
        "../teacher-config/mock": mock,
        "./store": {
          portraitState: vue.reactive({ myPortrait, snapshots: [] }),
          portraitReady: vue.ref(false),
          portraitLoading: vue.ref(false),
          portraitNotice: vue.ref(""),
          fetchPortraitGrowths: async teacher => ({ rows: await getGrowths(teacher.teacher_id) })
        }
      },
      {
        defineOptions() {},
        __PRODUCT_BRANDING__: { assistant_name: "测试助手" }
      }
    )
  );
  return { ...state, calls, hooks, close: () => scope.stop() };
}

function overview(name = "接口教师") {
  return {
    profile: {
      full_name: name,
      teacher_no: "T-REAL",
      department_name: "接口部门",
      hire_date: "2020-09-01",
      service_years: 6,
      head_teacher_classes: [],
      courses: [],
      education_name: "本科",
      mobile_masked: "138****1234",
      contact_status: "ready"
    },
    period: { term_name: "接口学期" },
    workload: { status: "ready", periods: 0, delta: 0 },
    classroom: { status: "empty", average_score: null, record_count: 0 },
    preparation: {
      status: "empty",
      rate: null,
      submitted_count: 0,
      expected_count: 0
    }
  };
}

test("facts use the API and preserve zero/null without mixing the legacy AI teacher object", async () => {
  const p = page(async () => overview());
  try {
    assert.equal(p.teacher.value.name, "招生教师演示");
    await p.loadOverview();
    assert.equal(p.factName.value, "接口教师");
    assert.equal(p.teacher.value.name, "招生教师演示");
    assert.ok(
      p.factFields.value.some(
        row => row.label === "教师编号" && row.value === "T-REAL"
      )
    );
    assert.ok(
      p.factFields.value.some(
        row => row.label === "联系方式" && row.value === "138****1234"
      )
    );
    assert.equal(p.overview.value.workload.periods, 0);
    assert.equal(p.factEvaluationNote.value, "暂无已审核评价");
    assert.equal(p.factPreparationNote.value, "暂无应交任务");
    assert.equal(p.factWorkloadNote.value, "较上周 0 节");
  } finally {
    p.close();
  }
});

test("weekday switching shows only that day's actual lessons and preserves partial totals", async () => {
  const p = page(async () => ({
    ...overview(),
    week: { start_date: "2026-11-09", end_date: "2026-11-15" },
    workload: { status: "partial", periods: 4, delta: null, message: "仅统计已确认课次" },
    week_lessons: ["2026-11-09", "2026-11-10"].map(date => ({
      occurrence_key: date, date, course_name: date, start_time: "08:00", end_time: "09:30"
    }))
  }));
  try {
    await p.loadOverview();
    await vue.nextTick();
    assert.equal(p.scheduleDays.value.length, 7);
    assert.deepEqual(Array.from(p.scheduleDays.value, day => day.count), [1, 1, 0, 0, 0, 0, 0]);
    p.selectedScheduleDate.value = "2026-11-10";
    assert.equal(p.visibleTeacherCourses.value.length, 1);
    assert.equal(p.visibleTeacherCourses.value[0].date, "2026-11-10");
    p.selectedScheduleDate.value = "2026-11-15";
    assert.equal(p.visibleTeacherCourses.value.length, 0);
    assert.equal(p.factWorkloadNote.value, "仅统计已确认课次");
  } finally {
    p.close();
  }
});

test("request failure clears facts and offers an error rather than demo teacher values", async () => {
  let fail = false;
  const p = page(async () => {
    if (fail) throw new Error("接口暂不可用");
    return overview();
  });
  try {
    await p.loadOverview();
    fail = true;
    await p.loadOverview();
    assert.equal(p.overview.value, null);
    assert.equal(p.factName.value, "资料未加载");
    assert.equal(p.factFields.value.length, 0);
    assert.equal(p.overviewError.value, "接口暂不可用");
    assert.equal(p.overviewLoading.value, false);
    assert.equal(p.teacher.value.name, "招生教师演示");
  } finally {
    p.close();
  }
});

test("switching teachers ignores an older response even when it finishes last", async () => {
  const pending = [];
  const p = page(() => new Promise(resolve => pending.push(resolve)));
  try {
    const old = p.loadOverview();
    p.activeTeacherId.value = "teacher-b";
    await vue.nextTick();
    assert.equal(p.overview.value, null);
    pending[1](overview("教师乙"));
    await new Promise(resolve => setImmediate(resolve));
    pending[0](overview("教师甲"));
    await old;
    assert.equal(p.factName.value, "教师乙");
  } finally {
    p.close();
  }
});

test("the self view always calls the own endpoint and the selector never falls back to demos", async () => {
  const p = page(async () => overview(), { own: true, id: "other-teacher" });
  try {
    await p.loadOverview();
    assert.deepEqual(p.calls, [undefined]);
    assert.equal(p.overviewTeachers.value.length, 0);
  } finally {
    p.close();
  }
  const manager = page(async () => overview(), {
    getTeachers: async () => {
      throw new Error("教师列表失败");
    }
  });
  try {
    await manager.loadOverviewTeachers();
    assert.equal(manager.overviewTeachers.value.length, 0);
    assert.equal(manager.overviewTeachersError.value, "教师列表失败");
  } finally {
    manager.close();
  }
});

test("mounting loads the selected or first teacher only once", async () => {
  for (const id of ["", "INS-001"]) {
    const p = page(async () => overview(), {
      id,
      getTeachers: async () => [
        { id: "teacher-real", teacher_no: "T-REAL", full_name: "接口教师" }
      ]
    });
    try {
      await p.hooks[0]();
      await vue.nextTick();
      assert.deepEqual(p.calls, [id || "teacher-real"]);
    } finally {
      p.close();
    }
  }
});

test("both views use the formal timetable and the same persisted growth task", async () => {
  const lesson = {
    occurrence_key: "formal-lesson", date: "2026-11-10", start_time: "14:00", end_time: "15:30",
    course_name: "接口课程", class_name: "接口班级", room_name: "接口实训室", occurrence_code: "moved_in"
  };
  const task = {
    id: "persisted-task", teacher_id: "teacher-real", title: "复盘公开课",
    due_date: null, source_code: "manual", status_code: "doing", content: "完成教研记录", progress: 35
  };
  for (const own of [true, false]) {
    const p = page(async () => ({ ...overview(), week_lessons: [lesson] }), {
      own, id: "teacher-real",
      myPortrait: own ? { teacher: { id: "teacher-real" }, snapshot: null, growths: [task] } : null,
      getGrowths: async () => [task]
    });
    try {
      p.activeTeacherId.value = "teacher-real";
      await p.loadOverview();
      await new Promise(resolve => setImmediate(resolve));
      assert.equal(p.teacherCourses.value.length, 1);
      assert.equal(p.teacherCourses.value[0].time, "11-10 14:00–15:30");
      assert.equal(p.teacherCourses.value[0].status, "调入");
      assert.equal(p.teacherTasks.value.length, 1);
      assert.equal(p.teacherTasks.value[0].id, "persisted-task");
      assert.equal(p.teacherTasks.value[0].progress, 35);
    } finally {
      p.close();
    }
  }
});
