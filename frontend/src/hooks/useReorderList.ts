import { useQuery } from "@tanstack/react-query";
import { appSettingsApi } from "../api/appSettings";
import { materialsApi } from "../api/materials";
import type { Material } from "../api/types";
import { reorderGroup, type ReorderGroup } from "../lib/reorder";

export interface ReorderItem {
  material: Material;
  group: ReorderGroup | null;
}

/** Active materials, each with its "to reorder" group. */
export function useReorderList() {
  const materials = useQuery({ queryKey: ["materials"], queryFn: materialsApi.list, refetchInterval: 30000 });
  const settings = useQuery({
    queryKey: ["settings", "forecast-settings"],
    queryFn: appSettingsApi.getForecastSettings,
  });
  const error = materials.error ?? settings.error;
  const items: ReorderItem[] | undefined =
    materials.data && settings.data
      ? materials.data
          .filter((m) => m.is_active)
          .map((m) => ({ material: m, group: reorderGroup(m, Number(settings.data.forecast_warning_weeks) || 0) }))
      : undefined;
  return { items, error, toReorder: items?.filter((i) => i.group).length };
}
