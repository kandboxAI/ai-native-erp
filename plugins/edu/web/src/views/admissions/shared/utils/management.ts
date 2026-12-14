const pad = (value: number) => String(value).padStart(2, "0");

export function today(value = new Date()) {
  return `${value.getFullYear()}-${pad(value.getMonth() + 1)}-${pad(value.getDate())}`;
}

export function now(value = new Date()) {
  return `${today(value)} ${pad(value.getHours())}:${pad(value.getMinutes())}`;
}

export function addDays(days: number, value = new Date()) {
  const result = new Date(value);
  result.setDate(result.getDate() + days);
  return today(result);
}
