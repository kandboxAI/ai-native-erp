import { inject, onScopeDispose, ref, type InjectionKey } from "vue";
export type MiniViewer = {
  mode: "admin" | "self";
  employee_id: string | null;
  employee_name: string;
  org_id: string | null;
  org_name: string;
};
export function createBusinessContext() {
  return {
    organizations: ref<Array<{ id: string; org_name: string }>>([]),
    operationOrg: ref(""),
    viewer: ref<MiniViewer>({
      mode: "admin",
      employee_id: null,
      employee_name: "",
      org_id: null,
      org_name: "",
    }),
  };
}
export type BusinessContextState = ReturnType<typeof createBusinessContext>;
export const businessContextKey: InjectionKey<BusinessContextState> =
  Symbol("mini-page");
export const useBusinessContext = () => inject(businessContextKey, undefined);
export function useOrganizationLifetime() {
  let active = true;
  onScopeDispose(() => {
    active = false;
  });
  return () => active;
}
