import { useCallback, useEffect, useState, type ReactNode } from "react";
import { AiRoiHttpError, type AiRoiDefinitionsV2, type AiRoiOptions, type AiRoiResult } from "../../api";
import { Button, ErrorNote, Loading, SkeletonRegion } from "../ui";

export type AiRoiLoad<T> =
  | { status: "loading" }
  | { status: "ready"; data: T; refreshing?: boolean }
  | { status: "unavailable"; reason: string; code: string }
  | { status: "error"; message: string; retryable: boolean };

/** Classify a v2 response or failure into the states the module renders. */
export function toLoad<T>(result: AiRoiResult<T> | Error): AiRoiLoad<T> {
  if (result instanceof Error) {
    if (result instanceof AiRoiHttpError && result.status === 400) {
      return { status: "error", message: `This selection can't be shown: ${result.detail}`, retryable: false };
    }
    return { status: "error", message: "AI ROI data is temporarily unavailable.", retryable: true };
  }
  const r = result as { available?: boolean; reason?: string; code?: string };
  if (r.available === false) return { status: "unavailable", reason: r.reason ?? "", code: r.code ?? "" };
  return { status: "ready", data: result as T };
}

/** Load one v2 payload; reloads when ``deps`` change, and on ``retry``. */
export function useAiRoiData<T>(loader: () => Promise<AiRoiResult<T>>, deps: unknown[]):
  AiRoiLoad<T> & { retry: () => void } {
  const [load, setLoad] = useState<AiRoiLoad<T>>({ status: "loading" });
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let active = true;
    // keep what is on screen while the next payload loads: no blank panel, no lost local state
    setLoad((prev) => (prev.status === "ready" ? { ...prev, refreshing: true } : { status: "loading" }));
    loader().then((r) => toLoad<T>(r), (e: unknown) => toLoad<T>(e instanceof Error ? e : new Error(String(e))))
      .then((next) => { if (active) setLoad(next); });
    return () => { active = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, attempt]);
  const retry = useCallback(() => setAttempt((a) => a + 1), []);
  return { ...load, retry };
}

/** The module's empty state: the data isn't there for this industry (not seeded, or no settings). */
export function AiRoiUnavailable({ reason, code }: { reason?: string; code?: string }) {
  return (
    <div data-testid="ai-roi-unavailable" className="tile ring-1 ring-line p-10 text-center">
      <p className="text-sm font-medium text-fg">AI ROI data not available</p>
      <p className="mt-1 text-xs text-fg-muted">
        {code === "settings" && reason ? reason : "The AI ROI tables have not been loaded for this industry yet."}
      </p>
    </div>
  );
}

/** Loading / unavailable / error (with retry) around one payload's view. */
export function AiRoiState<T>({ load, skeleton, children }: {
  load: AiRoiLoad<T> & { retry?: () => void };
  skeleton?: ReactNode;
  children: (data: T) => ReactNode;
}) {
  if (load.status === "loading") {
    return skeleton ? <SkeletonRegion>{skeleton}</SkeletonRegion> : <Loading />;
  }
  if (load.status === "unavailable") return <AiRoiUnavailable reason={load.reason} code={load.code} />;
  if (load.status === "error") {
    return (
      <div className="space-y-2" data-testid="ai-roi-error">
        <ErrorNote message={load.message} />
        {load.retryable && load.retry && (
          <Button variant="outline" size="sm" onClick={load.retry}>Retry</Button>
        )}
      </div>
    );
  }
  return (
    <div className={load.refreshing ? "opacity-60 transition-opacity" : "transition-opacity"} aria-busy={load.refreshing || undefined}>
      {children(load.data)}
    </div>
  );
}

function onceIn<T>(cache: Map<string, Promise<AiRoiResult<T>>>, industry: string, load: () => Promise<AiRoiResult<T>>) {
  let p = cache.get(industry);
  if (!p) {
    p = load().catch((e) => { cache.delete(industry); throw e; });
    cache.set(industry, p);
  }
  return p;
}

const optionsCache = new Map<string, Promise<AiRoiResult<AiRoiOptions>>>();
const definitionsCache = new Map<string, Promise<AiRoiResult<AiRoiDefinitionsV2>>>();

/** The selector's options, once per industry for the session (a failed load is not kept). */
export function cachedOptions(industry: string, load: () => Promise<AiRoiResult<AiRoiOptions>>) {
  return onceIn(optionsCache, industry, load);
}

/** The explanations (tips, n/a reasons, Methodology), once per industry, as the options are. */
export function cachedDefinitions(industry: string, load: () => Promise<AiRoiResult<AiRoiDefinitionsV2>>) {
  return onceIn(definitionsCache, industry, load);
}
