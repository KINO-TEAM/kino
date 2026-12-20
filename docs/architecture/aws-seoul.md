# AWS-01 · 서울 한 매장 베타의 마감 조회와 월 비용

2026-12-21 문서 검토안 · 담당 성근 · [운영 결정 1·2·10~12](../decisions/ADR-017-release-operations.md) · [미결정 D06·D09](../decisions/open-questions.md)

첫 시험에서는 기존 POS로 접수·수금·출력을 계속한다. KINO는 한 매장의 한 영업일에 대해 점주가 마감 차이를 조회하는 경로만 연다. 승인, 인증, 자료 출처 중 하나라도 확인할 수 없으면 조회를 닫고 기존 장부로 마감한다. 실제 주문을 받기 전에 태스크·DB 이중화와 로드 밸런서 도입을 재검토하고 복구 실측과 별도 승인을 거친다.

**추천은 서울 검증 환경 한 벌을 월 44.34 USD에 상시 가동하는 안이다.** Linux x86 온디맨드 Fargate 태스크 1개와 비공개 단일 AZ RDS 1개를 쓴다. 한 대가 멈추면 조회도 멈춘다. 이때 기존 장부로 마감할 수 있어야 한다. 운영 환경은 분리하고 베타 중에는 운영 자원을 만들지 않는다. 아래 금액은 가정에 따른 추정치다.

## 어느 환경에서 누가 접근하는가

| 환경         | 허용할 주체와 자료                                                                                                           | 차단 조건과 복귀                                                                                                                       |
| ------------ | ---------------------------------------------------------------------------------------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------- |
| 로컬·PR 검사 | 개발자와 CI가 합성 자료, 로컬 PostgreSQL 17 또는 CI 전용 DB 사용. AWS 권한 없음                                              | 개발 인증과 모의 세션은 연습용에 한정한다. 주소가 빠진 검증 빌드는 연결 불가로 끝낸다. 기존 [로컬 절차](../development.md)로 재현한다. |
| 서울 검증    | 승인된 검증 배포 역할과 등록한 시험 기기. 기본은 합성 자료만 사용한다. 실제 자료는 별도 동의·접근·보존 검토 후에만 허용한다. | 운영 주소·발급자·버킷이 섞이면 시작을 거부한다. 시험 기기를 철회하고 직전 검증 빌드로 복귀한다.                                        |
| 서울 운영    | 별도 승인된 빌드와 운영 역할, 등록된 매장 기기만 허용한다. 점주 확인과 매장 범위는 서버가 검사한다.                          | 승인 누락, 대조 실패, 타 매장 노출 시 접근을 즉시 닫고 기존 POS로 복귀한다. 재개는 담당자 확인 후에만 허용한다.                        |
| 격리 복원    | 기간을 제한한 복원 역할에 해당 환경 백업 읽기와 격리 대상 생성만 허용한다. 대조 담당은 읽기 전용이다.                        | 원본 변경, 운영 트래픽, 외부 전송과 이벤트 발행을 차단한다. 실패한 복제본을 격리하고 증거 보존 후 승인에 따라 폐기한다.                |

검증과 운영은 전용 계정 분리를 우선 검토한다. 각 환경의 VPC, 보안 그룹, RDS, Cognito 사용자 풀과 앱 클라이언트, S3 버킷, 로그 그룹, 암호화 키, 비밀값과 IAM 역할을 분리한다. 대상 계정·리전·리소스 목록이 승인되기 전에는 배포 역할을 열지 않는다.

### 로드 밸런서 없이 HTTPS를 유지하는 경로

등록 기기의 POS → API Gateway HTTP API → VPC Link V2 → Cloud Map으로 찾은 Fargate의 FastAPI → RDS PostgreSQL

