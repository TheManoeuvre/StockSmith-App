import { useMutation, useQuery, useQueryClient, type QueryKey } from "@tanstack/react-query";
import { useMemo, useState, type ReactNode } from "react";
import { DirtyPath } from "../../hooks/useDirtyRegistry";
import { useEditableCopy } from "../../hooks/useEditableCopy";
import { useGuard } from "../../hooks/useUnsavedChangesGuard";
import { useSaveStatus } from "../../hooks/useSaveStatus";
import { ApiError } from "../../api/client";
import { ConfirmDialog } from "../common/ConfirmDialog";
import { ErrorBanner } from "../common/ErrorBanner";
import { SaveButton } from "../common/SaveButton";
import { Switch } from "../common/Switch";
import { SettingsCard } from "../settings/SettingsCard";

export interface ReferenceRow {
  id: number;
  name: string;
  usage_count: number;
}

/**
 * Singularise a table title for "Add …" / "New …" labels. Naive enough for the handful of
 * titles this component is given ("Colours", "Suppliers", "Material categories"): strip a
 * trailing "s", but turn "-ies" into "-y" first so "Material categories" doesn't read
 * "material categorie".
 */
function singularise(title: string): string {
  return title.replace(/ies$/i, "y").replace(/s$/i, "");
}

/** Fields are addressed by string key, which the concrete row types don't declare. */
function fieldValue(row: ReferenceRow, key: string): string {
  const value = (row as unknown as Record<string, unknown>)[key];
  return value == null ? "" : String(value);
}

export interface ReferenceField {
  key: string;
  label: string;
  type?: "text" | "url" | "money" | "number" | "checkbox" | "select";
  /** Static, or derived from the row — e.g. a per-channel price whose placeholder is the
   *  row's own default price. */
  placeholder?: string | ((row: ReferenceRow) => string);
  /** For type "select". The empty option means "not set" and is sent as null. */
  options?: { value: string; label: string }[];
  /** Greys the control out and shows `hint` under it — a picker whose options come from a
   *  marketplace that isn't connected. */
  disabled?: boolean;
  hint?: string;
  /** For type "checkbox": the key of another checkbox this one depends on. While that one is off
   *  this one is disabled (with a note saying why), and switching that one off switches this one
   *  off too, so the form can never hold a dependent flag whose prerequisite is off. Chains work:
   *  turning off the first link clears everything downstream. */
  requires?: string;
  /** Explanatory text shown on hover over the field's label (and a small "i" beside it). */
  tooltip?: string;
  /** For type "money": a blank is sent as null (the column is `Decimal | None`) instead of "". */
  nullable?: boolean;
  /** Rendered beside the field's label — a drift marker, a "calculated" badge. */
  adornment?: (row: ReferenceRow, form: Record<string, string>) => React.ReactNode;
}

/** Switches off every checkbox that (directly or through a chain) requires `key`. Mutates `form`. */
function clearDependents(fields: ReferenceField[], form: Record<string, string>, key: string): void {
  for (const f of fields) {
    if (f.requires === key && form[f.key] === "true") {
      form[f.key] = "false";
      clearDependents(fields, form, f.key);
    }
  }
}

export interface ReferenceColumn<T extends ReferenceRow> {
  header: string;
  render: (row: T) => React.ReactNode;
  align?: "left" | "right";
}

/** What `expandedExtras` gets to work with: the row as stored, the form as being edited,
 *  and a way to accept a server-returned row as the new saved baseline (for an action that
 *  writes the row itself, such as pulling a price from a marketplace). */
export interface ExpandedRowContext<T extends ReferenceRow> {
  row: T;
  form: Record<string, string>;
  setForm: React.Dispatch<React.SetStateAction<Record<string, string>>>;
  acceptSaved: (saved: T) => void;
}

/**
 * Turn the form's all-strings state back into what the API expects.
 *
 * Form state stays Record<string, string> even for booleans — see the comment on `seed` in
 * ExpandedRow. That's harmless going in, because fieldValue() stringifies anyway, but it must
 * not leak back out: the backend would receive the string "false", and leaning on Pydantic to
 * coerce that is the kind of accident that works until it doesn't.
 */
