"""Run pure menu searches in bounded child processes, leaving the HTTP/Redis loop responsive."""
from __future__ import annotations

import asyncio
import multiprocessing
from queue import Empty
import time
import traceback
from types import SimpleNamespace
from weakref import WeakKeyDictionary

from .models import CanRecipe
from .optimizer import OptimizationCancelled, optimize_menu

_slots = WeakKeyDictionary()
POLL_SECONDS = 0.05
CANCEL_GRACE_SECONDS = 2


def _compute(snapshot, events, cancelled):
    """Only food/menu snapshots enter this process: no sessions, users, Redis or model clients."""
    try:
        menu, recipe_rows, details, costs, target_dates, generation, options = snapshot
        # Accept already-started jobs during a development reload of the worker protocol.
        options = options if isinstance(options, dict) else {"budget": options}
        recipes = [CanRecipe(**row) for row in recipe_rows]
        result = optimize_menu(
            menu, recipes, details, costs, SimpleNamespace(budget_amount=options["budget"]),
            target_dates=target_dates, generation=generation, reduce_cost=options.get("reduce_cost"),
            on_progress=lambda *values: events.put(("progress", values)), cancelled=lambda: bool(cancelled.value),
        )
        events.put(("result", result))
    except OptimizationCancelled:
        events.put(("cancelled", None))
    except Exception as error:
        error._canteen_worker_frames = [
            {"file": frame.filename, "line": frame.lineno, "function": frame.name}
            for frame in traceback.extract_tb(error.__traceback__)[-16:]
        ]
        events.put(("error", error))


async def _stop(process, cancelled):
    cancelled.value = 1
    deadline = time.monotonic() + CANCEL_GRACE_SECONDS
    while process.is_alive() and time.monotonic() < deadline:
        await asyncio.sleep(POLL_SECONDS)
    if process.is_alive():
        # The child is pure computation and owns no transaction or business writes.
        process.terminate()
        while process.is_alive():
            await asyncio.sleep(POLL_SECONDS)
    process.join()


async def run_menu_optimization(menu, recipes, details, costs, _payload, *, target_dates=None,
                                on_progress=None, generation=False, reduce_cost=None):
    loop = asyncio.get_running_loop()
    slots = _slots.setdefault(loop, asyncio.Semaphore(2))
    async with slots:
        context = multiprocessing.get_context("spawn")
        events, cancelled = context.Queue(), context.RawValue("b", 0)
        fields = ("id", "recipe_name", "meal_type", "slot_type", "target_group", "sort_no", "is_formula_confirmed")
        food_details = {
            key: {"nutrition_per_serving": detail["nutrition_per_serving"], "ingredients": [
                {field: line[field] for field in ("item_id", "item_name", "net_quantity_g")}
                for line in detail["ingredients"]
            ]} for key, detail in details.items()
        }
        snapshot = (menu, [{field: getattr(recipe, field) for field in fields} for recipe in recipes],
                    food_details, costs, target_dates, generation,
                    {"budget": getattr(_payload, "budget_amount", None), "reduce_cost": reduce_cost})
        process = context.Process(target=_compute, args=(snapshot, events, cancelled), daemon=True)
        try:
            process.start()
            exited_at = None
            while True:
                try:
                    kind, value = events.get_nowait()
                except Empty:
                    if process.exitcode is not None:
                        exited_at = exited_at or time.monotonic()
                        if time.monotonic() - exited_at > 0.2:
                            raise RuntimeError("菜谱计算子进程退出且未返回结果")
                    await asyncio.sleep(POLL_SECONDS)
                    continue
                if kind == "progress":
                    if on_progress:
                        on_progress(*value)
                elif kind == "result":
                    return value
                elif kind == "error":
                    raise value
                elif kind == "cancelled":
                    raise OptimizationCancelled()
        finally:
            if process.pid is not None:
                await _stop(process, cancelled)
            events.close()
            events.join_thread()
            if process.pid is not None:
                process.close()
