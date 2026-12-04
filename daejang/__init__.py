"""대장읽기: 주소 한 줄로 건축물대장을 읽어 광고 문구와 다른 곳만 짚는 핵심 로직.

함수 경계(빌더 꼴에 얹기 쉽게): resolve_address -> fetch_ledger -> summarize -> compare_claim.
LLM 은 쓰지 않는다.
"""
from .address import resolve_address, load_table
from .ledger import fetch_ledger
from .summary import summarize
from .compare import compare_claim

__all__ = ["resolve_address", "load_table", "fetch_ledger", "summarize", "compare_claim"]
