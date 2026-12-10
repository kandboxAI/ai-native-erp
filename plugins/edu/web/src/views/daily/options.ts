export type DailyOption = {
  label: string;
  value: string;
  [key: string]: any;
};

export type DailyOptions = Record<string, DailyOption[]>;

export const dailyOptionFallback: DailyOptions = {};

export function mergeDailyOptions(
  remote?: Record<string, any[]>
): DailyOptions {
  const result: DailyOptions = {};
  const source = remote || {};
  const keys = new Set([
    ...Object.keys(dailyOptionFallback),
    ...Object.keys(source)
  ]);
  keys.forEach(key => {
    const items = source[key];
    const validRemoteItems = Array.isArray(items)
      ? items.filter(item => item && item.label != null && item.value != null)
      : [];
    if (key === "affairOwner") {
      const merged = [...validRemoteItems, ...(dailyOptionFallback[key] || [])];
      result[key] = [
        ...new Map(merged.map(item => [item.value, item])).values()
      ];
      return;
    }
    const hasRemoteItems = Object.prototype.hasOwnProperty.call(source, key);
    result[key] = hasRemoteItems
      ? validRemoteItems.map(item => ({ ...item }))
      : dailyOptionFallback[key] || [];
  });
  return result;
}
