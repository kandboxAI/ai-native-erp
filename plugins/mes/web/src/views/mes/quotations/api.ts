import { http } from "@/utils/http";
import { getToken } from "@/utils/auth";
export type QuoteFile = {
  attachment_id: string;
  kind: "pdf" | "model" | "other";
  role_key?: "drawing" | "model" | "extra";
  name: string;
  size: number;
};
export function canPreviewDrawing(file: QuoteFile) {
  return file.kind === "pdf" || /\.(png|jpe?g)$/i.test(file.name);
}

export function primaryRole(file: QuoteFile): NonNullable<QuoteFile["role_key"]> {
  if (file.kind === "other" || /\.(ai|psd)$/i.test(file.name)) return "extra";
  return file.kind === "pdf" || /\.(png|jpe?g|dxf|dwg)$/i.test(file.name) ? "drawing" : "model";
}

export function assignRoles(files: QuoteFile[]) {
  const result = files.map(file => ({ ...file }));
  for (const role of ["drawing", "model"] as const) {
    const group = result.filter(f => primaryRole(f) === role);
    const main = group.find(f => f.role_key === role) || group.find(f => f.kind === "pdf") || group[0];
    for (const file of group) file.role_key = file === main ? role : "extra";
  }
  for (const file of result) file.role_key ||= "extra";
  return result;
}
export type QuickData = {
  drawing_bounds?: (number | null)[];
  model_material?: string;
  material?: string;
  treatment?: string;
  heat_treatment?: string;
  hardness?: string;
  bounds?: (number | null)[];
  diameter_mm?: number;
  stock_mm?: number[];
  weight_kg?: number;
  volume_mm3?: number;
  area_mm2?: number;
  density?: number;
  has_geometry?: boolean;
  warnings?: string[];
};
export type CncRecord = {
  is_quick?: boolean;
  quick_data?: QuickData | null;
  id: string;
  part_id: string;
  is_stale: boolean;
  created_at: string;
  status_code: string;
  stage: string;
};
export type Recognition = Pick<CncRecord, "id" | "stage" | "status_code" | "created_at" | "quick_data"> & {
  has_retained_data?: boolean;
  reviewed_at?: string | null;
};
export function canSupplement(line: QuoteLine) {
  return !!line.id && !!line.recognition && ["completed", "failed", "cancelled"].includes(line.recognition.status_code)
    && line.files.some(file => file.role_key === "drawing" || (!file.role_key && file.kind === "pdf"));
}
export type CncProgress = {
  lines: { id: string; cnc_records?: CncRecord[]; recognition?: Recognition }[];
};
export type ExchangeRateReference = {
  base: string;
  quote: string;
  rate: string;
  rate_date: string;
  provider: string;
  fetched_at: string;
  reference: string;
};
export type LeadEstimate = {
  quantity: string;
  fixed: string[];
  fixed_days: number;
  suggested_days?: number;
  hours: number | null;
  machining_days: number | null;
  missing: string[];
  days: number | null;
};
export type ManualField = {
  hourly_rate?: number | null;
  id: ProcessCostKey | "tooling";
  name: string;
  color: string;
  pricing: "unit" | "spread" | "reference";
  category: "process" | "separate";
  default_visible: boolean;
  is_active: boolean;
};
export type ProcessCostKey =
  | `fee_${string}`
  | "milling" | "gantry" | "lathe" | "round_grind" | "honing" | "engraving" | "third_inspection"
  | "material" | "casting" | "finishing" | "surface" | "heat" | "cnc3" | "cnc4" | "cnc5"
  | "horizontal" | "turning" | "mill_turn" | "flat_grind" | "water_grind"
  | "jig_grind" | "wire" | "bench" | "edm" | "deep_drill" | "fixture" | "inspection" | "other";