function serialize(fields: ReferenceField[], form: Record<string, string>): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  for (const field of fields) {
    const raw = form[field.key] ?? "";
    if (field.type === "checkbox") out[field.key] = raw === "true";
    else if (field.type === "select") out[field.key] = raw || null;
    // Empty stays null rather than "" — the backend field is `Decimal | None`, and "" would
    // fail validation instead of clearing it.
    else if (field.type === "number") out[field.key] = raw.trim() === "" ? null : Number(raw);
    // Same for a money field declared nullable (a per-channel price whose blank means "use
    // the default"); a non-nullable one keeps sending "" so the backend refuses it visibly.
    else if (field.type === "money" && field.nullable) out[field.key] = raw.trim() === "" ? null : raw;
    else out[field.key] = raw;
  }
  return out;
}

export interface ReferenceDataApi<T extends ReferenceRow> {
  list: () => Promise<T[]>;
  create: (name: string) => Promise<T>;
  update: (id: number, input: Record<string, unknown>) => Promise<T>;
  remove?: (id: number) => Promise<void>;
  merge?: (id: number, targetId: number) => Promise<T>;
  /** Only supplied by tables whose order is meaningful. Its presence is what renders the
   *  up/down controls, so the tables without it are unaffected. */
  reorder?: (ids: number[]) => Promise<unknown>;
}

/**
 * A reference-data list you can edit in place.
 *
 * Replaces click-through-to-a-detail-page (which for these three tables didn't even exist —
 * they were read-only) with an accordion: expand a row, edit it, save, move to the next. The
 * point is that comparing and correcting several entries doesn't cost a navigation each time.
 *
 * Unsaved-changes handling is entirely inherited. Each expanded row registers through
 * useEditableCopy under `<segment>/row-<id>`, so the root blocker covers navigating away and
 * switching settings tabs with no code here. The one thing this component must do itself is
 * veto its *own* collapse — an unmount can't be cancelled after the fact, so the guard has to
 * be asked before the state changes. Same pattern, and the same reason, as VariantEditor.
 */
