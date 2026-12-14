export type AdmissionsWorkLog = {
  id: string;
  teacher_name: string;
  punched_at: string;
  location: string;
  description: string;
  photos: string[];
};

const STORAGE_KEY = "edu_admissions_work_logs_v1";

const seedLogs: AdmissionsWorkLog[] = [
  {
    id: "AWL-20250912-001",
    teacher_name: "招生教师演示",
    punched_at: "2025-09-12 09:20",
    location: "示例中学门口",
    description: "到校宣讲计算机应用专业，发放简章 80 份，登记意向 6 人。",
    photos: []
  },
  {
    id: "AWL-20250918-002",
    teacher_name: "招生教师演示",
    punched_at: "2025-09-18 15:40",
    location: "学生家访 · 演示人员42",
    description: "与家长确认缴费节点，约定下周到校办理。",
    photos: []
  },
  {
    id: "AWL-20250920-003",
    teacher_name: "演示人员47",
    punched_at: "2025-09-20 10:05",
    location: "县职业中专校园招聘点",
    description: "护理专业咨询接待，收集 4 份意向表。",
    photos: []
  },
  {
    id: "AWL-20250922-004",
    teacher_name: "演示人员49",
    punched_at: "2025-09-22 19:10",
    location: "乡镇赶集点",
    description: "兼职招生晚场摆点，拍摄现场与咨询记录。",
    photos: []
  }
];

function readAll() {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return structuredClone(seedLogs);
    const parsed = JSON.parse(raw) as AdmissionsWorkLog[];
    return Array.isArray(parsed) ? parsed : structuredClone(seedLogs);
  } catch {
    return structuredClone(seedLogs);
  }
}

function writeAll(rows: AdmissionsWorkLog[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(rows));
}

export function loadWorkLogs(teacherName?: string) {
  const rows = readAll().sort((a, b) =>
    String(b.punched_at).localeCompare(String(a.punched_at))
  );
  if (!teacherName) return rows;
  return rows.filter(item => item.teacher_name === teacherName);
}

export function saveWorkLog(
  input: Omit<AdmissionsWorkLog, "id"> & { id?: string }
) {
  const rows = readAll();
  const next: AdmissionsWorkLog = {
    id: input.id || `AWL-${Date.now()}`,
    teacher_name: input.teacher_name,
    punched_at: input.punched_at,
    location: input.location,
    description: input.description,
    photos: input.photos || []
  };
  writeAll([next, ...rows.filter(item => item.id !== next.id)]);
  return next;
}
