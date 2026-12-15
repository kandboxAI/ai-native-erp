/** AI 确认链接使用站点根路径上的 request_id / software_claim_id。 */

const CONFIRM_PATH = "/mini/confirm";
const UUID =
  /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

type QueryValue = unknown;

function one(value: QueryValue): string {
  const picked = Array.isArray(value) ? value[0] : value;
  return typeof picked === "string" ? picked : "";
}

export function confirmationTarget(
  query: Record<string, QueryValue>,
  search = ""
): { path: string; query: Record<string, string> } | null {
  const merged = { ...query };
  if (search) {
    const params = new URLSearchParams(
      search.startsWith("?") ? search.slice(1) : search
    );
    if (!one(merged.request_id) && params.get("request_id"))
      merged.request_id = params.get("request_id");
    if (!one(merged.software_claim_id) && params.get("software_claim_id"))
      merged.software_claim_id = params.get("software_claim_id");
  }
  const next: Record<string, string> = {};
  const requestId = one(merged.request_id);
  const claimId = one(merged.software_claim_id);
  if (UUID.test(requestId)) next.request_id = requestId;
  if (UUID.test(claimId)) next.software_claim_id = claimId;
  if (!Object.keys(next).length) return null;
  return { path: CONFIRM_PATH, query: next };
}

export function formatConfirmation(target: {
  path: string;
  query: Record<string, string>;
}): string {
  return `${target.path}?${new URLSearchParams(target.query).toString()}`;
}

/** 只接受确认页本身，避免登录回跳被带到其他地址。 */
export function confirmationRedirect(value: QueryValue): string | null {
  const text = one(value);
  if (!text.startsWith(CONFIRM_PATH)) return null;
  let url: URL;
  try {
    url = new URL(text, "https://confirm.local");
  } catch {
    return null;
  }
  if (url.pathname !== CONFIRM_PATH) return null;
  const target = confirmationTarget(Object.fromEntries(url.searchParams.entries()));
  return target ? formatConfirmation(target) : null;
}
