import type {
  HazardDraft,
  HazardRegistration,
} from "@plugins/edu/miniprogram/src/api/eduPatrol";

export function hazardFields(value?: HazardDraft | null) {
  return { risk_level_code: value?.risk_level_code || "unassessed" };
}

export function hazardRegistration(
  value?: HazardDraft | null,
): HazardRegistration {
  return {
    ...hazardFields(value),
    description: value?.description?.trim() || undefined,
  };
}
