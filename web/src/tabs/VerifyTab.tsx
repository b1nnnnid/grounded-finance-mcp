import { useState } from "react";
import { api, type Source, type Verification } from "../api";
import type { Selection } from "../App";
import { Highlighted, VerificationTable } from "../Highlighted";
import { errorText } from "../useLoad";

export function VerifyTab({ sel }: { sel: Selection }) {
  const [text, setText] = useState("");
  const [result, setResult] = useState<{ text: string; r: Verification & { source: Source } } | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const fillExample = async () => {
    // 원천 값으로 맞는 문장과 지어낸 숫자를 섞은 예시를 만든다
    try {
      const f = await api.financials(sel.company, sel.year, sel.report, sel.fs);
      const rev = f.accounts.find((a) => a.label === "매출액" && a.which === "current");
      const rate = f.metrics.find((m) => m.label === "영업이익률");
      const fake = rate ? (rate.value + 1.7).toFixed(1) : "12.5"; // 일부러 틀린 값
      const net = f.accounts.find((a) => a.label === "당기순이익" && a.which === "current");
      setText(
        `${sel.company}의 ${sel.year}년 매출액은 ${rev?.amount_kr ?? "-"}입니다. ` +
          `영업이익률은 ${rate?.percent ?? "-"}%로, 일부 보도에서는 ${fake}%로 알려졌습니다. ` +
          (net ? `영업이익이 ${net.amount_kr}이라는 글도 있습니다. ` : "") +
          "시장 점유율은 23.5%입니다.",
      );
    } catch (e) {
      setError(errorText(e));
    }
  };

  const run = async () => {
    setBusy(true);
    setError("");
    try {
      setResult({ text, r: await api.verify(text, sel.company, sel.year, sel.report, sel.fs) });
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div>
      <p className="muted" style={{ marginTop: 12 }}>
        LLM 답변이나 기사 문장을 붙여 넣으면, 문장 속 숫자를 {sel.company} {sel.year} 공시의 원천 값과 대조합니다.
        원천 값을 문장과 같은 자릿수로 반올림했을 때 같으면 일치로 봅니다.
      </p>
      <textarea value={text} onChange={(e) => setText(e.target.value)} placeholder="검증할 문장" />
      <div className="row" style={{ marginTop: 8 }}>
        <button onClick={run} disabled={!text.trim() || busy}>{busy ? "검증 중..." : "검증"}</button>
        <button className="secondary" onClick={fillExample}>예시 문장 넣기</button>
      </div>
      {error && <div className="box error">{error}</div>}
      {result && (
        <>
          <h2>검증 결과</h2>
          <p className={result.r.passed ? "status-pass" : "status-fail"}>
            {result.r.passed ? "모든 숫자가 원천 값과 일치합니다." : `원천에 없는 숫자 ${result.r.unverified.length}개가 있습니다.`}
          </p>
          <div className="box"><Highlighted text={result.text} result={result.r} /></div>
          <VerificationTable result={result.r} />
          <p className="small muted">
            한계: 단위가 없는 숫자(예: 2024, 3개)는 검사하지 않으며, 증가와 감소 방향은 검사하지 않습니다.
          </p>
        </>
      )}
    </div>
  );
}
