import { useState } from "react";
import { api, type AskResult, type Config } from "../api";
import type { Selection } from "../App";
import { Highlighted, VerificationTable } from "../Highlighted";
import { errorText } from "../useLoad";

const EXAMPLES = [
  "영업이익이 전년보다 줄었다면 그 이유는 무엇인가요?",
  "영업이익률과 부채비율을 알려 주세요.",
  "회사가 밝힌 환율 위험과 대응 방법은 무엇인가요?",
];
const TOOL_NAME: Record<string, string> = {
  get_key_financials: "재무 수치 조회 (DART 원천)",
  search_filings: "공시 원문 검색 (RAG)",
  list_disclosures: "공시 목록 조회",
  search_knowledge: "용어 지식베이스 검색",
  verify_answer: "답변 숫자 검증",
};

export function AskTab({ sel, config }: { sel: Selection; config: Config | null }) {
  const [q, setQ] = useState(EXAMPLES[0]);
  const [res, setRes] = useState<AskResult | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const ask = async () => {
    setBusy(true);
    setError("");
    setRes(null);
    try {
      setRes(await api.ask(q, sel.company, sel.year));
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <p className="muted" style={{ marginTop: 12 }}>
        LLM이 도구로 원천 숫자와 공시 원문을 받아 답합니다. 서버가 답변 숫자를 자동으로 검증하고, 원천에 없는 숫자가 있으면
        한 번 다시 쓰게 합니다. 그래도 맞지 않으면 답변을 보류합니다. 원문 근거를 쓰려면 원문 검색 탭에서 사업보고서를 먼저 색인하세요.
      </p>
      {config?.llm === "scripted" && (
        <div className="box small">오프라인 테스트 모드입니다. 실제 LLM 대신 정해진 순서로 동작하는 가짜 LLM이 답하며, 재작성 흐름을 보여 주려고 첫 초안에 지어낸 숫자를 하나 넣습니다.</div>
      )}
      <div className="row">
        <input style={{ flex: 1, minWidth: 320 }} value={q} onChange={(e) => setQ(e.target.value)} onKeyDown={(e) => e.key === "Enter" && ask()} />
        <button onClick={ask} disabled={!q.trim() || busy}>{busy ? "답변 생성 중..." : "질문"}</button>
      </div>
      <div className="small" style={{ marginTop: 6 }}>
        예시:{" "}
        {EXAMPLES.map((e, i) => (
          <span key={e}>
            <button className="linkbtn" onClick={() => setQ(e)}>{e}</button>
            {i < EXAMPLES.length - 1 && " / "}
          </span>
        ))}
      </div>
      {error && <div className="box error">{error}</div>}
      {res && res.status !== "error" && (
        <>
          <h2>답변</h2>
          <p className={res.status === "passed" ? "status-pass" : "status-fail"}>
            {res.status === "passed"
              ? `숫자 검증 통과${res.retried ? " (첫 초안에서 원천에 없는 숫자가 나와 한 번 다시 썼습니다)" : ""}`
              : "숫자 검증에 실패해 답변을 보류했습니다. 아래는 보류된 초안입니다."}
          </p>
          <div className="box"><Highlighted text={res.answer} result={res.verification} /></div>
          <VerificationTable result={res.verification} />

          <div className="grid2">
            <div>
              <h2>참고한 공시 원문</h2>
              {res.citations.length === 0 && <p className="muted small">원문 검색 결과가 없습니다.</p>}
              <table>
                <tbody>
                  {res.citations.map((c) => (
                    <tr key={c.cite_id}>
                      <td style={{ width: 44 }}>{c.cite_id}</td>
                      <td>
                        <div className="small muted">{c.section} / 유사도 {c.score} {c.used ? "/ 답변에 인용됨" : ""}</div>
                        <div className="small">{c.content.slice(0, 180)}{c.content.length > 180 ? "..." : ""}</div>
                        <a className="small" href={c.url} target="_blank" rel="noreferrer">원문 보기</a>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div>
              <h2>처리 과정</h2>
              <table>
                <thead><tr><th style={{ width: 44 }}>순서</th><th style={{ width: 130 }}>단계</th><th>입력</th><th style={{ width: 96 }}>결과</th></tr></thead>
                <tbody>
                  {res.trace.map((t, i) => (
                    <tr key={i}>
                      <td>{i + 1}</td>
                      <td>{TOOL_NAME[t.tool] ?? t.tool}</td>
                      <td className="small muted">{Object.entries(t.arguments).map(([k, v]) => `${k}: ${String(v)}`).join(", ") || "-"}</td>
                      <td className={t.ok ? "status-pass" : "status-fail"}>{t.ok ? "성공" : t.tool === "verify_answer" ? "미검증 숫자" : "실패"}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="small muted">모델: {res.model}</p>
            </div>
          </div>
        </>
      )}
      {res?.status === "error" && <div className="box error">{res.message}</div>}
    </div>
  );
}