- Amplify Hosting이 POS 정적 파일을 HTTPS로 제공한다. 검증용 빌드에는 검증 API 주소만 넣고 비밀값·매장 자료는 넣지 않는다. API에는 별도 도메인과 서울 ACM 인증서를 연결한다. [기본 execute-api 주소를 비활성화](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-disable-default-endpoint.html)하고 스테이지에 반영한다. 허용한 POS 출처와 인증·조회에 필요한 경로만 연다.
- [서울의 VPC Link V2](https://docs.aws.amazon.com/apigateway/latest/developerguide/apigateway-vpc-links-v2.html)는 AZ ID `apne2-az1`, `apne2-az2`, `apne2-az3`를 지원한다. 같은 환경의 HTTP API·링크·Cloud Map 서비스를 같은 계정과 리전에 둔다. 지원 서브넷에서 링크가 AVAILABLE인지 확인한다. 60일 무통신 뒤에는 링크가 INACTIVE가 될 수 있어 재개 전 실제 경로를 다시 점검한다.
- [HTTP API 비공개 통합](https://docs.aws.amazon.com/apigateway/latest/developerguide/http-api-develop-integrations-private.html)은 HTTP_PROXY의 대상으로 Cloud Map 서비스 ARN을 사용한다. [ECS 서비스 검색](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/service-discovery.html)은 awsvpc 태스크의 사설 IP와 TLS 포트를 프라이빗 DNS 네임스페이스에 SRV로 등록한다. API Gateway가 DiscoverInstances로 정상 대상을 찾고 링크를 통해 해당 IP와 포트로 보낸다. Cloud Map은 요청 본문을 중계하지 않는다. 경로 매핑에서 스테이지 접두사를 제거한다.
- 내부 기본값은 HTTP다. [tlsConfig.serverNameToVerify](https://docs.aws.amazon.com/apigatewayv2/latest/api-reference/apis-apiid-integrations.html)를 백엔드 호스트명으로 지정한다. DNS로 소유권을 확인한 내보내기 가능한 ACM 공개 인증서와 체인을 태스크의 TLS 리스너에 설치한다. 키는 해당 환경의 Secrets Manager에서만 받아 메모리에 적재한다. 인증서 갱신 시 새 버전을 배포하고 이름·만료·체인 오류는 연결 실패로 처리한다.
- 태스크의 공인 IPv4 하나는 이미지와 AWS 서비스 등 외부 연결용이다. 인터넷 게이트웨이가 있는 서브넷에서 태스크 보안 그룹은 **VPC Link 전용 보안 그룹에서 오는 TLS 포트만** 수신한다. 이 그룹을 다른 ENI에 재사용하지 않는다. 인터넷·VPC 일반 주소의 직접 호출, SSH와 평문 포트를 차단한다. RDS는 공개 접근을 끄고 두 AZ에 걸친 사설 DB 서브넷 그룹에 단일 AZ 인스턴스를 둔다. Core 보안 그룹에서만 PostgreSQL TLS 연결을 허용한다.

### 요청 한 건의 권한 확인

1. 등록 기기가 Cognito에서 매장당 이메일 계정으로 로그인한다. 최초 등록 시 MFA를 거친다. HTTP API가 Cognito JWT를 확인한 뒤 Core로 전달한다.
2. Core가 해당 풀의 서명·발급자·만료·토큰 용도와 클라이언트, 서버의 매장 연결·기기 철회 상태를 확인한다. 원격 로그아웃 시 기존 토큰도 기기 상태에서 거절한다. 요청의 매장 ID만으로 권한을 주지 않는다. 마감 조회마다 점주 PIN 확인을 요구하고 실패 횟수와 기기 잠금을 검사한다. 내보내기는 별도 재인증 대상이며 첫 시험에서는 닫는다.
3. REST와 MCP는 같은 Application Service에서 매장 권한과 조회 범위를 확인한다. RDS PostgreSQL에서 매장 격리를 적용하고 감사에 매장·기기·시각·작업·결과를 남긴다. 시험에서 주문 변경과 외부 부작용을 막는다. Agent Runtime에는 운영 DB 경로와 자격 증명을 주지 않는다. 비서를 꺼도 직접 조회할 수 있어야 한다.
4. 실제 자료 반입은 SOURCE-01에서 점주가 사용을 허용한 독립 출처 두 개와 최소 필드를 확정한 후에만 연다. 지정된 반입 담당자가 검증 전용 역할로 승인된 변환 결과만 전달한다. 원문을 저장하지 않는다. 매장·영업일·채널·금액·취소 기준과 형식이 맞지 않거나 개인정보 열이 남으면 반입을 거부한다. 합계만 승인된 경우 상세 비교를 차단한다. 승인된 최소 자료만 비공개 S3에 암호화해 보관한다. Core가 매장과 객체의 소유 관계를 검증한 뒤 허용된 경로만 읽는다. 공개 접근과 임의 키·다른 매장 조회를 차단한다. 보존·삭제 기준 미승인 시 실자료 업로드를 막는다.
5. CloudWatch에는 허용 목록의 오류 코드, 추적 ID, 지연, 실패 건수만 보낸다. PIN·토큰·원문·연락처를 제외한다. HTTP API 기본 5xx·지연과 사용자 지정 지표 두 개에 경보를 건다. 태스크에서 PIN·매장 권한 거절 합계와 현재 시각에서 RDS LatestRestorableTime을 뺀 지연을 [구조화 로그](https://docs.aws.amazon.com/AmazonCloudWatch/latest/monitoring/CloudWatch_Embedded_Metric_Format.html)로 내보낸다. 복원 시각은 해당 DB의 DescribeDBInstances 읽기 권한으로 주기적으로 확인한다. 응답 원문은 기록하지 않고 매장·요청별 지표 차원을 만들지 않는다. 지연 지표가 누락돼도 경보를 보낸다. 경보 수신 실패 시 담당자가 직접 점검하고 관측이 불가능하면 시험을 중지한다. 알림 전송은 거래 트랜잭션 밖에서 처리한다.

ECS 실행 역할은 해당 이미지 읽기와 로그 전송에 한정한다. Core 태스크 역할에는 해당 환경의 지정 비밀값과 허용된 S3 경로 읽기, 해당 자료에 한정한 KMS 복호화, 복원 지연 관측용 [rds:DescribeDBInstances](https://docs.aws.amazon.com/service-authorization/latest/reference/list_rds.html)만 부여한다. 상태 조회 대상은 해당 환경의 DB ARN으로 제한하며 인스턴스 변경·백업 복원 권한은 제외한다. DB 업무 역할과 스키마 변경 역할을 분리하고 점주 PIN 보호용 비밀값도 별도 관리한다. 관측 담당에게는 가린 로그와 지표 읽기만 허용한다.

## 배포와 긴급 차단 순서

1. PR에서는 계약·검사만 수행한다. 보호된 소스에서 검사한 커밋과 이미지 다이제스트, 스키마 호환 범위, 이전 정상 버전을 묶어 기록한다. 빌드 역할은 지정한 ECR 저장소에만 게시한다.
2. [GitHub Actions OIDC](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)로 환경마다 단기 역할을 사용한다. 승인된 이미지 게시·배포 작업에만 토큰 발급 권한을 주고 AWS 신뢰 조건에 발급자, `aud=sts.amazonaws.com`, 저장소와 해당 Environment의 정확한 `sub`를 고정한다. Environment에도 허용 브랜치와 승인자를 제한한다. 보호 기능을 사용할 수 없거나 공용 키가 필요하면 중단한다.
3. 배포 역할은 지정한 ECS 서비스와 승인된 실행·태스크 역할 전달에만 사용한다. DB 변경·복원, IAM 변경, 비밀값 열람은 제외한다. STAGE-01에서 승인된 검증 대상에 같은 다이제스트를 재배포하고 정상 조회·잘못된 매장 거절·기기 철회·이전 버전 복귀를 확인한다.
4. 운영은 별도 수동 요청과 사람의 승인 후 검증된 다이제스트를 대조한다. main 병합으로 운영 배포를 시작하지 않는다. 대상·검사·승인·버전이 다르면 중단한다. 베타 배포는 마감 시간을 피하고 점검 중 매장 접근을 닫는다. 희망 수 1개에 최소 정상 비율 0%, 최대 비율 100%로 기존 태스크를 내린 다음 새 태스크를 올리므로 조회 중단이 있다.
5. [ECS 배포 회로 차단기](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/deployment-circuit-breaker.html)와 컨테이너 상태 검사를 사용한다. 실행 이미지 다이제스트, ECS 배포 완료, 정상 태스크 1개, Cloud Map의 새 IP·포트와 이전 대상 제거를 확인한다. 등록된 시험 기기로 POS부터 합성 마감 조회까지 확인한다. PIN 누락·타 매장·직접 IP·기본 주소 거절과 로그 원문 부재까지 확인한 뒤에만 매장 접근을 연다. 실패하면 접근을 닫은 채 직전 정상 버전으로 복귀한다.
6. 사고 시 환경별 긴급 대응 담당자가 일반 배포 역할과 독립된 단기 역할로 접근을 차단한다. 이 역할은 사전 검토한 절차만 호출할 수 있다. 우선 Core에서 매장 접근을 거부하고 기기 세션을 철회한다. API 도메인 매핑을 제거하고 새 요청이 차단됐는지 외부에서 확인한다. 제어가 안 되거나 기존 연결이 남으면 ECS 서비스의 희망 수를 0으로 내리고 실행 중 태스크가 사라졌는지 확인한다. 진행 중인 배포와 일반 배포 역할의 신규·기존 세션도 차단한다. 긴급 역할에는 이 차단 절차, 승인된 동일 버전 재시작·직전 버전 복귀, 승인 후 매핑·접근 복구와 배포 차단 해제만 허용한다. 임의 이미지나 IAM 정책을 입력받지 않는다. 호출자·시각·승인 근거·대상·결과를 감사 기록에 남긴다.
7. 이전 POS 정적 빌드·API 매핑·태스크 정의와 이미지 다이제스트를 한 묶음으로 보존한다. 복귀 전 DB 호환성을 먼저 확인한다. 불일치 시 전환을 차단한다. 유출 의심 시 별도 비밀값 관리 역할이 해당 환경의 영향받은 값만 교체하고 이전 값의 무효화와 감사 기록을 확인한다. 시작 때만 비밀값을 읽으면 승인된 버전을 재시작한다. 매장 차단을 유지한 채 정상 버전 한 대와 매핑을 복원한다. 시험 기기만 허용해 5단계를 반복하고 재개 승인자의 확인을 거쳐 긴급 대응 담당자가 매장 접근을 다시 연다. 일반 배포는 원인 제거와 배포 경로 재검증 후 배포 승인자가 별도로 승인해야 긴급 대응 담당자가 차단을 해제한다.

## 데이터 손상 시 복구 판정

RDS 자동 백업 보존을 **14일**로 설정하는 설계다. [시점 복구(PITR)](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_PIT.html)는 새 인스턴스를 만든다. 로그 업로드 주기만으로 RPO를 판정할 수 없다.

1. 장애 시작 시각을 기록하고 KINO 접근과 쓰기를 닫는다. 기존 POS로 복귀하고 결과가 불명확한 거래는 보류한다. 오프라인 확정과 일괄 재전송을 막는다.
2. 원본 식별자·환경·백업 기간·가장 이른 복원 시각과 `LatestRestorableTime`을 대조한다. 손상 직전의 안전한 시점이 범위 밖이거나 백업이 다르면 중단한다. 승인된 격리망으로만 복원하고 키·보안 그룹·접속 대상·스키마를 재확인한다.
3. 삭제 대상 개인정보를 다시 제거하고 S3 자료의 버전·권한·만료도 별도로 대조한다. 두 매장의 교차 조회 거절, 주문·수금·재고·장부, 멱등 키·감사·이벤트 수를 독립 기준과 맞춘다. 기존 키로 결과를 조회하고 격리 시험에서 같은 요청을 반복해 중복 효과가 없는지 확인한다.
4. RPO는 장애 시작과 복원된 마지막 정상 거래의 시각 차이, RTO는 장애 시작부터 업무 검증과 대조 완료까지다. 거래가 드문 훈련에서는 시각을 아는 합성 거래를 미리 넣는다. **RPO 5분 이하, RTO 30분 이하, 대조 이상 0건**을 3회 연속 충족해야 한다. 실패·제외 회차도 기록한다.
5. 누락 한 건, 격리 실패, 재삭제 누락, 버전 불일치라도 있으면 전환을 막고 원본과 복제본을 분리해 유지한다. 훈련은 격리 상태에서 종료한다. 실제 장애의 전환은 담당자 승인 후 단일 쓰기 대상만 열고 기존 키로 다시 대조한다. 전환 이후 쓰기가 생겼다면 재대조 없이 원본으로 되돌리지 않는다.

## 월 비용 비교

**2026-12-21 KST 확인 · 서울 ap-northeast-2 · 월 730시간 · 세전 USD · 크레딧 0원**. 무료 사용량·약정 할인은 빼지 않고 유료 단가를 적용했다. 서울 가격표는 버전별 링크로 고정했고 도메인 등 글로벌 요금은 해당 서비스 표를 사용했다. 사용량은 한 매장의 비교용 가정이다. 합계와 차이는 원값으로 계산한 뒤 반올림했다.

| 한 매장 검증 환경                                   |    월 USD | 현재안 대비 월 절약 | 선택 근거                                                                   |
| --------------------------------------------------- | --------: | ------------------: | --------------------------------------------------------------------------- |
| 현재안 · 기존 ALB, x86 한 대                        |     68.02 |                기준 | 종전 검증 소계 61.78에 아래 공통 누락 비용 약 6.24를 더했다.                |
| **추천안 · HTTP API, x86 한 대 상시**               | **44.34** |           **23.69** | ALB와 공인 주소 두 개의 고정비를 없애고 마감 조회의 상시 가용성을 우선한다. |
| 최저가안 · 비교한 조건 중 ARM Spot 하루 평균 12시간 |     32.17 |               35.85 | 중단·기동 실패와 추가 운영 부담이 있어 채택하지 않는다.                     |

세 안 모두 같은 비공개 단일 AZ DB를 상시 유지한다. 기존 문서의 159.17 USD는 검증과 이중화 운영을 동시에 가동한 값이다. 베타에서는 운영 쪽에 별도 유료 자원을 배정하지 않고 운영 접근을 차단한다. 향후 운영을 시작할 때는 별도 예산을 산정한다.

### 공통 비용과 추천안 산식

| 월 사용량과 AWS 공식 가격                                                                                                                                                                                                                                                                                           |       월 USD |
| ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- | -----------: |
| [RDS PostgreSQL](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonRDS/20261218175724/ap-northeast-2/index.json) db.t4g.micro 단일 AZ 730 × 0.025 + gp3 20 GB × 0.131                                                                                                                                   |        20.87 |
| 같은 RDS 가격표로 14일 백업 20 GB·월을 전량 유료로 가정해 0.095씩 계산. 격리 복원 3회에 회당 1시간씩 3 × (0.025 + 2.62 / 730) 추가                                                                                                                                                                                  |      1.98577 |
| [Amplify Hosting](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSAmplify/20260911124522/ap-northeast-2/index.json) 정적 POS 빌드 10분 × 0.01 + 저장 0.1 GB·월 × 0.023 + 화면 전송 1 GB × 0.15                                                                                                           |      0.25230 |
| [도메인 요금표](https://d32ze2gidvkk54.cloudfront.net/Amazon_Route_53_Domain_Registration_Pricing_20140731.pdf?v=7KR9MP) 일반 .com 1개 연 16 / 12 + [Route 53](https://aws.amazon.com/route53/pricing/) 공개 영역 0.50 + 표준 쿼리 1만 × 0.40/백만. 등록비는 연납                                                   |      1.83733 |
| [ACM](https://aws.amazon.com/certificate-manager/pricing/) 내보내기 가능한 공개 인증서도 발급 추가 요금 없음. 백엔드 인증서 내보내기 월 1회에 유료 단가 0.50/1만 적용                                                                                                                                               |      0.00005 |
| [KMS](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/awskms/20261210175552/ap-northeast-2/index.json) 고객 관리형 대칭 키 1개 버전 × 1 + 요청 1만 × 0.000003                                                                                                                                               |         1.03 |
| [데이터 전송](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSDataTransfer/20261216201215/ap-northeast-2/index.json) API 인터넷 송신 1 GB × 0.126 + AZ 간 과금 대상 양쪽 합산 1 GB × 0.01. 화면 전송은 Amplify에만 반영                                                                                  |        0.136 |
| [Secrets Manager](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSSecretsManager/20261210175428/ap-northeast-2/index.json) DB·PIN 보호·멱등성 보호·TLS 4개 × 0.40 + API 1만 × 0.000005                                                                                                                   |         1.65 |
| [ECR](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonECR/20261210175457/ap-northeast-2/index.json) 1 GB·월 × 0.10 + [S3 Standard](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonS3/20261214230727/ap-northeast-2/index.json) 1 GB·월 × 0.025 + PUT 1천 회 0.0045 + GET 1만 회 0.0035 |        0.133 |
| [CloudWatch](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonCloudWatch/20261217171758/ap-northeast-2/index.json) 표준 로그 1 GB 수집 0.76 + 1 GB·월 보관 0.0314 + 표준 경보 지표 4개 × 0.10 + 사용자 지정 2개 × 0.30                                                                                 |       1.7914 |
| [Cognito Essentials](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonCognito/20261119183922/ap-northeast-2/index.json) 직접 로그인 월 활성 사용자 1명 × 0.015. [AWS Budgets](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/) 이메일 예산 알림은 추가 요금 없음                       |        0.015 |
| **공통 소계**                                                                                                                                                                                                                                                                                                       | **29.70085** |
| [Fargate](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonECS/20261210175500/ap-northeast-2/index.json) Linux x86 온디맨드 730 × (0.25 vCPU × 0.04656 + 0.5 GB × 0.00511)                                                                                                                             |     10.36235 |
| [공인 IPv4](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonVPC/20261214171413/ap-northeast-2/index.json) 태스크 1개 × 730 × 0.005                                                                                                                                                                    |         3.65 |
| [API Gateway HTTP API](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonApiGateway/20261210175445/ap-northeast-2/index.json) 512 KB 이하 과금 단위 1만 × 1.23/백만                                                                                                                                     |      0.01230 |
| [Cloud Map](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSCloudMap/20261210175348/ap-northeast-2/index.json) 등록 1개 0.10 + 탐색 1만 회 × 1/백만 + [SRV용 사설 영역](https://aws.amazon.com/cloud-map/pricing/) 0.50                                                                                  |         0.61 |
| **추천안 합계**                                                                                                                                                                                                                                                                                                     | **44.33550** |

- 현재안에서는 HTTP API와 Cloud Map 통합 비용 0.62230을 빼고 [ALB](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AWSELB/20261210175411/ap-northeast-2/index.json) 730 × 0.0225 + 73 LCU·시간 × 0.008 + 주소 2개 × 730 × 0.005 = 24.309를 더한다. [API Gateway 요금표](https://aws.amazon.com/api-gateway/pricing/)에서 HTTP API의 VPC Link 자체에 대한 별도 시간당 단가는 미확인이다. 공개 HTTP API에서 백엔드로 연결하므로 사설 REST API 접속용 PrivateLink 엔드포인트를 따로 만들지 않는다.
- [AWS Budgets](https://aws.amazon.com/aws-cost-management/aws-budgets/pricing/)에서 환경별 월 실비와 예상액 경보를 설정하고 수신 시험을 거친다. 한도 초과 예상 시 신규 배포·증설을 보류하고 담당자가 비용을 확인한다. 알림은 지출을 자동 차단하지 않는다. 백업과 복원 훈련 예산은 유지한다.
- 실제 청구액, 백업 증가량과 복원 시간, 저장 키의 추가 버전, CPU 초과, 메시지, 추가 로그·전송, DNS 별칭 적용량, 환율·세금은 **미확인**이다. [GitHub Actions](https://docs.github.com/en/billing/reference/actions-runner-pricing)의 Linux x64 2코어 유료 100분은 별도 0.60 USD이며 실제 유료 사용량은 미확인이다.

### 추가 절약 방안

각 행은 추천안에서 해당 항목만 바꾼 월 차액이다. 난이도는 기존 x86 이미지·배포 경로에서 추가로 필요한 검증과 운영 부담으로 판단했다.

| 방안                                                                                                                    |  월 절약 USD | 단점과 조건                                                                                                                                                                                                                                                                                                                          | 난이도 | 추천 여부                  |
| ----------------------------------------------------------------------------------------------------------------------- | -----------: | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ | ------ | -------------------------- |
| ALB 제거와 공인 IPv4 2개 감축                                                                                           |        23.69 | 현재안 대비 금액이다. TLS와 배포 상태를 직접 확인해야 한다.                                                                                                                                                                                                                                                                          | 중     | 추천안에 포함              |
| Fargate ARM 온디맨드                                                                                                    |         2.07 | 730 × (0.25 × 0.03725 + 0.5 × 0.00409) = 8.29. 이미지·네이티브 의존성·복귀 빌드 호환 확인 필요                                                                                                                                                                                                                                       | 중     | 보류 · 효과 작음           |
| [Fargate Spot](https://aws.amazon.com/fargate/pricing/) x86 상시                                                        |         7.25 | [서울 변동 단가](https://dftu77xade0tc.cloudfront.net/fargate-spot-prices.json)로 730 × (0.25 × 0.013968 + 0.5 × 0.001533) = 3.11. [중단 2분 전 통지](https://docs.aws.amazon.com/AmazonECS/latest/developerguide/fargate-capacity-providers.html) 후 대체 용량이 없으면 마감 조회 불가                                              | 중     | 비추천                     |
| 영업시간만 서버 가동                                                                                                    |         7.01 | 365시간 중지로 컴퓨팅과 IPv4를 절반 절약. 기동 지연·인증서·서비스 등록 점검과 시간 외 조회 대응 필요. 정지 중 복원 지표 수집 대체 비용 미확인                                                                                                                                                                                        | 중     | 비추천                     |
| 영업시간만 RDS 가동                                                                                                     |    최대 9.13 | 365 × 0.025. [재기동](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_StopInstance.html)에 수분~수시간, 7일 후 자동 시작. 저장 비용은 지속되고 [정지 중 자동 백업](https://docs.aws.amazon.com/AmazonRDS/latest/UserGuide/USER_WorkingWithAutomatedBackups.BackupRetention.html)이 생성되지 않아 연속 복구 검증에 부적합 | 높음   | 제외                       |
| 남은 공인 IP 1개 제거                                                                                                   | 총 3.65 이하 | 외부 경로 대체 전 상한. 인터페이스 엔드포인트 하나도 한 AZ에서 730 × 0.013 = 9.49에 처리료 별도. IPv6 전용은 이미지·인증 등 모든 의존 경로 확인 필요                                                                                                                                                                                 | 높음   | 비추천                     |
| [SSM Parameter Store](https://aws.amazon.com/systems-manager/pricing/) 표준 SecureString                                |         1.20 | 3개 × 0.40만 제거. TLS는 Secrets Manager에 유지하고 API·KMS 비용은 보수적으로 유지한다. 표준 크기·처리량 제한과 교체·이전 값 무효화 절차 필요                                                                                                                                                                                        | 중     | 비추천                     |
| 진단 로그 보관 30일 → 7일                                                                                               |        0.024 | 균등 발생 시 0.0314 × 23/30 절감. 수집료는 같고 조사 기간이 짧아진다. 감사·백업은 유지                                                                                                                                                                                                                                               | 낮음   | 비추천                     |
| [Lightsail](https://aws.amazon.com/lightsail/pricing/) Linux 한 대                                                      |    최대 7.01 | [서울](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonLightsail/20261207220356/ap-northeast-2/index.json) IPv4 포함 1 GB 번들 월 7과 태스크·주소 14.01 비교. 사설 연동·접근 차단 재설계, 패치·장애 대응 필요                                                                                                          | 높음   | ADR-017 변경 필요 · 비교만 |
| [EC2](https://pricing.us-east-1.amazonaws.com/offers/v1.0/aws/AmazonEC2/20261219005551/ap-northeast-2/index.json) 한 대 |    최대 2.04 | t4g.micro Linux 730 × 0.0104 + gp3 8 GB × 0.0912 + IPv4 3.65 = 11.97. ARM 검증·패치·이미지 복구 추가                                                                                                                                                                                                                                 | 높음   | ADR-017 변경 필요 · 비교만 |

두 가상 서버 비교는 애플리케이션 서버만 바꾼 부품 가격 차이다. DB를 같은 서버에 두면 RDS 14일 백업·PITR 조건과 달라져 제외한다. 동등한 사설 연결, 운영 인력과 추가 백업 비용을 반영한 순절약액은 미확인이다.

**최저가안 재계산** · 영업시간은 예시로 월 365시간을 잡았다. [ARM Spot 지원 조건](https://docs.aws.amazon.com/AmazonECS/latest/APIReference/API_CapacityProviderStrategyItem.html)은 Linux ARM64 플랫폼 1.4.0 이상이다. 공통 29.70085에서 표준 파라미터 1.20과 진단 로그 0.0314 × 23/30을 빼고 통합 0.62230, ARM Spot과 IPv4 365 × (0.25 × 0.011175 + 0.5 × 0.001227 + 0.005), [예약 실행](https://aws.amazon.com/eventbridge/pricing/) 62회 × 1/백만을 더해 32.17 USD다. 등록비는 한 달치로 유지한다. ARM·Spot·시간 단축의 개별 절약액을 더하면 같은 컴퓨팅 비용이 중복된다. Spot 가격과 가용 용량은 변동한다. 정지 중 지표 누락 경보에 응답할 대체 수단의 비용은 미확인이다.

[신규 계정](https://docs.aws.amazon.com/awsaccountbilling/latest/aboutv2/free-tier-plans.html)은 신규 AWS 고객의 가입 크레딧 100 USD와 지정 활동 완료 시 추가 최대 100 USD 대상이다. 무료 플랜은 6개월 또는 크레딧 소진 중 먼저 도달하는 시점에 끝나며 서비스 제한이 있다. [무료 구간](https://aws.amazon.com/free/)은 계정 생성일·플랜·서비스·조직 합산 사용량을 확인해야 한다. 예를 들어 [Cognito](https://aws.amazon.com/cognito/pricing/) 직접 로그인 Lite·Essentials는 계정 또는 조직당 월 1만 MAU까지 해당한다. 이 계정의 자격은 미확인이고 세 안 모두 혜택을 차감하지 않았다.

## 문서로 대조한 사례와 남은 결정

| 입력 사례                                                      | 설계상 판정                                                 | 후속 실측         |
| -------------------------------------------------------------- | ----------------------------------------------------------- | ----------------- |
| 검증 주소 누락 또는 개발 토큰으로 접근                         | 연결 불가 또는 인증 거절. 연습 화면으로 우회 금지           | BASE-09, AUTH-01  |
| 등록 기기와 점주 PIN으로 자기 매장 조회 후 다른 매장 키로 반복 | 첫 조회만 허용. 두 번째 응답에 타 매장 자료 0건             | AUTH-01, STAGE-01 |
| 검증 역할로 운영 변경 또는 다른 다이제스트 제출                | 역할 인수 또는 배포 단계에서 중단. 기존 버전 유지           | STAGE-01          |
| 로그에 합성 연락처 포함 또는 경보 전달 실패                    | 원문 노출 시 시험 중지. 전달 실패 시 수동 확인              | OBS-01            |
| 장애 12시, 마지막 정상 거래 11시 56분, 대조 완료 12시 28분     | 4분·28분으로 시간 기준 충족. 한 건이라도 누락되면 전환 불가 | RESTORE-01        |

위 사례는 문서상의 예상 판정이다. AWS 연결·배포, 접근 거절, 실청구, 백업·복원 시간과 현장 업무는 미검증이다. 이 설계를 철회할 때는 문서 변경만 되돌린다.

다음 사항은 실제 자원 생성이나 실자료 처리 전에 결정해야 한다.

1. 검증·운영 각각의 월 한도, 복원 훈련 한도, 경보 기준과 초과 시 중단 결정자는 누구인가?
2. 검증 전용 환경 한 벌을 상시 가동하고 마감 외 점검 중 조회 중단을 허용할 수 있는가? 사용할 도메인과 환경별 계정은 무엇인가?
3. 배포 승인·실행, 긴급 차단, 비밀값 교체, 백업 접근·복원, 재개 승인과 경보 수신은 누가 맡으며 부재 시 누구에게 연락하는가?
4. 자료 종류별 수집 허용 범위, 열람자, 보존·삭제 기한, 복원 후 재삭제 근거와 점주 동의는 어떻게 확인할 것인가?
