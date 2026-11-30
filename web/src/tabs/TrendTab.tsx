import { useState } from "react";
import { CartesianGrid, Legend, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, fmt, wonToEok } from "../api";
import type { Selection } from "../App";
import { useLoad } from "../useLoad";

const SERIES = [
  { key: "매출액", color: "#1f4e79" },
  { key: "영업이익", color: "#2f7d6d" },
  { key: "당기순이익", color: "#8a6d3b" },
] as const;

export function TrendTab({ sel }: { sel: Selection }) {
  const [years, setYears] = useState(5);
  const [shown, setShown] = useState<string[]>(["매출액", "영업이익", "당기순이익"]);
  const { data, error, loading } = useLoad(
    () => api.trend(sel.company, sel.year, years, sel.fs),
    [sel.company, sel.year, years, sel.fs],
  );

  const rows = (data?.points ?? []).map((p) => ({
    연도: String(p.year),
    매출액: wonToEok(p.매출액), 영업이익: wonToEok(p.영업이익), 당기순이익: wonToEok(p.당기순이익),
    영업이익률: p.영업이익률, 부채비율: p.부채비율,
  }));

  return (
    <div>
      <div className="row" style={{ marginTop: 12 }}>
        <span className="muted small">기간</span>
        <select value={years} onChange={(e) => setYears(Number(e.target.value))}>
          {[3, 5, 7].map((y) => <option key={y} value={y}>최근 {y}년</option>)}
        </select>
        <span className="muted small" style={{ marginLeft: 12 }}>표시할 계정</span>
        {SERIES.map((s) => (
          <label key={s.key} className="row small">
            <input
              type="checkbox"
              checked={shown.includes(s.key)}
              onChange={(e) => setShown(e.target.checked ? [...shown, s.key] : shown.filter((k) => k !== s.key))}
            />
            {s.key}
          </label>
        ))}
      </div>
      {loading && <p className="muted">불러오는 중... 연도마다 사업보고서를 조회합니다.</p>}
      {error && <div className="box error">{error}</div>}
      {data && rows.length === 0 && <div className="box">조회된 연도가 없습니다.</div>}
      {data && rows.length > 0 && (
        <>
          <h2>{data.company} 연도별 실적 (억 원, 사업보고서 당기 값)</h2>
          <div style={{ width: "100%", height: 300 }}>
            <ResponsiveContainer>
              <LineChart data={rows} margin={{ left: 20 }}>
                <CartesianGrid stroke="#e5e9ee" vertical={false} />
                <XAxis dataKey="연도" />
                <YAxis tickFormatter={(v: number) => v.toLocaleString("ko-KR")} />
                <Tooltip formatter={(v: number) => `${fmt(v)}억 원`} />
                <Legend />
                {SERIES.filter((s) => shown.includes(s.key)).map((s) => (
                  <Line isAnimationActive={false} key={s.key} dataKey={s.key} stroke={s.color} strokeWidth={2} dot={{ r: 3 }} connectNulls />
                ))}
              </LineChart>
            </ResponsiveContainer>
          </div>
          <h2>영업이익률과 부채비율 (%, 서버 코드로 계산)</h2>
          <div style={{ width: "100%", height: 220 }}>
            <ResponsiveContainer>
              <LineChart data={rows} margin={{ left: 20 }}>
                <CartesianGrid stroke="#e5e9ee" vertical={false} />
                <XAxis dataKey="연도" />
                <YAxis yAxisId="l" />
                <YAxis yAxisId="r" orientation="right" />
                <Tooltip formatter={(v: number) => `${fmt(v)}%`} />
                <Legend />
                <Line isAnimationActive={false} yAxisId="l" dataKey="영업이익률" stroke="#1f4e79" strokeWidth={2} dot={{ r: 3 }} connectNulls />
                <Line isAnimationActive={false} yAxisId="r" dataKey="부채비율" stroke="#9aa7b4" strokeWidth={2} dot={{ r: 3 }} connectNulls />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <table>
            <thead>
              <tr>
                <th>연도</th>
                {SERIES.map((s) => <th key={s.key} className="num">{s.key} (억 원)</th>)}
                <th className="num">영업이익률</th><th className="num">부채비율</th><th>기준</th>
              </tr>
            </thead>
            <tbody>
              {data.points.map((p, i) => (
                <tr key={p.year}>
                  <td>{p.year}</td>
                  {SERIES.map((s) => <td key={s.key} className="num">{fmt(rows[i][s.key])}</td>)}
                  <td className="num">{p.영업이익률 === null ? "-" : `${fmt(p.영업이익률)}%`}</td>
                  <td className="num">{p.부채비율 === null ? "-" : `${fmt(p.부채비율)}%`}</td>
                  <td className="small muted">{p.fs_div === "CFS" ? "연결" : "별도"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  );
}
