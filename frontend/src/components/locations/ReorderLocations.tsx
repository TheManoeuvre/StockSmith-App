import { useMutation } from "@tanstack/react-query";
import { locationsApi, type LocationRow } from "../../api/locations";
import { buildTree, type TreeNode } from "../../lib/locations";
import { ErrorBanner } from "../common/ErrorBanner";
import { useInvalidateLocations } from "./useLocations";

interface Entry {
  node: TreeNode;
  siblings: number[];
  index: number;
}

function flatten(nodes: TreeNode[]): Entry[] {
  const siblings = nodes.map((n) => n.row.id);
  return nodes.flatMap((node, index) => [{ node, siblings, index }, ...flatten(node.children)]);
}

/**
 * The whole tree, open, with arrows to set the order you walk it in. A location moves among the
 * ones beside it (its contents go with it) and each move saves at once.
 */
export function ReorderLocations({ rows }: { rows: LocationRow[] }) {
  const invalidate = useInvalidateLocations();
  const save = useMutation({
    mutationFn: ({ parentId, ids }: { parentId: number | null; ids: number[] | null }) =>
      locationsApi.setOrder(parentId, ids),
    // Also on failure: a refused order means this list is out of date.
    onSettled: invalidate,
  });
  const reset = useMutation({
    mutationFn: async () => {
      const parents = new Set(rows.filter((r) => r.position != null).map((r) => r.parent_id));
      for (const parentId of parents) await locationsApi.setOrder(parentId, null);
    },
    onSettled: invalidate,
  });
  const busy = save.isPending || reset.isPending;

  const move = ({ node, siblings, index }: Entry, by: -1 | 1) => {
    const ids = [...siblings];
    [ids[index], ids[index + by]] = [ids[index + by], ids[index]];
    save.mutate({ parentId: node.row.parent_id, ids });
  };

  const arrow = "h-6 w-7 flex-none rounded border border-slate-300 text-xs disabled:opacity-30";

  return (
    <div className="flex flex-col gap-2">
      <p className="px-1 text-xs text-slate-600">
        Put locations in the order you walk past them. Stock takes by location follow this order.
      </p>
      <ErrorBanner error={save.error ?? reset.error} />
      <ul aria-label="Walk order" className="flex flex-col gap-px">
        {flatten(buildTree(rows, false)).map((entry) => {
          const { node, siblings, index } = entry;
          return (
            <li
              key={node.row.id}
              className="flex h-8 items-center gap-1.5 rounded-md pr-1 text-[13px] hover:bg-slate-50"
              style={{ paddingLeft: 8 + node.depth * 16 }}
            >
              <span className="min-w-0 flex-1 truncate">{node.row.name}</span>
              <button
                type="button"
                aria-label={`Move ${node.row.name} up`}
                disabled={busy || index === 0}
                onClick={() => move(entry, -1)}
                className={arrow}
              >
                ↑
              </button>
              <button
                type="button"
                aria-label={`Move ${node.row.name} down`}
                disabled={busy || index === siblings.length - 1}
                onClick={() => move(entry, 1)}
                className={arrow}
              >
                ↓
              </button>
            </li>
          );
        })}
      </ul>
      {rows.some((r) => r.position != null) && (
        <button
          type="button"
          disabled={busy}
          onClick={() => reset.mutate()}
          className="self-start px-1 text-xs text-slate-500 hover:underline"
        >
          Reset everything to A–Z
        </button>
      )}
    </div>
  );
}