export function ReferenceDataTable<T extends ReferenceRow>({
  title,
  description,
  segment,
  queryKey,
  api,
  fields,
  usageLabel,
  allowDelete = true,
  isBuiltIn,
  extraRowActions,
  rowLeading,
  columns,
  nameHeader = "Name",
  expandedExtras,
}: {
  title: string;
  description?: ReactNode;
  /** DirtyPath segment, e.g. "manufacturers". Must be unique within the page. */
  segment: string;
  queryKey: QueryKey;
  api: ReferenceDataApi<T>;
  fields: ReferenceField[];
  /** "12 materials" — reads differently per resource, so the caller words it. */
  usageLabel: (count: number) => string;
  allowDelete?: boolean;
  /** A row the app relies on: its name is fixed and it can't be deleted. */
  isBuiltIn?: (row: T) => boolean;
  extraRowActions?: (row: T) => React.ReactNode;
  /** Small visual rendered before the row's name in the collapsed header — e.g. a colour
   *  swatch. Omit for tables with nothing to show there. */
  rowLeading?: (row: T) => React.ReactNode;
  /** Columns shown in the collapsed row between the name and the usage count, under a header
   *  row, so entries can be read and compared without expanding them. Omit for tables where the
   *  name says it all — those keep the plain name-and-usage row. */
  columns?: ReferenceColumn<T>[];
  /** Header over the name column when `columns` is given. */
  nameHeader?: string;
  /** Extra content under the field grid of an expanded row, with access to the working
   *  copy — for actions and read-only detail that belong to the row but aren't fields. */
  expandedExtras?: (ctx: ExpandedRowContext<T>) => React.ReactNode;
}) {
  const { data: rows } = useQuery({ queryKey, queryFn: api.list });
  const [expandedId, setExpandedId] = useState<number | null>(null);
  const guard = useGuard();
  const queryClient = useQueryClient();

  // Name | …columns | usage. The same template drives the header and every row so they align.
  const gridStyle = columns
    ? { gridTemplateColumns: `minmax(8rem,1.2fr) repeat(${columns.length}, minmax(7rem,1fr)) minmax(4.5rem,auto)` }
    : undefined;

  const toggle = (id: number) => {
    const next = expandedId === id ? null : id;
    if (expandedId === null) {
      setExpandedId(next);
      return;
    }
    // The prefix is the row about to unmount, not the one being clicked.
    guard.attempt(() => setExpandedId(next), { prefix: `${segment}/row-${expandedId}/` });
  };

  const reorderMutation = useMutation({
    mutationFn: (ids: number[]) => api.reorder!(ids),
    onSuccess: () => queryClient.invalidateQueries({ queryKey }),
  });

  /**
   * Swap a row with its neighbour and send the whole order.
   *
   * Deliberately not routed through `guard.attempt`, even though it looks like it should be.
   * Reordering changes the order of the list, not which row is expanded, and useEditableCopy is
   * seeded by row.id — so the refetch that follows re-renders the open editor with the same
   * seedKey and cannot clobber what's being typed into it.
   */
  const move = (index: number, delta: number) => {
    if (!rows) return;
    const ids = rows.map((row) => row.id);
    const target = index + delta;
    if (target < 0 || target >= ids.length) return;
    [ids[index], ids[target]] = [ids[target], ids[index]];
    reorderMutation.mutate(ids);
  };

  return (
    <DirtyPath segment={segment}>
      <SettingsCard title={title} help={description}>
        <CreateForm title={title} api={api} queryKey={queryKey} />

        {rows && rows.length === 0 && <p className="text-sm text-slate-500">Nothing here yet.</p>}

        {rows && rows.length > 0 && (
          <ul className="flex flex-col divide-y divide-slate-100 overflow-x-auto rounded border border-slate-200 bg-white">
            {columns && (
              <li aria-hidden className="bg-slate-50/60 text-[11px] font-medium uppercase tracking-wide text-slate-400">
                <div className="grid items-center gap-3 px-3 py-1.5" style={gridStyle}>
                  <span>{nameHeader}</span>
                  {columns.map((column) => (
                    <span key={column.header} className={column.align === "right" ? "text-right" : ""}>
                      {column.header}
                    </span>
                  ))}
                  <span className="text-right">Used by</span>
                </div>
              </li>
            )}
            {rows.map((row, index) => (
              <li key={row.id}>
                {/* The arrows sit beside the expand control, not inside it: a button nested in a
                    button is invalid HTML and silently breaks getByRole queries. Keeping them
                    siblings also means no stopPropagation. */}
                <div className="flex items-center">
                  <button
                    type="button"
                    aria-expanded={expandedId === row.id}
                    onClick={() => toggle(row.id)}
                    style={gridStyle}
                    className={`flex-1 items-center gap-3 px-3 py-2 text-left text-sm hover:bg-slate-50 ${columns ? "grid" : "flex justify-between"}`}
                  >
                    <span className="flex min-w-0 items-center gap-2 font-medium">
                      {rowLeading?.(row)}
                      <span className="truncate">{row.name}</span>
                    </span>
                    {columns?.map((column) => (
                      <span key={column.header} className={`min-w-0 ${column.align === "right" ? "text-right" : ""}`}>
                        {column.render(row)}
                      </span>
                    ))}
                    <span className={`text-xs text-slate-400 ${columns ? "text-right" : ""}`}>
                      {row.usage_count > 0 ? usageLabel(row.usage_count) : "unused"}
                    </span>
                  </button>
                  {api.reorder && (
                    <span className="flex shrink-0 items-center pr-2">
                      <button
                        type="button"
                        aria-label={`Move ${row.name} up`}
                        disabled={index === 0 || reorderMutation.isPending}
                        onClick={() => move(index, -1)}
                        className="px-1 text-xs text-slate-400 hover:text-slate-700 disabled:opacity-30"
                      >
                        ▲
                      </button>
                      <button
                        type="button"
                        aria-label={`Move ${row.name} down`}
                        disabled={index === rows.length - 1 || reorderMutation.isPending}
                        onClick={() => move(index, 1)}
                        className="px-1 text-xs text-slate-400 hover:text-slate-700 disabled:opacity-30"
                      >
                        ▼
                      </button>
                    </span>
                  )}
                </div>
                {expandedId === row.id && (
                  <DirtyPath segment={`row-${row.id}`}>
                    <ExpandedRow
                      row={row}
                      rows={rows}
                      title={title}
                      fields={
                        isBuiltIn?.(row)
                          ? fields.map((f) => (f.key === "name" ? { ...f, disabled: true, hint: "Built in" } : f))
                          : fields
                      }
                      api={api}
                      queryKey={queryKey}
                      allowDelete={allowDelete && !isBuiltIn?.(row)}
                      usageLabel={usageLabel}
                      extraRowActions={extraRowActions}
                      expandedExtras={expandedExtras}
                      onDone={() => setExpandedId(null)}
                    />
                  </DirtyPath>
                )}
              </li>
            ))}
          </ul>
        )}
      </SettingsCard>
    </DirtyPath>
  );
}

