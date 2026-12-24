# Windows POS · 독립 창과 비서가 같은 주문을 다루는 방법

[ADR-023](../decisions/ADR-023-electron-pos.md)에서 Electron과 독립 창 방향을 결정했다. 아래 배치와 수치는 검증할 설계안이다. 구현 순서와 보류 조건은 [Git 작업표](../../tasks/backlog.json)의 DESK-01~04를 따른다.

[담당·시험 결정](../decisions/ADR-025-windows-practice.md)과 [DESK-01 Windows 시험 절차](desk-01-readiness.md)를 따른다.

## 현재 출발점

[App](../../apps/web/src/App.tsx)이 주문서·활성 창·선택을 한 화면 안에서 관리한다. [OrderWindow](../../apps/web/src/pos/OrderWindow.tsx)는 브라우저 영역 안에서만 이동한다. [연습 진입점](../../apps/web/src/main.tsx)을 각 창에서 실행하면 매번 다른 메모리 서버와 예시 주문이 생긴다. [KinoDock](../../apps/web/src/pos/KinoDock.tsx)의 단축 명령과 [선택 참조](../../apps/web/src/pos/assistantFocus.tsx)는 로컬 범위다.

[MCP-01](../contracts/local-assistant-tools.md)은 프로세스 내부의 메뉴 단건 조회다. [AFT-01](aft-01-offline.md)은 선택 주문·최근 접수·주방 부하의 합성 조회다. 운영 MCP 서버, 실제 모델, 독립 창과의 연결은 남아 있다.

## 창과 데이터 소유권

```mermaid
flowchart LR
  subgraph Desktop["KINO Desktop"]
    UI["React 업무 창"] <-->|"제한된 preload IPC"| Main["Electron Main · 창과 세션"]
    Chat["비서 창"] <-->|"대상 별칭과 제안"| Main
  end
  Main -->|REST| API["Core API"]
  Main <-->|"최소 맥락과 응답"| Agent["LangGraph 단일 비서"]
  Agent -->|"허용된 MCP"| API
  API --> S["동일 Application Service"]
  S --> DB[(PostgreSQL)]
  S -.->|"커밋 후 변경 알림"| Main
  Bridge["독립 KINO Bridge"] <-->|"등록 기기 계약"| API
  Bridge <--> Adapters["장치와 허용된 외부 Adapter"]
```

- 메인 창은 장부와 분리 가능한 오더 대기창을 제공한다. 주문 작성·수정, 전화 대기, 비서는 별도 창으로 이동할 수 있다. 주문서를 닫으면 장부와 대기창으로 돌아간다. 상세 창을 다시 열지 않는다. 주문마다 새 프로세스를 무제한 만들지 않고 주문서 탭과 창을 재사용한다.
- 메뉴·재고·매출은 메인 화면에서, 확인은 해당 업무 창에서 연다. 비서의 항상 위 표시는 선택 사항이다. 창 종류별 크기·위치만 기기에 저장하고 모니터 제거·배율 변경 시 보이는 영역으로 복구한다. 고객 정보와 주문서는 위치 설정에 넣지 않는다.
- Main은 허용된 창과 세션, 활성 업무 대상, 요청 번호를 관리한다. 초안마다 편집 소유 창 하나와 개정 번호를 둔다. 창 이동은 소유권을 넘긴 뒤에만 완료한다. 저장 전 초안이 있는 창은 닫기 전에 확인한다. 비정상 종료 시 유실 가능성을 알리고 저장 성공으로 표시하지 않는다.
- 연습 모드는 세션당 Mock 하나와 알림 발행자 하나를 공유한다. 실서비스는 Core가 주문 원장과 권한을 소유한다. 연습 빌드에서 운영 연결을 차단한다. 주방에는 필요한 주문 항목만 전달한다. KDS와 모바일 알람은 Desktop 창의 수명에 의존하지 않는다.

## 도구 동기화는 네 가지를 따로 검증한다

