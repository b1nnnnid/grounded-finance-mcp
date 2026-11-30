import { useEffect, useState } from "react";
import { ApiError } from "./api";

// 의존 값이 바뀔 때마다 다시 불러오는 간단한 훅
export function useLoad<T>(fn: () => Promise<T>, deps: unknown[]) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    setError("");
    fn()
      .then((d) => alive && setData(d))
      .catch((e) => {
        if (!alive) return;
        setData(null);
        if (e instanceof ApiError && e.candidates?.length)
          setError(`${e.message} 후보: ${e.candidates.map((c) => c.corp_name).join(", ")}`);
        else setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  return { data, error, loading };
}

export function errorText(e: unknown) {
  if (e instanceof ApiError && e.candidates?.length)
    return `${e.message} 후보: ${e.candidates.map((c) => c.corp_name).join(", ")}`;
  return e instanceof Error ? e.message : String(e);
}
