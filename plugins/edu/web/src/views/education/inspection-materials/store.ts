/**
 * 迎检资料模块状态层（已接入后端真实接口）。
 *
 * 说明：
 * - 任务树（categories → indicators → materials）由后端返回，前端只做展示与统计计算；
 * - 模板保存/复制、任务创建/确认/归档、材料上传/确认/编辑/下载、导出均走 `/api/education/inspection-*`；
 * - **AI 生成本期不实现（校方确认 #6）**：`generateIndicatorMaterials` / `generateAllMaterials`
 *   保留函数签名但不再生成内容，页面提示"AI 生成本期未开放"。
 */
import { reactive } from "vue";
import { ElMessage } from "element-plus";
import { getHttpErrorMessage } from "@/utils/http/index";
import {
  archiveInspectionTask,
  confirmInspectionMaterial,
  confirmInspectionTask,
  copyInspectionTemplate,
  createInspectionTask as createTaskApi,
  createInspectionTemplate,
  exportInspectionTask,
  getInspectionTask,
  isOk,
  listInspectionTasks,
  listInspectionTemplates,
  updateInspectionMaterial,
  updateInspectionTemplate,
  uploadInspectionMaterial,
  type TemplateSavePayload
} from "@plugins/edu/web/src/api/eduInspectionMaterials";
import type {
  ExportRecord,
  InspectionCategory,
  InspectionMaterial,
  InspectionTask,
  InspectionTaskInput,
  InspectionTaskStatus,
  InspectionTemplate,
  TaskSummary
} from "@plugins/edu/web/src/views/education/inspection-materials/types";

function pad(value: number) {
  return String(value).padStart(2, "0");
}

