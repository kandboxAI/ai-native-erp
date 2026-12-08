import type { PlanningTask } from "@plugins/edu/web/src/api/eduCanteenProcurement";

export function createPlanningTaskId(): string {
  if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
  // getRandomValues also works on an intranet HTTP origin, where randomUUID is unavailable.
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, value => value.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function isTransientPlanningError(error: unknown): boolean {
  const value = error as { code?: string; response?: { status?: number } } | null;
  const status = value?.response?.status;
  return ["ECONNABORTED", "ETIMEDOUT", "ERR_NETWORK", "ECONNRESET"].includes(value?.code ?? "") ||
    status === 408 || status === 429 || (status != null && status >= 500 && status <= 599);
}

export async function waitForPlanningTask<T>(
  task: PlanningTask<T>,
  read: (id: string) => Promise<PlanningTask<T>>,
  progress: (task: PlanningTask<T>) => void,
  signal: AbortSignal,
  awaitingAcknowledgement = false
): Promise<T> {
  const deadline = Date.now() + 20 * 60 * 1000;
  let readFailures = 0;
  let missingAcknowledgements = 0;
  let pollDelay = 2000;
  while (true) {
    signal.throwIfAborted();
    progress(task);
    if (task.status_code === "failed") {
      const details = task.error_code && task.error_code !== "CANTEEN_PLANNING_REJECTED"
        ? `（${task.failure_stage ?? "计算任务"}；错误编号：${task.error_code}；任务编号：${task.id}）`
        : "";
      throw new Error(task.message + details);
    }
    if (task.status_code === "completed") {
      if (!task.result) throw new Error("计算结果不可用，请刷新计划列表核对");
      return task.result;
    }
    if (Date.now() >= deadline) throw new Error(readFailures
      ? "暂时无法获取计算进度，任务引用已保留。请刷新页面恢复查询，避免重复生成"
      : "计算等待时间较长，请刷新计划列表核对结果，避免重复生成");
    await new Promise<void>((resolve, reject) => {
      const abort = () => { clearTimeout(timer); reject(signal.reason); };
      const timer = setTimeout(() => { signal.removeEventListener("abort", abort); resolve(); }, pollDelay);
      signal.addEventListener("abort", abort, { once: true });
    });
    signal.throwIfAborted();
    try {
      task = await read(task.id);
      readFailures = 0;
      missingAcknowledgements = 0;
      pollDelay = 2000;
      awaitingAcknowledgement = false;
    } catch (error) {
      signal.throwIfAborted();
      const status = (error as { response?: { status?: number } })?.response?.status;
      if (!isTransientPlanningError(error) && !(awaitingAcknowledgement && status === 404)) throw error;
      if (status === 404 && ++missingAcknowledgements > 3) {
        throw new Error("尚未查到原计算任务，请刷新页面核对结果，避免重复生成");
      }
      readFailures++;
      pollDelay = Math.min(2000 * 2 ** Math.min(readFailures - 1, 3), 10000);
      progress({ ...task, message: `连接暂时中断，系统正在自动恢复计算进度，请勿重复提交（第${readFailures}次）` });
    }
  }
}
