import { createFileRoute } from "@tanstack/react-router";
import { PickListView } from "../components/picking/PickListView";
import { useDevice } from "../hooks/useDevice";

/** One pick list (docs/plan-pick-pack.md §4). The same address serves the computer and a phone. */
export const Route = createFileRoute("/pick-lists/$runId")({
  component: PickListPage,
});

function PickListPage() {
  const { runId } = Route.useParams();
  const touch = useDevice().kind !== "desktop";
  return <PickListView key={runId} id={Number(runId)} touch={touch} />;
}
