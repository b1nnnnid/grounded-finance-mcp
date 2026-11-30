// 백엔드 REST API 호출과 응답 타입

export type Company = { corp_code: string; corp_name: string; stock_code: string };

export type Account = {
  evidence_id: string; label: string; period: string; which: "current" | "previous";
  value: number; amount_won: string; amount_eok: string; amount_kr: string;
};
export type Metric = { evidence_id: string; label: string; percent: string; value: number };
export type Source = { company: string; year: number; report: string; fs_div: string; rcept_no: string; url: string };
export type Financials = { ok: boolean; message?: string; source: Source; available_fs: string[]; accounts: Account[]; metrics: Metric[] };

export type TrendPoint = {
  year: number; fs_div: string;
  매출액: number | null; 영업이익: number | null; 당기순이익: number | null;
  영업이익률: number | null; 부채비율: number | null;
};

export type Disclosure = { date: string; title: string; filer: string; rcept_no: string; url: string };

export type Span = { text: string; start: number; end: number; reason?: string };
export type VerifiedSpan = Span & { evidence_id: string; label: string; source_url: string; calc?: string | null };
export type Verification = { passed: boolean; verified: VerifiedSpan[]; unverified: Span[]; guide: string };

export type Chunk = {
  rcept_no: string; section: string; content: string; score: number; url: string;
  chunk_index: number; doc_corp_name?: string; doc_report_nm?: string;
};
export type Citation = Chunk & { cite_id: string; used: boolean };
export type TraceItem = { tool: string; arguments: Record<string, unknown>; ok: boolean };
export type AskResult = {
  status: "passed" | "blocked" | "error"; answer: string; retried: boolean; message?: string;
  verification: Verification; trace: TraceItem[]; citations: Citation[]; model: string;
};
export type EvalResult = {
  k: number; cases: number; hit_rate: number; mrr: number; embedding_model: string;
  rows: { question: string; expected_section: string; rank: number | null; top_section: string | null; top_score: number | null }[];
};
export type IndexedDoc = { rcept_no: string; corp_name: string; report_nm: string; chunks: number; embedding_model: string };
export type Config = { offline: boolean; llm: string; embedding: string; vector_store: string; openai_key: boolean };

export class ApiError extends Error {
  status: number;
  candidates?: Company[];
  constructor(status: number, message: string, candidates?: Company[]) {
    super(message);
    this.status = status;
    this.candidates = candidates;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, init);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) {
    const detail = typeof body.detail === "string" ? body.detail : `요청 실패 (${res.status})`;
    throw new ApiError(res.status, detail, body.candidates);
  }
  return body as T;
}

const qs = (params: Record<string, string | number | undefined | null>) =>
  new URLSearchParams(
    Object.entries(params).filter(([, v]) => v !== undefined && v !== null && v !== "").map(([k, v]) => [k, String(v)]),
  ).toString();

const post = <T,>(path: string, body: unknown) =>
  request<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });

export const api = {
  config: () => request<Config>("/api/config"),
  companies: (q: string) => request<{ candidates: Company[] }>(`/api/companies?${qs({ q })}`),
  financials: (company: string, year: number, report: string, fs?: string) =>
    request<Financials>(`/api/financials?${qs({ company, year, report, fs })}`),
  trend: (company: string, end_year: number, years: number, fs?: string) =>
    request<{ company: string; points: TrendPoint[] }>(`/api/trend?${qs({ company, end_year, years, fs })}`),
  disclosures: (company: string, days: number, kind?: string) =>
    request<{ company: string; kinds: Record<string, string>; disclosures: Disclosure[] }>(
      `/api/disclosures?${qs({ company, days, kind })}`),
  verify: (answer: string, company: string, year: number, report: string, fs?: string) =>
    post<Verification & { source: Source }>("/api/verify", { answer, company, year, report, fs }),
  ask: (question: string, company: string, year: number) => post<AskResult>("/api/ask", { question, company, year }),
  ragIndex: (company: string, year: number) => post<IndexedDoc & { sections: number; url: string }>("/api/rag/index", { company, year }),
  ragSearch: (q: string, company: string | undefined, k: number) =>
    request<{ results: Chunk[] }>(`/api/rag/search?${qs({ q, company, k })}`),
  ragDocuments: () => request<{ documents: IndexedDoc[] }>("/api/rag/documents"),
  ragEval: (k: number) => post<EvalResult>("/api/rag/eval", { k }),
};

// 억 원 문자열("34,500.0")을 숫자로. 화면 표시용 변환이며 새 숫자를 계산하지 않는다.
export const eokToNumber = (s: string) => Number(s.replace(/,/g, ""));
export const wonToEok = (v: number | null) => (v === null ? null : Math.round(v / 1e7) / 10);
export const fmt = (v: number | null | undefined, digits = 1) =>
  v === null || v === undefined ? "-" : v.toLocaleString("ko-KR", { minimumFractionDigits: digits, maximumFractionDigits: digits });
