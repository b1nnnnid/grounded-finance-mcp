"""공시 원문 RAG: 사업보고서 본문을 섹션 단위로 나누고, 임베딩해 벡터 저장소에 넣고, 질문과 가까운 문단을 찾는다.

원칙: RAG는 '이유와 배경' 같은 서술 근거만 찾는다. 금액과 비율은 주요계정 API 값만 쓴다.
그래서 원문의 표(TABLE)는 색인에서 뺀다. 숫자가 많은 표가 검색 결과를 차지하지 않게 하기 위해서다.

구성 요소는 환경 변수로 고른다.
- EMBEDDING_PROVIDER: openai(기본, text-embedding-3-small) | hash(테스트용 간이 임베딩, 네트워크 불필요)
- VECTOR_STORE: pgvector(기본, PostgreSQL) | memory(파일에 저장하는 간이 저장소)
"""
from __future__ import annotations

import hashlib
import html
import json
import math
import os
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from .dart_client import CACHE, DartClient, DartError, disclosure_url

# ---------------------------------------------------------------- 원문 파싱

@dataclass
class Section:
    path: str  # 예: "II. 사업의 내용 > 3. 원재료 및 생산설비"
    text: str


_EVENT = re.compile(r"<SECTION-(\d)[^>]*>|<TITLE[^>]*>(.*?)</TITLE>", re.S)
_TABLE = re.compile(r"<TABLE.*?</TABLE>", re.S | re.I)
_TAG = re.compile(r"<[^>]+>")
_COMMENT = re.compile(r"<!--.*?-->", re.S)


def _clean(fragment: str) -> str:
    text = _TAG.sub(" ", fragment)
    return re.sub(r"\s+", " ", html.unescape(text)).strip()


def parse_filing(xml: str) -> list[Section]:
    """DART 원문 XML에서 섹션 제목 경로와 본문 텍스트를 뽑는다. 표는 뺀다."""
    xml = _TABLE.sub(" ", _COMMENT.sub(" ", xml))
    events = list(_EVENT.finditer(xml))
    titles: dict[int, str] = {}
    level = 1
    sections: list[Section] = []
    for i, ev in enumerate(events):
        if ev.group(1):
            level = int(ev.group(1))
            continue
        titles[level] = _clean(ev.group(2))
        for deeper in [k for k in titles if k > level]:
            del titles[deeper]
        end = events[i + 1].start() if i + 1 < len(events) else len(xml)
        body = _clean(xml[ev.end():end])
        if len(body) >= 20:
            path = " > ".join(titles[k] for k in sorted(titles))
            sections.append(Section(path, body))
    return sections


def chunk_sections(sections: list[Section], size: int = 700, overlap: int = 1) -> list[dict]:
    """문장 단위로 size 글자 안팎까지 묶는다. 앞 덩어리의 마지막 문장 overlap개를 다음 덩어리에 겹쳐 둔다."""
    chunks = []
    for sec in sections:
        sentences = [s.strip() for s in re.split(r"(?<=[.다요])\s+", sec.text) if s.strip()]
        buf: list[str] = []
        for s in sentences:
            if buf and sum(len(x) for x in buf) + len(s) > size:
                chunks.append({"section": sec.path, "content": " ".join(buf)})
                buf = buf[-overlap:] if overlap else []
            buf.append(s)
        if buf:
            chunks.append({"section": sec.path, "content": " ".join(buf)})
    for i, c in enumerate(chunks):
        c["chunk_index"] = i
    return chunks


# ---------------------------------------------------------------- 임베딩

class HashEmbedder:
    """테스트용 간이 임베딩: 글자 2-gram을 해시해 고정 길이 벡터로 만든다. 의미를 이해하지 못하며, 네트워크 없이 흐름을 확인하는 용도다."""
    name = "hash-bigram-256"
    dim = 256

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for t in texts:
            v = [0.0] * self.dim
            t = re.sub(r"\s+", "", t)
            for i in range(len(t) - 1):
                h = int(hashlib.md5(t[i:i + 2].encode()).hexdigest()[:8], 16)
                v[h % self.dim] += 1.0
            n = math.sqrt(sum(x * x for x in v)) or 1.0
            out.append([x / n for x in v])
        return out


class OpenAIEmbedder:
    name = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
    dim = 1536

    def __init__(self):
        from openai import OpenAI
        self.client = OpenAI()

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for i in range(0, len(texts), 64):
            res = self.client.embeddings.create(model=self.name, input=texts[i:i + 64])
            out.extend(d.embedding for d in res.data)
        return out


# ---------------------------------------------------------------- 저장소

