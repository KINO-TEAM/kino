"""개발용 토큰을 출력한다. ./kino token이 실행하며 DB 설정은 읽지 않는다."""

import sys
from uuid import UUID

from restaurant.access.public import dev_tokens

tokens = dev_tokens()
if tokens is None:
    sys.exit("KINO_ENV=development가 아니에요. ./kino token으로 실행하세요.")
print(tokens.issue(UUID(sys.argv[1])))
