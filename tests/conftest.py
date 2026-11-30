import os
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
# 테스트는 네트워크 없이 가짜 데이터, 간이 임베딩, 파일 저장소, 가짜 LLM으로 돈다
os.environ["DART_OFFLINE"] = "1"
os.environ["EMBEDDING_PROVIDER"] = "hash"
os.environ["VECTOR_STORE"] = "memory"
os.environ["LLM_PROVIDER"] = "scripted"
os.environ["GFM_CACHE_DIR"] = tempfile.mkdtemp(prefix="gfm-test-")
