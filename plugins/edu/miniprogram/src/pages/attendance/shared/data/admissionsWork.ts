export type AdmissionsWorkLog = {
  id: string;
  teacher_name: string;
  punched_at: string;
  location: string;
  description: string;
  photos: string[];
};

const STORAGE_KEY = "edu-admissions-work-v1";

function nowText() {
  const date = new Date();
  const pad = (value: number) => String(value).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function readAll(): AdmissionsWorkLog[] {
  try {
    const raw = uni.getStorageSync(STORAGE_KEY);
    return Array.isArray(raw) ? raw : [];
  } catch {
    return [];
  }
}

function writeAll(rows: AdmissionsWorkLog[]) {
  uni.setStorageSync(STORAGE_KEY, rows.slice(0, 80));
}

export function loadMyWorkLogs(teacherName: string) {
  return readAll()
    .filter(item => item.teacher_name === teacherName)
    .sort((a, b) => String(b.punched_at).localeCompare(String(a.punched_at)));
}

export function saveWorkLog(input: {
  teacher_name: string;
  location: string;
  description: string;
  photos: string[];
}) {
  const row: AdmissionsWorkLog = {
    id: `AWL-${Date.now()}`,
    teacher_name: input.teacher_name,
    punched_at: nowText(),
    location: input.location,
    description: input.description,
    photos: input.photos
  };
  writeAll([row, ...readAll()]);
  return row;
}
