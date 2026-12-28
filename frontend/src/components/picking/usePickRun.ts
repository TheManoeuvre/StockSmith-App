import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { pickRunsApi, type PickLine, type PickRun } from "../../api/pickRuns";
import { invalidateLocations } from "../locations/useLocations";

/** One pick list and everything that can be done to it, shared by the computer and phone screens. */
export function usePickRun(id: number) {
  const queryClient = useQueryClient();
  const key = ["pick-run", id];
  const query = useQuery({
    queryKey: key,
    queryFn: () => pickRunsApi.get(id),
    // Ticks made on the other device show up without a reload.
    refetchInterval: 4000,
  });
  // The line whose box was just tapped, so it changes at once rather than after the server answers.
  const [pending, setPending] = useState<number | null>(null);
  const action = useMutation({
    mutationFn: (run: () => Promise<PickRun>) => run(),
    onSuccess: (run) => {
      queryClient.setQueryData(key, run);
      invalidateLocations(queryClient);
      void queryClient.invalidateQueries({ queryKey: ["pick-runs"] });
    },
    onError: () => void queryClient.invalidateQueries({ queryKey: key }),
    onSettled: () => setPending(null),
  });
  return {
    run: query.data,
    error: query.error ?? action.error,
    busy: action.isPending,
    pending,
    problems: action.data?.problems ?? [],
    toggle: (line: PickLine) => {
      setPending(line.id);
      action.mutate(() =>
        line.state === "to_pick" ? pickRunsApi.pick(id, line.id, null) : pickRunsApi.unpick(id, line.id),
      );
    },
    short: (line: PickLine, found: string) => action.mutate(() => pickRunsApi.pick(id, line.id, found)),
    pickAll: () => action.mutate(() => pickRunsApi.pickAll(id)),
    finish: (done: () => void) => action.mutate(() => pickRunsApi.finish(id), { onSuccess: done }),
  };
}
