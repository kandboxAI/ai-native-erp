import { http } from "@/utils/http";

export interface KnowledgeSource {
  document_id: string;
  source_hash_snapshot: string;
  chunk_no: string;
}
export interface KnowledgeContent {
  document_name: string;
  page: number;
  page_size: number;
  total_chunks: number;
  chunks: {
    chunk_no: string | null;
    chunk_index: number | null;
    content: string;
    truncated: boolean;
  }[];
}

/** 只解析桌面端同款的 ERP 文档、版本快照和分块地址。 */
export function parseKnowledgeCitation(
  address: string
): KnowledgeSource | null {
  const match =
    /^dsh-resource:\/\/knowledge\/([0-9a-f-]{36})\/([0-9a-f]{64})\/([a-zA-Z0-9_-]{1,128})$/.exec(
      address
    );
  return match
    ? {
        document_id: match[1],
        source_hash_snapshot: match[2],
        chunk_no: match[3]
      }
    : null;
}

export async function readKnowledgeCitation(
  source: KnowledgeSource,
  page?: number
) {
  const { chunk_no, ...document } = source;
  const reply = await http.request<{
    code: number;
    message: string;
    data: KnowledgeContent;
  }>("post", "/api/knowledge/read", {
    data: {
      ...document,
      ...(page === undefined ? { chunk_no } : { page, page_size: 10 })
    },
    timeout: 30000
  });
  if (reply.code !== 0) throw new Error(reply.message || "来源读取失败");
  return reply.data;
}

/** 在旧 Widget 的 Markdown 上接管知识引用，避免浏览器打开桌面协议。 */
export function handleKnowledgeCitationClick(
  event: MouseEvent,
  open: (address: string) => void
) {
  const link =
    event.target instanceof Element
      ? event.target.closest(".agent-runtime-widget-host .assistant-markdown a")
      : null;
  const address = link?.getAttribute("href") || "";
  if (!address.startsWith("dsh-resource://knowledge/")) return;
  event.preventDefault();
  event.stopPropagation();
  if (parseKnowledgeCitation(address)) open(address);
}