function CreateForm<T extends ReferenceRow>({
  title,
  api,
  queryKey,
}: {
  title: string;
  api: ReferenceDataApi<T>;
  queryKey: QueryKey;
}) {
  const queryClient = useQueryClient();
  // A command form: registered so half-typed input isn't silently dropped on navigate, but
  // gated on having a name rather than on being dirty.
  const {
    value: draft,
    setValue: setDraft,
    isDirty,
    markSaved,
  } = useEditableCopy<{ name: string }>({
    key: "new",
    label: `New ${singularise(title).toLowerCase()}`,
    initial: { name: "" },
    seed: { name: "" },
    seedKey: "const",
  });

  const createMutation = useMutation({
    mutationFn: () => api.create(draft.name.trim()),
    onSuccess: () => {
      markSaved({ name: "" });
      queryClient.invalidateQueries({ queryKey });
    },
  });
  const status = useSaveStatus(createMutation.status);

  return (
    <form
      className="flex items-end gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        if (draft.name.trim()) createMutation.mutate();
      }}
    >
      <label className="flex flex-col gap-1">
        <span className="text-sm">Add {singularise(title).toLowerCase()}</span>
        <input
          aria-label={`New ${singularise(title).toLowerCase()} name`}
          className="rounded border border-slate-300 px-2 py-1 text-sm"
          value={draft.name}
          onChange={(e) => setDraft({ name: e.target.value })}
        />
      </label>
      <SaveButton
        type="submit"
        isDirty={isDirty}
        isPending={createMutation.isPending}
        status={status}
        enabledWhen={!!draft.name.trim()}
        className="rounded border border-slate-300 px-3 py-1.5 text-sm disabled:cursor-not-allowed disabled:opacity-50"
      >
        Add
      </SaveButton>
      <ErrorBanner error={createMutation.error} />
    </form>
  );
}