| 기준        | 동작과 실패 시 처리                                                                                                                                                                                                                                                                                                                           |
| ----------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 업무 기능   | [REST](../../apps/core-api/src/core_api/rest/catalog.py)와 [MCP](../../apps/core-api/src/core_api/mcp/menu.py)의 메뉴 조회가 같은 CatalogService를 호출한다. 동일 권한·버전에서 값과 오류 의미를 비교한다. 도구 이름·버전·허용 필드·권한·확인 요건을 명시하고 계약 변경은 양쪽 테스트로 검출한다. GUI 버튼은 자동으로 도구에 등록하지 않는다. |
| 업무 데이터 | 저장 전 초안과 확정 주문을 구분한다. 커밋 후 매장별 변경 알림은 재조회 단서다. 이전 버전·중복 이벤트는 무시하고 누락·재접속 시 권한을 확인해 Core에서 다시 읽는다. 화면별로 원장을 복제하지 않는다. 운영 전송 방식은 D07과 함께 검토한다.                                                                                                     |
| 사용자 맥락 | [기존 맥락 계약](agent-context.md)에 따라 질문 시 마지막 업무 창·선택 줄·화면 세대·초안 개정·주문 버전을 고정한다. 비서 입력창으로 이동해도 마지막 업무 대상을 유지한다. 주문 번호만 있고 영업일이 불분명하면 다시 묻는다.                                                                                                                    |
| 실행 결과   | 요청 번호와 창·대상·세션·버전이 일치할 때만 제안을 표시한다. 사용자 편집, 창 교체, 권한 회수 시 늦은 제안을 폐기한다. 이미 커밋된 변경은 원래 주문으로 재조회한다. 응답 유실 시 같은 멱등 키로 결과를 확인하고 새 키로 자동 재실행하지 않는다.                                                                                                |

**예시** — 전화 주문 A에서 “이거 한 판 더”라고 하면 선택 줄과 수량 차이를 A의 초안에 제안한다. 그동안 배달 주문 B를 열거나 사람이 수량을 고치면 A의 오래된 응답을 어느 주문에도 적용하지 않는다. A로 돌아와 새 견적을 검토하고 건별 확인한 뒤 저장한다. 장부와 대기창이 동일한 버전을 표시하고 중복 수신에도 주문은 한 건이어야 한다. 첫 실험에서는 저장·승인을 합성 대역으로만 재생한다.

## 실행 권한과 플랫폼 확장