class MemoryStore:
    """간이 벡터 저장소. data/cache/memory_store.json 에 저장한다(Docker 없이 실행할 때용)."""

    def __init__(self, path: Path | None = None):
        self.path = path or (CACHE / "memory_store.json")
        self.docs: dict[str, dict] = {}
        self.chunks: list[dict] = []
        if self.path.exists():
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self.docs, self.chunks = data["docs"], data["chunks"]

    def _save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps({"docs": self.docs, "chunks": self.chunks}, ensure_ascii=False), encoding="utf-8")

    def upsert_document(self, doc: dict, chunks: list[dict], vectors: list[list[float]]):
        self.chunks = [c for c in self.chunks if c["rcept_no"] != doc["rcept_no"]]
        self.docs[doc["rcept_no"]] = doc
        for c, v in zip(chunks, vectors):
            self.chunks.append({**c, "rcept_no": doc["rcept_no"], "corp_code": doc["corp_code"], "embedding": v})
        self._save()

    def search(self, vector: list[float], k: int, corp_code: str | None = None) -> list[dict]:
        scored = []
        for c in self.chunks:
            if corp_code and c["corp_code"] != corp_code:
                continue
            score = sum(a * b for a, b in zip(vector, c["embedding"]))  # 벡터가 정규화되어 있어 내적 = 코사인 유사도
            scored.append((score, c))
        scored.sort(key=lambda x: -x[0])
        return [{**{k2: v for k2, v in c.items() if k2 != "embedding"}, "score": round(s, 4),
                 **{f"doc_{k2}": v for k2, v in self.docs[c["rcept_no"]].items() if k2 in ("corp_name", "report_nm")}}
                for s, c in scored[:k]]

    def documents(self) -> list[dict]:
        return [{**d, "chunks": sum(1 for c in self.chunks if c["rcept_no"] == r)} for r, d in self.docs.items()]


class PgVectorStore:
    """PostgreSQL + pgvector 저장소. 문서 표와 문단 표를 나누고, 코사인 거리로 검색한다."""

    def __init__(self, dsn: str, dim: int):
        import psycopg
        from pgvector.psycopg import register_vector
        self.dim = dim
        self.conn = psycopg.connect(dsn, autocommit=True)
        self.conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        register_vector(self.conn)
        self.conn.execute("""
            CREATE TABLE IF NOT EXISTS filing_documents (
                rcept_no TEXT PRIMARY KEY,
                corp_code TEXT NOT NULL,
                corp_name TEXT NOT NULL,
                report_nm TEXT NOT NULL,
                rcept_dt TEXT,
                embedding_model TEXT NOT NULL,
                indexed_at TIMESTAMPTZ DEFAULT now()
            )""")
        self.conn.execute(f"""
            CREATE TABLE IF NOT EXISTS filing_chunks (
                id BIGSERIAL PRIMARY KEY,
                rcept_no TEXT NOT NULL REFERENCES filing_documents(rcept_no) ON DELETE CASCADE,
                corp_code TEXT NOT NULL,
                chunk_index INT NOT NULL,
                section TEXT NOT NULL,
                content TEXT NOT NULL,
                embedding vector({dim}) NOT NULL
            )""")
        self.conn.execute("CREATE INDEX IF NOT EXISTS filing_chunks_corp_idx ON filing_chunks (corp_code)")
        self.conn.execute("CREATE INDEX IF NOT EXISTS filing_chunks_hnsw_idx ON filing_chunks USING hnsw (embedding vector_cosine_ops)")
        row = self.conn.execute(
            "SELECT atttypmod FROM pg_attribute WHERE attrelid = 'filing_chunks'::regclass AND attname = 'embedding'").fetchone()
        if row and row[0] != dim:
            raise RuntimeError(f"저장소의 벡터 차원({row[0]})과 임베딩 차원({dim})이 다릅니다. 임베딩 모델을 바꿨다면 filing_* 표를 지우고 다시 색인하세요.")

    def upsert_document(self, doc: dict, chunks: list[dict], vectors: list[list[float]]):
        import numpy as np
        with self.conn.transaction():
            self.conn.execute("DELETE FROM filing_documents WHERE rcept_no = %s", (doc["rcept_no"],))
            self.conn.execute(
                "INSERT INTO filing_documents (rcept_no, corp_code, corp_name, report_nm, rcept_dt, embedding_model) VALUES (%s,%s,%s,%s,%s,%s)",
                (doc["rcept_no"], doc["corp_code"], doc["corp_name"], doc["report_nm"], doc.get("rcept_dt"), doc["embedding_model"]))
            with self.conn.cursor() as cur:
                cur.executemany(
                    "INSERT INTO filing_chunks (rcept_no, corp_code, chunk_index, section, content, embedding) VALUES (%s,%s,%s,%s,%s,%s)",
                    [(doc["rcept_no"], doc["corp_code"], c["chunk_index"], c["section"], c["content"], np.array(v, dtype=np.float32))
                     for c, v in zip(chunks, vectors)])

    def search(self, vector: list[float], k: int, corp_code: str | None = None) -> list[dict]:
        import numpy as np
        q = np.array(vector, dtype=np.float32)
        sql = """SELECT c.rcept_no, c.corp_code, c.chunk_index, c.section, c.content,
                        1 - (c.embedding <=> %s) AS score, d.corp_name, d.report_nm
                 FROM filing_chunks c JOIN filing_documents d USING (rcept_no)"""
        params: list = [q]
        if corp_code:
            sql += " WHERE c.corp_code = %s"
            params.append(corp_code)
        sql += " ORDER BY c.embedding <=> %s LIMIT %s"
        params += [q, k]
        rows = self.conn.execute(sql, params).fetchall()
        return [{"rcept_no": r[0], "corp_code": r[1], "chunk_index": r[2], "section": r[3], "content": r[4],
                 "score": round(float(r[5]), 4), "doc_corp_name": r[6], "doc_report_nm": r[7]} for r in rows]

    def documents(self) -> list[dict]:
        rows = self.conn.execute("""SELECT d.rcept_no, d.corp_code, d.corp_name, d.report_nm, d.rcept_dt, d.embedding_model,
                                           count(c.id) FROM filing_documents d LEFT JOIN filing_chunks c USING (rcept_no)
                                    GROUP BY d.rcept_no ORDER BY d.indexed_at DESC""").fetchall()
        return [{"rcept_no": r[0], "corp_code": r[1], "corp_name": r[2], "report_nm": r[3], "rcept_dt": r[4],
                 "embedding_model": r[5], "chunks": r[6]} for r in rows]