function ExpandedRow<T extends ReferenceRow>({
  row,
  rows,
  title,
  fields,
  api,
  queryKey,
  allowDelete,
  usageLabel,
  extraRowActions,
  expandedExtras,
  onDone,
}: {
  row: T;
  rows: T[];
  title: string;
  fields: ReferenceField[];
  api: ReferenceDataApi<T>;
  queryKey: QueryKey;
  allowDelete: boolean;
  usageLabel: (count: number) => string;
  extraRowActions?: (row: T) => React.ReactNode;
  expandedExtras?: (ctx: ExpandedRowContext<T>) => React.ReactNode;
  onDone: () => void;
}) {
  const queryClient = useQueryClient();
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [mergeTargetId, setMergeTargetId] = useState<number | null>(null);
  const [confirmingMerge, setConfirmingMerge] = useState(false);

  // Every field lives in the form as a string, booleans included ("true"/"false"). That's
  // deliberate: useEditableCopy's dirty check is a deepEqual against this same shape, and
  // fieldValue() already stringifies whatever the row holds, so the baseline and the working
  // copy compare correctly with no special cases. Widening this to string | boolean would ripple
  // through fieldValue, markSaved and the 409 conflict check below for nothing visible. The
  // conversion back happens once, in serialize(), on the way to the API.
  const seed = useMemo(
    () => Object.fromEntries(fields.map((f) => [f.key, fieldValue(row, f.key)])),
    [row, fields]
  );

  const {
    value: form,
    setValue: setForm,
    isDirty,
    markSaved,
  } = useEditableCopy<Record<string, string>>({
    key: "fields",
    label: `${title}: ${row.name}`,
    initial: seed,
    seed,
    // The row id: a different row is a different thing being edited, but a background refetch
    // of the same row must not clobber what's being typed.
    seedKey: row.id,
  });

  const invalidate = () => {
    queryClient.invalidateQueries({ queryKey });
    // Names are read through relationships, so anything displaying one is now stale.
    queryClient.invalidateQueries({ queryKey: ["materials"] });
    queryClient.invalidateQueries({ queryKey: ["purchases"] });
  };

  // Baseline from what was stored, not what was sent — the server trims names, and a
  // trimmed value coming back would otherwise leave the row looking dirty immediately.
  const acceptSaved = (saved: T) => {
    markSaved(Object.fromEntries(fields.map((f) => [f.key, fieldValue(saved, f.key)])));
    invalidate();
  };

  const saveMutation = useMutation({
    mutationFn: () => api.update(row.id, serialize(fields, form)),
    onSuccess: acceptSaved,
  });
  const saveStatus = useSaveStatus(saveMutation.status);

  const deleteMutation = useMutation({
    mutationFn: () => api.remove!(row.id),
    onSuccess: () => {
      setConfirmingDelete(false);
      invalidate();
      onDone();
    },
  });

  const mergeMutation = useMutation({
    mutationFn: (targetId: number) => api.merge!(row.id, targetId),
    onSuccess: () => {
      setConfirmingMerge(false);
      invalidate();
      onDone();
    },
  });

  // A 409 on save means the name is taken. The list is already loaded, so the clashing row can
  // be found locally — no need for the server to return a structured error.
  const conflictName =
    saveMutation.error instanceof ApiError && saveMutation.error.status === 409 ? form.name.trim() : null;
  const conflictRow = conflictName ? rows.find((r) => r.name === conflictName && r.id !== row.id) : undefined;

  const others = rows.filter((r) => r.id !== row.id);
  const mergeTarget = others.find((r) => r.id === mergeTargetId);

  return (
    <div className="flex flex-col gap-3 border-t border-slate-100 bg-slate-50 px-3 py-3">
      <div className="grid gap-3 sm:grid-cols-2">
        {fields.map((field) => {
          if (field.type === "checkbox") {
            // Label after the control, not above it — the flex-col layout the text inputs use
            // puts a tick box under its own caption, which reads as a different question.
            const fieldId = `reference-row-${row.id}-${field.key}`;
            const prerequisite = field.requires ? fields.find((f) => f.key === field.requires) : undefined;
            const locked = prerequisite !== undefined && form[prerequisite.key] !== "true";
            return (
              <div
                key={field.key}
                className={`flex items-center gap-2 text-sm ${locked ? "opacity-60" : ""}`}
                title={locked ? `Turn on "${prerequisite.label}" first` : field.tooltip}
              >
                <Switch
                  id={fieldId}
                  ariaLabel={`${row.name} ${field.label}`}
                  checked={form[field.key] === "true"}
                  // Locked only blocks turning ON: one left on under an off prerequisite by older
                  // data must still be switchable off.
                  disabled={locked && form[field.key] !== "true"}
                  onChange={(checked) =>
                    setForm((prev) => {
                      const next = { ...prev, [field.key]: checked ? "true" : "false" };
                      if (!checked) clearDependents(fields, next, field.key);
                      return next;
                    })
                  }
                />
                <label htmlFor={fieldId}>{field.label}</label>
                {field.tooltip && (
                  <span aria-hidden="true" className="cursor-help text-xs text-slate-400">
                    ⓘ
                  </span>
                )}
              </div>
            );
          }
          const placeholder =
            typeof field.placeholder === "function" ? field.placeholder(row) : field.placeholder;
          const labelNode = (
            <span className="flex items-center gap-2">
              {field.label}
              {field.adornment?.(row, form)}
            </span>
          );
          const hint = field.hint && <span className="text-xs text-slate-400">{field.hint}</span>;
          if (field.type === "select") {
            // A stored value the options don't include (a marketplace profile that has since
            // been deleted, or a list that failed to load) is kept visible rather than
            // silently reset to "Not set" — clearing a link should be a deliberate act.
            const current = form[field.key] ?? "";
            const known = (field.options ?? []).some((o) => o.value === current);
            return (
              <label key={field.key} className="flex flex-col gap-1 text-sm">
                {labelNode}
                <select
                  aria-label={`${row.name} ${field.label}`}
                  className="rounded border border-slate-300 px-2 py-1 disabled:bg-slate-100 disabled:text-slate-400"
                  value={current}
                  disabled={field.disabled}
                  onChange={(e) => setForm((prev) => ({ ...prev, [field.key]: e.target.value }))}
                >
                  <option value="">{placeholder ?? "Not set"}</option>
                  {current && !known && <option value={current}>{current} (not in current list)</option>}
                  {(field.options ?? []).map((option) => (
                    <option key={option.value} value={option.value}>
                      {option.label}
                    </option>
                  ))}
                </select>
                {hint}
              </label>
            );
          }
          return (
            <label key={field.key} className="flex flex-col gap-1 text-sm">
              {labelNode}
              <input
                aria-label={`${row.name} ${field.label}`}
                type={field.type === "money" || field.type === "number" ? "number" : "text"}
                step={field.type === "money" ? "0.01" : field.type === "number" ? "1" : undefined}
                placeholder={placeholder}
                disabled={field.disabled}
                className="rounded border border-slate-300 px-2 py-1 disabled:bg-slate-100 disabled:text-slate-400"
                value={form[field.key] ?? ""}
                onChange={(e) => setForm((prev) => ({ ...prev, [field.key]: e.target.value }))}
              />
              {hint}
            </label>
          );
        })}
      </div>

      {expandedExtras?.({ row, form, setForm, acceptSaved })}

      {conflictRow && api.merge && (
        <div className="flex flex-wrap items-center gap-2 rounded bg-amber-50 p-2 text-sm text-amber-900">
          <span>Another entry is already called "{conflictRow.name}".</span>
          <button
            type="button"
            onClick={() => {
              setMergeTargetId(conflictRow.id);
              setConfirmingMerge(true);
            }}
            className="underline"
          >
            Merge into it
          </button>
        </div>
      )}
      {!conflictRow && <ErrorBanner error={saveMutation.error} />}

      <div className="flex flex-wrap items-center gap-2">
        <SaveButton
          isDirty={isDirty}
          isPending={saveMutation.isPending}
          status={saveStatus}
          onClick={() => saveMutation.mutate()}
        >
          Save
        </SaveButton>

        {api.merge && others.length > 0 && (
          <div className="flex items-center gap-1 text-sm">
            <label className="text-slate-500" htmlFor={`merge-${row.id}`}>
              Merge into
            </label>
            <select
              id={`merge-${row.id}`}
              className="rounded border border-slate-300 px-2 py-1 text-sm"
              value={mergeTargetId ?? ""}
              onChange={(e) => setMergeTargetId(e.target.value ? Number(e.target.value) : null)}
            >
              <option value="">Choose…</option>
              {others.map((other) => (
                <option key={other.id} value={other.id}>
                  {other.name}
                </option>
              ))}
            </select>
            <button
              type="button"
              disabled={mergeTargetId === null}
              onClick={() => setConfirmingMerge(true)}
              className="rounded border border-slate-300 px-2 py-1 disabled:opacity-50"
            >
              Merge
            </button>
          </div>
        )}

        {extraRowActions?.(row)}

        {allowDelete && api.remove && (
          <button
            type="button"
            disabled={row.usage_count > 0}
            title={row.usage_count > 0 ? `Used by ${usageLabel(row.usage_count)}` : undefined}
            onClick={() => setConfirmingDelete(true)}
            className="ml-auto text-sm text-red-600 disabled:cursor-not-allowed disabled:text-slate-400"
          >
            {row.usage_count > 0 ? `In use by ${usageLabel(row.usage_count)}` : "Delete"}
          </button>
        )}
      </div>
      <ErrorBanner error={deleteMutation.error ?? mergeMutation.error} />

      <ConfirmDialog
        open={confirmingDelete}
        title={`Delete "${row.name}"?`}
        confirmLabel="Delete"
        busy={deleteMutation.isPending}
        // No typed gate: an unused reference row is about as low-stakes as a destructive action
        // gets, and reserving that friction for restore keeps it meaningful.
        body={<p>Nothing references it, so nothing else changes.</p>}
        onConfirm={() => deleteMutation.mutate()}
        onCancel={() => setConfirmingDelete(false)}
      />

      <ConfirmDialog
        open={confirmingMerge && mergeTarget !== undefined}
        title="Merge these entries?"
        confirmLabel="Merge"
        busy={mergeMutation.isPending}
        body={
          mergeTarget && (
            <p>
              Everything using <span className="font-medium">{row.name}</span>
              {row.usage_count > 0 && <> ({usageLabel(row.usage_count)})</>} will be changed to use{" "}
              <span className="font-medium">{mergeTarget.name}</span>, and{" "}
              <span className="font-medium">{row.name}</span> will be deleted. This can't be undone.
            </p>
          )
        }
        onConfirm={() => mergeTargetId !== null && mergeMutation.mutate(mergeTargetId)}
        onCancel={() => setConfirmingMerge(false)}
      />
    </div>
  );
}
