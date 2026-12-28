import { Link, useNavigate } from "@tanstack/react-router";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { pickRunsApi } from "../../api/pickRuns";
import { formatDayMonth } from "../../lib/format";
import { ErrorBanner } from "../common/ErrorBanner";

/** The phone home screen's picking section: carry on a list, or make one from the ready orders. */
export function PhonePicking() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { data: runs } = useQuery({ queryKey: ["pick-runs"], queryFn: pickRunsApi.open, refetchInterval: 5000 });
  const { data: readiness } = useQuery({
    queryKey: ["pick-runs", "ready"],
    queryFn: pickRunsApi.readiness,
    refetchInterval: 15000,
  });
  const create = useMutation({
    mutationFn: () => pickRunsApi.create(null),
    onSuccess: (run) => {
      void queryClient.invalidateQueries({ queryKey: ["pick-runs"] });
      void navigate({ to: "/pick-lists/$runId", params: { runId: String(run.id) } });
    },
  });
  const ready = readiness?.ready.length ?? 0;

  return (
    <div className="flex flex-col gap-3">
      <ErrorBanner error={create.error} />
      {runs?.map((run) => (
        <Link
          key={run.id}
          to="/pick-lists/$runId"
          params={{ runId: String(run.id) }}
          className="block rounded-xl border border-slate-200 bg-white p-4 shadow-sm"
        >
          <span className="flex items-baseline justify-between gap-3">
            <span className="font-semibold">
              Pick list #{run.id} · {run.order_count} order{run.order_count === 1 ? "" : "s"}
            </span>
            <span className="text-sm tabular-nums text-slate-500">
              {run.picked} of {run.picked + run.to_pick}
            </span>
          </span>
          <span className="mt-1 block text-sm text-slate-500">Started {formatDayMonth(run.created_at)}</span>
          <span className="mt-2 block text-sm font-semibold text-blue-700">Carry on picking ›</span>
        </Link>
      ))}
      {ready > 0 ? (
        <button
          type="button"
          disabled={create.isPending}
          onClick={() => create.mutate()}
          className="min-h-12 rounded-xl bg-slate-900 px-4 text-[15px] font-semibold text-white"
        >
          Pick ready orders ({ready})
        </button>
      ) : (
        <p className="text-sm text-slate-500">No more orders are ready to pick.</p>
      )}
    </div>
  );
}
