"""自动排课共享约束与历史启发式实现（需求 3 / B-3）。

当前生产入口经 self_study_rule 调用 scheduling_global_solver 的全局求解器；
本模块保留约束、候选与诊断工具及旧算法回归入口。

需求原文（要点与落点）
----------------------
| 需求原文 | 本模块落点 |
| --- | --- |
| 线下合班与线上联班 | 联班组整体求解；线下共用一个满足总人数的场地，线上各班独立场地 |
| 双专业并行授课 | 整班课占全部专业组，分组课只占本组；不同组可并行 |
| 机房/实验室课程连排并避免多班级撞机房、撞时间 | 上机课强制 ``consecutive ≥ 2``；场地按类型 + 容量筛选，占用冲突硬排除 |
| 满足全校 30 多个班级一周满排 38 节课的容量 | 贪心按「当天该班占用最少」优先，天然做负载均衡；排不下的如实返回未排原因 |
| 内置排课规则：先排专业课后排语数英 | 求解顺序即规则：``PROFESSIONAL_FIRST`` 关闭时公共课先排 |
| 三年级优先四节连排 | ``SENIOR_FOUR_PERIODS`` 开启时三年级专业课连排提到 4 节，并在打分上加成 |
| 上机两节连排 | ``LAB_CONSECUTIVE`` 开启时上机课至少 2 节 |

算法：受限资源优先、多顺序试算与有限课块移位
----------------------------------------
1. 把开课计划排成求解顺序（优先级 → 专业课 / 上机 / 高年级 → 连排长优先）；
2. 逐个开课计划（联班组按整体）按 ``consecutive_periods`` 拆成若干连排块；
3. 每块枚举「星期 × 开始节次 × 场地」候选，先过**硬约束**
   （班级 / 教师 / 场地占用、教师不可排、场地类型与容量、连排不得跨教学与非教学节次），
   再按打分排序取最优；
4. 最多比较四种顺序（含可用时段少的课程优先），并尝试移动最多两个自动课块修复卡点；手工条目不移动。
5. 区分可证明的资源不足与搜索尚未完成，返回课程级卡点。
6. 同等硬约束下白天优先，晚间按教师每周晚班天数、课时方差择优；
   求解后以有界移位/等长交换减少晚课并均衡教师，已有手工占用不移动。
7. 课程名含“体育”时逐节限制为第2—6节；节次编号取名称而非排序值。

打分口径（满分 100，扣分项全部可解释）
----------------------------------------
| 维度 | 分值 | 说明 |
| --- | --- | --- |
| 基准分 | 100 | 进入打分环节即视为满足全部硬约束 |
| 当天该班已有课 | −30 × 占用比 | 把一周课时摊匀到各天 |
| 当天该教师已有课 | −25 × 占用比 | 教师侧均衡 |
| 同一开课计划当天已有课 | −15 | 同一天不来回跑 |
| 公共课未用班级固定教室 | −10 | ``CLASS_FIXED_ROOM`` 软约束 |
| 场地当天已被占用 | −20 × 比例 | 缩短换场 |
| 三年级专业课四节连排 | +10 | ``SENIOR_FOUR_PERIODS`` 软约束加成 |

求解不调用外部模型，所有班级、教师和场地冲突均由确定性约束校验。
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, date
from typing import Any, Iterable
from uuid import UUID

from .timetable_service import LAB_ROOM_TYPES, slot_sort_key
from .course_room_rules import room_matches,expected_students
from .scheduling_rules import FRIDAY_ACTIVITY_NAMES, friday_activity_name, is_joint, joint_size, is_evening_slot, is_sports_course, sports_slots_allowed
from .self_study_rule import is_rule_offering
from .course_room_rules import parallel_sports,allows_single_lab_period

# 打分权重
BASE_SCORE = 100
PENALTY_CLASS_DAY_LOAD = 30
PENALTY_TEACHER_DAY_LOAD = 25
PENALTY_SAME_OFFERING_SAME_DAY = 15
PENALTY_NOT_DEFAULT_ROOM = 10
PENALTY_ROOM_DAY_LOAD = 20
BONUS_SENIOR_FOUR_PERIODS = 10

# 求解顺序权重（越大越先排）
ORDER_SENIOR_LAB = 40
ORDER_SENIOR = 30
ORDER_LAB = 20
ORDER_FOUR_PERIODS = 10
ORDER_PUBLIC_LAST = 100

WEEKDAYS = (1, 2, 3, 4, 5)

# 未排原因
REASON_NO_CANDIDATE = "没有满足硬约束的时段"
REASON_NO_ROOM = "没有满足条件的场地（类型或容量）"
REASON_NO_TEACHER = "尚未指定主讲教师"
REASON_NO_PERIODS = "未填写周课时"
REASON_NOT_READY = "开课计划未确认"

# 硬约束失败原因（卡点统计用）
BLOCK_CLASS = "班级时间冲突"
BLOCK_TEACHER = "教师时间冲突"
BLOCK_ROOM = "场地时间冲突"
BLOCK_UNAVAILABLE = "教师该时段不可排课"
BLOCK_ROOM_TYPE = "场地类型不匹配"
BLOCK_CAPACITY = "场地容量不足"
BLOCK_WEEKLY_LOAD = "教师周课时超过配置上限"
BLOCK_SPORTS_SLOT = "体育课程仅允许安排在第2、3、4、5、6节"


@dataclass(slots=True)
class SolveOptions:
    """求解参数。

    - ``class_ids``：只排这些班级（主任务书 B-P1 定的「单年级试点 + 人工确认」口径）；
      为空表示排全部班级。
    - ``offering_ids``：只排这些开课计划（优先于 ``class_ids``）。
    """

    class_ids: set[UUID] = field(default_factory=set)
    offering_ids: set[UUID] = field(default_factory=set)
    max_periods_per_offering: int | None = None


@dataclass(slots=True)
class SolveBlock:
    """求解出的一个连排块（每个开课计划各一条课表条目的解）。"""

    offering_ids: list[UUID]
    weekday: int
    start_slot_id: UUID
    consecutive_periods: int
    rooms: list[UUID]
    score: int
    reasons: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "offering_ids": [str(value) for value in self.offering_ids],
            "weekday": self.weekday,
            "start_slot_id": str(self.start_slot_id),
            "consecutive_periods": self.consecutive_periods,
            "rooms": [str(value) for value in self.rooms],
            "score": self.score,
            "reasons": self.reasons,
        }


@dataclass(slots=True)
class UnplacedOffering:
    """没排上的开课计划与原因（不是错误，是给教务科看的解释）。"""

    offering_id: UUID
    offering_no: str
    class_name: str
    course_name: str
    planned_periods: int
    scheduled_periods: int
    remaining_periods: int
    reason: str
    detail: str = ""

    def as_dict(self) -> dict[str, Any]:
        return {
            "offering_id": str(self.offering_id),
            "offering_no": self.offering_no,
            "class_name": self.class_name,
            "course_name": self.course_name,
            "planned_periods": self.planned_periods,
            "scheduled_periods": self.scheduled_periods,
            "remaining_periods": self.remaining_periods,
            "reason": self.reason,
            "detail": self.detail,
        }


@dataclass(slots=True)
class SolveResult:
    blocks: list[SolveBlock] = field(default_factory=list)
    unplaced: list[UnplacedOffering] = field(default_factory=list)
    skipped: list[dict[str, Any]] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    diagnostics: list[dict[str, Any]] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return {
            "blocks": [item.as_dict() for item in self.blocks],
            "unplaced": [item.as_dict() for item in self.unplaced],
            "skipped": self.skipped,
            "stats": self.stats,
            "diagnostics": self.diagnostics,
        }


class ScheduleSolver:
    """把一个学期的开课计划落成每周课表（内存内求解，不落库）。"""

    def __init__(self, context: Any, entries: Iterable[Any] = ()) -> None:
        self.context = context
        self.entries = [row for row in entries if row.offering_id not in context.offerings
                        or not is_rule_offering(context, context.offerings[row.offering_id])]
        self.slots: list[Any] = sorted(
            (row for row in context.slots.values() if row.is_schedulable), key=slot_sort_key
        )
        self.class_major_keys: dict[UUID, list[UUID]] = defaultdict(list)
        for row in context.class_majors.values():
            self.class_major_keys[row.class_id].append(row.id)

        # 占用表
        self.busy_class: dict[tuple[str, UUID, int], set[UUID]] = defaultdict(set)
        self.busy_teacher: dict[tuple[UUID, int], set[UUID]] = defaultdict(set)
        self.busy_patrol: dict[tuple[UUID, int], set[UUID]] = defaultdict(set)
        self.busy_room: dict[tuple[UUID, int], set[UUID]] = defaultdict(set)
        self.exclusive_room: dict[tuple[UUID, int], set[UUID]] = defaultdict(set)
        self.offerings_on_day: dict[tuple[UUID, int], int] = defaultdict(int)
        self.scheduled: dict[UUID, int] = defaultdict(int)
        self.blocked: dict[str, int] = defaultdict(int)
        self.locked_entry_ids: set[UUID] = set()
        self.teacher_periods: dict[tuple[UUID, int], set[UUID]] = defaultdict(set)
        self._unavailable = {(row.teacher_id, row.weekday, row.time_slot_id) for row in context.unavailable}
        self._room_cache: dict[UUID, list[Any]] = {}
        self.evening_slot_ids = {row.id for row in self.slots if is_evening_slot(row)}
        self.slot_positions = {row.id: index for index, row in enumerate(self.slots)}
        self.evening_teachers = {teacher for offering in context.offerings.values()
            if not is_sports_course(context.courses.get(offering.course_id))
            for teacher in self._teachers_of(offering)}
        self.overlaps = {row.id: {other.id for other in self.slots
            if row.start_time < other.end_time and other.start_time < row.end_time} | {row.id} for row in self.slots}

        for entry in self.entries:
            self._occupy_entry(entry, locked=True)
        self.fixed_evenings = {key: ids & self.evening_slot_ids for key, ids in self.teacher_periods.items() if ids & self.evening_slot_ids}

    def _night_variance(self, periods):
        teachers = self.evening_teachers | {teacher for teacher, _ in periods}
        days = [sum(bool(periods.get((teacher, day))) for day in WEEKDAYS) for teacher in teachers]
        loads = [sum(len(periods.get((teacher, day), ())) for day in WEEKDAYS) for teacher in teachers]
        # 将零晚班教师纳入比较；以方差衡量公平，不把“总晚班天数少”误当作均衡。
        n = len(teachers)
        return n*sum(v*v for v in days)-sum(days)**2, n*sum(v*v for v in loads)-sum(loads)**2

    def _evening_fairness(self, unit=(), weekday=None, slots=()):
        periods = {key: ids & self.evening_slot_ids for key, ids in self.teacher_periods.items() if ids & self.evening_slot_ids}
        ids = {slot.id for slot in slots} & self.evening_slot_ids
        if ids:
            for teacher in {t for row in unit for t in self._teachers_of(row)}:
                periods.setdefault((teacher, weekday), set()).update(ids)
        return self._night_variance(periods)

    def _block_slots(self, block):
        index = self.slot_positions[block.start_slot_id]
        return self.slots[index:index+block.consecutive_periods]

    def _night_quality(self, blocks):
        periods = {key: set(ids) for key, ids in self.fixed_evenings.items()}
        total = 0
        for block in blocks:
            ids = {slot.id for slot in self._block_slots(block)} & self.evening_slot_ids
            if not ids: continue
            total += len(ids)*len(block.offering_ids)
            for teacher in {t for offering_id in block.offering_ids for t in self._teachers_of(self.context.offerings[offering_id])}:
                periods.setdefault((teacher, block.weekday), set()).update(ids)
        return total, *self._night_variance(periods)

    def _balance_evenings(self, result):
        """有界移位/等长课块交换：先减少晚课，再改善晚班方差；不移动手工占用。"""
        budget, moves = 160, 0
        quality = self._night_quality(result.blocks)
        if not quality[0]:
            result.stats.update(evening_balance_moves=0, evening_periods=0, evening_day_variance=quality[1], evening_period_variance=quality[2])
            return
        while budget:
            accepted = False
            nights = sorted((b for b in result.blocks if any(s.id in self.evening_slot_ids for s in self._block_slots(b))),
                key=lambda b: -sum(len(self.teacher_periods[(t, day)] & self.evening_slot_ids)
                    for t in {t for oid in b.offering_ids for t in self._teachers_of(self.context.offerings[oid])} for day in WEEKDAYS))
            for night in nights:
                unit = [self.context.offerings[oid] for oid in night.offering_ids]
                night_teachers = {t for row in unit for t in self._teachers_of(row)}
                # 直接移回白天，避免因早先的贪心顺序留下可利用的白天空位。
                if budget:
                    budget -= 1
                    trial = ScheduleSolver(self.context, self.entries)
                    trial.evening_teachers = set(self.evening_teachers)
                    kept = [b for b in result.blocks if b is not night]
                    trial._seed_blocks(kept)
                    picked = trial._pick(unit, night.consecutive_periods, [])
                    if picked:
                        day, slots, rooms, score, reasons = picked
                        moved = SolveBlock(night.offering_ids, day, slots[0].id, len(slots), [r.id for r in rooms], score, reasons)
                        candidate = kept + [moved]
                        new_quality = self._night_quality(candidate)
                        if new_quality < quality:
                            trial._seed_blocks([moved]);self.__dict__.update(trial.__dict__)
                            result.blocks, quality, accepted = candidate, new_quality, True
                            moves += 1
                if accepted: break
                days = [b for b in result.blocks if b.consecutive_periods == night.consecutive_periods and not any(
                    s.id in self.evening_slot_ids for s in self._block_slots(b))]
                days.sort(key=lambda b: (not any(self.context.offerings[oid].class_id == unit[0].class_id for oid in b.offering_ids),
                    sum(len(self.teacher_periods[(t, day)] & self.evening_slot_ids)
                        for t in {t for oid in b.offering_ids for t in self._teachers_of(self.context.offerings[oid])} for day in WEEKDAYS)))
                for daytime in days:
                    if not budget: break
                    if {t for oid in daytime.offering_ids for t in self._teachers_of(self.context.offerings[oid])} == night_teachers:
                        continue
                    budget -= 1
                    candidate = [SolveBlock(b.offering_ids, daytime.weekday, daytime.start_slot_id, b.consecutive_periods, b.rooms, b.score, b.reasons)
                        if b is night else SolveBlock(b.offering_ids, night.weekday, night.start_slot_id, b.consecutive_periods, b.rooms, b.score, b.reasons)
                        if b is daytime else b for b in result.blocks]
                    new_quality = self._night_quality(candidate)
                    if new_quality >= quality: continue
                    trial = ScheduleSolver(self.context, self.entries)
                    trial.evening_teachers = set(self.evening_teachers)
                    trial._seed_blocks([b for b in result.blocks if b is not night and b is not daytime])
                    replacements = [b for b, old in zip(candidate, result.blocks) if old is night or old is daytime]
                    for moved in replacements:
                        rows = [self.context.offerings[oid] for oid in moved.offering_ids]
                        slots = trial._block_slots(moved)
                        rooms = trial._rooms_for_unit(rows, moved.weekday, slots)
                        if rooms is None or trial._hard_ok(rows, moved.weekday, slots, rooms): break
                        moved.rooms = [r.id for r in rooms]
                        moved.score, moved.reasons = trial._score(rows, moved.weekday, slots, rooms)
                        moved.reasons = [*moved.reasons, '调整自动课块以均衡教师晚间排课']
                        trial._seed_blocks([moved])
                    else:
                        self.__dict__.update(trial.__dict__)
                        result.blocks, quality, accepted = candidate, new_quality, True
                        moves += 2
                        break
                if accepted or not budget: break
            if not accepted: break
        result.stats.update(evening_balance_moves=moves, evening_periods=quality[0],
            evening_day_variance=quality[1], evening_period_variance=quality[2], occupancy=self._occupancy())

    # ───────── 规则与工具 ─────────

    def _rule(self, code: str) -> bool:
        row = self.context.rules.get(code)
        return row.is_active if row is not None else True

    @staticmethod
    def _needs_lab(offering: Any, course: Any) -> bool:
        return offering.is_lab_required if offering.is_lab_required is not None else bool(course and course.is_lab_required)

    def _teachers_of(self, offering: Any) -> list[UUID]:
        return [t for t in [self.context.lead_of(offering.id), self.context.assistant_of(offering.id)] if t]

    def _conflict_keys(self, offering: Any) -> set[tuple[str, UUID]]:
        """该开课计划要占的「授课对象」键。

        - 整班教学：占班级本身 + 该班所有专业分组（分组课也在这个班上课）；
        - 分组教学：只占本分组；整班课已同时占所有专业分组。
        """
        if offering.target_scope_code == "major_group" and offering.class_major_id:
            return {("major", offering.class_major_id)}
        return {("class", offering.class_id)} | {("major", value) for value in self.class_major_keys.get(offering.class_id, [])}

    def _expected_size(self, offering: Any) -> int:
        return expected_students(self.context,offering)

    def _consecutive_periods(self, offering: Any) -> int:
        course = self.context.courses.get(offering.course_id)
        student_class = self.context.classes.get(offering.class_id)
        senior = bool(student_class and (student_class.grade_level or 0) >= 3)
        base = int(
            offering.consecutive_periods
            or (course.default_consecutive_periods if course and course.default_consecutive_periods else 1)
            or 1
        )
        if not offering.consecutive_periods and senior and course and course.course_type_code == "professional" and self._rule("SENIOR_FOUR_PERIODS"):
            base = max(base, 4)
        if self._needs_lab(offering, course) and self._rule("LAB_CONSECUTIVE"):
            base = max(base, 2)
        return max(1, base)

    def _slot_block(self, start_index: int, periods: int) -> list[Any] | None:
        """从 ``start_index`` 起取 ``periods`` 个连排节次；不得跨教学 / 非教学。"""
        if start_index + periods > len(self.slots):
            return None
        selected = self.slots[start_index : start_index + periods]
        is_teaching = selected[0].is_teaching
        if any(row.is_teaching != is_teaching for row in selected):
            return None
        for left, right in zip(selected, selected[1:]):
            end = datetime.combine(date.min, left.end_time)
            start = datetime.combine(date.min, right.start_time)
            duration = max(end - datetime.combine(date.min, left.start_time),
                datetime.combine(date.min, right.end_time) - start)
            if start < end or start - end > duration:
                return None
        return selected

    # ───────── 占用登记 ─────────

    def _occupy_entry(self, entry: Any, *, locked: bool = False) -> None:
        offering = self.context.offerings.get(entry.offering_id)
        if offering is None:
            return
        if locked:
            self.locked_entry_ids.add(entry.id)
        start = next((i for i, row in enumerate(self.slots) if row.id == entry.start_slot_id), None)
        count = int(entry.consecutive_periods or 1)
        # Invalid legacy/manual spans still reserve their real slots; never silently release resources.
        selected = (self._slot_block(start, count) or self.slots[start:start + count]) if start is not None else []
        slot_ids = {row.id for row in selected}
        self._mark_busy(offering, entry.weekday, slot_ids, entry.room_id)
        self.scheduled[offering.id] += int(entry.consecutive_periods or 1)

    def _mark_busy(self, offering: Any, weekday: int, slot_ids: set[UUID], room_id: UUID | None) -> None:
        if not slot_ids:
            return
        occupied = set().union(*(self.overlaps[value] for value in slot_ids))
        for key in self._conflict_keys(offering):
            self.busy_class[(key[0], key[1], weekday)] |= occupied
        for teacher_id in self._teachers_of(offering):
            if getattr(offering,'is_self_study_patrol',False):
                self.busy_patrol[(teacher_id,weekday)] |= occupied
            else:
                self.busy_teacher[(teacher_id, weekday)] |= occupied
                self.teacher_periods[(teacher_id, weekday)] |= slot_ids
        if room_id:
            self.busy_room[(room_id, weekday)] |= occupied
            if not parallel_sports(self.context.rooms.get(room_id), self.context.courses.get(offering.course_id)):
                self.exclusive_room[(room_id,weekday)] |= occupied
        self.offerings_on_day[(offering.id, weekday)] += len(slot_ids)

    # ───────── 候选生成与打分 ─────────

    def _room_candidates(self, offering: Any) -> list[Any]:
        if offering.id in self._room_cache:
            return self._room_cache[offering.id]
        expected = self._expected_size(offering)
        course = self.context.courses.get(offering.course_id)
        student_class = self.context.classes.get(offering.class_id)
        needs_lab = self._needs_lab(offering, course)
        rooms = [row for row in self.context.rooms.values() if row.is_active]
        if offering.fixed_room_id:
            rooms = [row for row in rooms if row.id == offering.fixed_room_id]
        picked = [row for row in rooms
            if room_matches(self.context,offering,course,row)
            and (parallel_sports(row,course) or not self._rule("ROOM_CAPACITY") or row.capacity is None or row.capacity >= expected)]
        default_id = student_class.default_room_id if student_class else None
        result = sorted(picked, key=lambda row: (row.id != default_id,
            row.room_type_code != "classroom" if not needs_lab else False,
            row.capacity if row.capacity is not None else 10**6, row.room_no))
        self._room_cache[offering.id] = result
        return result

    def _rooms_for_unit(self, unit: list[Any], weekday=None, slots=()) -> list[Any] | None:
        """与 ``unit`` 等长的场地列表：联排组各班各占一个场地。"""
        slot_ids = {row.id for row in slots}
        candidates = [[row for row in self._room_candidates(offering)
            if weekday is None or not (self.exclusive_room if parallel_sports(row,self.context.courses.get(offering.course_id))
                else self.busy_room)[(row.id, weekday)] & slot_ids] for offering in unit]
        if len(unit) > 1 and unit[0].delivery_mode_code == "offline":
            common = set.intersection(*({row.id for row in rows} for rows in candidates))
            size = joint_size(self.context, unit)
            room = next((row for row in candidates[0] if row.id in common
                and (parallel_sports(row,self.context.courses.get(unit[0].course_id)) or not self._rule("ROOM_CAPACITY") or row.capacity is None or row.capacity >= size)), None)
            return [room] * len(unit) if room else None
        owners: dict[UUID, int] = {}
        picked: dict[int, Any] = {}
        def assign(index, seen):
            for room in candidates[index]:
                if parallel_sports(room,self.context.courses.get(unit[index].course_id)):
                    picked[index]=room
                    return True
                if room.id in seen:
                    continue
                seen.add(room.id)
                if room.id not in owners or assign(owners[room.id], seen):
                    owners[room.id] = index
                    picked[index] = room
                    return True
            return False
        for index in sorted(range(len(unit)), key=lambda value: len(candidates[value])):
            if not assign(index, set()):
                return None
        return [picked[index] for index in range(len(unit))]

    def _hard_ok(self, unit: list[Any], weekday: int, slots: list[Any], rooms: list[Any]) -> str | None:
        """硬约束检查；返回失败原因码，全通过返回 ``None``。"""
        if any(friday_activity_name(slot, weekday) for slot in slots):
            return "周五第5、6节为安全教育、大扫除固定活动，不能排课"
        slot_ids = {row.id for row in slots}
        expanded = set().union(*(self.overlaps[value] for value in slot_ids))
        for offering in unit:
            course = self.context.courses.get(offering.course_id)
            patrol = getattr(offering,'is_self_study_patrol',False)
            if patrol and self.offerings_on_day[(offering.id,weekday)]+len(slots)>2:
                return '自习巡视每天最多2节'
            if patrol and not all(s.is_teaching for s in slots):
                return '自习巡视只安排在教学节次'
            if not sports_slots_allowed(course, slots):
                return BLOCK_SPORTS_SLOT
            if course and course.course_type_code in {"public", "professional"} and not all(row.is_teaching for row in slots):
                return "普通课程不能占用早读或活动节次"
            if any(self.busy_class[(key[0], key[1], weekday)] & slot_ids for key in self._conflict_keys(offering)):
                return BLOCK_CLASS
            for teacher_id in self._teachers_of(offering):
                if self.busy_teacher[(teacher_id, weekday)] & slot_ids:
                    return BLOCK_TEACHER
                if not patrol and self.busy_patrol[(teacher_id,weekday)] & slot_ids:
                    return BLOCK_TEACHER
                if any((teacher_id, weekday, slot_id) in self._unavailable for slot_id in expanded):
                    return BLOCK_UNAVAILABLE
                profile = getattr(self.context, "teacher_profiles", {}).get(teacher_id)
                used = sum(len(self.teacher_periods[(teacher_id, day)]) for day in WEEKDAYS)
                if not patrol and profile and profile.max_weekly_periods and used + len(slots) > profile.max_weekly_periods:
                    return BLOCK_WEEKLY_LOAD
        for offering, room in zip(unit, rooms):
            if room is None or not room.is_active:
                return BLOCK_ROOM_TYPE
            if not room_matches(self.context,offering,self.context.courses.get(offering.course_id),room):
                return BLOCK_ROOM_TYPE
            shared_room=parallel_sports(room,self.context.courses.get(offering.course_id))
            if not shared_room and self._rule("ROOM_CAPACITY") and room.capacity is not None and room.capacity < self._expected_size(offering):
                return BLOCK_CAPACITY
            if (self.exclusive_room if shared_room else self.busy_room)[(room.id, weekday)] & slot_ids:
                return BLOCK_ROOM
        return None

    def _score(self, unit: list[Any], weekday: int, slots: list[Any], rooms: list[Any]) -> tuple[int, list[str]]:
        reasons: list[str] = []
        score = BASE_SCORE
        if any(is_evening_slot(slot) for slot in slots):
            reasons.append("晚间课次参与教师每周晚间天数、课时均衡；白天位置优先")
        day_capacity = len(self.slots) or 1

        for offering in unit:
            used = max((len(self.busy_class[(key[0], key[1], weekday)]) for key in self._conflict_keys(offering)), default=0)
            penalty = int(PENALTY_CLASS_DAY_LOAD * min(1.0, used / day_capacity))
            if penalty:
                score -= penalty
                reasons.append(f"当天该班已排 {used} 节（扣 {penalty} 分）")
            if self.offerings_on_day[(offering.id, weekday)]:
                score -= PENALTY_SAME_OFFERING_SAME_DAY
                reasons.append(f"当天已有本课程（扣 {PENALTY_SAME_OFFERING_SAME_DAY} 分）")
            if getattr(offering,'is_self_study_patrol',False) and any(
                self.busy_patrol[(teacher,weekday)] & {s.id for s in slots}
                for teacher in self._teachers_of(offering)):
                score += 25
                reasons.append('复用本班主任已有巡视时段，保留正常授课时间')

        for teacher_id in sorted({t for offering in unit for t in self._teachers_of(offering)}):
            used = len(self.busy_teacher[(teacher_id, weekday)])
            penalty = int(PENALTY_TEACHER_DAY_LOAD * min(1.0, used / day_capacity))
            if penalty:
                score -= penalty
                reasons.append(f"当天该教师已排 {used} 节（扣 {penalty} 分）")

        for room in rooms:
            used = len(self.busy_room[(room.id, weekday)])
            penalty = int(PENALTY_ROOM_DAY_LOAD * min(1.0, used / day_capacity))
            if penalty:
                score -= penalty
                reasons.append(f"场地当天已用 {used} 节（扣 {penalty} 分）")

        student_class = self.context.classes.get(unit[0].class_id)
        senior = bool(student_class and (student_class.grade_level or 0) >= 3)
        for offering, room in zip(unit, rooms):
            course = self.context.courses.get(offering.course_id)
            if (
                self._rule("CLASS_FIXED_ROOM")
                and course
                and course.course_type_code in {"public", "self_study"}
                and student_class
                and student_class.default_room_id
                and room
                and room.id != student_class.default_room_id
            ):
                score -= PENALTY_NOT_DEFAULT_ROOM
                reasons.append(f"{offering.offering_no} 未用班级固定教室（扣 {PENALTY_NOT_DEFAULT_ROOM} 分）")
            if senior and course and course.course_type_code == "professional" and len(slots) >= 4:
                score += BONUS_SENIOR_FOUR_PERIODS
                reasons.append(f"三年级专业课四节连排（加 {BONUS_SENIOR_FOUR_PERIODS} 分）")
        return score, reasons

    # ───────── 求解顺序 ─────────

    def _order_key(self, offering: Any) -> tuple[Any, ...]:
        course = self.context.courses.get(offering.course_id)
        student_class = self.context.classes.get(offering.class_id)
        senior = bool(student_class and (student_class.grade_level or 0) >= 3)
        needs_lab = self._needs_lab(offering, course)
        is_professional = bool(course and course.course_type_code == "professional")
        weight = 0
        if needs_lab and senior:
            weight += ORDER_SENIOR_LAB
        elif senior:
            weight += ORDER_SENIOR
        elif needs_lab:
            weight += ORDER_LAB
        if self._consecutive_periods(offering) >= 4:
            weight += ORDER_FOUR_PERIODS
        # 需求「先排专业课后排语数英」：PROFESSIONAL_FIRST 关闭时公共课先排（加权重）
        if self._rule("PROFESSIONAL_FIRST"):
            weight += ORDER_PUBLIC_LAST if is_professional else 0
        else:
            weight += 0 if is_professional else ORDER_PUBLIC_LAST
        return (len(self._room_candidates(offering)), -(offering.priority or 0), -weight, offering.offering_no)

    def _label(self, offering: Any) -> dict[str, Any]:
        course = self.context.courses.get(offering.course_id)
        student_class = self.context.classes.get(offering.class_id)
        return {
            "offering_id": str(offering.id),
            "offering_no": offering.offering_no,
            "class_name": student_class.class_name if student_class else "",
            "course_name": course.course_name if course else "",
        }

    def _units(self, options: SolveOptions) -> tuple[list[list[Any]], list[dict[str, Any]]]:
        """开课计划分组：线上联班组合成一个求解单元，其余各自一个。"""
        units: list[list[Any]] = []
        skipped: list[dict[str, Any]] = []
        handled: set[str] = set()
        offerings = sorted(self.selected_offerings(self.context, options), key=self._order_key)
        eligible = []

        for offering in offerings:
            course = self.context.courses.get(offering.course_id)
            if course and course.course_name in FRIDAY_ACTIVITY_NAMES.values():
                skipped.append({**self._label(offering), "reason": "固定活动由规则展示，不参与课程排课"})
                continue
            if offering.status_code != "ready":
                skipped.append({**self._label(offering), "reason": REASON_NOT_READY})
                continue
            if offering.weekly_periods is None:
                skipped.append({**self._label(offering), "reason": REASON_NO_PERIODS})
                continue
            if self.context.lead_of(offering.id) is None:
                skipped.append({**self._label(offering), "reason": REASON_NO_TEACHER})
                continue
            eligible.append(offering)
        for offering in eligible:
            if is_joint(offering):
                group_no = offering.joint_group_no
                if group_no in handled:
                    continue
                handled.add(group_no)
                units.append(
                    [
                        row
                        for row in eligible
                        if is_joint(row) and row.joint_group_no == group_no
                    ]
                )
                continue
            units.append([offering])
        return units, skipped

    @staticmethod
    def selected_offerings(context, options):
        return [row for row in context.offerings.values()
            if not is_rule_offering(context, row)
            and (row.status_code != 'disabled' or row.id in options.offering_ids)
            and (row.id in options.offering_ids if options.offering_ids
                else not options.class_ids or row.class_id in options.class_ids)]

    # ───────── 主流程 ─────────

    def solve(self, options: SolveOptions | None = None) -> SolveResult:
        """Try several deterministic orders; never report an incomplete greedy result as infeasible."""
        options = options or SolveOptions()
        results = []
        for attempt in range(6):
            solver = self if attempt == 0 else ScheduleSolver(self.context, self.entries)
            result = solver._solve_once(options, attempt)
            results.append((solver, result))
            if not result.unplaced:
                break
        solver, best = min(results, key=lambda value: (sum(row.remaining_periods for row in value[1].unplaced), len(value[1].unplaced), value[0]._night_quality(value[1].blocks)))
        solver._repair(best, options)
        solver._balance_evenings(best)
        best.stats["attempts"] = len(results)
        best.diagnostics = self._diagnostics(options)
        return best

    def _seed_blocks(self, blocks):
        for block in blocks:
            slots = self._slot_block(next(i for i, row in enumerate(self.slots) if row.id == block.start_slot_id), block.consecutive_periods)
            ids = {row.id for row in slots}
            for offering_id, room_id in zip(block.offering_ids, block.rooms):
                self._mark_busy(self.context.offerings[offering_id], block.weekday, ids, room_id)
                self.scheduled[offering_id] += len(slots)

    def _repair(self, result, options):
        """Bounded ejection repair: move up to two generated blocks; manual/locked entries never move."""
        budget = 100
        moves = 0
        units, _ = self._units(options)
        repairable = {row.offering_id for row in result.unplaced if row.reason in {REASON_NO_CANDIDATE, REASON_NO_ROOM}}
        for unit in sorted(units, key=lambda rows: (-self._remaining(rows, options), self._order_key(rows[0]))):
            if not any(row.id in repairable for row in unit):
                continue
            remaining = self._remaining(unit, options)
            while remaining > 0 and budget:
                periods = min(self._consecutive_periods(unit[0]), remaining)
                if self._needs_lab(unit[0], self.context.courses.get(unit[0].course_id)) and self._rule("LAB_CONSECUTIVE") and not allows_single_lab_period(self.context.courses.get(unit[0].course_id)):
                    if remaining < 2:
                        break
                    if remaining - periods == 1:
                        periods = 3 if periods == 4 else periods + 1
                candidates = []
                keys = set().union(*(self._conflict_keys(row) for row in unit))
                teachers = {value for row in unit for value in self._teachers_of(row)}
                for day in WEEKDAYS:
                    for start in range(len(self.slots)):
                        slots = self._slot_block(start, periods)
                        if not slots:
                            continue
                        rooms = self._rooms_for_unit(unit, day, slots) or self._rooms_for_unit(unit)
                        if not rooms:
                            continue
                        ids = set().union(*(self.overlaps[row.id] for row in slots))
                        room_ids = {row.id for row in rooms}
                        blockers = []
                        for index, block in enumerate(result.blocks):
                            if block.weekday != day:
                                continue
                            offset = next(i for i, row in enumerate(self.slots) if row.id == block.start_slot_id)
                            if not ids.intersection(row.id for row in self.slots[offset:offset + block.consecutive_periods]):
                                continue
                            other = [self.context.offerings[value] for value in block.offering_ids]
                            if (room_ids.intersection(block.rooms)
                                or keys.intersection(set().union(*(self._conflict_keys(row) for row in other)))
                                or teachers.intersection(value for row in other for value in self._teachers_of(row))):
                                blockers.append(index)
                        if len(blockers) <= 2:
                            candidates.append((len(blockers), day, start, blockers, rooms, slots))
                accepted = False
                for _, day, start, blockers, rooms, slots in sorted(candidates, key=lambda value: value[:3]):
                    if not budget:
                        break
                    budget -= 1
                    trial = ScheduleSolver(self.context, self.entries)
                    trial.evening_teachers = set(self.evening_teachers)
                    kept = [block for index, block in enumerate(result.blocks) if index not in blockers]
                    trial._seed_blocks(kept)
                    if trial._hard_ok(unit, day, slots, rooms):
                        continue
                    score, reasons = trial._score(unit, day, slots, rooms)
                    added = SolveBlock([row.id for row in unit], day, slots[0].id, len(slots), [row.id for row in rooms], score, reasons)
                    trial._seed_blocks([added])
                    relocated = []
                    for index in blockers:
                        old = result.blocks[index]
                        other = [self.context.offerings[value] for value in old.offering_ids]
                        picked = trial._pick(other, old.consecutive_periods, [])
                        if picked is None:
                            break
                        target_day, target_slots, target_rooms, target_score, target_reasons = picked
                        moved = SolveBlock(old.offering_ids, target_day, target_slots[0].id, old.consecutive_periods,
                            [row.id for row in target_rooms], target_score, target_reasons)
                        trial._seed_blocks([moved])
                        relocated.append(moved)
                    if len(relocated) != len(blockers):
                        continue
                    self.__dict__.update(trial.__dict__)
                    result.blocks = kept + [added] + relocated
                    moves += len(relocated)
                    accepted = True
                    break
                if not accepted:
                    break
                remaining = self._remaining(unit, options)
        for row in result.unplaced:
            row.scheduled_periods = self.scheduled.get(row.offering_id, 0)
            row.remaining_periods = max(0, row.planned_periods - row.scheduled_periods)
        result.unplaced = [row for row in result.unplaced if row.remaining_periods]
        result.stats.update(blocks=len(result.blocks), scheduled_periods=sum(row.consecutive_periods for row in result.blocks),
            unplaced=len(result.unplaced), remaining_periods=sum(row.remaining_periods for row in result.unplaced),
            repair_moves=moves, occupancy=self._occupancy())

    def _solve_once(self, options: SolveOptions, attempt: int = 0) -> SolveResult:
        options = options or SolveOptions()
        units, skipped = self._units(options)
        self.evening_teachers = {t for unit in units for row in unit
            if not is_sports_course(self.context.courses.get(row.course_id))
            for t in self._teachers_of(row)} | {t for t, _ in self.fixed_evenings}
        if attempt in {4,5}:
            # 联课需要多个班共同空闲；不能被单班固定教室课提前打碎窗口。
            loads=defaultdict(int)
            for group in units:
                for teacher in {t for row in group for t in self._teachers_of(row)}:
                    loads[teacher]+=max(int(row.weekly_periods or 0) for row in group)
            windows={id(group):self._time_window_order_key(group,options,prefer_weight=True) for group in units}
            if attempt==4:
                units.sort(key=lambda group:(-len(group), windows[id(group)]))
            else:
                units.sort(key=lambda group:(-max((loads[t] for row in group for t in self._teachers_of(row)),default=0),
                    -len(group),windows[id(group)]))
        elif attempt in {1, 3}:
            # 场地数量不能代表时间自由度：体育仅第2—6节可排，长连排块也只有
            # 少量合法起点。先保护这些时段，再沿用既有专业课、优先级等排序。
            # 在排课前一次性计算，避免排序过程中受新增占用影响。
            units.sort(key=lambda unit: self._time_window_order_key(unit, options, prefer_weight=attempt == 3))
        elif attempt == 2:
            units.sort(key=lambda unit: (min(len(self._room_candidates(row)) for row in unit),
                -len(unit), -self._consecutive_periods(unit[0]),
                -sum(int(row.weekly_periods or 0) for row in unit),
                unit[0].offering_no if attempt == 1 else tuple(-ord(char) for char in unit[0].offering_no)))
        result = SolveResult(skipped=skipped)

        for unit in units:
            self._unit_blocked_start = dict(self.blocked)
            if len(unit) > 1:
                signatures = {(row.course_id, self.context.lead_of(row.id), row.weekly_periods, row.delivery_mode_code) for row in unit}
                assistants = [self.context.assistant_of(row.id) for row in unit if self.context.assistant_of(row.id)]
                lead = self.context.lead_of(unit[0].id)
                profile = getattr(self.context, "teacher_profiles", {}).get(lead)
                if len(signatures) != 1 or (unit[0].delivery_mode_code == "online_joint" and len(assistants) != len(set(assistants))) or lead in assistants:
                    self._mark_unplaced(result, unit, "联班组的课程、教师、周课时或协助教师配置冲突")
                    continue
                if unit[0].delivery_mode_code == "online_joint" and profile and profile.max_online_classes and len(unit) > profile.max_online_classes:
                    self._mark_unplaced(result, unit, "联班数量超过教师配置上限")
                    continue
            remaining = self._remaining(unit, options)
            if remaining <= 0:
                continue
            periods = min(self._consecutive_periods(unit[0]), remaining)
            guard = 0
            while remaining > 0 and guard < 64:
                guard += 1
                course = self.context.courses.get(unit[0].course_id)
                if self._needs_lab(unit[0], course) and self._rule("LAB_CONSECUTIVE") and not allows_single_lab_period(course):
                    if remaining < 2:
                        self._mark_unplaced(result, unit, "剩余上机课时不足两节，无法满足连排要求")
                        break
                    if remaining - periods == 1:
                        periods = 3 if periods == 4 else periods + 1
                rooms = self._rooms_for_unit(unit)
                if rooms is None:
                    self._mark_unplaced(result, unit, REASON_NO_ROOM)
                    break
                block = self._pick(unit, periods, rooms, attempt)
                if block is None:
                    self._mark_unplaced(result, unit, REASON_NO_CANDIDATE)
                    break
                weekday, slot_rows, chosen_rooms, score, reasons = block
                slot_ids = {row.id for row in slot_rows}
                for offering in unit:
                    room = chosen_rooms[unit.index(offering)] if len(unit) > 1 else chosen_rooms[0]
                    self._mark_busy(offering, weekday, slot_ids, room.id)
                    self.scheduled[offering.id] += len(slot_rows)
                result.blocks.append(
                    SolveBlock(
                        offering_ids=[row.id for row in unit],
                        weekday=weekday,
                        start_slot_id=slot_rows[0].id,
                        consecutive_periods=len(slot_rows),
                        rooms=[room.id for room in chosen_rooms],
                        score=score,
                        reasons=reasons,
                    )
                )
                remaining -= len(slot_rows)
                periods = min(self._consecutive_periods(unit[0]), remaining) if remaining else 1

        result.unplaced.sort(key=lambda item: item.offering_no)
        result.stats = {
            "units": len(units),
            "blocks": len(result.blocks),
            "scheduled_periods": sum(block.consecutive_periods for block in result.blocks),
            "unplaced": len(result.unplaced),
            "skipped": len(skipped),
            "blocked_reasons": dict(sorted(self.blocked.items(), key=lambda item: -item[1])),
            "locked_entries": len(self.locked_entry_ids),
            "occupancy": self._occupancy(),
            "selected_classes": len({row.class_id for row in self.selected_offerings(self.context, options)}),
            "selected_offerings": len(self.selected_offerings(self.context, options)),
            "remaining_periods": sum(row.remaining_periods for row in result.unplaced),
        }
        return result

    def _time_window_order_key(self, unit: list[Any], options: SolveOptions, *, prefer_weight: bool = False) -> tuple[Any, ...]:
        remaining = self._remaining(unit, options)
        periods = min(self._consecutive_periods(unit[0]), remaining) if remaining else 1
        if self._needs_lab(unit[0], self.context.courses.get(unit[0].course_id)) and self._rule("LAB_CONSECUTIVE") and not allows_single_lab_period(self.context.courses.get(unit[0].course_id)):
            if remaining - periods == 1:
                periods = 3 if periods == 4 else periods + 1
        windows = sum(
            self._hard_ok(unit, day, slots, []) is None
            for day in WEEKDAYS
            for start in range(len(self.slots))
            if (slots := self._slot_block(start, periods)) is not None
        )
        rooms, priority, weight, number = self._order_key(unit[0])
        # 公共课绑定教室后只有一个场地候选。增加一轮专业课权重优先的平局
        # 排序，避免所有公共课因“只有一个教室”又抢占专业课的可用时段。
        return (windows, priority, weight, rooms, number) if prefer_weight else (windows, rooms, priority, weight, number)

    def _remaining(self, unit: list[Any], options: SolveOptions) -> int:
        planned = int(unit[0].weekly_periods or 0)
        if options.max_periods_per_offering:
            planned = min(planned, options.max_periods_per_offering)
        if len(unit) == 1:
            return max(0, planned - self.scheduled.get(unit[0].id, 0))
        # 联班组只算一份课时：取组内最小剩余
        return max(0, min(planned - self.scheduled.get(row.id, 0) for row in unit))

    def _pick(
        self, unit: list[Any], periods: int, rooms: list[Any], attempt: int = 0
    ) -> tuple[int, list[Any], list[Any], int, list[str]] | None:
        best_key: tuple[int, ...] | None = None
        best: tuple[int, list[Any], list[Any], int, list[str]] | None = None
        for weekday in WEEKDAYS:
            for start_index in range(len(self.slots)):
                slot_rows = self._slot_block(start_index, periods)
                if slot_rows is None:
                    continue
                failure = self._hard_ok(unit, weekday, slot_rows, [])
                if failure:
                    self.blocked[failure] += 1
                    continue
                chosen = self._rooms_for_unit(unit, weekday, slot_rows)
                if chosen is None:
                    self.blocked[BLOCK_ROOM] += 1
                    continue
                score, reasons = self._score(unit, weekday, slot_rows, chosen)
                # Alternative orders also try the reverse day/slot direction to escape greedy dead ends.
                night_count = sum(row.id in self.evening_slot_ids for row in slot_rows)
                fairness = self._evening_fairness(unit, weekday, slot_rows) if night_count else (0, 0)
                key = (night_count, *fairness, -score, -weekday if attempt == 2 else weekday, -start_index if attempt == 2 else start_index)
                if best_key is None or key < best_key:
                    best_key, best = key, (weekday, slot_rows, chosen, score, reasons)
        return best

    def _mark_unplaced(self, result: SolveResult, unit: list[Any], reason: str) -> None:
        detail = self._failure_detail()
        for offering in unit:
            planned = int(offering.weekly_periods or 0)
            scheduled = self.scheduled.get(offering.id, 0)
            course = self.context.courses.get(offering.course_id)
            student_class = self.context.classes.get(offering.class_id)
            result.unplaced.append(
                UnplacedOffering(
                    offering_id=offering.id,
                    offering_no=offering.offering_no,
                    class_name=student_class.class_name if student_class else "",
                    course_name=course.course_name if course else "",
                    planned_periods=planned,
                    scheduled_periods=scheduled,
                    remaining_periods=max(0, planned - scheduled),
                    reason=reason,
                    detail=detail,
                )
            )

    def _failure_detail(self) -> str:
        counts = {key: value - getattr(self, "_unit_blocked_start", {}).get(key, 0) for key, value in self.blocked.items()}
        counts = {key: value for key, value in counts.items() if value}
        if not counts:
            return ""
        top = sorted(counts.items(), key=lambda item: -item[1])[:3]
        return "本课程候选位置被拦截：" + "、".join(f"{name}×{count}" for name, count in top) + "；当前试算未找到完整解，不代表已证明无解"

    def _diagnostics(self, options):
        selected = [row for row in self.selected_offerings(self.context, options) if row.status_code == "ready"
                    and not getattr(row,'is_self_study_patrol',False)]
        teaching = [row for row in self.slots if row.is_teaching]
        demand = sum(int(row.weekly_periods or 0) for row in selected
            if (course := self.context.courses.get(row.course_id)) and course.course_type_code in {"professional", "public"})
        rooms = {room.id for row in selected for room in self._room_candidates(row)}
        capacity = sum(not friday_activity_name(slot, day) for day in WEEKDAYS for slot in teaching) * len(rooms)
        issues = []
        class_offerings=defaultdict(list)
        for row in selected:class_offerings[row.class_id].append(row)
        week_capacity=sum(not friday_activity_name(slot,day) for day in WEEKDAYS for slot in teaching)
        for cid,rows in class_offerings.items():
            klass=self.context.classes.get(cid)
            whole=sum(int(r.weekly_periods or 0) for r in rows if r.target_scope_code=='whole_class')
            groups=defaultdict(int)
            for row in rows:
                if row.target_scope_code=='major_group':groups[row.class_major_id]+=int(row.weekly_periods or 0)
            patrol=4 if klass and getattr(klass,'class_type_code','')=='administrative' else 0
            minimum=whole+max(groups.values(),default=0)+patrol
            if minimum>week_capacity:
                issues.append({'code':'CLASS_CAPACITY_SHORTAGE','message':
                    f'{klass.class_name if klass else cid} 的整班课程{whole}节、最重专业方向{max(groups.values(),default=0)}节、自习巡视{patrol}节，'
                    f'每周至少需要{minimum}节，但只有{week_capacity}个教学时段，至少超出{minimum-week_capacity}节；请核对开课计划和专业方向，调整排课顺序无法消除这一缺口',
                    'offering_nos':[r.offering_no for r in rows]})
        if demand > capacity:
            issues.append({"code": "ROOM_CAPACITY_SHORTAGE", "message": f"所选课程需 {demand} 个场地课时，{len(rooms)} 个可用场地最多提供 {capacity} 个教学课时；请补齐普通教室和班级固定教室关联", "offering_nos": []})
        for row in selected:
            if not self._room_candidates(row):
                label = self._label(row)
                issues.append({"code": "NO_MATCHING_ROOM", "message": f"{label['class_name']} / {label['course_name']} 没有符合固定场地、类型和容量要求的有效场地", "offering_nos": [row.offering_no]})
        loads = defaultdict(int)
        teacher_codes = defaultdict(list)
        units, _ = self._units(options)
        room_demands=[]
        for unit in units:
            physical=len(unit)>1 and unit[0].delivery_mode_code=='offline'
            parts=unit[:1] if physical else unit
            for row in parts:
                course=self.context.courses.get(row.course_id)
                candidates=self._room_candidates(row)
                if candidates and any(parallel_sports(r,course) for r in candidates):continue
                pool=frozenset(r.id for r in candidates)
                if physical:
                    pool=frozenset.intersection(*(frozenset(r.id for r in self._room_candidates(o)) for o in unit))
                if pool:room_demands.append((pool,int(row.weekly_periods or 0),[o.offering_no for o in unit],
                    bool(course and course.course_type_code in {'public','professional'}) or getattr(row,'is_self_study_patrol',False)))
        for pool in {r[0] for r in room_demands}:
            included=[r for r in room_demands if r[0]<=pool]
            count=sum(r[1] for r in included)
            slots=teaching if all(r[3] for r in included) else self.slots
            available=sum(not friday_activity_name(s,d) for d in WEEKDAYS for s in slots)*len(pool)
            if count>available:
                names='、'.join(sorted(self.context.rooms[r].room_name for r in pool))
                issues.append({'code':'ROOM_POOL_CAPACITY_SHORTAGE','message':
                    f'{names} 被限定的课程合计需要{count}节，每周最多提供{available}个时段，至少超出{count-available}节；请核对是否把普通教室课时也全部固定到了实训室',
                    'offering_nos':sorted({n for r in included for n in r[2]})})
        for unit in units:
            if all(getattr(row,'is_self_study_patrol',False) for row in unit):continue
            if len(unit) > 1 and unit[0].delivery_mode_code == "offline" and self._rooms_for_unit(unit) is None:
                issues.append({"code": "OFFLINE_JOINT_ROOM_REQUIRED", "message": f"线下合班组 {unit[0].joint_group_no} 合计 {joint_size(self.context, unit)} 人，没有满足各计划固定场地、类型与合班总容量的共同场地", "offering_nos": [row.offering_no for row in unit]})
            for teacher_id in {value for row in unit for value in self._teachers_of(row)}:
                loads[teacher_id] += max(int(row.weekly_periods or 0) for row in unit)
                teacher_codes[teacher_id].extend(row.offering_no for row in unit)
        for teacher_id, demand in loads.items():
            profile = getattr(self.context, "teacher_profiles", {}).get(teacher_id)
            available = sum(not friday_activity_name(row, day) and not any((teacher_id, day, other) in self._unavailable for other in self.overlaps[row.id])
                for day in WEEKDAYS for row in teaching)
            limit = min(available, profile.max_weekly_periods) if profile and profile.max_weekly_periods else available
            if demand > limit:
                weekly_limit = f"{profile.max_weekly_periods} 节" if profile and profile.max_weekly_periods else "未设置"
                guidance = []
                if demand > available:
                    guidance.append("请核对教学节次、教师不可用时间及任课/联班安排；调高每周最多课时不会增加可用时段")
                if profile and profile.max_weekly_periods and demand > profile.max_weekly_periods:
                    guidance.append("请核对教师排课配置中的每周最多课时或减少任课量")
                issues.append({"code": "TEACHER_CAPACITY_SHORTAGE", "message": f"{self.context.teacher_name(teacher_id)} 的所选课程合计 {demand} 节（联班主讲只计一次）；周一至周五可用教学时段 {available} 节，教师配置的每周最多课时为{weekly_limit}，两者取小后最多可排 {limit} 节；" + "；".join(guidance), "offering_nos": teacher_codes[teacher_id]})
        return issues

    def _occupancy(self) -> dict[str, Any]:
        """按天统计节次占用率（用于「一周满排 N 节容量」的直观核对）。"""
        total = len(self.slots)
        by_weekday: dict[str, Any] = {}
        for weekday in WEEKDAYS:
            used = max((len(ids) for (_, _, day), ids in self.busy_class.items() if day == weekday), default=0)
            by_weekday[str(weekday)] = {
                "used": used,
                "total": total,
                "rate": round(used / total, 4) if total else 0.0,
            }
        return {"slots_per_day": total, "by_weekday": by_weekday}


__all__ = [
    "BLOCK_CAPACITY",
    "BLOCK_CLASS",
    "BLOCK_ROOM",
    "BLOCK_ROOM_TYPE",
    "BLOCK_TEACHER",
    "BLOCK_UNAVAILABLE",
    "REASON_NO_CANDIDATE",
    "REASON_NO_PERIODS",
    "REASON_NO_ROOM",
    "REASON_NO_TEACHER",
    "REASON_NOT_READY",
    "ScheduleSolver",
    "SolveBlock",
    "SolveOptions",
    "SolveResult",
    "UnplacedOffering",
]
