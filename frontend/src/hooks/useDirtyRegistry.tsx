import { createContext, useContext, useEffect, useMemo, useRef, useSyncExternalStore, type ReactNode } from "react";

/**
 * Tracks which editors on a page have unsaved changes, so an ancestor can ask "is anything
 * unsaved below me?" before doing something that would destroy those edits.
 *
 * A single flat map keyed by hierarchical path strings, rather than nested per-subtree
 * contexts. Every place that needs to veto — the variant accordion collapsing a row, "Show
 * less" unmounting rows past a limit, the pricing-mode select swapping out the whole form —
 * is an ANCESTOR asking about a DESCENDANT subtree, imperatively, at click time. Nested
 * providers can't answer that without ref-forwarding gymnastics; a flat map with prefix
 * queries answers it in one line.
 *
 * ## Path allocation (the contract — keep this list current)
 *
 * Product page:
 *   details                                  Details form
 *   bom / kitting-bom / bundle-items         the Bill of Materials tab's editors
 *   variant-attributes                       Generate variants form
 *   stock/build, stock/adjust                Stock tab's two command forms
 *   assets/images                            Asset URL import field
 *   assets/new-file-type                     New file type name on the Assets tab
 *   stores/${platform}/listing-setup         Stores tab's per-platform listing copy + profile
 *   pricing/product                          product-mode price form
 *   pricing/group-${attributeValue}          variable-mode group forms
 *   pricing/line-${variantId}/price          line-mode per-variant forms
 *   variant-${id}/rename                     variant name + SKU suffix
 *   variant-${id}/bom-overrides              build BOM overrides
 *   variant-${id}/kitting-bom-overrides      kitting BOM overrides
 *
 * Stock takes:
 *   count-sheet                              the count sheet's per-line quantity inputs
 *
 * Materials:
 *   material-details, material-adjust, material-image-url
 *   new-material                             the list page's create form
 *
 * Settings (page ids match the settings route's grouped sub-nav):
 *   connection                                        backend URL + shared password
 *   forecasting                                       forecasting thresholds
 *   stock-counts                                      ABC tiers and count cadences
 *   shipping-packaging/default-kitting-bom            default packaging BOM
 *   stores-sync/${platform}/credentials               developer app credentials
 *   stores-sync/${platform}/order-sync                auto-sync, interval and start date
 *   pricing-fees/fee-components/${platform}/new       add-a-fee-component form
 *   backup-restore/settings                           schedule and second-folder form
 *   ${resource}/new                                   reference-data create form
 *   ${resource}/row-${id}/fields                      an expanded reference-data row
 *
 * Not every settings control registers, and that's deliberate: a single select whose whole
 * option set is visible in the control auto-saves and has nothing to be dirty about. Buffering
 * is for free text, numbers, and multi-field forms whose valid end state passes through invalid
 * intermediates. See MarginFeeSettings (auto-save) against ForecastSettings (buffered).
 *
 * Paths are built by nesting <DirtyPath segment="..."> around a subtree; each editor then
 * registers a short local key. Prefix queries use the trailing slash, so `variant-1/` never
 * matches `variant-12/`.
 */

interface DirtyEntry {
  label: string;
  dirty: boolean;
}

/** How the slide-over footer's Save / Revert reaches an individual buffered editor. */
export interface CommitActions {
  save: () => void;
  revert: () => void;
}

export class DirtyRegistry {
  private entries = new Map<string, DirtyEntry>();
  private commits = new Map<string, CommitActions>();
  private listeners = new Set<() => void>();
  private snapshot: string[] = [];
  private commitSnapshot: string[] = [];

  set(path: string, label: string, dirty: boolean): void {
    const existing = this.entries.get(path);
    if (existing && existing.label === label && existing.dirty === dirty) return;
    this.entries.set(path, { label, dirty });
    this.publish();
  }

  remove(path: string): void {
    if (this.entries.delete(path)) this.publish();
  }

  /** An editor with a registered commit is one the footer Save can drive; a command form
   *  (record-a-build, stock adjustment) registers dirtiness but no commit. */
  setCommit(path: string, actions: CommitActions): void {
    this.commits.set(path, actions);
    this.publish();
  }

  removeCommit(path: string): void {
    if (this.commits.delete(path)) this.publish();
  }

  /** Fires save() on every dirty editor under `prefix` that registered a commit. */
  commitDirtyUnder(prefix = ""): void {
    for (const [path, entry] of this.entries) {
      if (entry.dirty && path.startsWith(prefix)) this.commits.get(path)?.save();
    }
  }

  /** Discards edits on every dirty editor under `prefix` that registered a commit. */
  revertDirtyUnder(prefix = ""): void {
    for (const [path, entry] of this.entries) {
      if (entry.dirty && path.startsWith(prefix)) this.commits.get(path)?.revert();
    }
  }

  isDirtyUnder(prefix = ""): boolean {
    for (const [path, entry] of this.entries) {
      if (entry.dirty && path.startsWith(prefix)) return true;
    }
    return false;
  }

  /** Human-readable names of the dirty editors under `prefix`, for the confirmation dialog. */
  dirtyLabelsUnder(prefix = ""): string[] {
    const labels: string[] = [];
    for (const [path, entry] of this.entries) {
      if (entry.dirty && path.startsWith(prefix) && !labels.includes(entry.label)) labels.push(entry.label);
    }
    return labels;
  }

  subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  /**
   * useSyncExternalStore requires a referentially STABLE result when nothing has changed —
   * returning a fresh array every call is an infinite render loop. So the snapshot is cached
   * and only swapped when the set of dirty paths actually differs.
   */
  getSnapshot = (): string[] => this.snapshot;

  /** Dirty paths that also carry a commit — what the footer's Save/status reflects. */
  getCommitSnapshot = (): string[] => this.commitSnapshot;

  private publish(): void {
    const nextDirty: string[] = [];
    const nextCommittable: string[] = [];
    for (const [path, entry] of this.entries) {
      if (!entry.dirty) continue;
      nextDirty.push(path);
      if (this.commits.has(path)) nextCommittable.push(path);
    }
    nextDirty.sort();
    nextCommittable.sort();
    const eq = (a: string[], b: string[]) => a.length === b.length && a.every((p, i) => p === b[i]);
    if (eq(nextDirty, this.snapshot) && eq(nextCommittable, this.commitSnapshot)) return;
    this.snapshot = nextDirty;
    this.commitSnapshot = nextCommittable;
    for (const listener of this.listeners) listener();
  }
}

// Default is a real (shared, never-written-to) registry rather than null, so
// useDirtyRegistration is inert outside a provider. That keeps components built on
// useEditableCopy renderable standalone — unit tests mount them bare, with no provider and no
// router. The app itself always has one: DirtyRegistryProvider wraps everything at the root
// (see routes/__root.tsx), so every route is covered, settings included.
const NOOP_REGISTRY = new DirtyRegistry();

const RegistryContext = createContext<DirtyRegistry>(NOOP_REGISTRY);
const PathContext = createContext<string>("");

export function DirtyRegistryProvider({ children }: { children: ReactNode }) {
  const registry = useMemo(() => new DirtyRegistry(), []);
  return <RegistryContext.Provider value={registry}>{children}</RegistryContext.Provider>;
}

/** Nests a path segment for everything rendered inside — see the path table above. */
export function DirtyPath({ segment, children }: { segment: string; children: ReactNode }) {
  const parent = useContext(PathContext);
  const path = `${parent}${segment}/`;
  return <PathContext.Provider value={path}>{children}</PathContext.Provider>;
}

export function useDirtyRegistration(localKey: string, label: string, dirty: boolean): void {
  const registry = useContext(RegistryContext);
  const parent = useContext(PathContext);
  const path = `${parent}${localKey}`;

  // Two effects on purpose. The first re-runs whenever `dirty` flips; the second must only
  // run its cleanup when the component actually unmounts (or moves path), because
  // unregistering on every dirty flip would briefly report "nothing unsaved" mid-edit.
  const registryRef = useRef(registry);
  registryRef.current = registry;

  useEffect(() => {
    registry.set(path, label, dirty);
  }, [registry, path, label, dirty]);

  useEffect(() => {
    return () => registryRef.current.remove(path);
  }, [path]);
}

/** Imperative, non-subscribing access — for veto sites that only read on click. */
export function useDirtyRegistryApi(): DirtyRegistry {
  return useContext(RegistryContext);
}

/** Subscribing read, for UI that must re-render as dirtiness changes. */
export function useAnyDirty(prefix = ""): { isDirty: boolean; labels: string[] } {
  const registry = useContext(RegistryContext);
  useSyncExternalStore(registry.subscribe, registry.getSnapshot, registry.getSnapshot);
  return { isDirty: registry.isDirtyUnder(prefix), labels: registry.dirtyLabelsUnder(prefix) };
}

/** Subscribing read of just the editors the footer Save can commit — excludes command
 *  forms (record-a-build, stock adjustment) which are dirty-tracked but self-submitting. */
export function useCommittableDirty(prefix = ""): { isDirty: boolean } {
  const registry = useContext(RegistryContext);
  const paths = useSyncExternalStore(
    registry.subscribe,
    registry.getCommitSnapshot,
    registry.getCommitSnapshot,
  );
  return { isDirty: paths.some((p) => p.startsWith(prefix)) };
}

/**
 * Set on the subtree whose per-editor Save buttons are replaced by one footer Save (the
 * product slide-over). Editors read it to hide their own button and register a commit.
 */
export const SlideOverManagedContext = createContext(false);

/**
 * Called by a buffered editor alongside useEditableCopy. Inside a slide-over that manages
 * saving centrally it registers `actions` so the footer's Save/Revert can drive this editor,
 * and returns `true` so the editor hides its own Save button. Outside such a slide-over it is
 * inert and returns `false` (the editor keeps its own button — how these components are also
 * mounted standalone, in tests and elsewhere).
 */
export function useManagedSave(localKey: string, actions: CommitActions): boolean {
  const managed = useContext(SlideOverManagedContext);
  const registry = useContext(RegistryContext);
  const parent = useContext(PathContext);
  const path = `${parent}${localKey}`;

  const actionsRef = useRef(actions);
  actionsRef.current = actions;

  useEffect(() => {
    if (!managed) return;
    registry.setCommit(path, {
      save: () => actionsRef.current.save(),
      revert: () => actionsRef.current.revert(),
    });
    return () => registry.removeCommit(path);
  }, [managed, registry, path]);

  return managed;
}