function nowText(value = new Date()) {
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())} ${pad(value.getHours())}:${pad(value.getMinutes())}`;
}

function allMaterials(task: InspectionTask) {
  return task.categories.flatMap(category =>
    category.indicators.flatMap(indicator => indicator.materials)
  );
}

export const inspectionMaterialState = reactive({
  tasks: [] as InspectionTask[],
  templates: [] as InspectionTemplate[],
  exports: [] as ExportRecord[],
  loading: false,
  ready: false,
  error: ""
});

/** 拉取模板 + 任务（任务需逐个取详情以获得指标树）。 */
export async function loadInspectionData() {
  inspectionMaterialState.loading = true;
  inspectionMaterialState.error = "";
  try {
    const loadTasks = async () => {
      const tasks: InspectionTask[] = [];
      for (let page = 1; ; page++) {
        const response = await listInspectionTasks({ page, page_size: 100 });
        if (!isOk(response))
          throw new Error(response.message || "巡检任务加载失败");
        const list = response.data.list || [];
        tasks.push(...list);
        if (
          !list.length ||
          tasks.length >= response.data.total ||
          list.length < 100
        )
          break;
      }
      return Promise.all(tasks.map(item => getInspectionTask(item.id)));
    };
    const [templatesResult, tasksResult] = await Promise.allSettled([
      listInspectionTemplates(),
      loadTasks()
    ]);
    const failures: string[] = [];
    if (templatesResult.status === "fulfilled" && isOk(templatesResult.value))
      inspectionMaterialState.templates = templatesResult.value.data || [];
    else
      failures.push(
        templatesResult.status === "rejected"
          ? getHttpErrorMessage(templatesResult.reason, "指标模板加载失败")
          : "指标模板加载失败"
      );
    if (tasksResult.status === "fulfilled") {
      if (tasksResult.value.some(res => !isOk(res)))
        failures.push("部分巡检任务详情加载失败");
      else
        inspectionMaterialState.tasks = tasksResult.value.map(res => res.data);
    } else
      failures.push(
        getHttpErrorMessage(tasksResult.reason, "巡检任务加载失败")
      );
    inspectionMaterialState.ready = !failures.length;
    inspectionMaterialState.error = failures.join("；");
    if (failures.length) ElMessage.error(inspectionMaterialState.error);
  } catch (error) {
    inspectionMaterialState.error = getHttpErrorMessage(
      error,
      "巡检资料加载失败"
    );
    ElMessage.error(inspectionMaterialState.error);
  } finally {
    inspectionMaterialState.loading = false;
  }
}

/** 从缓存取任务（含指标树）。 */
export function getTask(id: string) {
  return inspectionMaterialState.tasks.find(task => task.id === id);
}

export function getTemplate(id: string) {
  return inspectionMaterialState.templates.find(template => template.id === id);
}

export function taskSummary(): TaskSummary {
  const tasks = inspectionMaterialState.tasks;
  return {
    total: tasks.length,
    active: tasks.filter(
      task => !["archived", "confirmed"].includes(task.status)
    ).length,
    pendingConfirm: tasks.filter(task => task.status === "pending_confirm")
      .length,
    archived: tasks.filter(task => task.status === "archived").length,
    missingMaterials: tasks.reduce(
      (sum, task) =>
        sum +
        allMaterials(task).filter(material => material.status === "missing")
          .length,
      0
    )
  };
}

export function taskMaterialStats(task: InspectionTask) {
  const materials = allMaterials(task);
  return {
    total: materials.length,
    existing: materials.filter(material => material.status === "existing")
      .length,
    generated: materials.filter(material => material.status === "generated")
      .length,
    confirmed: materials.filter(material => material.status === "confirmed")
      .length,
    missing: materials.filter(material => material.status === "missing").length
  };
}

export function taskIndicatorCount(task: InspectionTask) {
  return task.categories.reduce(
    (sum, category) => sum + category.indicators.length,
    0
  );
}

export async function createInspectionTask(input: InspectionTaskInput) {
  const template = getTemplate(input.templateId);
  if (!template) throw new Error("未找到所选指标模板");
  const res = await createTaskApi({
    name: input.name,
    inspection_type_code: input.inspectionType,
    template_id: input.templateId,
    academic_term: input.academicTerm || undefined,
    inspection_date: input.inspectionDate || undefined,
    issuer: input.issuer || undefined,
    owner: input.owner || undefined,
    departments: input.departments,
    remark: input.remark || undefined
  });
  if (!isOk(res)) throw new Error(res?.message || "创建迎检任务失败");
  inspectionMaterialState.tasks.unshift(res.data);
  return res.data;
}

/** 任务状态流转：confirmed → 确认接口；archived → 归档接口；其余本地占位。 */
export async function setTaskStatus(id: string, status: InspectionTaskStatus) {
  if (status === "confirmed") {
    const res = await confirmInspectionTask(id);
    if (isOk(res)) {
      const index = inspectionMaterialState.tasks.findIndex(t => t.id === id);
      if (index >= 0) inspectionMaterialState.tasks[index] = res.data;
      return true;
    }
    return false;
  }
  if (status === "archived") return archiveTask(id);
  return true;
}

export function findMaterial(task: InspectionTask, materialId: string) {
  for (const category of task.categories) {
    for (const indicator of category.indicators) {
      const material = indicator.materials.find(item => item.id === materialId);
      if (material) return { category, indicator, material };
    }
  }
  return undefined;
}

/** AI 生成本期不实现（#6）：保留签名，不产生任何材料。 */
export function generateIndicatorMaterials(
  _taskId: string,
  _indicatorId: string
) {
  return 0;
}

/** AI 生成本期不实现（#6）：保留签名，不产生任何材料。 */
export function generateAllMaterials(_taskId: string) {
  return 0;
}

export async function saveMaterial(
  taskId: string,
  materialId: string,
  patch: Partial<Pick<InspectionMaterial, "title" | "summary" | "content">>
) {
  const res = await updateInspectionMaterial(taskId, materialId, patch);
  if (!isOk(res)) return false;
  const index = inspectionMaterialState.tasks.findIndex(t => t.id === taskId);
  if (index >= 0) inspectionMaterialState.tasks[index] = res.data;
  return true;
}

export async function confirmMaterial(taskId: string, materialId: string) {
  const res = await confirmInspectionMaterial(taskId, materialId);
  if (!isOk(res)) return false;
  const index = inspectionMaterialState.tasks.findIndex(t => t.id === taskId);
  if (index >= 0) inspectionMaterialState.tasks[index] = res.data;
  return true;
}

/** 上传材料到指定二级指标；`materialId` 可指定替换既有材料行。 */
export async function addUploadedMaterial(
  taskId: string,
  indicatorId: string,
  file: File,
  materialId?: string
) {
  const title = file.name.replace(/\.[^.]+$/, "");
  const res = await uploadInspectionMaterial(taskId, {
    title,
    indicatorId,
    materialId,
    file
  });
  if (!isOk(res)) return undefined;
  const index = inspectionMaterialState.tasks.findIndex(t => t.id === taskId);
  if (index >= 0) inspectionMaterialState.tasks[index] = res.data;
  const updated = findMaterial(res.data, materialId || "");
  return (
    updated?.material || allMaterials(res.data).find(item => item.fileName)
  );
}

export async function archiveTask(taskId: string) {
  const res = await archiveInspectionTask(taskId);
  if (!isOk(res)) return false;
  const index = inspectionMaterialState.tasks.findIndex(t => t.id === taskId);
  if (index >= 0) inspectionMaterialState.tasks[index] = res.data;
  return true;
}

/** 导出 ZIP 资料包（后端忽略 formats，统一 ZIP）并写入本地导出记录。 */
export async function createExportRecord(
  taskId: string,
  formats: ExportRecord["formats"]
) {
  const task = getTask(taskId);
  if (!task) return undefined;
  try {
    const blob = await exportInspectionTask(taskId);
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `${task.name}-装订材料包.zip`;
    document.body.appendChild(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
  } catch (error) {
    ElMessage.error(getHttpErrorMessage(error, "导出巡检材料失败"));
    return undefined;
  }
  const record: ExportRecord = {
    id: `EXP-${Date.now()}`,
    taskId,
    formats: [...formats],
    fileName: `${task.name}-装订材料包.zip`,
    createdAt: nowText(),
    status: "completed"
  };
  inspectionMaterialState.exports.unshift(record);
  return record;
}

function toPayload(template: InspectionTemplate): TemplateSavePayload {
  return {
    name: template.name,
    inspection_type_code: template.inspectionType,
    version: template.version,
    is_enabled: template.enabled,
    description: template.description,
    categories: template.categories.map(category => ({
      id: category.id || undefined,
      indicator_code: category.code,
      indicator_name: category.name,
      description: category.description,
      color: category.color,
      is_enabled: category.enabled,
      indicators: category.indicators.map(indicator => ({
        id: indicator.id || undefined,
        indicator_code: indicator.code,
        indicator_name: indicator.name,
        requirement: indicator.requirement,
        responsible_dept: indicator.responsibleDepartment,
        responsible_person: indicator.responsiblePerson,
        is_enabled: indicator.enabled,
        materials: indicator.materials.map(material => ({
          title: material.title,
          file_type_code: material.fileType,
          is_required: material.required
        }))
      }))
    }))
  };
}

export async function saveTemplate(template: InspectionTemplate) {
  const payload = toPayload(template);
  const res = template.id
    ? await updateInspectionTemplate(template.id, payload)
    : await createInspectionTemplate(payload);
  if (!isOk(res)) throw new Error(res?.message || "保存模板失败");
  const index = inspectionMaterialState.templates.findIndex(
    item => item.id === res.data.id
  );
  if (index >= 0) inspectionMaterialState.templates[index] = res.data;
  else inspectionMaterialState.templates.unshift(res.data);
  return res.data;
}

export function createBlankTemplate(): InspectionTemplate {
  return {
    id: "",
    name: "新建巡检指标模板",
    inspectionType: "special",
    version: "V1.0",
    enabled: true,
    updatedAt: nowText(),
    description: "可按教育局正式检查表配置一级指标和二级指标。",
    categories: [] as InspectionCategory[]
  };
}

export async function duplicateTemplate(templateId: string) {
  const res = await copyInspectionTemplate(templateId);
  if (!isOk(res)) return undefined;
  inspectionMaterialState.templates.unshift(res.data);
  return res.data;
}