- **화면**은 열기·선택 강조·변경 미리보기만 허용한다. 모델에 임의 JavaScript, 좌표 클릭, 파일, 셸, 전체 IPC를 노출하지 않는다. 로컬 앱 콘텐츠만 로드하고 외부 탐색과 임의 창 생성을 차단한다. Renderer에 Node 접근을 끄고 sandbox와 contextIsolation을 켠다. Main은 채널마다 발신 프레임·출처·등록 창·세션·입력 형식을 검증한다. [Electron 보안 지침](https://www.electronjs.org/docs/latest/tutorial/security)
- **호출 신원**은 [인증 문맥](agent-context.md)에서 가져온다. 설계안에서는 Main이 인증된 세션으로 Core에 요청별 위임을 신청한다. Core는 매장·사용자·세션·허용 도구·만료 시각을 요청에 묶는다. Runtime의 도구 실행부만 위임 참조를 전달하고 모델에는 노출하지 않는다. Core는 호출과 재개마다 유효성을 다시 확인한다. 모델이 넘긴 매장 ID로 권한을 만들지 않는다. DESK-03은 합성 위임 대역으로만 시험한다. 실제 위임 발급·검증과 전송 방식은 미검증이며 운영 MCP 연결 전 별도 Core 계약 검토가 필요하다.
- **업무**는 Core가 인증된 매장과 현재 권한을 재확인한다. [ADR-017](../decisions/ADR-017-release-operations.md)의 건별 확인, 가격 변경·취소 등 점주 승인, 멱등성·감사를 유지한다. “피자 1,000원 인상”은 기본 메뉴만 미리 보여 주고 토핑·사이드는 명시적 선택 전 제외한다. 혼잡 시 중지는 제안까지만 한다. Agent에 DB·장치 자격 증명이나 PIN을 주지 않는다.
- **외부 수집**은 플랫폼별 Adapter가 정규화한다. 공통 조회에 출처·외부 키·관측 시각·누락 범위를 붙인다. 같은 업무면 플랫폼이 늘어도 MCP 도구를 복제하지 않는다. 미수집은 0건과 구분한다. 지원하지 않는 변경은 거절한다. 플랫폼별 성공·실패·미확인을 분리하고 환불·재출력을 임의로 반복하지 않는다.
- **장치**는 독립 Bridge가 맡는다. Web 자동화가 허용된 경우에만 별도 프로세스에서 필요 시 Playwright를 실행하고 매장·계정별 세션을 격리한다. 실계정 자동화 전에는 [D17](../decisions/open-questions.md)에서 세션 저장 위치·보호·폐기 방식을 정한다. 쿠키와 자격 증명은 로그·테스트 자료·저장소에 남기지 않는다. Windows 접근성·시리얼·공식 API는 각각 별도 경로다. POS에 외부 로그인 화면을 넣지 않는다. 주방 준비 완료와 플랫폼 통지 성공, 원본 출력과 재발급을 구분한다. POS는 모든 채널을 다루되 Toss Pay의 현장 접수 범위와 OKPOS 관계는 별도 확인한다.

## 매장 PC 기준과 검증 방법

**관찰** · 2026-12-25 새벽 약 2분, 기존 영업 앱과 원격 접속이 켜진 Windows 11 PC의 작업 관리자 표본이다. i5-12400(6코어 12스레드), DDR4 16GB, UHD 730, NVMe SSD. RAM 9.0~9.1GB 사용, 가용 6.7~6.8GB. CPU 대체로 2~7%, 그래프에 일시적으로 약 75~80%까지 상승했다. 원인과 영업 피크 부하는 미확인이다. Electron은 실행하지 않았다.

**초기 목표안** · 아래 값은 합격 기준을 정하기 위한 실험 예산이다. Electron 합계에는 Main·Renderer·GPU·유틸리티를 포함한다. 전체 로컬 합계는 여기에 Bridge와 별도 자동화 프로세스를 한 번씩 더한다.

| 측정 범위                              | 잠정 목표                                                                   |
| -------------------------------------- | --------------------------------------------------------------------------- |
| 기본 창 / 장부·대기·주문·전화·비서 5창 | Electron 메모리 각각 400MB / 1GB 이하                                       |
| 전체 로컬                              | 메모리 1.5GB 이하, 유휴 CPU 2% 이하, 일반 조작 평균 10% 이하                |
| 초기 실행 / 주문 창 / 입력             | 사용 가능까지 3초, 창 표시 300ms, 입력 반영 100ms 이하                      |
| 장기 실행                              | 12시간 반복 후 같은 유휴 상태에서 지속 증가 없음. 중복 알림·초안 오적용 0건 |

1. Windows 개발과 저장소 검사는 WSL2 Ubuntu의 Linux 홈에서 진행한다. D17에서 정한 전용 VM과 별도 시험기를 준비하고 패키지만 전달한다. Windows 패키지 빌드와 버전, PC·배율·상주 앱·원격 접속 조건을 기록한다. 동일 조건에서 미실행 → 기본 창 → 5창 → Bridge 및 허용한 자동화 포함 순으로 측정한다. 없는 구성은 미측정으로 남긴다. Mac·WSL 결과와 Windows 실측을 구분한다.
2. 단계별 안정화 후 5분간 1초 간격으로 프로세스별 전용 작업 집합 합계와 전체 가용 RAM, CPU를 기록한다. 공유 메모리를 중복 합산하지 않는다. CPU는 전체 논리 프로세서 기준으로 정규화한다. 메모리는 p95·최대, CPU는 평균·최대를 나누고 다른 앱의 영향도 병기한다.
3. [S0-A](../day-replay.md) 합성 100건과 전화 중첩, 두 창 동시 편집, 비서 지연, 재접속, Bridge 중단을 재생한다. 실행·열기·입력은 각각 20회 이상 측정해 p95와 최댓값을 남긴다. 창을 닫고 같은 조건으로 돌아올 때의 잔류 메모리와 구독 수도 비교한다. 운영 주문·프린터·외부 전송은 사용하지 않는다.
4. 창과 모듈은 필요할 때 로딩한다. 숨긴 창의 반복 조회와 중복 구독을 해제한다. AI·웹 자동화는 UI 스레드 밖에서 실행한다. 예산 초과 시 비필수 창과 자동화를 줄여 재측정한다. 거래·격리 오류가 있으면 시험을 중단하고 기존 웹 검증 경로로 복귀한다. 영업 피크 관찰과 실제 배포는 별도 승인 사항이다.

## DESK-01 합성 연습 실행

[ADR-025](../decisions/ADR-025-windows-practice.md)와 [실기 판정표](desk-01-readiness.md)를 함께 적용한다. 아래 명령은 저장소 루트에서 시작한다. macOS 개발 기동은 Windows 패키지 판정에 쓰지 않는다.

```sh
./kino bootstrap
./kino doctor
export PATH="$PWD/.tools/pnpm/node_modules/.bin:$PATH"
pnpm install --frozen-lockfile --ignore-scripts
pnpm --filter @kino/desktop build
pnpm --filter @kino/desktop test
pnpm --filter @kino/web build:practice
pnpm --filter @kino/web build:verification
./kino check
# macOS에서만 설치 도구와 checksums.json 검토 후 실행
electron_config_cache="$PWD/.tools/electron-cache" node apps/desktop/node_modules/electron/install.js
pnpm --filter @kino/desktop smoke
pnpm --filter @kino/desktop start
```

- 기본 웹은 계속 정적 연결 차단 화면이다. desktop-build.mjs가 desktop.html과 기존 React 장부 메뉴 표시, 주문 요청 입력, 수량, 전화 목록, 키노 비서를 별도로 번들한다. 웹 main.tsx, 개발 인증, 원격 API, MCP, 장치 연결은 실행하지 않는다.
- Main은 한 프로필에 한 인스턴스만 허용한다. 한 번 읽은 합성 shift에서 원래 매장·주문 ID와 번호를 보존한다. 장부 7건 중 마지막 kitchen 상태가 queued 또는 started인 #41·#43·#47만 대기에 보인다. 완료·취소는 조회 전용이다. 금액은 total_krw 또는 packet.total을 사용하고 누락은 미확인으로 둔다. 비서 집계는 매장·전화만 포함하고 금액이 빠지면 집계를 중지한다.
- 처음에는 장부·대기·가상 전화·비서가 열린다. 목록에서 주문을 선택하거나 새 주문으로 다섯째 창을 연다. 기존 메뉴·옵션·금액·할인은 고정하고 가게 요청, 배달 시 배달 요청, 메모만 바꾼다. 신규는 매장 포장 한 줄, 세 메뉴와 네 옵션 구성, 1~2개로 제한한다. 빌드 시 기존 웹 Mock의 priceLine으로 검증한 조합만 Main에서 선택한다. 임의 옵션·가격, 결제, 조리 변경, 주문 자체의 취소는 제공하지 않는다. 편집 취소는 원본을 유지한다. 전화 수신은 가상이고 처리 상태는 수동이다.
- Main이 창과 주문의 소유 관계·버전을 확인하고 저장 시 잠금을 소모한다. 장부와 대기만 변경 ID와 버전을 받아 재조회하고 장부만 저장을 알린다. 취소·종료·렌더러 장애는 잠금을 해제한다. 위치만 역할별 bounds.json에 남긴다. 재시작하면 주문 데이터는 초기화하고 주문창은 자동으로 열지 않는다.
- 전용 메모리 세션, kino://practice의 역할별 URL, 최상위 프레임과 등록 창 일치, 작업별 preload와 Main 권한·입력 검사를 사용한다. 외부 자원·탐색·팝업·권한·다운로드를 거부한다. smoke는 dist/smoke-*의 별도 프로필과 숨긴 실제 창을 쓰며 dist에 역할별 PNG와 420px 폭 증거를 남긴다. 정상 기동, 중복 열기, 수정·취소·재조회, 신규 저장, 재개방 좌표, 렌더러 강제 종료, IPC 거부, 루프백 대조를 확인한다. 한글 문자열 주입은 IME 조합 시험을 대신하지 않는다.

### WSL 검증본과 전용 VM 대조

1. WSL2 Ubuntu Linux 홈의 깨끗한 검증 커밋에서 위 하네스와 빌드·테스트를 재실행한다. 성공한 HEAD를 고정한다. `sha=$(git rev-parse HEAD)` 후 `node apps/desktop/transfer.mjs export ".tools/desk-$sha" "$sha"`를 실행한다. 이 명령은 Git의 대상 소스, fixture, 잠금 파일과 LF 설정만 source.tar에 담고 별도 files.json에 경로별 SHA-256을 쓴다. 검증 SHA, 전체 목록, tarHash, listHash, verifier, 환경 버전과 검사 기록을 아카이브와 독립된 승인 경로에 보관한다. 검증 뒤 수정·재압축·줄바꿈 변환을 금지한다.
2. 승인한 Windows 11 x64 전용 VM에 source.tar, files.json과 검증기 transfer.mjs만 전달한다. 소스가 없는 새 디렉터리를 쓴다. PowerShell에서 독립 기록의 값을 사용해 아래 순서로 확인한다. 불일치·파일 추가·누락·추출 오류는 즉시 중단하고 전체 디렉터리를 격리한다. VM에서 Git을 실행하지 않는다.

```powershell
if ((Get-FileHash .\transfer.mjs -Algorithm SHA256).Hash -ne $verifier) { throw 'verifier' }
node .\transfer.mjs verify . $sha $tarHash $listHash
if ($LASTEXITCODE -ne 0) { throw 'source' }
```

검증기는 **풀기 전** 아카이브와 목록의 SHA-256, 커밋과 tar 내부 경로 목록을 대조한다. 새 source에 풀고 모든 파일의 바이트 해시를 재검사해 LF와 잠금 파일 보존을 확인한다.

### 서명 전 준비와 중단 조건

[공식 45.8.2](https://releases.electronjs.org/release/v45.8.2), [릴리스 일정](https://releases.electronjs.org/schedule), [최신 마이너 지원 정책](https://www.electronjs.org/docs/latest/tutorial/electron-timelines), [보안 공지](https://github.com/electron/electron/security/advisories)를 패키징 당일 다시 확인한다. 2026-12-25 기준 최신 안정판은 45.8.2, Chromium 156.0.8078.159, 내장 Node 24.24.0이다. 45 계열 종료 예정일인 2027-04-27까지 123일이며 이 날짜부터 사용하지 않는다. 고정 패치 자체가 그날까지 안전하다는 보장은 없다. 새 보안 수정 필요, 지원 단축, 잔여 기간 부족, 도구·시험 인증서·담당자·내부 경로 미승인 중 하나라도 있으면 중단한다. 교체 시 결정과 재검증을 선행한다.

- VM은 Node 24.19.0과 pnpm 10.34.10을 사용한다. source에서 승인된 오프라인 캐시로 `pnpm install --offline --frozen-lockfile --ignore-scripts` 후 `pnpm --filter @kino/desktop build`를 실행한다. 설치 스크립트를 일괄 허용하지 않는다. Electron 설치 스크립트 대신 공식 win32-x64 ZIP을 별도로 대조한다.
- apps/desktop에서 `node stage.mjs C:\approved\electron-v45.8.2-win32-x64.zip YYYY-MM-DD`에 실제 검토일(KST)을 넣는다. VM·OS 빌드·승인 확인은 담당자가 수행한다. 스크립트는 플랫폼·아키텍처·날짜·배포본 체크섬·버전을 확인한다. Electron 공식 디렉터리 방식으로 dist/unsigned에 필요한 파일만 복사하고 @electron/fuses 2.1.3으로 RunAsNode, NODE_OPTIONS, Node inspector, file 추가 권한을 끈 뒤 다시 읽는다. 패키지 실행 인수는 기본 기동과 고정 루프백 검사만 허용한다.
- 이 단계는 서명하지 않는다. 별도 승인된 시험 서명 담당자가 인증서 지문·용도·권한·도구 버전을 기록한다. VM과 시험기에서 시험 서명한 KinoPractice.exe의 Get-AuthenticodeSignature 결과가 Valid이고 인증서 지문이 독립 기록과 일치해야 한다. 실행 파일 서명은 resources/app 등의 내용을 보증하지 않는다.

### 시험 서명 후 전체 파일 검증

1. 승인된 담당자가 **서명과 최종 파일 배치를 모두 마친 뒤, 압축하기 전에** 전용 VM에서 Windows PowerShell 5.1로 아래 Record를 한 번 실행한다. 시험기에서 기준 목록을 다시 만들지 않는다. 패키지 루트, 목록, 검증기는 각각 분리한다. NTFS 로컬 드라이브의 절대 경로를 쓴다. 검증기 자체도 검증된 커밋에서 얻은 SHA-256으로 양쪽에서 실행 전에 대조한다. 승인된 실행 정책에서만 실행한다.
2. Record는 숨김 파일과 빈 디렉터리까지 포함한 상대 경로와 모든 파일의 SHA-256을 정렬해 UTF-8 LF로 기록한다. 새 파일만 생성한다. 링크·재분석 지점·대체 데이터 스트림·app.asar를 거부한다. 신뢰할 수 있는 원본에서만 생성하고, 출력 목록을 확인한 뒤 동일한 루트의 내용만 ZIP으로 압축한다. 서명 후 파일이 바뀌었다면 승인부터 다시 확인한다.
3. 소스 SHA·도구 버전·검증기 SHA-256·최종 ZIP SHA-256·목록 원본과 SHA-256·시험 서명자 지문을 패키지와 독립된 변경 제한 기록에 보관한다. 시험기에는 시험 ZIP만 전달하고 목록과 검증기는 승인된 별도 검증 경로에서 준비한다. 프로젝트 소스·키·Node 설치는 필요 없다. 검증기 무결성과 매개변수는 ZIP 내부 자료로 결정하지 않는다.

```powershell
# VM 전용. 아래 경로와 신뢰값은 승인된 별도 기록으로 설정한다.
if ((Get-FileHash -LiteralPath $tool -Algorithm SHA256 -ErrorAction Stop).Hash -ne $toolHash) { throw 'verifier' }
& $tool -Mode Record -Root $signedRoot -Manifest $manifest
```

시험기에서 ZIP 해시 대조 후 비어 있는 새 폴더에 풀고 Verify를 실행한다. 시험 표준 사용자는 패키지와 검증 자료에 읽기·실행 권한만 갖도록 관리자가 준비한다. 검증과 실행 사이의 파일 교체를 막기 위해 쓰기 가능한 상위 경로나 공유 폴더를 사용하지 않는다. 매 기동 직전에 아래처럼 검증기 해시와 독립 기록을 확인한다. **직접 EXE를 열거나 이전 Verify 결과로 실행하지 않는다.** Launch와 Loopback은 매번 목록 자체의 SHA-256, 현재 트리 전체, 서명과 지문을 확인한 뒤에만 실행한다. 허용된 명령 이외의 인수는 전달하지 않는다.

```powershell
# 시험기 최초 추출 직전
if ((Get-FileHash -LiteralPath $zip -Algorithm SHA256 -ErrorAction Stop).Hash -ne $zipHash) { throw 'archive' }
if (Test-Path -LiteralPath $root) { throw 'fresh directory required' }
Expand-Archive -LiteralPath $zip -DestinationPath $root -ErrorAction Stop
# 최초에는 Verify, 이후 매 기동마다 Launch 또는 Loopback으로 이 블록을 다시 실행한다.
$mode = 'Verify'
if ((Get-FileHash -LiteralPath $tool -Algorithm SHA256 -ErrorAction Stop).Hash -ne $toolHash) { throw 'verifier' }
& $tool -Mode $mode -Root $root -Manifest $manifest -ExpectedHash $manifestHash -SignerThumbprint $thumbprint
```

파일·폴더 추가, 누락, 내용·경로 변경, 링크나 app.asar 추가, 목록 변경, 권한 부족 또는 검사 오류가 있으면 기동하지 않고 격리한다. fsutil hardlink list와 스트림 검사가 표준 사용자 권한에서 동작하는지 실기로 확인한다. 실패 시 권한을 높이거나 검사를 생략하지 않는다.

### Windows 11 x64 비영업 실기 기록

1. 표준 사용자·격리 프로필에서 외부망을 끊고 Launch로 첫 기동과 재기동을 확인한다. 별도 루프백 시험은 승인된 로컬 수신기만 127.0.0.1:48731에 열고 시험 도구로 `http://127.0.0.1:48731/`에 대조 GET을 보내 수신 1건을 기록한다. 앱을 완전히 닫고 Loopback으로 기동한다. 검증기는 매 실행마다 새 ID를 만들고 해당 ID의 결과 경로가 비어 있을 때만 기동한다. 기존 loopback.json과 이전 실행별 파일은 지우거나 재사용하지 않는다. 프로세스 종료를 기다려 종료 코드 0, 새 `%APPDATA%/Kino-Practice/loopback-<ID>.json`의 ID 일치, 이번 기동부터 종료 사이의 UTC 시각과 아래 판정값을 모두 확인한다. 기동 실패·결과 누락·불일치·비정상 종료는 실패다. 만료·불허 인수는 코드 1, 루프백의 단일 인스턴스 잠금 실패는 코드 2다. 이미 기동한 앱이 있을 때와 이전 성공 기록만 남은 경우를 별도로 시험한다. 수신기에서 대조 1건 이후 추가 수신이 없었는지는 독립 확인한다. Main의 ses.fetch는 sessionRejected=true, sessionBlocked=1로 webRequest 거부를 입증한다. 렌더러 fetch는 rendererRejected=true, connectSrcViolation=true로 CSP의 connect-src 위반 이벤트를 확인하고 rendererBlocked=0으로 세션까지 도달하지 않았음을 확인한다. 두 증거나 대조 요청이 빠지면 실패다.
2. 두 화면에서 다섯 창의 배율·위치·크기를 기록한다. 주문창 닫기와 재개방, 앱 재시작, 실행 중·종료 중 보조 화면 제거, 배율 변경을 각각 시험한다. 일반 창은 즉시 보정하고 최대화·최소화 창은 복원한 후에만 현재 작업 영역으로 보정한다. 최대화·최소화 상태에서도 각각 보조 화면 제거와 배율 변경을 반복하고 최대화 유지 여부, 복원 후 일반 창 좌표와 조작부 가시성을 기록한다. 다른 창 좌표와 제목줄·조작부 가시성, 중복 편집·저장·알림, 취소, 한글 IME 조합, 장애 후 재열기를 확인한다. SHA·OS 빌드·좌표 전후·화면 증거·차단 로그·웹 회귀와 독립 리뷰를 PR에 남긴다.
3. 실측 전까지 초안과 예약을 유지한다. 유실·동기화 오류·거부 실패 시 패키지와 프로필을 격리하고 기존 웹 연습으로 복귀한다. 데스크톱 진입점과 의존성은 함께 되돌린다.
