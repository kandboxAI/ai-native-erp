/** 教育客户端公开发布清单支持的安装包平台。 */
export type DownloadTarget = "mac_arm64" | "mac_x64" | "win_x64";

export type AssistantRelease = {
  version: string;
  released_at: string;
  notes: string[];
  downloads: Partial<Record<DownloadTarget, string>>;
};

function safeDownloadUrl(value: unknown): string | undefined {
  if (typeof value !== "string") return;
  const url = value.trim();
  if (!url) return;
  if (url.startsWith("/") && !url.startsWith("//")) return url;
  try {
    if (new URL(url).protocol === "https:") return url;
  } catch {
    return;
  }
}

export function parseAssistantReleases(value: unknown): AssistantRelease[] {
  const rows = (value as { releases?: unknown })?.releases;
  if (!Array.isArray(rows)) return [];
  return rows.flatMap(row => {
    if (!row || typeof row !== "object") return [];
    const item = row as Record<string, unknown>;
    if (typeof item.version !== "string" || !item.version.trim()) return [];
    const downloads =
      item.downloads && typeof item.downloads === "object"
        ? (item.downloads as Record<string, unknown>)
        : {};
    const targets: DownloadTarget[] = ["mac_arm64", "mac_x64", "win_x64"];
    return [
      {
        version: item.version.trim(),
        released_at:
          typeof item.released_at === "string" ? item.released_at : "",
        notes: Array.isArray(item.notes)
          ? item.notes.filter(
              (note): note is string => typeof note === "string"
            )
          : [],
        downloads: Object.fromEntries(
          targets.flatMap(target => {
            const url = safeDownloadUrl(downloads[target]);
            return url ? [[target, url]] : [];
          })
        ) as Partial<Record<DownloadTarget, string>>
      }
    ];
  });
}