# ---------------------------------------------------------------- RAG 파이프라인

class FilingRAG:
    def __init__(self, client: DartClient, embedder, store):
        self.client, self.embedder, self.store = client, embedder, store

    def index_annual_report(self, company: dict, year: int) -> dict:
        report = self.client.latest_annual_report(company["corp_code"], year)
        if report is None:
            raise DartError(f"{company['corp_name']}의 {year}년 사업보고서를 찾지 못했습니다.")
        xml = self.client.document(report["rcept_no"])
        sections = parse_filing(xml)
        chunks = chunk_sections(sections)
        if not chunks:
            raise DartError("원문에서 본문을 추출하지 못했습니다.")
        vectors = self.embedder.embed([f"{c['section']}\n{c['content']}" for c in chunks])
        doc = {"rcept_no": report["rcept_no"], "corp_code": company["corp_code"], "corp_name": company["corp_name"],
               "report_nm": report["report_nm"].strip(), "rcept_dt": report.get("rcept_dt"),
               "embedding_model": self.embedder.name}
        self.store.upsert_document(doc, chunks, vectors)
        return {**doc, "sections": len(sections), "chunks": len(chunks), "url": disclosure_url(report["rcept_no"])}

    def search(self, query: str, corp_code: str | None = None, k: int = 4) -> list[dict]:
        vec = self.embedder.embed([query])[0]
        hits = self.store.search(vec, k, corp_code)
        for h in hits:
            h["url"] = disclosure_url(h["rcept_no"])
        return hits

    def evaluate(self, cases: list[dict], resolve, k: int = 3) -> dict:
        """검색 평가: 질문마다 '정답이 들어 있어야 할 섹션' 키워드를 정해 두고, 상위 k개 안에 들어오는지 본다."""
        rows, hits, rr = [], 0, 0.0
        for case in cases:
            corp = resolve(case["company"])["corp_code"]
            results = self.search(case["question"], corp, k)
            rank = next((i + 1 for i, r in enumerate(results) if case["expected_section"] in r["section"]), None)
            hits += rank is not None
            rr += 1 / rank if rank else 0
            rows.append({"question": case["question"], "expected_section": case["expected_section"],
                         "rank": rank, "top_section": results[0]["section"] if results else None,
                         "top_score": results[0]["score"] if results else None})
        n = len(cases) or 1
        return {"k": k, "cases": len(cases), "hit_rate": round(hits / n, 3), "mrr": round(rr / n, 3),
                "embedding_model": self.embedder.name, "rows": rows}


_RAG: FilingRAG | None = None


def make_embedder():
    return HashEmbedder() if os.getenv("EMBEDDING_PROVIDER", "openai") == "hash" else OpenAIEmbedder()


def make_store(dim: int):
    if os.getenv("VECTOR_STORE", "pgvector") == "memory":
        return MemoryStore()
    dsn = os.getenv("DATABASE_URL", "postgresql://gfm:gfm@localhost:5432/gfm")
    return PgVectorStore(dsn, dim)


def get_rag() -> FilingRAG:
    global _RAG
    if _RAG is None:
        emb = make_embedder()
        _RAG = FilingRAG(DartClient(), emb, make_store(emb.dim))
    return _RAG


def load_eval_cases(path: Path | None = None) -> list[dict]:
    path = path or Path(__file__).resolve().parents[2] / "data" / "rag_eval.json"
    return json.loads(path.read_text(encoding="utf-8"))["cases"]


__all__ = ["Section", "parse_filing", "chunk_sections", "HashEmbedder", "OpenAIEmbedder",
           "MemoryStore", "PgVectorStore", "FilingRAG", "get_rag", "load_eval_cases", "asdict"]
