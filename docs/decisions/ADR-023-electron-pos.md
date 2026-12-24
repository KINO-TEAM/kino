# ADR-023 · KINO 매장 POS의 Electron 채택

Status: accepted, 2026-12-25 (KST). 오현석이 Windows POS의 Electron 채택과 독립 업무 창 방향을 확정했다. [D17](open-questions.md)의 배포·성능 기준은 일부 미결이다.

## Context

직원은 주문 장부 옆에서 전화 주문서를 편집하며 다른 화면으로 비서를 옮겨 쓴다. 매장에는 여러 주문 앱과 프린터가 함께 동작한다. 두 개발자는 기존 React 화면과 TypeScript 검사를 유지하고 외부 프로그램이 늘어도 비서의 업무 도구를 재사용하려 한다.

## Decision

- Windows에 설치하는 **독립 POS 프로그램**으로 Electron과 포함된 Chromium을 선택한다. 기존 React·TypeScript·Vite 화면을 재사용한다. 외부 사이트를 탐색하는 탭이나 배달앱 로그인 페이지를 POS에 넣지 않는다. 태블릿 KDS와 웹 검증 경로는 유지한다.
- 업무 창을 바탕화면에서 분리·이동할 수 있게 한다. 비서가 멈춰도 수동 주문을 처리한다. [창·도구 설계](../architecture/desktop.md)에 따라 UI 선택과 저장된 사실을 구분한다.
- GUI의 REST와 비서의 MCP가 동일한 Core 업무 서비스를 사용한다. 플랫폼별 접근 차이는 Adapter가 담당한다. [Windows Bridge](ADR-017-release-operations.md)는 장치 경계로 유지한다. Electron 선택으로 외부 연동 권한이나 AI 변경 권한이 늘어나지 않는다.

## Alternatives and consequences

WebView2와 Windows 네이티브 호스트 조합은 런타임 공유와 장치 API 활용에 유리하다. Electron은 두 개발자가 Mac에서 같은 TypeScript 창 코드를 실행하고 패키지에 포함된 Chromium 버전을 함께 검증하기 쉽다. 그 대신 배포 용량과 창별 메모리를 관리하고 Chromium 보안 패치를 앱 업데이트에 반영해야 한다. 두 환경 모두 창 간 동기화 계약이 필요하다. 실측에서 예산을 넘으면 상주 창과 중복 작업부터 줄인 뒤 같은 시나리오로 대안을 비교한다.

## Evidence

- 2026-12-25 사용자 결정과 [현장 관찰·검증안](../architecture/desktop.md). 매장에서는 기존 프로그램의 대기 부하만 관찰했다. Electron 구현 및 운영 전환은 별도다.
- [기존 화면 선택](../../apps/web/src/pos/assistantFocus.tsx) · [MCP 로컬 실험](../contracts/local-assistant-tools.md) · [비서 실행 경계](ADR-021-agent-async-boundaries.md)
- [Electron 프로세스](https://www.electronjs.org/docs/latest/tutorial/process-model) · [WebView2 프로세스](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/process-model)
