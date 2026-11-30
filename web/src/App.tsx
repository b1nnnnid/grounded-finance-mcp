import { useEffect, useState } from "react";
import { api, ApiError, type Company, type Config } from "./api";
import { SummaryTab } from "./tabs/SummaryTab";
import { TrendTab } from "./tabs/TrendTab";
import { DisclosuresTab } from "./tabs/DisclosuresTab";
import { VerifyTab } from "./tabs/VerifyTab";
import { AskTab } from "./tabs/AskTab";
import { RagTab } from "./tabs/RagTab";

export type Selection = { company: string; year: number; report: string; fs?: string };

const TABS = ["재무 요약", "추이", "공시", "숫자 검증", "AI 질의", "원문 검색"] as const;
const THIS_YEAR = new Date().getFullYear();
const YEARS = Array.from({ length: 8 }, (_, i) => THIS_YEAR - 1 - i);

export default function App() {
  const [config, setConfig] = useState<Config | null>(null);
  const [tab, setTab] = useState<(typeof TABS)[number]>("재무 요약");
  // 한 번 연 탭은 숨기기만 하고 내리지 않는다. 다른 탭에 다녀와도 조회 결과와 입력이 그대로 남는다.
  const [visited, setVisited] = useState<string[]>(["재무 요약"]);
  const open = (t: (typeof TABS)[number]) => {
    setTab(t);
    setVisited((v) => (v.includes(t) ? v : [...v, t]));
  };
  const [sel, setSel] = useState<Selection | null>(null);
  const [query, setQuery] = useState("");
  const [candidates, setCandidates] = useState<Company[]>([]);
  const [error, setError] = useState("");

  useEffect(() => {
    api.config().then((c) => {
      setConfig(c);
      const name = c.offline ? "테스트전자" : "삼성전자";
      setQuery(name);
      setSel({ company: name, year: c.offline ? 2025 : THIS_YEAR - 1, report: "annual" });
    });
  }, []);

  const search = async () => {
    setError("");
    try {
      const { candidates } = await api.companies(query);
      setCandidates(candidates);
      if (candidates.length === 1 && sel) setSel({ ...sel, company: candidates[0].corp_name, fs: undefined });
      if (candidates.length === 0) setError("일치하는 상장사가 없습니다.");
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  };

  return (
    <div className="page">
      <div className="header">
        <div>
          <h1>grounded-finance</h1>
          <p className="desc">공시 숫자는 DART 원천에서 가져오고, LLM은 설명만 합니다. 답변 속 숫자는 원천 값과 대조합니다.</p>
        </div>
        {config && (
          <div className="mode">
            <div>데이터: {config.offline ? "테스트용 가짜 데이터" : "DART 실제 공시"}</div>
            <div>LLM: {config.llm} / 임베딩: {config.embedding} / 저장소: {config.vector_store}</div>
          </div>
        )}
      </div>

      {sel && (
        <div className="controls">
          <div className="field">
            <label>회사</label>
            <div className="row">
              <input value={query} onChange={(e) => setQuery(e.target.value)} onKeyDown={(e) => e.key === "Enter" && search()} />
              <button className="secondary" onClick={search}>찾기</button>
            </div>
          </div>
          {candidates.length > 1 && (
            <div className="field">
              <label>후보 {candidates.length}곳</label>
              <select value={sel.company} onChange={(e) => setSel({ ...sel, company: e.target.value, fs: undefined })}>
                {!candidates.some((c) => c.corp_name === sel.company) && <option value={sel.company}>선택</option>}
                {candidates.map((c) => <option key={c.corp_code} value={c.corp_name}>{c.corp_name} ({c.stock_code})</option>)}
              </select>
            </div>
          )}
          <div className="field">
            <label>사업연도</label>
            <select value={sel.year} onChange={(e) => setSel({ ...sel, year: Number(e.target.value) })}>
              {YEARS.map((y) => <option key={y} value={y}>{y}</option>)}
            </select>
          </div>
          <div className="field">
            <label>보고서</label>
            <select value={sel.report} onChange={(e) => setSel({ ...sel, report: e.target.value })}>
              <option value="annual">사업보고서</option>
              <option value="half">반기보고서</option>
              <option value="q1">1분기보고서</option>
              <option value="q3">3분기보고서</option>
            </select>
          </div>
          <div className="field">
            <label>재무제표</label>
            <select value={sel.fs ?? ""} onChange={(e) => setSel({ ...sel, fs: e.target.value || undefined })}>
              <option value="">자동(연결 우선)</option>
              <option value="CFS">연결</option>
              <option value="OFS">별도</option>
            </select>
          </div>
          <div className="field">
            <label>선택한 회사</label>
            <div style={{ padding: "6px 0" }}><strong>{sel.company}</strong></div>
          </div>
        </div>
      )}
      {error && <div className="box error">{error}</div>}

      <div className="tabs">
        {TABS.map((t) => (
          <button key={t} className={t === tab ? "active" : ""} onClick={() => open(t)}>{t}</button>
        ))}
      </div>

      {sel &&
        TABS.filter((t) => visited.includes(t)).map((t) => (
          <div key={t} style={{ display: t === tab ? "block" : "none" }}>
            {t === "재무 요약" && <SummaryTab sel={sel} />}
            {t === "추이" && <TrendTab sel={sel} />}
            {t === "공시" && <DisclosuresTab sel={sel} />}
            {t === "숫자 검증" && <VerifyTab sel={sel} />}
            {t === "AI 질의" && <AskTab sel={sel} config={config} />}
            {t === "원문 검색" && <RagTab sel={sel} />}
          </div>
        ))}
    </div>
  );
}
