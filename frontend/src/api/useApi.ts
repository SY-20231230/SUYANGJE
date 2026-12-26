import { useCallback, useEffect, useState } from "react";
import { ApiError } from "./client";

export interface Loaded<T> { data: T | null; error: ApiError | null; reload: () => void }

/** Loads on mount and when `key` changes; polls while `pollMs(data)` returns a number. */
export function useApi<T>(key: string, load: (signal: AbortSignal) => Promise<T>, pollMs?: (data: T) => number | null): Loaded<T> {
  const [state, setState] = useState<{ key: string; data: T | null; error: ApiError | null }>({ key, data: null, error: null });
  const [tick, setTick] = useState(0);
  const reload = useCallback(() => setTick((n) => n + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    let timer: number | undefined;
    const run = async () => {
      try {
        const data = await load(controller.signal);
        if (controller.signal.aborted) return;
        setState({ key, data, error: null });
        const next = pollMs?.(data);
        if (next) timer = window.setTimeout(run, next);
      } catch (error) {
        if (controller.signal.aborted) return;
        const shown = error instanceof ApiError ? error : new ApiError("UNKNOWN", "화면을 불러오지 못했습니다.");
        setState((old) => ({ key, data: old.key === key ? old.data : null, error: shown }));
      }
    };
    void run();
    return () => {
      controller.abort();
      window.clearTimeout(timer);
    };
    // `load` and `pollMs` are described fully by `key`.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tick]);

  return state.key === key ? { ...state, reload } : { data: null, error: null, reload };
}
