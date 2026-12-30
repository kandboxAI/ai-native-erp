import { http } from "@/utils/http";

export interface Batch {
  id: string;
  delivery_no: string;
  quantity: number;
  accepted: number | null;
  received_at: string;
  disposition: string | null;
  note?: string;
  stock_no?: string;
}
export interface Line {
  id: string;
  order_id: string;
  order_no: string;
  supplier: string;
  expected_on: string;
  created_at: string;
  note: string;
  item: string;
  specification: string;
  quantity: number;
  unit_price: number;
  amount: number;
  accepted: number;
  pending: number;
  remaining: number;
  closed: boolean;
  receipts: Batch[];
}
export interface Demand {
  id: string;
  org_id: string;
  number: string;
  product: string;
  drawing: string;
  material: string | null;
  material_source?: string | null;
  cutting_operation_id?: string;
  material_count?: number;
  completed_count?: number;
  specification: string | null;
  quantity: number;
  unit: string;
  inspect: boolean;
  status: string;
  due_at?: string;
  paused: boolean;
  lines: Line[];
}
export interface Options {
  suppliers: { id: string; supplier_name: string; supplier_no: string }[];
  items: {
    id: string;
    item_no: string;
    item_name: string;
    specification: string | null;
    unit_code: string;
  }[];
  warehouses: { id: string; org_id: string; label: string }[];
}
export interface Drawing {
  id: string;
  file_name: string;
  file_size?: number;
  url: string;
}
interface Result<T> {
  code: number;
  message: string;
  data: T;
}
export const getDemands = () =>
  http.request<Result<Demand[]>>("get", "/api/pur/demands");
export const getOptions = (keyword = "") =>
  http.request<Result<Options>>("get", "/api/pur/options", {
    params: { keyword },
  });
export const getDemandItems = (id: string, keyword?: string) =>
  http.request<Result<{ items: Options["items"]; matched_id: string | null }>>(
    "get",
    "/api/pur/demands/" + id + "/items",
    { params: { keyword } },
  );
export const getDrawings = (id: string) =>
  http.request<Result<Drawing[]>>(
    "get",
    "/api/pur/demands/" + id + "/drawings",
  );
export const perform = (path: string, data?: unknown) =>
  http.request<Result<string | null>>("post", "/api/pur/" + path, { data });

export interface StatementOptions {
  orgs: { id: string; org_name: string }[];
  suppliers: Options["suppliers"];
  today: string;
  org_id: string;
}
export interface Cycle {
  cutoff_day: number;
  notice_days: number;
  start_on: string;
  end_on: string;
}
export interface Charge {
  selection: string;
  charge_key: "material" | "processing" | "purchase";
  delivery_on: string;
  delivery_no_snapshot: string | null;
  order_no_snapshot: string;
  work_order_no_snapshot: string;
  drawing_snapshot: string;
  description_snapshot: string;
  quantity: string;
  unit_snapshot: string;
  unit_price: string;
  amount: string;
}
export interface Statement {
  id: string;
  statement_no: string;
  supplier: string;
  buyer: string;
  maker: string;
  statement_on: string;
  start_on: string;
  end_on: string;
  total: string;
  status: string;
}
export interface Party {
  name: string;
  tax_no: string;
  address: string;
  contact: string;
  phone: string;
  bank: string;
  account_name: string;
  account_no: string;
}
export type Parties = {
  seller: Party;
  seller_profile_id?: string | null;
  buyer_profile_id: string;
};
export interface BuyerProfile {
  id: string;
  party: Party;
  is_default: boolean;
  is_active: boolean;
}
export interface SellerProfile extends BuyerProfile {
  supplier_id: string;
}
export const listSellers = (org_id: string) =>
  read<SellerProfile[]>("sellers", { org_id });
export const sellerMaster = (org_id: string, supplier_id: string) =>
  read<Party>("sellers/master", { org_id, supplier_id });
export const saveProfiles = (
  org_id: string,
  seller: SellerProfile,
  buyer?: BuyerProfile,
) =>
  write<{ seller: SellerProfile; buyer?: BuyerProfile }>(
    "statements/profiles",
    {
      org_id,
      seller: {
        id: seller.id || undefined,
        supplier_id: seller.supplier_id,
        party: seller.party,
        is_active: seller.is_active,
      },
      buyer: buyer
        ? { ...buyer, org_id, id: buyer.id || undefined }
        : undefined,
    },
  );
export const listBuyers = (org_id: string) =>
  read<BuyerProfile[]>("buyers", { org_id });
export const saveBuyer = (
  data: Omit<BuyerProfile, "id"> & { id?: string; org_id: string },
) => write<BuyerProfile>("buyers", data);
export type Bill = Statement & {
  lines: Charge[];
  seller_profile?: Party;
  buyer_profile?: Party;
  legacy?: boolean;
};
export const statementProfiles = (params: object) =>
  read<{
    seller: Party;
    seller_profile_id: string | null;
    master: Party;
    buyers: BuyerProfile[];
  }>("statements/profiles", params);
export interface Progress {
  id: string;
  supplier: string;
  order_no: string;
  work_order_no: string;
  operation: string;
  product: string;
  drawing: string;
  quantity: string;
  good: string;
  unit: string;
  expected_on: string;
  sent_at?: string;
  returned_at?: string;
  stage: string;
  paused: boolean;
  days: number;
  elapsed?: number;
  alert: "late" | "soon" | "normal" | "returned";
}
const read = <T>(path: string, params?: object) =>
  http
    .request<Result<T>>("get", "/api/pur/" + path, { params })
    .then((r) => r.data);
const write = <T>(path: string, data?: object) =>
  http
    .request<Result<T>>("post", "/api/pur/" + path, { data })
    .then((r) => r.data);
export const statementOptions = () =>
  read<StatementOptions>("statements/options");
export const getCycle = (params: object) =>
  read<Cycle>("statements/policy", params);
export const saveCycle = (data: object) =>
  write<Cycle>("statements/policy", data);
export const statements = (params: object) =>
  read<{ items: Charge[]; records: Statement[] }>("statements", params);
export const createBill = (data: object) => write<Bill>("statements", data);
export const getBill = (id: string) => read<Bill>("statements/" + id);
export const updateBill = (id: string, action: "confirm" | "void") =>
  write<Bill>("statements/" + id + "/" + action);
export const getProgress = (params: object) =>
  read<Progress[]>("tracking", params);
