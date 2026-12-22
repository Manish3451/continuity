// Shared data for every page.
//
//   <DataProvider>  health + the loads list, fetched once, refreshed after any change
//   useData()       read them from any page: { health, loads, refreshLoads }
//   useLoad(id)     one load's detail, with reload() and setLoad() (calls return the updated load)

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, connect, type Health, type LoadDetail, type LoadSummary } from "./api";

type Data = {
  health: Health | null;
  loads: LoadSummary[] | null;
  loadsError: string | null;
  refreshLoads: () => Promise<void>;
};

const Ctx = createContext<Data | null>(null);

export function DataProvider({ children }: { children: ReactNode }) {
  const [health, setHealth] = useState<Health | null>(null);
  const [loads, setLoads] = useState<LoadSummary[] | null>(null);
  const [loadsError, setLoadsError] = useState<string | null>(null);

  const refreshLoads = useCallback(async () => {
    try {
      setLoadsError(null);
      setLoads(await api.loads());
    } catch (e) {
      setLoadsError(e instanceof Error ? e.message : String(e));
    }
  }, []);

  useEffect(() => {
    connect().then((h) => { setHealth(h); refreshLoads(); });
  }, [refreshLoads]);

  return <Ctx.Provider value={{ health, loads, loadsError, refreshLoads }}>{children}</Ctx.Provider>;
}

export function useData(): Data {
  const v = useContext(Ctx);
  if (!v) throw new Error("useData() outside <DataProvider>");
  return v;
}

export function useLoad(id: string) {
  const { refreshLoads } = useData();
  const [load, setLoadState] = useState<LoadDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  const reload = useCallback(async () => {
    try {
      setError(null);
      setLoadState(await api.load(id));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [id]);

  useEffect(() => { setLoadState(null); reload(); }, [reload]);

  /** A call or a resolve returned the new detail: show it, and refresh the queue's numbers. */
  const setLoad = useCallback((next: LoadDetail) => { setLoadState(next); refreshLoads(); }, [refreshLoads]);

  return { load, error, reload, setLoad };
}
