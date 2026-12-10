export type AttendanceEntryIntent = "exceptions" | "statistics";

const STORAGE_KEY = "edu-attendance-entry-intent";
const MAX_AGE = 10_000;

interface StoredIntent {
  value: AttendanceEntryIntent;
  createdAt: number;
}

export function setAttendanceEntryIntent(value: AttendanceEntryIntent) {
  const intent: StoredIntent = { value, createdAt: Date.now() };
  uni.setStorageSync(STORAGE_KEY, intent);
}

export function consumeAttendanceEntryIntent(): AttendanceEntryIntent | null {
  try {
    const intent = uni.getStorageSync(STORAGE_KEY) as StoredIntent | "";
    uni.removeStorageSync(STORAGE_KEY);
    if (!intent || typeof intent !== "object") return null;
    if (Date.now() - intent.createdAt > MAX_AGE) return null;
    return intent.value;
  } catch {
    return null;
  }
}
