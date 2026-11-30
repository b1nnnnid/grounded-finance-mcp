import { useState } from "react";
import { api } from "../api";
import type { Selection } from "../App";
import { useLoad } from "../useLoad";

const KINDS: Record<string, string> = {
  "": "전체", A: "정기공시", B: "주요사항보고", C: "발행공시", D: "지분공시", E: "기타공시", F: "외부감사관련", I: "거래소공시",
};

export function DisclosuresTab({ sel }: { sel: Selection }) {
  const [days, setDays] = useState(90);
  const [kind, setKind] = useState("");
  const [keyword, setKeyword] = useState("");
  const { data, error, loading } = useLoad(() => api.disclosures(sel.company, days, kind), [sel.company, days, kind]);
  const list = (data?.disclosures ?? []).filter((d) => !keyword || d.title.includes(keyword));
  const date = (s: string) => `${s.slice(0, 4)}-${s.slice(4, 6)}-${s.slice(6, 8)}`;

  return (
    <div>
      <div className="row" style={{ marginTop: 12 }}>
        <select value={days} onChange={(e) => setDays(Number(e.target.value))}>
          {[30, 90, 180, 365].map((d) => <option key={d} value={d}>최근 {d}일</option>)}
        </select>
        <select value={kind} onChange={(e) => setKind(e.target.value)}>
          {Object.entries(KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <input placeholder="제목 검색" value={keyword} onChange={(e) => setKeyword(e.target.value)} />
        {data && <span className="muted small">{list.length}건</span>}
      </div>
      {loading && <p className="muted">불러오는 중...</p>}
      {error && <div className="box error">{error}</div>}
      {data && (
        <table>
          <thead><tr><th style={{ width: 110 }}>접수일</th><th>제목</th><th style={{ width: 160 }}>제출인</th></tr></thead>
          <tbody>
            {list.map((d) => (
              <tr key={d.rcept_no}>
                <td>{date(d.date)}</td>
                <td><a href={d.url} target="_blank" rel="noreferrer">{d.title}</a></td>
                <td className="muted">{d.filer}</td>
              </tr>
            ))}
            {list.length === 0 && <tr><td colSpan={3} className="muted">해당 조건의 공시가 없습니다.</td></tr>}
          </tbody>
        </table>
      )}
    </div>
  );
}
