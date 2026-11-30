"""OpenAI 연결 점검: 키가 어디서 읽히는지, 실제 호출이 되는지, 실패하면 정확한 원인을 보여 준다.

실행: python scripts/check_openai.py
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
shell_key = os.environ.get("OPENAI_API_KEY")

from dotenv import dotenv_values, load_dotenv  # noqa: E402

file_key = dotenv_values(ROOT / ".env").get("OPENAI_API_KEY")
load_dotenv(ROOT / ".env", override=True)
key = os.environ.get("OPENAI_API_KEY", "")


def mask(k):
    return "(없음)" if not k else f"{k[:7]}...{k[-4:]} (길이 {len(k)})"


print("1. 키 확인")
print("   .env 파일의 키      :", mask(file_key))
print("   실행 전 시스템 변수 :", mask(shell_key))
if shell_key and file_key and shell_key != file_key:
    print("   -> 시스템 환경 변수에 다른 키가 있습니다. 서버는 이제 .env 값을 우선 씁니다.")
if key != key.strip():
    print("   -> 키 앞뒤에 공백이 있습니다.")
if key and not key.startswith("sk-"):
    print("   -> 키가 sk-로 시작하지 않습니다. 복사가 잘못됐을 수 있습니다.")
if not key:
    sys.exit("   -> 키가 없습니다. .env에 OPENAI_API_KEY=sk-... 형식으로 넣으세요.")

print("2. 호출 확인")
import openai  # noqa: E402

print("   openai 패키지 버전:", openai.__version__)
client = openai.OpenAI()
model_emb = os.getenv("EMBEDDING_MODEL", "text-embedding-3-small")
model_llm = os.getenv("LLM_MODEL", "gpt-4o-mini")
try:
    r = client.embeddings.create(model=model_emb, input=["연결 확인"])
    print(f"   임베딩({model_emb}) 성공: 차원 {len(r.data[0].embedding)}")
    r = client.chat.completions.create(model=model_llm, messages=[{"role": "user", "content": "OK라고만 답하세요."}], max_tokens=5)
    print(f"   채팅({model_llm}) 성공: {r.choices[0].message.content!r}")
    print("모두 정상입니다.")
except openai.AuthenticationError as e:
    print("   실패: 인증 오류. 키가 틀렸거나 삭제된 키입니다.\n  ", e)
except openai.RateLimitError as e:
    if "insufficient_quota" in str(e):
        print("   실패: 크레딧 부족. platform.openai.com > Settings > Billing에서 결제 수단 등록과 크레딧 충전이 필요합니다.\n  ", e)
    else:
        print("   실패: 호출 한도 초과. 잠시 뒤 다시 시도하세요.\n  ", e)
except openai.PermissionDeniedError as e:
    print("   실패: 권한 없음. 프로젝트 키의 권한(Restricted)이나 모델 접근 권한을 확인하세요.\n  ", e)
except openai.NotFoundError as e:
    print("   실패: 모델을 찾지 못함. 이 프로젝트에서 해당 모델을 쓸 수 있는지 확인하세요.\n  ", e)
except openai.APIConnectionError as e:
    print("   실패: 연결 오류. 네트워크, 프록시, 백신의 HTTPS 검사를 확인하세요.\n  ", repr(e.__cause__ or e))
