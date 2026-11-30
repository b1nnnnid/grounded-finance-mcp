import { useEffect, useState } from "react";
import { api, type Chunk, type EvalResult, type IndexedDoc } from "../api";
import type { Selection } from "../App";
import { errorText } from "../useLoad";

export function RagTab({ sel }: { sel: Selection }) {
  const [docs, setDocs] = useState<IndexedDoc[]>([]);
  const [indexMsg, setIndexMsg] = useState("");
  const [q, setQ] = useState("영업이익이 줄어든 이유");
  const [k, setK] = useState(5);
  const [onlyThis, setOnlyThis] = useState(true);
  const [hits, setHits] = useState<Chunk[] | null>(null);
  const [evalK, setEvalK] = useState(3);
  const [ev, setEv] = useState<EvalResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState("");

  const loadDocs = () => api.ragDocuments().then((d) => setDocs(d.documents)).catch((e) => setError(errorText(e)));
  useEffect(() => {
    loadDocs();
  }, []);

  const wrap = (name: string, fn: () => Promise<void>) => async () => {
    setBusy(name);
    setError("");
    try {
      await fn();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy("");
    }
  };

  const index = wrap("index", async () => {
    const r = await api.ragIndex(sel.company, sel.year);
    setIndexMsg(`${r.report_nm}: 섹션 ${r.sections}개, 문단 ${r.chunks}개를 색인했습니다 (${r.embedding_model}).`);
    await loadDocs();
  });
  const search = wrap("search", async () => setHits((await api.ragSearch(q, onlyThis ? sel.company : undefined, k)).results));
  const runEval = wrap("eval", async () => setEv(await api.ragEval(evalK)));

  return (
    <div>
      <h2>1. 사업보고서 원문 색인</h2>
      <p className="muted small">
        DART에서 {sel.company}의 {sel.year}년 사업보고서 원문을 받아 섹션별로 나누고, 표는 빼고 문단만 임베딩해 벡터 저장소에 넣습니다.
        숫자는 원문이 아니라 주요계정 API에서만 가져오기 때문입니다.
      </p>
      <button onClick={index} disabled={busy !== ""}>{busy === "index" ? "색인 중..." : `${sel.company} ${sel.year} 사업보고서 색인`}</button>
      {indexMsg && <p className="small">{indexMsg}</p>}
      <table>
        <thead><tr><th>회사</th><th>보고서</th><th className="num">문단 수</th><th>임베딩 모델</th><th>원문</th></tr></thead>
        <tbody>
          {docs.map((d) => (
            <tr key={d.rcept_no}>
              <td>{d.corp_name}</td><td>{d.report_nm}</td><td className="num">{d.chunks}</td>
              <td className="small muted">{d.embedding_model}</td>
              <td><a href={`https://dart.fss.or.kr/dsaf001/main.do?rcpNo=${d.rcept_no}`} target="_blank" rel="noreferrer">{d.rcept_no}</a></td>
            </tr>
          ))}
          {docs.length === 0 && <tr><td colSpan={5} className="muted">아직 색인한 문서가 없습니다.</td></tr>}
        </tbody>
      </table>

      <h2>2. 원문 검색</h2>
      <div className="row">
        <input style={{ flex: 1, minWidth: 280 }} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && search()} />
        <select value={k} onChange={(e) => setK(Number(e.target.value))}>
          {[3, 5, 10].map((n) => <option key={n} value={n}>상위 {n}개</option>)}
        </select>
        <label className="row small"><input type="checkbox" checked={onlyThis} onChange={(e) => setOnlyThis(e.target.checked)} />{sel.company}만</label>
        <button onClick={search} disabled={!q.trim() || busy !== ""}>검색</button>
      </div>
      {hits && (
        <table>
          <thead><tr><th style={{ width: 44 }}>순위</th><th className="num" style={{ width: 70 }}>유사도</th><th>섹션과 문단</th></tr></thead>
          <tbody>
            {hits.map((h, i) => (
              <tr key={`${h.rcept_no}-${h.chunk_index}`}>
                <td>{i + 1}</td>
                <td className="num">{h.score.toFixed(3)}</td>
                <td>
                  <div className="small muted">{h.doc_corp_name} / {h.section}</div>
                  <div className="small">{h.content}</div>
                </td>
              </tr>
            ))}
            {hits.length === 0 && <tr><td colSpan={3} className="muted">결과가 없습니다. 먼저 색인하세요.</td></tr>}
          </tbody>
        </table>
      )}

      <h2>3. 검색 평가</h2>
      <p className="muted small">
        질문마다 정답이 들어 있어야 할 섹션을 미리 정해 두고(data/rag_eval.json), 상위 k개 결과 안에 그 섹션이 나오는지 셉니다.
        적중률은 상위 k개 안에 정답 섹션이 있는 질문의 비율, MRR은 정답이 처음 나온 순위의 역수 평균입니다.
      </p>
      <div className="row">
        <select value={evalK} onChange={(e) => setEvalK(Number(e.target.value))}>
          {[1, 3, 5].map((n) => <option key={n} value={n}>k = {n}</option>)}
        </select>
        <button onClick={runEval} disabled={busy !== ""}>{busy === "eval" ? "평가 중..." : "평가 실행"}</button>
      </div>
      {ev && (
        <>
          <table style={{ width: "auto" }}>
            <tbody>
              <tr><th>질문 수</th><td className="num">{ev.cases}</td><th>적중률 (상위 {ev.k})</th><td className="num">{(ev.hit_rate * 100).toFixed(1)}%</td>
                <th>MRR</th><td className="num">{ev.mrr.toFixed(3)}</td><th>임베딩</th><td className="small">{ev.embedding_model}</td></tr>
            </tbody>
          </table>
          <table>
            <thead><tr><th>질문</th><th>정답 섹션</th><th className="num">정답 순위</th><th>1위로 나온 섹션</th></tr></thead>
            <tbody>
              {ev.rows.map((r) => (
                <tr key={r.question}>
                  <td>{r.question}</td><td>{r.expected_section}</td>
                  <td className={`num ${r.rank ? "" : "status-fail"}`}>{r.rank ?? "없음"}</td>
                  <td className="small muted">{r.top_section ?? "-"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
      {error && <div className="box error">{error}</div>}
    </div>
  );
}
