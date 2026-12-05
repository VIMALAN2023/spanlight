import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from "react";
import { get, type Window } from "./api";

interface Filters {
  window: Window;
  service: string;
  live: boolean;
  tick: number;
  setWindow: (w: Window) => void;
  setService: (s: string) => void;
  setLive: (l: boolean) => void;
  refresh: () => void;
}

const Ctx = createContext<Filters | null>(null);

function stored<T extends string>(key: string, fallback: T): T {
  try {
    return (localStorage.getItem(key) as T) || fallback;
  } catch {
    return fallback;
  }
}

function store(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* private mode */
  }
}

export function FiltersProvider({ children }: { children: ReactNode }) {
  const [window, setWindowState] = useState<Window>(() => stored("spanlight.window", "1h"));
  const [service, setService] = useState("");
  const [live, setLiveState] = useState(() => stored("spanlight.live", "on") === "on");
  const [tick, setTick] = useState(0);

  const setWindow = (w: Window) => {
    setWindowState(w);
    store("spanlight.window", w);
  };
  const setLive = (l: boolean) => {
    setLiveState(l);
    store("spanlight.live", l ? "on" : "off");
  };

  useEffect(() => {
    if (!live) return;
    const id = setInterval(() => setTick((t) => t + 1), 15_000);
    return () => clearInterval(id);
  }, [live]);

  const refresh = useCallback(() => setTick((t) => t + 1), []);

  return (
    <Ctx.Provider value={{ window, service, live, tick, setWindow, setService, setLive, refresh }}>
      {children}
    </Ctx.Provider>
  );
}

export function useFilters(): Filters {
  const v = useContext(Ctx);
  if (!v) throw new Error("useFilters outside provider");
  return v;
}

export interface Loaded<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  updatedAt: number | null;
}

/** Fetch `path` with the global window/service filters; re-fetches on filter change and every live tick. */
export function useApi<T>(
  path: string | null,
  params: Record<string, string | number | undefined | null> = {},
  opts: { global?: boolean } = { global: true },
): Loaded<T> {
  const { window, service, tick } = useFilters();
  const [state, setState] = useState<Loaded<T>>({ data: null, error: null, loading: true, updatedAt: null });
  const merged = opts.global === false ? params : { window, service, ...params };
  const key = path ? `${path}?${JSON.stringify(merged)}` : "";
  const lastKey = useRef(key);

  useEffect(() => {
    if (!path) return;
    let cancelled = false;
    const keyChanged = lastKey.current !== key;
    lastKey.current = key;
    setState((s) => ({ ...s, loading: true, data: keyChanged ? null : s.data }));
    get<T>(path, merged)
      .then((data) => !cancelled && setState({ data, error: null, loading: false, updatedAt: Date.now() }))
      .catch((e: Error) => !cancelled && setState((s) => ({ ...s, error: e.message, loading: false })));
    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, tick]);

  return state;
}
