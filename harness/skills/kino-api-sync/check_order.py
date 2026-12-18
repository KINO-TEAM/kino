"""Compare the named success type for POST /orders. No HTTP requests or writes."""

import re
from pathlib import Path


def compare(contract: str, client: str, mock: str) -> int:
    declarations = {
        "계약": (contract, r"`POST /v1/stores/\{store_id\}/orders` *\|[^|\n]*\| *`201` +(\w+) *\|"),
        "클라이언트 선언": (client, r"\bcreateOrder\([^)]*\):\s*Promise<(\w+)>"),
        "클라이언트 요청": (client, r"""request<(\w+)>\(\s*["']/orders["']\s*,"""),
        "Mock 생성 함수": (mock, r"\bfunction createOrder\([^)]*\):\s*(\w+)\s*\{"),
    }
    types = set()
    for name, (text, pattern) in declarations.items():
        matches = list(re.finditer(pattern, text))
        if len(matches) != 1:
            print(f"{name}에서 선언 {len(matches)}개 발견. 직접 확인 필요")
            return 2
        match = matches[0]
        line = text.count("\n", 0, match.start()) + 1
        print(f"{name} {line}행  {match[1]}")
        types.add(match[1])
    if len(types) != 1:
        print("주문 생성 응답 타입 불일치. 성공 응답과 재시도 저장 필드를 검토하세요.")
        return 1
    print("타입 이름 일치. 실제 필드는 별도 검증하세요.")
    return 0


def check_files(root: Path) -> int:
    api = root / "apps/web/src/shared/api"
    try:
        return compare(
            (root / "docs/contracts/menu-orders-v1-draft.md").read_text(encoding="utf-8"),
            (api / "client.ts").read_text(encoding="utf-8"),
            (api / "mock/server.ts").read_text(encoding="utf-8"),
        )
    except (OSError, UnicodeError) as error:
        print(f"계약 또는 웹 파일을 읽을 수 없습니다. {type(error).__name__}")
        return 2


if __name__ == "__main__":
    raise SystemExit(check_files(Path(__file__).resolve().parents[3]))
