import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { api, eokToNumber, type Account } from "../api";
import type { Selection } from "../App";
import { useLoad } from "../useLoad";

const FORMULA: Record<string, string> = {
  영업이익률: "영업이익 / 매출액 x 100",
  부채비율: "부채총계 / 자본총계 x 100",
};
const REPORT_NAME: Record<string, string> = { annual: "사업보고서", half: "반기보고서", q1: "1분기보고서", q3: "3분기보고서" };

export function SummaryTab({ sel }: { sel: Selection }) {
  const { data, error, loading } = useLoad(
    () => api.financials(sel.company, sel.year, sel.report, sel.fs),
    [sel.company, sel.year, sel.report, sel.fs],
  );
  if (loading) return <p className="muted">불러오는 중...</p>;
  if (error) return <div className="box error">{error}</div>;
  if (!data) return null;
  if (!data.ok) return <div className="box">{data.message}</div>;

  const labels = [...new Set(data.accounts.map((a) => a.label))];
  const pick = (label: string, which: Account["which"]) => data.accounts.find((a) => a.label === label && a.which === which);
  const periods = { cur: pick(labels[0], "current")?.period, prev: pick(labels[0], "previous")?.period };
  const chart = ["매출액", "영업이익", "당기순이익"].filter((l) => labels.includes(l)).map((l) => ({
    계정: l,
    [`당기 ${periods.cur ?? ""}`]: pick(l, "current") ? eokToNumber(pick(l, "current")!.amount_eok) : null,
    [`전기 ${periods.prev ?? ""}`]: pick(l, "previous") ? eokToNumber(pick(l, "previous")!.amount_eok) : null,
  }));

  return (
    <div>
      <p className="muted small" style={{ marginTop: 12 }}>
        {data.source.company} {data.source.year} {REPORT_NAME[data.source.report]},{" "}
        {data.source.fs_div === "CFS" ? "연결" : "별도"}재무제표 기준. 원문:{" "}
        <a href={data.source.url} target="_blank" rel="noreferrer">{data.source.rcept_no}</a>
      </p>
      <div className="grid2">
        <div>
          <h2>핵심 계정 (DART 원천 값)</h2>
          <table>
            <thead>
              <tr><th>계정</th><th className="num">당기 {periods.cur}</th><th className="num">전기 {periods.prev}</th></tr>
            </thead>
            <tbody>
              {labels.map((l) => (
                <tr key={l}>
                  <td>{l}</td>
                  {(["current", "previous"] as const).map((w) => {
                    const a = pick(l, w);
                    return (
                      <td key={w} className="num" title={a ? `${a.amount_won}원 / ${a.amount_kr} (근거 ${a.evidence_id})` : ""}>
                        {a ? `${a.amount_eok}억 원` : "-"}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          <p className="small muted">억 원은 원 단위 원천 값을 소수 첫째 자리에서 반올림한 표시입니다. 칸에 마우스를 올리면 원 단위 값이 보입니다.</p>
        </div>
        <div>
          <h2>지표 (서버 코드로 계산)</h2>
          <table>
            <thead><tr><th>지표</th><th className="num">값</th><th>계산</th></tr></thead>
            <tbody>
              {data.metrics.map((m) => (
                <tr key={m.label}>
                  <td>{m.label}</td>
                  <td className="num">{m.percent}%</td>
                  <td className="muted small">{FORMULA[m.label] ?? "(당기 - 전기) / |전기| x 100"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
      <h2>당기와 전기 비교 (억 원)</h2>
      <div style={{ width: "100%", height: 300 }}>
        <ResponsiveContainer>
          <BarChart data={chart} margin={{ left: 20 }}>
            <CartesianGrid stroke="#e5e9ee" vertical={false} />
            <XAxis dataKey="계정" />
            <YAxis tickFormatter={(v: number) => v.toLocaleString("ko-KR")} />
            <Tooltip formatter={(v: number) => `${v.toLocaleString("ko-KR")}억 원`} />
            <Legend />
            <Bar isAnimationActive={false} dataKey={`당기 ${periods.cur ?? ""}`} fill="#1f4e79" />
            <Bar isAnimationActive={false} dataKey={`전기 ${periods.prev ?? ""}`} fill="#9aa7b4" />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
