import { useState } from "react";
import type { Verification, VerifiedSpan } from "./api";

// 답변 문장 안의 숫자를 검증 결과에 따라 밑줄로 표시하고, 누르면 근거를 보여 준다.
export function Highlighted({ text, result }: { text: string; result: Verification }) {
  const [selected, setSelected] = useState<number | null>(null);
  const spans = [
    ...result.verified.map((v) => ({ ...v, pass: true as const })),
    ...result.unverified.map((u) => ({ ...u, pass: false as const })),
  ].sort((a, b) => a.start - b.start);

  const parts: JSX.Element[] = [];
  let pos = 0;
  spans.forEach((s, i) => {
    if (s.start > pos) parts.push(<span key={`t${i}`}>{text.slice(pos, s.start)}</span>);
    parts.push(
      <span
        key={`s${i}`}
        className={`hl ${s.pass ? "pass" : "fail"} ${selected === i ? "selected" : ""}`}
        onClick={() => setSelected(selected === i ? null : i)}
        title={s.pass ? "원천 값과 일치" : "원천 값에 없음"}
      >
        {text.slice(s.start, s.end)}
      </span>,
    );
    pos = s.end;
  });
  if (pos < text.length) parts.push(<span key="end">{text.slice(pos)}</span>);

  const chosen = selected !== null ? spans[selected] : null;
  return (
    <div>
      <div className="answer">{parts}</div>
      <p className="small muted">
        숫자 {spans.length}개 중 {result.verified.length}개는 원천 값과 일치(초록 밑줄), {result.unverified.length}개는
        불일치(빨간 밑줄). 숫자를 누르면 근거가 보입니다.
      </p>
      {chosen && (
        <div className="box small">
          {chosen.pass ? (
            <Evidence span={chosen as VerifiedSpan} />
          ) : (
            <p>
              "{chosen.text}": {chosen.reason && chosen.reason !== "원천 값에 없음"
                ? chosen.reason
                : "이번 조회에서 도구가 돌려준 원천 값 어디에도 없습니다."}
            </p>
          )}
        </div>
      )}
    </div>
  );
}

function Evidence({ span }: { span: VerifiedSpan }) {
  return (
    <table>
      <tbody>
        <tr><th>답변 표기</th><td>{span.text}</td></tr>
        <tr><th>근거</th><td>{span.evidence_id} {span.label}</td></tr>
        <tr><th>출처</th><td>{span.calc ? "원천 값으로 서버 코드가 계산" : "DART 주요계정 원천 값"}</td></tr>
        <tr><th>공시 원문</th><td><a href={span.source_url} target="_blank" rel="noreferrer">{span.source_url}</a></td></tr>
      </tbody>
    </table>
  );
}

export function VerificationTable({ result }: { result: Verification }) {
  const rows = [
    ...result.verified.map((v) => ({ ...v, pass: true })),
    ...result.unverified.map((u) => ({ ...u, pass: false, evidence_id: "", label: u.reason ?? "" })),
  ].sort((a, b) => a.start - b.start);
  return (
    <table>
      <thead><tr><th>답변 속 숫자</th><th>결과</th><th>대조한 근거</th></tr></thead>
      <tbody>
        {rows.map((r, i) => (
          <tr key={i}>
            <td>{r.text}</td>
            <td className={r.pass ? "status-pass" : "status-fail"}>
              {r.pass ? "일치" : r.label && r.label !== "원천 값에 없음" ? "다른 계정의 값" : "원천에 없음"}
            </td>
            <td className={r.pass ? "" : "small"}>{r.pass ? `${r.evidence_id} ${r.label}` : r.label || "-"}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}
