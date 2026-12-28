import { Link, useNavigate } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { pickRunsApi } from "../../api/pickRuns";

/** Picking on the Orders page: what can be chosen, and making a list from the choice. */
export function useOrderPicking(enabled: boolean) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  // Under "orders" so anything that changes an order refreshes what can be picked.
  const { data: readiness } = useQuery({
    queryKey: ["orders", "pick-readiness"],
    queryFn: pickRunsApi.readiness,
    enabled,
  });
  const { data: runs } = useQuery({ queryKey: ["pick-runs"], queryFn: pickRunsApi.open, enabled });
  const create = useMutation({
    mutationFn: (ids: number[] | null) => pickRunsApi.create(ids),
    onSuccess: (run) => {
      void queryClient.invalidateQueries({ queryKey: ["pick-runs"] });
      void queryClient.invalidateQueries({ queryKey: ["orders", "pick-readiness"] });
      void navigate({ to: "/pick-lists/$runId", params: { runId: String(run.id) } });
    },
  });
  return { readiness, runs: runs ?? [], create };
}

export function OpenPickLists({ runs }: { runs: ReturnType<typeof useOrderPicking>["runs"] }) {
  if (runs.length === 0) return null;
  return (
    <ul className="flex flex-wrap gap-2" aria-label="Open pick lists">
      {runs.map((run) => (
        <li key={run.id}>
          <Link
            to="/pick-lists/$runId"
            params={{ runId: String(run.id) }}
            className="block rounded border border-blue-300 bg-blue-50 px-2.5 py-1.5 text-sm text-blue-900"
          >
            Pick list #{run.id} · {run.picked} of {run.picked + run.to_pick} picked
          </Link>
        </li>
      ))}
    </ul>
  );
}