export type ProcessCostRow = {
  tooling_amount?: number;
  quantity: number;
  costs: Partial<Record<ProcessCostKey, number>>;
};
export type AdditionalMaterial = {
  name: string;
  unit_name: string;
  usage?: number;
  unit_price?: number;
  tier_prices: { quantity: number; unit_price?: number }[];
};
export type CostComponent = {
  name: string;
  drawing_no: string;
  material: string;
  usage?: number;
  weight_kg?: number;
  note: string;
  parameters: Partial<ManualCost>;
  rows: ProcessCostRow[];
};
export type ProcessCost = { components?: CostComponent[]; additional_materials?: AdditionalMaterial[]; fields_snapshot?: ManualField[]; mode: "process" | "casting"; parameters?: Partial<ManualCost>; tooling_amount?: number; rows: ProcessCostRow[] };
export type ManualCost = {
  surface_area_mm2?: number;
  surface_rate_per_m2?: number;
  cny_price_per_kg?: number;
  shape: "block" | "round";
  length_mm: number;
  width_mm?: number;
  height_mm?: number;
  diameter_mm?: number;
  density: number;
  price_per_kg: number;
  minutes: number;
  hourly_rate: number;
};
export type QuoteLine = {
  lead_estimates?: LeadEstimate[];
  manual_cost?: ManualCost | ProcessCost | null;
  tooling_in_unit_price?: boolean;
  additional_item?: QuotationAdditionalItem;
  additional_items?: QuotationAdditionalItem[];
  requested_items?: QuotationAdditionalItem[];
  historical_route_line_id?: string;
  historical_route?: {
    quotation_line_id: string;
    quote_no: string;
    revision: number;
    quoted_material: string;
    operation_names: string[];
  };
  historical_reference?: {
    quotation_line_id: string;
    quote_no: string;
    revision: number;
    quoted_at: string;
    currency: string;
    drawing_revision: string;
    quoted_material: string;
    quantity: string;
    unit_price: string;
    weight_kg: string | null;
    unit_name: string;
    is_compatible: boolean;
  };
  id?: string;
  drawing_no: string;
  drawing_revision: string;
  description: string;
  quantity: number;
  unit_name: string;
  customer_material: string;
  customer_dimensions?: string;
  heat_treatment: string;
  surface_treatment: string;
  note: string;
  quoted_material: string;
  weight_kg: number | null;
  unit_price: number | null;
  engineering_unit_price?: number | null;
  first_review_rate?: number | null;
  final_review_rate?: number | null;
  lead_days: number | null;
  engineering_note: string;
  adopted_cnc_quote_id?: string;
  status_code?: string;
  files: QuoteFile[];
  cnc_records?: CncRecord[];
  recognition?: Recognition;
  quantity_tiers?: {
    id?: string;
    quantity: number;
    unit_price: number | null;
    engineering_unit_price?: number | null;
    calculation_note?: string;
  }[];
};
export type QuotationAdditionalItem = {
  is_requested?: boolean;
  is_fixed_price?: boolean;
  engineering_amount?: number | null;
  line_id?: string;
  item_code: string;
  item_name_snapshot?: string;
  amount: number | null;
};
export type QuotationAdjustments = {
  additional_items: QuotationAdditionalItem[];
  discount: {
    quantity: number | null;
    unit_price: number | null;
    amount?: string;
  } | null;
};
export type AdditionalItemOption = {
  import_aliases?: string[];
  item_code: string;
  item_name: string;
};
export type QuoteLineProgress = {
  pending: number;
  review: number;
  sales_adjustment: number;
  final_review: number;
  quoted: number;
  returned: number;
  total: number;
};
export type Quote = {
  review_message?: string;
  manual_exchange_rate?: number | string | null;
  can_export?: boolean;
  can_manage?: boolean;
  can_price?: boolean;
  can_approve?: boolean;
  can_final_approve?: boolean;
  line_progress?: QuoteLineProgress;
  can_submit_final_review?: boolean;
  created_at?: string;
  updated_at?: string;
  id?: string;
  customer_order_count?: number;
  org_id?: string;
  quote_no: string;
  revision: number;
  version_no: number;
  title: string;
  customer_id: string;
  customer_name_snapshot?: string;
  currency: string;
  deadline: string | null;
  status_code: string;
  note: string;
  return_reason?: string;
  lines: QuoteLine[];
  adjustments?: QuotationAdjustments;
  additional_item_options?: AdditionalItemOption[];
  events?: {
    id: string;
    action_key: string;
    note: string;
    created_at: string;
  }[];
};
export async function request<T>(path: string, method = "get", data?: unknown) {
  const identity = getToken()?.userId;
  const result = await http
    .request<{ code: number; message: string; data: T }>(
      method as "get" | "post" | "put" | "delete",
      `/api/mes/quotations${path}`,
      {
        data,
        ...(data instanceof FormData
          ? { headers: { "Content-Type": undefined } }
          : {}),
        timeout: 120000,
      },
    )
    .catch(async (cause) => {
      throw await responseError(cause);
    });
  if (getToken()?.userId !== identity)
    throw Error("登录身份已变化，请重新加载询价");
  if (result.code !== 0)
    throw new QuotationError(result.message || "询价操作失败", result.code);
  return result.data;
}
export class QuotationError extends Error {
  constructor(
    message: string,
    public status?: number,
  ) {
    super(message);
  }
}
async function responseError(cause: {
  response?: { status?: number; data?: { message?: string } | Blob };
  message?: string;
}) {
  let data = cause?.response?.data;
  if (data instanceof Blob) {
    try {
      data = JSON.parse(await data.text());
    } catch {
      data = undefined;
    }
  }
  return new QuotationError(
    (data as { message?: string })?.message ||
      cause?.message ||
      "请求失败，请重试",
    cause?.response?.status,
  );
}
export function normalize(quote: Quote): Quote {
  const adjustments = quote.adjustments;
  const items = (adjustments?.additional_items || []).map((item) => ({
    ...item,
    amount: item.amount == null ? null : Number(item.amount),
  }));
  const itemsByLine = new Map(items.filter((item) => item.line_id).map((item) => [item.line_id, item]));
  return {
    ...quote,
    ...(adjustments && {
      adjustments: {
        additional_items: items,
        discount: adjustments.discount && {
          ...adjustments.discount,
          quantity: Number(adjustments.discount.quantity),
          unit_price: Number(adjustments.discount.unit_price),
        },
      },
    }),
    lines: quote.lines.map((line) => ({
      ...line,
      files: assignRoles(line.files || []),
      additional_items: [
        ...(line.requested_items || []).map(item => ({
          ...item,
          amount: item.amount == null ? null : Number(item.amount),
          engineering_amount: item.engineering_amount == null ? null : Number(item.engineering_amount),
        })),
        ...items.filter(i => i.line_id && i.line_id === line.id &&
          !line.requested_items?.some(r => r.item_code === i.item_code)),
      ],
      ...(adjustments && {
        additional_item: { item_code: "", amount: null, ...itemsByLine.get(line.id) },
      }),
      quantity: Number(line.quantity),
      weight_kg: line.weight_kg == null ? null : Number(line.weight_kg),
      unit_price: line.unit_price == null ? null : Number(line.unit_price),
      engineering_unit_price:
        line.engineering_unit_price == null
          ? line.unit_price == null
            ? null
            : Number(line.unit_price)
          : Number(line.engineering_unit_price),
      first_review_rate:
        line.first_review_rate == null ? null : Number(line.first_review_rate),
      final_review_rate:
        line.final_review_rate == null ? null : Number(line.final_review_rate),
      quantity_tiers: (line.quantity_tiers || []).map((tier) => ({
        ...tier,
        quantity: Number(tier.quantity),
        unit_price: tier.unit_price == null ? null : Number(tier.unit_price),
        engineering_unit_price:
          tier.engineering_unit_price == null
            ? tier.unit_price == null
              ? null
              : Number(tier.unit_price)
            : Number(tier.engineering_unit_price),
      })),
    })),
  };
}
export function requirements(quote: Quote) {
  return {
    org_id: quote.org_id,
    version_no: quote.version_no,
    title: quote.title,
    customer_id: quote.customer_id,
    currency: quote.currency,
    deadline: quote.deadline || null,
    note: quote.note,
    lines: quote.lines.map((line) => ({
      ...(line.id ? { id: line.id } : {}),
      drawing_no: line.drawing_no,
      drawing_revision: line.drawing_revision,
      description: line.description,
      quantity: line.quantity,
      unit_name: line.unit_name,
      customer_material: line.customer_material,
      customer_dimensions: line.customer_dimensions ?? "",
      heat_treatment: line.heat_treatment ?? "",
      surface_treatment: line.surface_treatment,
      note: line.note,
      requested_item_codes: line.additional_items?.filter(i => i.is_requested).map(i => i.item_code),
      quantity_tiers: (line.quantity_tiers || []).map((tier) => tier.quantity),
      files: line.files.map((file) => ({
        attachment_id: file.attachment_id,
        kind: file.kind,
        role_key: file.role_key,
      })),
    })),
  };
}
export function engineering(quote: Quote) {
  return {
    version_no: quote.version_no,
    lines: quote.lines.map((line) => ({
      id: line.id,
      fees: line.additional_items?.filter(i => i.is_requested).map(i => ({
        item_code: i.item_code, amount: i.engineering_amount ?? null,
      })),
      ...(line.historical_route_line_id ? { historical_route_line_id: line.historical_route_line_id } : {}),
      quoted_material: line.quoted_material,
      manual_cost: line.manual_cost ?? null,
      weight_kg: line.weight_kg,
      unit_price: line.unit_price,
      engineering_note: line.engineering_note || "",
      quantity_tiers: (line.quantity_tiers || []).map((tier) => ({
        id: tier.id,
        unit_price: tier.unit_price,
        calculation_note: tier.calculation_note || "",
      })),
    })),
  };
}
export const DEFAULT_DRAWING_REVISION = "A";
export const newLine = (): QuoteLine => ({
  drawing_no: "",
  drawing_revision: DEFAULT_DRAWING_REVISION,
  description: "",
  quantity: 1,
  unit_name: "件",
  customer_material: "",
  customer_dimensions: "",
  heat_treatment: "",
  surface_treatment: "",
  note: "",
  quoted_material: "",
  weight_kg: null,
  unit_price: null,
  lead_days: null,
  engineering_note: "",
  files: [],
});

export type QuotationExportContact = {
  contact_name: string;
  contact_phone: string;
};

export async function download(path: string, name: string, contact?: QuotationExportContact) {
  const identity = getToken()?.userId;
  const blob = await http
    .request<Blob>(contact ? "post" : "get", path, {
      data: contact,
      responseType: "blob",
      timeout: 120000,
    })
    .catch(async (cause) => {
      throw await responseError(cause);
    });
  if (getToken()?.userId !== identity)
    throw Error("登录身份已变化，已取消下载");
  if (blob.type.includes("json")) {
    const result = JSON.parse(await blob.text());
    throw Error(result.message || "下载失败");
  }
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
