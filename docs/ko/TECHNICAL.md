# Rust-first 기술 가이드 (한국어) · v1.1.1

Linux x86_64에서 Python 테스트 571개를 통과했습니다. Apple Silicon은 크로스 타깃 검사만 수행했습니다. 아래 Mac 실기 테스트 결과는 v1.1.0의 기록입니다. `LOCAL_DIAGNOSIS_ONLY`

[README](README.md) · [전체 CLI 명세](../technical/RUST-FIRST.md) · [검증 근거](../RELEASE-EVIDENCE.md)

![상세 흐름도](../../assets/runtime-flow-ko.svg)

## 현재 Rust 실행 경로

데모, 수신·라우팅 원장, 정규 JSON/HMAC, 인증 SQLite WAL 저널, 범위별 page/feed, 완료 감사, 로컬 통신 클라이언트·서버 및 파일 인증서 발급·검증은 네이티브 Rust로 실행됩니다. 계획·평가 및 호스트 연동 Python 도구는 명시적인 호환 기능으로 남아 있습니다. 실행 파일 부재·변조 시 자동 전환 없이 중단합니다.

```sh
./swarm-signal doctor
./swarm-signal demo --lanes 4
./swarm-signal build  # source-only checkout, existing Rust required
python3 -B tools/native-ledger-rust/tests/public_cli_smoke.py
```

- `ledger DB_PATH`: JSON-lines 입력/출력. 일반 원장과 인증 저널은 다른 파일을 사용합니다.
- `serve DB MANIFEST_JSON BASE64_KEYS_JSON`: 루프백 READY 포트, 8개 작업자 입장 상한, 절대 기한.
- `client MANIFEST_JSON ACTOR_KEY_JSON ACTOR PORT`: append/events/feed JSON 요청, manifest·actor·challenge에 묶인 인증.
- `issue` / `verify`: 실제 결과물과 증거 바이트, 독립 검증 키, 실행 ID가 일치해야 합니다. 기존 출력은 덮어쓰지 않습니다. [세부 인수](../technical/RUST-FIRST.md) 참조.
- 응답 확인 실패는 UNKNOWN. 쓰기 여부를 단정하지 말고 영속 저널을 대조한 다음 동일한 봉투만 멱등적으로 재시도합니다.
- 캐시는 경로·스키마·데이터 버전을 검사하여 무효화합니다. recent-idle은 선택 연구 모드이며 기본 FIFO입니다. 합성 순차 100 행위자 읽기 1.89배·전체 1.55배, 혼합 동시 처리량 미확인.

Linux x86_64와 Apple Silicon macOS 핵심 기능을 확인했습니다. Intel Mac/Windows, 실제 100/1000개 AI 실행, 원격 신원·TLS, 생산 환경 성능은 검증하지 않았습니다. 실제 키와 민감한 기록을 공유하지 마세요.

---

## 이하 기존 Python 기준의 상세 설계 및 호환 참고 자료 (역사적)

이전 구현과 예제를 보존합니다. 현재 기본 경로 및 완료 검증에는 위 Rust CLI를 사용합니다. 과거 패키지·버전·검증 주장은 당시 범위로 한정합니다.

# Swarm Signal 기술 문서 · AI 연동 가이드

본문의 245개 항목 ZIP 해시는 이전 벤치마크 소스에 해당합니다. 현재 5개 언어 제품 아카이브는 별도의 SOURCE-MANIFEST.json을 사용합니다([제품 기준](../RELEASE-EVIDENCE.md)).

**제품 v1.0.0 · 비공개 소스 기준판**

[한국어 소개](README.md) · [English architecture](../technical/architecture.md) · [English AI integration](../technical/AI-INTEGRATION.md) · [스킬 원문](../../skills/swarm-signal/SKILL.md)

Swarm Signal은 여러 AI가 독립적으로 탐색하고, 그 과정에서 얻은 근거를 필요한 상대와 공유하도록 운영하는 방법입니다. 이 저장소에는 이식 가능한 지침 스킬, 로컬 Python 도구, 선택적인 진단·가속 도구가 있습니다. **AI 모델이나 에이전트 실행기, 클라우드 서비스, 호스팅 플랫폼, 에이전트를 생성하는 MCP 서버는 아닙니다.**

이 문서는 구현된 인터페이스, 로컬 실측, 프로토타입, 미래 배포 설계를 서로 구분합니다. 제품 기준 버전은 1.0.0이며 기존 플러그인 매니페스트의 10.0.0은 별개의 버전 축으로 유지합니다.

---

## A. 기술 아키텍처

### A1. 설계의 목적

어려운 문제를 여러 방법으로 탐색할 때, 먼저 실패한 탐색이 정확한 반례를 남기면 같은 실수를 반복할 다른 탐색자에게 도움이 됩니다. 다만 실패의 입력, 실행 조건, 버전, 근거가 정확해야 합니다. 모든 메시지를 일괄 방송하면 독립성이 약해지며 읽기·통신·토큰 비용이 늘어날 수 있습니다. 모든 작은 판단을 상위 에이전트 승인에 맡기는 방식도 시간 낭비가 될 수 있습니다.

Swarm Signal의 기본 원칙은 다음과 같습니다.

- 공유 전에 각 탐색자의 최초 독립 가설을 기록합니다.
- 재현 가능한 짧은 근거를 관련 있고 권한이 있는 수신자에게만 전달합니다. 소수의 반례와 필수 경고를 신속히 다루되 접근 범위를 확대하지 않습니다.
- 정확히 같은 조건에서 확인된 실패와 새로운 가설을 구분합니다. 다수결은 증명이 아니며 아직 시험하지 않은 방법은 중복으로 판정하지 않습니다.
- 후보 결과물과 실제로 전달받은 근거의 반영을 독립적으로 확인합니다. 근거 있는 기각도 인정합니다.
- 목표 달성형은 미리 정한 기준을 실제로 통과한 첫 후보를, 최적화형은 예산·기한과 독립 평가에 따른 개선을 중심으로 선택합니다.
- 결과를 수렴한 뒤에도 실패·검증 근거를 보존하고, 실제 실행 환경에서 권한에 따라 불필요한 작업을 중지합니다.

유용한 결과물이 목표입니다. 이벤트 수, 작업 시간, 시험 자체, 탐색자가 스스로 매긴 점수를 늘리는 것이 목표가 되어서는 안 됩니다.

### A2. 시스템 구성

```text
                    권한이 있는 호스트 / 프로젝트 소유자
       고정 작업·입력·평가·시간·예산·권한
                              |
                    호스트 자체 기능으로 AI 실행
                              |
        +---------------------+---------------------+
        |                     |                     |
     탐색자 A              탐색자 B              탐색자 C ...
     독립 작업공간         독립 작업공간         독립 작업공간
     독립 가설             독립 가설             독립 가설
        |                     |                     |
        +--------------- 관련 근거만 ---------------+
                              |
       로컬 인증 통신 / 신뢰된 저널 운영자
       순서 있는 서명 이벤트, 관련 offer, 실제 수신
                              |
              증거 저장소         독립 검증자
              정확한 SHA-256      실제 시험과 판정
                         \        /
                          완료 게이트
                          인증서 어댑터
                              |
              호스트 기본 중지 / 승인된 반영·배포
```

이 구성은 논리적인 관계를 나타낸 것이며 이미 구축된 분산 배포 구조를 뜻하지 않습니다. 포함된 인증 통신은 로컬 루프백 TCP입니다. 원격 호스트의 에이전트 실행, 네트워크, 작업공간 외부의 저장소, 실제 실행 중지는 호스트가 별도로 제공해야 합니다. 경로를 계산하거나 요약을 만든 것만으로 정보가 전달되지는 않습니다.

|계층|구현된 주요 인터페이스|경계|
|---|---|---|
|운영 방법|[SKILL.md](../../skills/swarm-signal/SKILL.md), [호스트 운영](../../skills/swarm-signal/references/host-operator.md), [선택적 공유](../../skills/swarm-signal/references/selective-sharing.md)|지침입니다. 모델의 독립적 사고나 실행 권한을 강제하지 않습니다.|
|일반 이벤트·증거·후보 경쟁|[signal_demo.py](../../skills/swarm-signal/scripts/signal_demo.py), [durable_signal.py](../../skills/swarm-signal/scripts/durable_signal.py), [evidence_bus.py](../../skills/swarm-signal/scripts/evidence_bus.py), [competition_run.py](../../skills/swarm-signal/scripts/competition_run.py)|로컬 이벤트/경쟁 도구입니다. 자체 상태 보고는 암호학적 인증이 아닙니다.|
|인증된 완료 확인|[auth_gate.py](../../skills/swarm-signal/scripts/auth_gate.py), [journal_gate.py](../../skills/swarm-signal/scripts/journal_gate.py), [completion_gate.py](../../skills/swarm-signal/scripts/completion_gate.py), [certificate_gate.py](../../skills/swarm-signal/scripts/certificate_gate.py)|명시된 인증 완료 프로토콜의 기준 구현입니다.|
|로컬 통신·상태 투영|[transport_gate.py](../../skills/swarm-signal/scripts/transport_gate.py), [receipt_ledger.py](../../skills/swarm-signal/scripts/receipt_ledger.py), [route_ledger.py](../../skills/swarm-signal/scripts/route_ledger.py), [ready_probe.py](../../skills/swarm-signal/scripts/ready_probe.py)|실제 로컬 통신과 수신 기록·경로 상태입니다. 원격 서비스도 호스트 전체의 접근제어(ACL)도 아닙니다.|
|증거 출처·스코프|[failure_card_v2.py](../../skills/swarm-signal/scripts/failure_card_v2.py), [failure_link_audit.py](../../skills/swarm-signal/scripts/failure_link_audit.py), [evidence_scope_gate.py](../../skills/swarm-signal/scripts/evidence_scope_gate.py), [recipient_eligibility.py](../../skills/swarm-signal/scripts/recipient_eligibility.py), [recipient_batch.py](../../skills/swarm-signal/scripts/recipient_batch.py)|신뢰된 호스트의 사전검사와 감사 결과입니다. 실제 접근·수신이나 신원 증명은 아닙니다.|
|선택적 실패 공유·계획|[failure-exchange](../../tools/failure-exchange/README.md), [priority_delivery.py](../../tools/failure-exchange/priority_delivery.py)|코디네이터용 선택적 보조 도구입니다. 계획을 실제 전달·수신·중지로 추정하지 않습니다.|
|관측과 로컬 실행 지원|[swarm_cli.py](../../skills/swarm-signal/scripts/swarm_cli.py), [multiswarm_observe.py](../../skills/swarm-signal/scripts/multiswarm_observe.py), [process_supervisor.py](../../skills/swarm-signal/scripts/process_supervisor.py)|로컬 관측 및 소유한 직접 자식 프로세스 관리입니다. AI 호스팅 기능이 아닙니다.|
|선택적 가속·진단|[native-route](../../tools/native-route/README.md), [preflight](../../tools/swarm-preflight/README.md), [pods](../../tools/pod-coordinator/README.md)|Rust 로컬 경로 투영, 소스 진단(이 기준판의 pin 불일치에 주의), 관측 그룹입니다. Python 저널이 정본입니다.|
|실험 설계·평가|[real_trial_plan.py](../../skills/swarm-signal/scripts/real_trial_plan.py), [evaluation_catalog.py](../../skills/swarm-signal/scripts/evaluation_catalog.py), [coverage_audit.py](../../skills/swarm-signal/scripts/coverage_audit.py), [usage_receipts.py](../../skills/swarm-signal/scripts/usage_receipts.py), [evaluation_policy.py](../../skills/swarm-signal/scripts/evaluation_policy.py)|계획과 기록, 근거의 형식을 검증합니다. 실제 시험 실행을 자동 증명하지 않습니다.|

이 계층들은 모든 런타임에 통합되어 있는 단일 데몬이 아닙니다. 실제 문제 해결에 필요한 최소 구성부터 선택합니다.

### A3. 일반 이벤트와 인증 이벤트는 별개입니다

[이벤트 계층 설계](../../skills/swarm-signal/references/event-layer.md)는 시작, 진행, 하트비트, 의존성, 후보, 검증, 실패, 종료 등의 일반적인 이벤트를 설명합니다. signal_demo.py 등의 로컬 프로토타입은 그중 제한된 일부를 구현합니다. 설계 예제를 그대로 인증 이벤트로 사용하지 마세요.

인증 완료의 정본은 completion_gate.py의 구체적인 스키마입니다.

**매니페스트 예제**

```json
{
  "run_id": "example-run",
  "workers": ["explorer-a", "explorer-b"],
  "verifiers": ["independent-verifier"],
  "criteria": ["fixed-regression-suite", "acceptance-check"],
  "candidate_worker": "explorer-a"
}
```

이 다섯 필드만 허용됩니다. 서로 다른 작업자(worker)가 최소 두 명, 독립 검증자(verifier)가 최소 한 명 필요하며 두 집합은 겹치지 않습니다. candidate_worker는 시작 전에 정합니다. 한 후보에 대한 완료 인증 도구는 일반적인 다중 후보 경쟁 레지스트리가 아닙니다. 많은 후보를 비교할 때는 경쟁 수명주기를 사용하고 인증용 매니페스트는 사전에 정확히 선언합니다. 후보 지정 정책을 바꿔야 한다면 새 실행으로 구분합니다. 결과를 본 뒤 당선자에 맞춰 매니페스트를 소급 구성하지 않습니다.

모든 이벤트에는 공통 필드 id, run_id, actor, kind가 있고, 종류별 추가 필드는 다음과 같습니다.

|종류|추가 필드|발행 주체와 의미|
|---|---|---|
|hypothesis|text|각 작업자가 한 번 기록합니다. 모든 작업자의 가설이 offer보다 앞서야 합니다.|
|offer|fact, evidence_sha256, recipients|작업자가 발행합니다. 고유 fact ID와 등록된 다른 작업자 중 명시적인 비어 있지 않은 수신 대상이 필요합니다.|
|receipt|offer|지정된 수신자가 실제로 offer를 얻은 뒤에만 기록합니다. offer/recipient 조합별 정확히 한 번입니다.|
|disposition|receipt, artifact_sha256, outcome, reason|지정된 수신자가 adopted 또는 rejected를 근거와 결과물 해시로 기록합니다.|
|verdict|disposition, artifact_sha256, passed, evidence_sha256|등록된 독립 검증자가 근거 있는 처분 결과에 대한 명시적인 통과 여부를 기록합니다.|
|candidate|artifact_sha256|매니페스트에 지정된 작업자가 기록합니다. 모든 수신 의무가 처리되어 독립 확인되었고 자기에게 온 offer가 최소 한 건 있어야 합니다.|
|final_verify|candidate, artifact_sha256, checks, evidence_sha256|독립 검증자만 발행합니다. 정확한 결과물과 선언된 모든 검사 항목이 명시적으로 통과해야 합니다.|

구조 게이트 통과, 인증 서명 검증, 완료 인증서는 서로 다릅니다. 구조 게이트는 역할, 필드, 참조와 의무를 검증합니다. 인증은 서명된 이력을 확인합니다. 인증서 어댑터는 실제 결과물·증거 파일과 예상 run ID까지 요구합니다. **해시는 바이트의 동일성을 증명할 뿐 주장의 진실까지 증명하지 않습니다.** 독립 검증자는 실제 내용을 검사·재현해야 합니다.

코드 상한: 결과물 최대 1 MiB, 이벤트 목록 최대 10,000건, 수신 의무 최대 10000 // 3건(각 수신자에게 receipt, disposition, verdict 의무가 있기 때문). 이는 구현 입력 제한이지 실제 에이전트 처리 능력이 아닙니다. 유효한 작업도 이벤트 수가 상한을 넘으면 인증되지 않을 수 있습니다. 맞추기 위해 실제 의무를 삭제하거나 가짜 수신자를 기록하지 않습니다.

**예시: 스케줄러의 실패 재현**

탐색 A와 B는 다른 휴리스틱을 먼저 기록합니다. B는 오프라인 비교 목적 함수에서 기한이 늦은 경고를 잠시 미루면 기한이 임박한 일반 항목도 제시간에 배치할 수 있는 반례를 찾았다고 가정합니다. B는 두 행짜리 정확한 입력, 목적, 관측된 실패, 근거 SHA-256을 기록하여 관련 권한이 있는 탐색자에게만 전달합니다. A는 실제로 읽어 확인하고 테스트한 후 변경했는지, 이미 독립적으로 같은 해결책을 발견했는지 남깁니다. 검증자는 A의 실제 결과물로 반례를 재현합니다. A가 수신 전에 이미 발견했다면 중복이지 공유로 얻은 새로운 개선점이 아닙니다. 이 계획상의 발견은 실제 필수 경고 전달 정책을 변경하지 않습니다.

### A4. 인증, 내구성 있는 이력, 통신

v1 이벤트 봉투(envelope)의 필드는 event, sequence, previous, mac입니다. HMAC-SHA256 입력은 정확한 도메인 swarm-signal/envelope/v1, 매니페스트의 정규 SHA-256, 이벤트 객체, 정수 시퀀스, 이전 봉투의 해시를 담은 정규 UTF-8 JSON입니다. 키를 정렬하고 불필요한 공백과 비유한 숫자를 허용하지 않으며, JSON 입력의 크기와 형식을 검사합니다. 상세 구현: [auth_gate.py](../../skills/swarm-signal/scripts/auth_gate.py).

- 검증자를 포함한 각 actor는 최소 32바이트의 개별 난수 키를 사용합니다. 재사용 키 및 HMAC 관점에서 실질적으로 동일한 키는 거부됩니다. 키 소유가 사람의 신원 증명은 아닙니다.
- 첫 sequence는 1이고 previous는 0이 64개인 문자열입니다. 이후에는 이전 봉투의 전체 정규 SHA-256으로 연결합니다. 같은 시퀀스나 이벤트 ID에 다른 내용을 기록하면 단순 중복이 아니라 충돌입니다.
- SQLite Journal에는 서명 기록, actor별 시퀀스, 연속 커밋 순서, 누락 구간, 매니페스트·키 결합 메타데이터가 저장됩니다. 저널 전체 커밋 증명은 신뢰된 actor 키에서 도메인 분리된 HMAC 재료를 사용하여 순서 있는 이력을 결합합니다. 원시 키 바이트 자체는 DB에 저장하지 않습니다. 서버/저널 운영자는 검증 재료를 가지고 있으므로 신뢰 경계 내부입니다.
- 누락은 원래 서명된 봉투를 정확히 재전송해야 합니다. 거부는 수신이 아니며 정확한 중복은 새로운 이벤트가 아닙니다.
- 이력 검증과 캐시 최적화는 잘못된 상태에서 실패 폐쇄(fail closed)합니다. 외부 체크포인트나 별도 보관 이력이 없으면 유효한 마지막 구간의 삭제를 항상 감지할 수 있는 것은 아닙니다. 키를 가진 특권 운영자가 적대적으로 격리된 구조가 아니며 외부에 앵커링된 투명성 서비스도 아닙니다.

transport_gate.Server는 로컬 루프백에서 대기하고 Client는 별도 도메인 및 챌린지를 사용하여 요청·응답을 인증합니다. **인증되지만 암호화되지는 않습니다.** 외부 네트워크에 노출하거나 검토하지 않은 터널로 공개하지 마세요. 입력 파싱 상한, 작업 기한, actor 검사 기능이 있습니다. 실제로 시험된 범위는 합성 내용을 가진 로컬 TCP 및 개별 프로세스입니다.

client.events(cursor, limit)는 기존 전체 이력 API를 유지합니다. 선택형 client.feed(cursor=None, limit=100)는 자기 이벤트, 자기에게 주소 지정된 offer 및 연결된 receipt/disposition/verdict, 실행 수준 결과만 선택하고 검증자에게는 전체 뷰를 제공합니다. 불투명 커서(opaque cursor)는 매니페스트·actor·순서 있는 이력의 앞부분에 결합됩니다. 반환 값을 안전하게 저장하여 다음 요청에 그대로 전달하고, 거부 발생 시 앞으로 건너뛰지 말고 원인을 조사합니다.

이는 관련 정보만 읽기 위한 통신 최적화이며 **기존 시스템의 접근제어(ACL)를 대체하는 기능이 아닙니다.** 전체 이력을 읽거나 DB에 직접 접근할 권한이 있는 자는 다른 기록도 볼 수 있습니다. feed 페이지는 수신 증명이나 전체 감사를 뜻하지 않습니다. 루프백을 공유할 수 없다면 허용된 공유 작업공간에서 하나의 신뢰된 writer가 서명 저널에 기록하고 실제로 polling하도록 구성할 수 있습니다. 원격 통신이 구현된 것으로 부르지 않습니다. 로컬 SQLite의 실행 중 백업은 WAL을 빠뜨린 파일 복사 대신 일관된 SQLite 백업 절차를 사용합니다.

[인증 작업 흐름](../../skills/swarm-signal/references/certified-workflow.md) · [통신 테스트](../../skills/swarm-signal/scripts/test_transport_gate.py)

### A5. 근거 및 수신 범위

다음 네 가지를 서로 분리합니다.

1. **무엇을 관측했는가:** 정확한 방법, 조건, 결과물 버전, 재현 방법, 실제 근거 SHA-256, 신뢰 상태를 남깁니다. 재현하지 못한 관측은 가설로 구분합니다.
2. **누구에게 전달할 권한이 있는가:** 호스트가 별도로 신뢰하여 고정(pin)한 스코프와 명시적인 허용 수신자를 사용합니다. 중요도나 작업자의 주장만으로 범위를 추정하지 않습니다.
3. **누가 실제로 받았고 무엇을 했는가:** 주소 지정된 수신자마다 서명된 receipt, 결과물에 결합된 disposition, 독립 verdict를 보존합니다. 전달 계획이나 알림만으로 수신으로 간주하지 않습니다.
4. **진실하거나 유용했는가:** 실제 결과물 또는 실험을 독립적으로 검증합니다. 독립 발견 중복과 채택을 구분하며 단순 수신에 인과적 기여를 부여하지 않습니다.

선택형 [evidence_scope_gate](../../skills/swarm-signal/scripts/evidence_scope_gate.py)는 PUBLIC(해당 run의 등록 actor, 인터넷 공개가 아님), RECIPIENT_LIMITED(명시 수신자·소유자 및 검증자의 감사 대상), AUDIT_ONLY(검증자)를 지원합니다. 매니페스트, 소유자, 증거 해시와 정규 스코프 해시를 결합합니다. 호스트가 요청자에 의존하지 않고 예상 스코프의 해시를 pin하고, 호출자의 신원을 별도로 인증하며 실제 근거 바이트를 제공해야 합니다. pin 누락, 내용 불일치, 미등록 요청자, 스코프 충돌은 읽기/전달 허용 근거가 될 수 없습니다. 필수 경고라도 범위 확대는 금지되며 허용된 운영자에게 충돌을 전달합니다.

[failure_link_audit](../../skills/swarm-signal/scripts/failure_link_audit.py)는 실패 근거를 서명된 offer/recipient 의무와 연결합니다. recipient_eligibility.review_recipient(...)는 해당 서명 링크를 찾고 로컬 스코프를 사전검사합니다. 호스트 내 선택적 recipient_batch.review_batch(data, keys, queries)는 한 번의 **변경되지 않는 서명 스냅샷**을 재사용합니다. 최대 1,000개의 요청을 담은 list를 전달하며, 각 요청은 아래 다섯 필드 순서의 tuple/list입니다.

- offer ID
- 별도로 인증된 수신자
- 별도로 신뢰된 스코프
- 고정된 예상 스코프 SHA-256
- 실제 증거의 hex 바이트

요청이 0건이어도 전체 서명 스냅샷을 정확히 한 번 감사하고, 각 요청의 링크·소유자·스코프·pin·payload 검증은 유지합니다. 동일한 요청도 동일한 순서와 개수로 반환됩니다. 스냅샷이나 키가 바뀌면 새 감사가 필요합니다. 이전 결과를 접근 권한으로 캐시하지 않습니다.

통과 결과는 의도적으로 READ_PREFLIGHT_PASSED_UNVERIFIED라고 표시하고 그 외는 UNKNOWN입니다. 신원, 실제 읽기/수신, 자동 중지, 방송 권한 또는 인과적 기여를 인정하는 결과가 아닙니다. 운영자는 호출자에게 해당 결과만 돌려주고 전체 요청, 다른 사람의 결과, 키, 서명 감사 이력을 공유하지 않습니다. [정확한 배치 계약](../../skills/swarm-signal/references/recipient-batch.md)

**실패 공유와 정정.** [failure-exchange 프로토타입](../../tools/failure-exchange/README.md)은 신뢰된 인메모리 보조 조언 도구이며 정본 저널이 아닙니다. 서명된 경로는 정확한 run, 매니페스트 해시, 수신자, 스코프 해시, 커밋된 offer ID와 payload 해시를 결합합니다(합성 모드는 명시적으로 다름). 보고·재현 확인자·수신 서명의 도메인과 실질적 키도 서로 다릅니다. 정정은 독립 재현 확인, 기존 생산자 서명, revision 증가, 현재 활성인 이전 ID 참조와 정확한 스코프 유지가 필요합니다. 이전 수신자는 정정을 받아야 합니다. 이전 이력이 없는 새 수신자는 경고를 받을 수 있지만 앞선 근거를 얻기 전에는 조언을 보류해야 합니다. 중앙 역할의 전체 검증 키 묶음을 일반 작업자에게 제공하지 않습니다.

동일 근거는 중복 제거하되 서로 충돌하는 관측은 남깁니다. 동일 방법·조건·버전에서 독립 서명으로 재현된 정확히 같은 실패만 회피합니다. 하나의 사례가 실패했다고 작업자 전체, 가설 종류 전체 또는 별도 문제를 무효화하지 않습니다.

### A6. 우선순위, 정상 수렴, 점수

선택형 priority_delivery.plan은 인증된 경로 wire, 도착과 inclusive deadline(선언한 로컬 tick 기준), 용량과 선택적 horizon을 입력받습니다. 최대 10,000행, wire 전체 32 MiB로 제한하며 혼합 컨텍스트나 충돌 중복 경로를 거부합니다. 정확히 같은 항목만 중복 제거합니다. 예약된 항목과 명시적인 pending 메타데이터를 반환하며 수신 상태는 UNKNOWN입니다. I/O, 전달 기록, 중지 권한을 제공하지 않습니다. [검증 가드](../../tools/failure-exchange/deadline_plan_guard.py)가 반환 슬롯의 제약을 독립 검증합니다. 실험 스케줄러에 wire나 키가 아닌 메타데이터만 전달합니다.

- legacy (기본값): 모든 필수 경고 우선, 이후 가장 빠른 deadline, 경과 시간, 안정적인 digest.
- warning_deadline_fast (선택적): 아직 기한을 지킬 수 있는 경고를 deadline 순으로 우선합니다. 만료된 경고도 보존하고 모든 필수 경고가 일반 항목보다 앞섭니다.
- deadline_experimental (선택적이며 **오프라인 비교 전용**): 제시간 경고 수, 제시간 일반 항목 수, 경고·일반 항목의 지연을 차례대로 최적화하는 사전식 우선순위입니다. 만료된 경고보다 일반 항목을 먼저 배치할 수 있으므로 실제 경고 운영 정책으로는 승인되지 않았습니다. 큰 입력에 대한 제한된 휴리스틱의 전역 최적성도 보장하지 않습니다.

로컬 경쟁은 미리 정한 합격 기준을 통과한 단일 후보를 확정하고 새로운 논리 작업을 차단할 수 있습니다. **실제 AI가 중지됐다는 증거는 아닙니다.** 호스트의 실제 취소/종료 확인을 관측하고 늦게 도착한 결과와 사용량도 보존합니다. 상태가 불명확하면 중복 실행하지 않습니다. [ProcessSupervisor](../../skills/swarm-signal/scripts/process_supervisor.py)는 명시적으로 실행해 소유한 로컬 직접 자식 프로세스만 관측하며 AI 실행기, 전체 자손 프로세스 제어기, 샌드박스가 아닙니다. 셸 해석 없이 명시적 argv를 받아도 신뢰할 수 없는 실행 파일이 안전해지는 것은 아닙니다.

증거 기반 누적 가점에는 자의적인 100점 상한이 없습니다. 엄격한 안전·합격 조건은 점수와 별개입니다. 목표 및 비교 기준을 먼저 정하고, 실제로 독립 확인되어 채택된 개선만 가산합니다. 자기 보고, 대기 시간, 중복 공유나 에이전트 수는 가점 대상이 아닙니다. 큰 최적화 작업에서는 가장 효과가 높은 단계에서 최소 다섯 번의 완료된 독립 개선 루프 또는 실제 1시간의 집중 작업을 권장하며 사용자가 정한 안전·비용·기한·중지 조건을 우선합니다. 작은 작업을 불필요하게 늘리는 이유가 아닙니다. [평가 정책](../../skills/swarm-signal/references/evaluation-policy.md)

### A7. 규모별 실제 근거와 해석의 한계

넓은 탐색은 가치와 비용을 함께 가져옵니다. 작업자 수를 늘리면 전체 연산량과 발견 가능성이 증가할 수 있지만, 같은 예산을 너무 많은 작업자에게 배분하면 깊이 있는 탐색이 줄어듭니다. 강한 단일 AI, 공유 없는 독립 Best-of-N, 같은 인원·조건에서 선택적 근거를 공유하는 방식의 세 비교가 필요합니다. 통신의 효율은 모델 결과의 향상을 곧바로 증명하지 않습니다.

|결과|실제로 측정한 것|확인되지 않은 것|
|---|---|---|
|논리 탐색 1,000개|단일 프로세스 합성 이벤트 데모와 별도의 로컬 투영/SQLite 테스트|1,000개의 실제 AI 동시 실행|
|수신자 배치 검토|합성 수신자 100명·요청 202건에서 실제 로컬 Python 연산 시간의 중앙값: 기존 감사 반복 5.885225546초 → 선택된 배치 0.052289204초, 정확한 출력 일치. 별도의 1,000 요청 스트레스: 최적화 단일 스캔 약 0.727초 vs 선택된 배치 약 0.135초|LLM 추론 속도·비용, 종단 간 읽기, 제공자 접근, 실제 AI 100개 동시 실행, 공유의 인과적 효과|
|필수 경고 일정 계획|고정 합성 236사례: legacy의 기한 내 경고 11,766 → warning-fast 방식 15,583, 기한 내 일반 8,528 유지. 후보 프로그램의 품질과 속도 시험|네트워크 SLA, 모든 조건에서 지연 개선, 모델 실행 시간/가격|
|범위 선택 feed|합성 actor 20명 비교에서 실제 로컬 TCP 응용 프레임 바이트: 762,040 → 107,722, 다른 고정 입력은 809,175 → 186,968. 기존 전체 API 유지|WAN 비용 절감, 외부 서비스 처리 능력, 기밀성|
|선택적 관측 pod|논리 actor 100명: 중앙 관측자 유입 380,665 → 4,377 직렬화 바이트. 효율적 star 전체 비교는 419,157 → 428,159 바이트로 증가하고 경과 시간도 증가|시스템 전체 속도/비용 개선 보장|
|합성 난문 탐색|고정 평가·계산 예산 비교에서 일부 품질 향상과 동일 실패 감소, 일부 포화 또는 다양성 감소|일반 LLM에서의 성공 보장, 보편적인 향상 배수|

실제 유지보수 실험에서는 독립 실행된 AI 후보가 실제 코드도 개선했습니다. 기한 계획기 비교에서 단일·독립·공유 방식의 후보 13개를 고정했고 모두 236개 필수 검사와 172개 작은 정확 해 비교를 통과했습니다. 여러 방식이 동일한 최고 고정 품질에 도달했으며, 최종 반복 시간 비교에서 선택된 구현의 로컬 스트레스 시간은 약 0.658초, 한 단일 후보 3.296초, 최고 품질 독립 방식의 속도 비교 후보 1.036초였습니다. 전달된 예약 여유(reservation slack) 발견이 한 후보의 격리 휴리스틱 시험을 바꿨으나 전체 성능에 미친 인과 효과는 확정하지 못했습니다. 다른 공유 아키텍처는 품질을 유지했지만 실행 시간을 악화시켰습니다. 보편적인 Swarm 우위의 증거가 아니라 실제 부정적·중립적 결과도 포함한 비교입니다.

최종 수신자 배치 시험에서는 실제로 독립 실행된 네 구현과 강한 로컬 비교 구현이 동일한 275개 공통 검사를 모두 통과하고 동일한 정답을 만들었습니다. 선택된 배치는 전체 감사 반복을 줄였습니다. 이는 소프트웨어의 실제 개선이지만 단순한 이 문제에서 에이전트 간 공유가 가치를 더했다는 증명은 아닙니다.

정확한 제공자 모델 revision, 추론 토큰, 제공자 비용 및 동등한 실 AI 20/50/100개 비교 실적은 확인하지 못했습니다. 초기 실패 학습·다양한 탐색·효율적인 경로의 미래 효과라는 가설과 측정된 실행 시간·시험된 동작·제한된 실제 유지보수 시험이라는 관측을 구분합니다.

[난문 비교 근거](../hard-problem-scaling-evidence.md) · [release evidence](../RELEASE-EVIDENCE.md) · [변경 이력](../../CHANGELOG.md) · [스케일 벤치마크 범위](../../tools/scale-bench/README.md)

이곳의 어떤 측정도 실제 운영 준비 완료, 이용자 수용 또는 실 AI 1,000개 실행 능력을 증명하지 않습니다.

### A8. 버전 및 호환성·무결성

- 제품 v1.0.0은 비공개 소스의 제품/문서 기준 버전이지 공개 설치 출시가 아닙니다. 매니페스트 10.0.0은 유지하고 기존 v1.5.9 동작은 호환 경로의 과거 비교 기준입니다. 기존 인증서나 패키지는 변경된 결과물을 인증하지 않습니다.
- 기본은 Python 표준 라이브러리입니다. 실제 역사적 시험 환경은 Linux/POSIX Python 3.12였으며 일부 문법은 3.10 이상을 요구합니다. Linux x86_64를 대상으로 선택형 Rust 경로와 진단을 각각 시험했지만 macOS/Windows 또는 모든 호스트와의 호환성을 보증하지 않습니다. 기본 Python 실행에 Rust를 새로 설치할 필요는 없습니다.
- **선택적 Rust preflight 래퍼는 이 전체 소스 기준판과 일치하지 않습니다.** 래퍼는 과거 Python 소스 63개 파일의 pin을 포함하지만 최종 수신자 배치 패키지는 147개 스크립트 항목을 기록합니다. 최종 스크립트 매니페스트 SHA-256은 28cc9d5b7d5c13e01286dfaad774570d200634f2c505a93c47829a0bc7c7b850이며 래퍼의 내장 SHA-256은 e2a5767bf8f714412a0ab57587d69c3d6dae07450f3daf3cc53106d87873619f입니다. 불일치 시 실패 폐쇄해야 하며 전체 최신 소스의 검증된 preflight가 아닙니다. 비교를 우회하거나 해시만 갱신해서는 안 됩니다. 별도 승인을 받아 정확한 매니페스트·내장 값·독립 시험을 검토해야 합니다.
- 선택적 네이티브 투영은 지원 범위를 벗어나거나 오류가 나면 정확한 Python 처리로 돌아갑니다. 빌드 매니페스트/해시는 로컬 무결성 검사이지 코드 서명이나 출처 인증이 아닙니다. receipt 레지스트리의 작업자 수는 2–100명이고 별도 인증 매니페스트의 그룹은 10,000개 이름까지 허용하되 이력 상한이 적용됩니다. 이는 추천 동시 실행 인원 수가 아니라 구현의 제한입니다.
- 기존 events()와 단일 수신자 조회 API는 유지하며 feed 및 batch의 추가 기능은 선택 사항입니다. 새 최적화를 사용하기 위해 기존 권한, 필수 경고, 경로 또는 DB 스키마를 임의로 바꾸지 않습니다. 실제 마이그레이션 전에는 백업과 시험을 진행하며 모든 과거 프로토타입이 이전 스키마로 돌아갈 수 있는 것은 아닙니다.
- 이 기준판의 검증된 고정 source-only ZIP SHA-256: 2a7195195781d5d63eda80d56760a4dff36fdc95bd517c7c0c8aa43a5bc5c28c. 기본 검사 557개, 압축 해제 스모크 47개, failure-exchange 시험 39개가 통과했습니다. 서로 다른 범위의 시험 집합이며 독립 AI 시험의 횟수가 아닙니다. 해시는 해당 ZIP만 식별하며 이후 문서가 추가된 다른 트리까지 검증하지 않습니다.
- [release evidence](../RELEASE-EVIDENCE.md)는 검토한 allowlist, 정확한 소스 경로, 길이 및 해시를 사용합니다. 새 패키지는 권한 내에서 재구성하고 별도 검증해야 합니다. 무결성 검사에 성공해도 라이선스 선정, 공개, 설치 또는 운영 배포 권한은 생기지 않습니다.

### A9. 미래의 설계 문제

원격 이벤트 브로커, 외부 결과물 저장소, backpressure, 독립 키 관리, 검증 가능한 호스트 간 장애와 취소, 넓은 규모의 실제 모델·시간·비용 비교는 장기 설계 방향입니다. 각각 별도의 엔지니어링과 권한 문제입니다. 로컬 HMAC 저널, 논리 actor 모의실험, 호스트의 기능 선언, Rust 속도 비교가 해당 기능의 실제 운영 구현을 증명하지 않습니다.

여러 방법을 시험할 가치가 있는 난문에서 시작하여 가장 작은 유용한 Swarm을 단일 및 독립 방식과 비교합니다. 측정된 품질·신뢰성·중복 감소가 추가 자원을 정당화하는 경우에만 탐색의 폭을 늘립니다.

---

## B. AI 연동 및 재현 방법

### B1. 빠른 도입

소유자가 승인한 비공개 저장소 사본 또는 정확한 소스 아카이브를 준비하고 AI에게 [스킬 파일](../../skills/swarm-signal/SKILL.md)을 읽게 합니다. 호스트에 설치할 권한이나 공개 라이선스가 있다고 가정하지 않습니다. Codex 또는 다른 AI에 스킬 등록 기능이 있으면 해당 호스트의 공식 절차를 따르거나 승인된 스킬 폴더를 직접 참조합니다. 스킬 등록 기능이 없는 AI도 파일을 읽고 프롬프트로 운용할 수 있습니다.

Gemini/Antigravity, ChatGPT, Claude를 비롯한 각 호스트의 실행 도구, 통신 방식, 제한 및 보안 정책은 다를 수 있습니다. 이 프로젝트는 특정 제공자의 설치 명령, 에이전트 실행 MCP, 계정 비밀 또는 모든 호스트에서 동작한다는 보증을 제공하지 않습니다. 임의의 설치 API나 클라우드 URL을 만들지 말고, 지침만을 이유로 새로운 계정 연결·서비스 상시 실행·도구체인 설치를 하지 마세요.

**AI에게 전달할 프롬프트 예제**

> skills/swarm-signal/SKILL.md와 docs/ko/TECHNICAL.md 및 관련 참고 문서를 읽어. [구체적인 어려운 문제]를 기존 권한, 비용, 기한 안에서 해결해. 결과물, 합격 테스트와 비교 기준을 먼저 고정해. 실제 호스트가 독립 작업과 통신을 지원하는지 확인해. 유효하다면 각각 독립된 작업공간을 제공하고, 서로의 정보를 읽기 전에 서로 다른 최초 가설을 기록해. 재현 가능한 새로운 실패와 중요한 근거만 fact ID와 근거 해시로 관련·허용된 수신자에게 전달해. 실제 수신, 중복, 변경, 독립 검증과 미완료를 구분해. 동일한 고정 시험으로 실제 결과물을 비교해 목표 달성형은 최초 합격 후보를 채택하고, 최적화형은 근거와 예산이 정당화할 때만 계속해. 무단 에이전트 실행, 지출, 공개 또는 허위 인증 주장을 하지 마. 사용 가능한 결과물, 독립 검증, 실측 및 미확인 사항을 돌려줘. 호스트에서 인증 저널과 인증서 게이트를 실제 실행할 수 없다면 완료를 꾸며내지 말고 UNVERIFIED라고 표시해.

병렬 실행을 지원하지 않아도 단일 AI로 실제 검증 가능한 시도를 하거나 탐색 계획을 세울 수 있습니다. 동일 모델이 생각한 여러 아이디어를 독립적으로 실행된 여러 AI라고 보고해서는 안 됩니다.

### B2. 호스트에 맞는 가장 작은 구성

|이미 사용 가능한 호스트 기능|권장 구성|주장할 수 있는 범위|
|---|---|---|
|텍스트/파일 읽기만 가능|스킬, 고정 합격 기준, 실제 제공된 근거|운영 계획 또는 단일 실제 작업, 인증은 UNVERIFIED|
|허용된 독립 작업자 도구|호스트 기본 실행, 격리 작업공간, 관련 근거 직접 전달, 독립 검증|실제 관측한 실행·결과. 채팅만으로 인증 불가|
|Python과 신뢰된 공유 작업공간|Python 보조 도구, 신뢰된 저널 운영자, 서명 append 및 polling|실제 기록한 로컬 이벤트·수신. 원격 네트워크 아님|
|같은 머신의 루프백 TCP 및 신뢰된 운영자|transport_gate.Server/Client, 인증 저널, 독립 검증 및 호스트 인증서 CLI|모든 요구 조건 통과 시 정확한 실행만 CERTIFIED. 실제 중지·도입은 별도|
|기존 Linux x86_64 Rust 컴파일러|독립 검증 후 선택적 네이티브 경로 투영; Python fallback|해당 측정 조건에서의 로컬 투영 성능. 모델 속도 증명 아님|

### B3. Python으로 로컬 데모

소유자가 이미 제공한 승인 소스 트리 루트에서 실행합니다. 기존 Python 3.10+를 사용합니다(주요 역사적 환경 Linux/POSIX Python 3.12). 기본 Python 코드는 표준 라이브러리를 사용합니다.

```sh
python3 --version
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 4
```

이 명령은 하나의 프로세스에서 **논리 탐색 4개**를 모의로 실행하여 이벤트와 수렴을 보여 줍니다. 실제 AI 모델 호출이나 실 Swarm 처리 능력의 증거는 아닙니다. 1,000개 논리 탐색은 선택 사항입니다.

```sh
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 1000
```

로컬 회귀 시험은 검토한 소스의 스크래치 사본에서 운영 데이터 없이 진행합니다.

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest discover -q
)
```

일부 시험은 임시 SQLite DB, 자식 프로세스, 실제 루프백 소켓을 사용합니다. 호스트에서 허용하지 않는 작업은 해당 부분을 제외하고 실행하되 검사 내용을 몰래 약화하거나 전체 성공으로 보고하지 않습니다. 데모에 운영 키나 비공개 근거를 넣지 않습니다.

**검증된 소스 ZIP을 제공받은 경우:** 소유자 승인 ZIP과 별도로 신뢰한 빌더를 사용합니다. 이 기준판의 고정 ZIP 해시는 A8의 SHA-256입니다. 다른 아티팩트의 경우 예상 해시를 신뢰된 경로에서 따로 확보합니다. 신뢰된 package_builder.py와 해당 ZIP이 있는 디렉터리에서 실제 파일 경로를 대체하여 아래처럼 실행합니다.

```sh
python3 -B package_builder.py verify package.zip
python3 -B package_builder.py smoke package.zip
mkdir swarm-signal-fresh
python3 -B package_builder.py extract package.zip swarm-signal-fresh
cd swarm-signal-fresh
python3 -B skills/swarm-signal/scripts/signal_demo.py --lanes 4
```

새로운 빈 목적지를 사용합니다. 해시·패키지 무결성 검사는 코드 서명, 배포 허가 또는 라이선스 부여가 아닙니다. smoke 명령은 Python 감사 훅으로 소켓·자식 프로세스 작업을 막는 고정 로컬 테스트 부분 집합을 실행합니다(OS 네트워크 네임스페이스가 아님). 과거 매니페스트/시험은 해당 정확한 소스에만 적용됩니다. [release evidence](../RELEASE-EVIDENCE.md)

### B4. 실제 작업자의 고정 계약

실행 전에 짧은 작업표를 만듭니다. 행정을 위한 또 다른 프로젝트를 만드는 것이 목적은 아닙니다.

```text
목표: 자격 판단과 출력은 유지한 채 로컬 스케줄러 실행 시간 단축.
입력: 허용된 소스 SHA 및 고정 시험 입력.
결과물: 격리 작업 트리에서 검증된 패치 1개.
필수 조건: 정답 일치, 입력 변경 금지, 기존 보안 검사 유지.
평가 목표: 동일 품질에서 실제 프로그램 실행 시간 단축.
비교: 강한 단일 작업자, 독립 Best-of-N, 동일 예산 공유 방식.
예산: 소유자가 승인한 동시 실행 수, 경과 시간, 모델/자원 상한.
작업자: 독립 접근법과 분리 작업공간, 별도 독립 검증자.
중지: 실제 합격, 예산/기한, 금지된 행동, 또는 검증된 중복.
근거: 소스 SHA, 정확한 시험 입력, 명령, 출력, 측정 범위, 수신 ID.
```

위 표에서 목표·입력 소스 SHA·고정 시험·결과물·수정 가능 범위·비용·동시 실행 수·중지 조건·독립 검증 역할을 먼저 고정합니다. 이 문서는 사람이 읽는 예시이며 JSON 파서용 스키마가 아닙니다. 필요하다면 실제 운영자가 준비한 신뢰된 정확한 입력 파일으로 선택적 계획 검증을 진행합니다.

```sh
python3 -B skills/swarm-signal/scripts/real_trial_plan.py plan.json --matrix
python3 -B skills/swarm-signal/scripts/evaluation_catalog.py catalog.json
python3 -B skills/swarm-signal/scripts/coverage_audit.py audit-input.json
python3 -B skills/swarm-signal/scripts/usage_receipts.py usage-input.json
```

실제 필드는 각 소스와 [계획 시험](../../skills/swarm-signal/scripts/test_real_trial_plan.py), [카탈로그 시험](../../skills/swarm-signal/scripts/test_evaluation_catalog.py), [커버리지 시험](../../skills/swarm-signal/scripts/test_coverage_audit.py), [사용량 시험](../../skills/swarm-signal/scripts/test_usage_receipts.py)을 참조하세요. 계획 검증은 실행 허가가 아니며 완성된 신고 기록도 실제 시험의 독립 실측이 아닙니다.

**작업자에게 전달할 안내**

> 동일한 고정 문제를 독립적으로 분석해. 다른 탐색자의 답을 읽기 전에 네 최초 가설과 방법, 반증에 사용할 시험만 먼저 보내. 할당된 격리 작업공간에서만 작업하고 다른 탐색 영역 및 숨겨진 평가 자료를 읽지 마. 새로운 재현 가능한 실패를 찾으면 최소 입력/설정, 예상과 실제 결과, 버전/해시, 영향을 받는 경계를 짧게 기록하고 불확실성을 표시해. 소스 코드나 비공개 데이터를 일괄 방송하지 마. 허용된 상대 근거를 실제로 받으면 수신을 기록하고 시험하여 중복·기각·채택을 구분하고, 결과 및 시험 이름을 최종 결과물 SHA와 결합해. 미시험된 방법을 다양하게 탐색하고, 실제로 허용된 중지 조건에서만 멈춰. 검증 증거, 한계와 측정 가능한 사용량을 보고해.

호스트가 이미 제공하고 사용자가 승인한 방법으로 실행·통신합니다. 반환된 실제 실행 ID와 범위를 저장하고 논리 lane 이름과 실 호스트 작업을 구분합니다. 실행 결과가 미확인 상태가 되면 새로 실행하기 전에 호스트에서 확인해야 합니다. 상태가 불명확하다고 중복 실행 버튼을 누르거나 재요청으로 작업 수를 늘리지 않습니다.

**사람 또는 호스트가 중계하는 fact 기록의 예**

```text
Run: <고정 실행 ID>
Fact: <안정적인 고유 fact ID> | revision: 1
방법 / 조건 / 결과물 버전: <정확한 범위>
관측된 실패: <예상 대 실제, 최소 재현 조건>
근거 SHA-256 / 승인된 참조: <실제 바이트>
신뢰 상태: 관측 또는 독립 재현
수신자: <이미 권한이 있는 정확한 lane ID>
경고: 필수 / 일반 및 이유
```

이는 사람용 작업표이지 서명 이벤트 스키마가 아닙니다. 실제 수신자에게서 도착·수신 확인, 시험 명령/결과, 변경 또는 중복, 최종 결과물 SHA 및 독립 판정 기록을 확보합니다. 단순 상태 알림을 receipt로 사용하지 않습니다. 정정은 기존 근거를 보존하고 어떤 revision을 대체하는지 명확히 표시합니다. 필수 경고라 해도 예상 수신자의 권한이 없다면 허용된 운영자에게 충돌을 제기하고 자동 방송하지 않습니다.

### B5. 선택적 인증 로컬 통신

[인증 완료 프로토콜](../../skills/swarm-signal/references/certified-workflow.md)과 [정확한 이벤트 계약(A3)](#a3-일반-이벤트와-인증-이벤트는-별개입니다)을 먼저 읽습니다. skills/swarm-signal/scripts에서 직접 import하거나 호스트 프로세스의 PYTHONPATH에 명시하면 됩니다. 설치가 필요하지 않습니다.

아래 임시 하네스는 실제 Python 인터페이스를 실행하는 합성 실험입니다. **한 프로세스에서 두 클라이언트 신원**을 사용하며, 임시 난수 키, 실제 루프백 통신, 합성 증거 파일의 실제 읽기를 수행합니다. 모델을 실행하거나 독립 키 관리를 구축하거나 최종 독립 판정을 생성하거나 인증서를 발급하지 않습니다. 로컬 소켓과 임시 파일 사용이 허용될 때만 실행합니다.

```sh
PYTHONPATH="$PWD/skills/swarm-signal/scripts" python3 -B - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from hashlib import sha256
from secrets import token_bytes

from auth_gate import sign_envelope, envelope_digest
from transport_gate import Server, Client

manifest = {
    "run_id": "local-demo-not-an-ai-trial",
    "workers": ["lane-a", "lane-b"],
    "verifiers": ["verifier"],
    "criteria": ["actual-test-required"],
    "candidate_worker": "lane-b",
}
keys = {a: token_bytes(32) for a in
        manifest["workers"] + manifest["verifiers"]}
chains = {a: (0, "0" * 64) for a in manifest["workers"]}

with TemporaryDirectory() as tmp:
    path = Path(tmp)
    evidence = path / "fixture.txt"
    evidence.write_bytes(b"synthetic scheduler counterexample")
    digest = sha256(evidence.read_bytes()).hexdigest()

    server = Server(path / "journal.sqlite", manifest, keys)
    address = server.start()
    try:
        clients = {a: Client(address, manifest, a, keys[a])
                   for a in manifest["workers"]}

        def emit(actor, kind, event_id, **fields):
            seq, previous = chains[actor]
            event = dict(id=event_id, run_id=manifest["run_id"],
                         actor=actor, kind=kind, **fields)
            envelope = sign_envelope(manifest, event, seq + 1,
                                     previous, keys[actor])
            answer = clients[actor].append(envelope)
            assert answer["status"] == "ACCEPTED", answer["status"]
            chains[actor] = (seq + 1, envelope_digest(envelope))

        emit("lane-a", "hypothesis", "ha", text="synthetic method A")
        emit("lane-b", "hypothesis", "hb", text="synthetic method B")
        emit("lane-a", "offer", "offer-1", fact="demo-fact",
             recipients=["lane-b"], evidence_sha256=digest)

        page = clients["lane-b"].feed(cursor=None, limit=100)
        assert page["status"] == "OK"
        offer = next(e["event"] for e in page["events"]
                     if e["event"]["id"] == "offer-1")
        assert "lane-b" in offer["recipients"]
        assert sha256(evidence.read_bytes()).hexdigest() == offer["evidence_sha256"]
        emit("lane-b", "receipt", "receipt-1", offer=offer["id"])

        next_page = clients["lane-b"].feed(cursor=page["cursor"], limit=100)
        assert next_page["status"] == "OK"
        print("Local synthetic offer/receipt round-trip; NOT CERTIFIED.")
    finally:
        server.stop()
PY
```

이 코드에서는 운영자가 모든 합성 키를 가지고 있습니다. 실제 연동에서는 작업자마다 별도의 난수 키를 제공하고 승인된 비밀 전달 경로로 할당된 키만 전달합니다. 전체 검증 재료는 신뢰된 저널 운영자에게, 인증서 서명 키는 별도로 보관합니다. 운영 키, 감사 이력, 비공개 소스·결과물 바이트, 원시 로그, 회사 기밀, 내부 추론을 프롬프트, 소스 저장소 또는 일반 공유 작업공간에 넣지 않습니다.

**실제 전송과 복구**

- 정확한 run, actor, 수신자, 근거 바이트를 인증합니다. actor 자신의 sequence와 이전 봉투 SHA로 실제 이벤트를 서명하고 전송 전에 그 봉투를 저장해야 재전송할 수 있습니다.
- ACCEPTED: 저널 수락이지 상대의 receipt가 아닙니다. DUPLICATE: 같은 이벤트가 이미 존재하므로 두 번 세지 않습니다. GAP: 선행 이벤트가 누락되었고 이벤트를 보류했을 수 있습니다. 정확한 원래 서명 이벤트를 순서대로 재전송합니다. REJECTED: 호출/기록이 실패하거나 검증되지 못했습니다. 신원 변경이나 가짜 receipt를 만들지 않고 멈춰서 조사합니다.
- feed 성공은 읽은 응답을 관측했다는 뜻이며 수신 확인은 주소 지정된 실제 수신자만 남깁니다. 반환된 불투명 cursor를 정확히 저장하여 재사용합니다. 불일치나 이력 변경 시 관측을 보존하고 승인된 복구로 검증된 앞부분을 확보하기 전까지 앞으로 건너뛰지 않습니다.
- 루프백 사용이 불가능하면 허용된 신뢰 운영자가 Journal.append와 저장된 서명 봉투를 사용하고 공유 작업공간에서 polling하는 방식으로 구성할 수 있습니다. 직접 인터페이스는 클라이언트와 다르므로 [journal_gate.py](../../skills/swarm-signal/scripts/journal_gate.py)를 참고합니다. 실제 TCP나 다른 머신의 인증을 수행한 것으로 부르지 않습니다.
- scoped feed는 전송량 최적화이며 전체 DB/이력 독자를 막는 기밀 격리 기능이 아닙니다. 민감한 근거를 광범위한 로그에 넣고 필터가 막아 줄 것이라 가정하지 않습니다.

기존 로컬 통신 및 인증 관련 집중 시험:

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest -v test_transport_gate test_recipient_feed test_auth_gate test_journal_gate test_certificate_gate
)
```

합성 근거와 실제 로컬 작업을 사용한 코드 동작 검증이며 새로운 실제 AI 실행이 아닙니다.

### B6. 실제 근거가 있을 때만 완료 인증

정확한 실행의 인증 프로토콜, 실제 offer 수신, disposition의 독립 검사와 결과물 검증을 수행할 수 있는 호스트만 완료 인증을 주장할 수 있습니다. 매니페스트는 공유 전에 고정하고 주소 지정한 모든 수신 의무를 해결합니다. 실제 작업은 유용한 결과물을 만들었어도 교환 증거가 부족하면 특정 인증 게이트는 통과하지 못할 수 있습니다. 양식에 맞추기 위해 가짜 수신이나 합격 판정을 만들지 않습니다.

제한된 별도 운영 작업공간에 실제 파일을 준비합니다.

|파일|요구 조건|
|---|---|
|manifest.json|정확한 run·역할, A3 스키마 참조|
|journal.sqlite|실제로 존재하는 지속적 인증 저널|
|keys.json|등록 actor ID에서 hex 키로의 완전한 매핑. 신뢰된 저널/인증 운영자만 접근|
|verifier.hex|다른 actor 키와 HMAC 관점에서 동일하지 않은 최소 32바이트의 별도 인증서 키(hex)|
|candidate.bin|정확한 최종 비어 있지 않은 결과물(최대 1 MiB). 서명 후보 및 관련 disposition/verdict의 해시와 일치|
|evidence/|참조된 정확한 근거 바이트를 소문자 SHA-256만 파일명에 사용(확장자, 심볼릭 링크, 불필요 항목 없음). 각 파일 비어 있지 않고 최대 1 MiB, 합계 16 MiB 이하. 실제 내용과 검사 의미는 운영자가 별도 확인|
|completion.json|별도의 새 인증서 출력 경로. 입력, 근거, SQLite 부속 파일, 기존 인증서를 덮어쓰거나 같은 대상을 가리키지 않음|

소스 루트에서 실제 승인된 제한 작업공간 경로를 예제 파일명 대신 지정합니다.

```sh
python3 -B skills/swarm-signal/scripts/certificate_gate.py issue \
  --manifest manifest.json --journal journal.sqlite --keys keys.json \
  --verifier-key verifier.hex --artifact candidate.bin --evidence-dir evidence \
  --certificate completion.json

python3 -B skills/swarm-signal/scripts/certificate_gate.py verify \
  --manifest manifest.json --journal journal.sqlite --keys keys.json \
  --verifier-key verifier.hex --artifact candidate.bin --evidence-dir evidence \
  --certificate completion.json --expected-run YOUR_FIXED_RUN_ID
```

예상 run, 정확한 결과물, 근거, 저널로 검증자가 제어하는 확인 명령이 종료 코드 0과 {"status":"PASS"}를 얻었을 때만 **CERTIFIED**를 표시합니다. 신뢰 경계 안의 특정 구조 및 인증 재생을 확인하는 것이며 실제 독립 모델 실행, 이해, 제공자 과금, 외부 권한, 이후 공개, 실제 취소 완료를 증명하지 않습니다. 과거 실행의 인증서를 현재 실행에 사용하지 않습니다.

기본 게이트는 실제로 기록된 offer만 알고, 기록되지 않았어도 보내야 했던 모든 필수 경고를 추정하지 않습니다. 독립적으로 고지된 경고 송수신 쌍이 있는 흐름에서는 [warning_reconciliation](../../skills/swarm-signal/scripts/warning_reconciliation.py)과 [expected_completion_guard](../../skills/swarm-signal/scripts/expected_completion_guard.py)를 선택적으로 사용하고 예상 계획은 호스트가 pin합니다. 구조 인증서로 커버리지 검사를 대신하지 않습니다. 보류, 미송신, 미확인 의무를 그대로 남깁니다.

실제 입력이 없다면 유용한 결과와 함께 인증 상태 **UNVERIFIED**를 명시합니다. 검증에 실패하면 실제 원인을 보고하고 이력을 다시 작성하거나 검증 항목을 삭제하거나 합격 조건을 낮추지 않습니다.

### B7. 선택 기능은 별도로 검증합니다

**실패 공유 및 로컬 경로 우선순위**

코디네이터를 위한 조언 프로토타입으로, 검토한 임시 소스 사본에서 독립적으로 확인합니다.

```sh
(
  cd tools/failure-exchange
  export PYTHONPATH="$PWD/../../skills/swarm-signal/scripts"
  python3 -B tests.py
  python3 -B -m unittest -v test_priority_delivery test_deadline_plan_guard test_warning_deadline_strategy test_deadline_experimental
)
```

이 경로에서는 상대 PYTHONPATH가 필요합니다. 선택적 benchmark.py는 합성 데이터를 사용하며 네트워크나 모델 처리 실적으로 추정하지 않습니다. 선택 전략을 평가하는 경우 외에는 기본 legacy를 유지합니다. warning_deadline_fast는 필수 경고 우선순위를 유지하고, deadline_experimental은 오프라인 비교 전용으로 만료 경고보다 일반 항목을 우선할 수 있습니다. 어느 방식도 실제 수신 대상의 권한을 바꾸거나 근거를 읽거나 메시지를 전달하거나 중지 권한을 가지지 않습니다. [실패 공유 도구](../../tools/failure-exchange/README.md)

**수신자 자격 검토 배치**

신뢰된 호스트 코드에서 호출하는 방법입니다.

```python
from recipient_batch import review_batch

# data, operator_keys and each query are prepared by an authorized,
# trusted host using actual signed data and independently authenticated inputs.
# Every query is (offer_id, recipient, scope, expected_scope_sha256, payload_hex).
results = review_batch(data, operator_keys, queries)
```

data, operator_keys, queries는 운영자가 실제 서명 데이터·별도 인증·신뢰된 스코프를 바탕으로 준비합니다. 추정 신원이나 다른 수신자의 자격 증명을 사용하지 않습니다. 하나의 전체 불변 스냅샷을 한 번 감사하되 요청별 스코프 및 payload 검증을 유지합니다. 각 호출자는 해당 결과만 받습니다. READ_PREFLIGHT_PASSED_UNVERIFIED는 접근 또는 전달의 증명이 아닙니다. 기존 단일 조회는 그대로 사용할 수 있습니다.

```sh
(
  cd skills/swarm-signal/scripts
  python3 -B -m unittest -v test_recipient_eligibility test_recipient_batch
)
```

[정확한 배치 인터페이스](../../skills/swarm-signal/references/recipient-batch.md)

**선택적 네이티브 경로 투영**

기본 Python은 Rust를 요구하지 않습니다. 이미 신뢰한 Linux x86_64 Rust 컴파일러가 있고 네이티브 빌드 권한이 있으며 검토한 소스 사본을 사용할 때만 아래 명령을 검토합니다.

```sh
sh tools/native-route/build.sh
SWARM_NATIVE_ROUTE=1 python3 -B tools/native-route/tests/opt_in_test.py
SWARM_NATIVE_ROUTE=1 python3 -B tools/native-route/tests/cap100_contract.py
```

SWARM_NATIVE_ROUTE=1은 해당 실행에서만 opt-in입니다. 기본값은 Python이며 지원 범위 초과나 오류에는 정확한 Python 투영으로 fallback합니다. 해시를 코드 신뢰의 증명으로 취급하지 않습니다. [native-route 계약](../../tools/native-route/README.md)

A8의 제한처럼 선택형 Rust **preflight 래퍼**의 pin(63개 파일)은 현재 최종 수신자 배치 패키지(147개 항목)와 다릅니다. 실패 폐쇄 동작을 우회하지 않고 Python 기본 경로를 사용합니다. [과거 preflight 안내](../../tools/swarm-preflight/README.md)의 오프라인 빌드·진단은 일치하는 예전 pin의 경우만 설명합니다. 이 전체 최신 소스에 대한 검증 완료를 선언하려면 별도 승인된 매니페스트 및 내장 SHA/count 검토와 정확한 소스의 독립 시험이 필요합니다.

**선택적 관측 pod**

정확한 권한 범위를 가진 수신자를 pod로 묶으면 중앙 관측자의 부하를 줄일 수 있으나 문서에 기록된 합성 비교에서 전체 직렬화 통신량과 실행 시간은 늘어났습니다. 별도의 라우터 ACL이나 전달을 증명하는 기능이 아닙니다. 중앙 부하가 실제 병목인지 측정하고 근거의 검색·수신을 보존할 수 있을 때만 검토합니다.

```sh
(
  cd tools/pod-coordinator
  python3 -B -m unittest -v
  python3 -B benchmark_pods.py
)
```

[pod 설계와 한계](../../tools/pod-coordinator/README.md)

### B8. 효과에 대한 비교 시험

본격적인 비교 시험에서는 다음을 시작 전에 고정합니다.

- 동일한 소스/결과물 기준과 문제 난이도
- 독립된 hold-out 사례를 가진 고정 합격 시험, 검증자 및 평가 예산
- 가능한 한 같은 모델과 버전, 시간·자원 제한 및 도구 권한
- 독립 시행 순서 또는 짝을 이룬 비교 방법
- 계획한 모든 시험 및 실패, 취소, 타임아웃도 분모에 포함

비교 방식은 강한 단일 AI, 공유하지 않는 독립 Best-of-N, 같은 조건에서 선택적으로 공유하는 Swarm입니다. 독립 작업자는 공유 전 초기 가설을 고정합니다. 새롭고 관련된 근거와 경고만 보내고 독립 발견 중복·기각·유용한 반영·미확인을 구분합니다. 가능하다면 실제 통신 payload, 전달 및 처리도 기록합니다.

결과 품질과 합격률을 경과 시간, 최초 독립 합격까지 걸린 시간, 전체 모델/검증/조율 자원, 실제 화폐 비용과 추정 비용, 사용자 개입과 각각 구분합니다. 로컬 소프트웨어 속도 비교에서는 동일한 작업량, 하드웨어, 반복 횟수, 정확한 비교 대상과 측정 범위에 CPU/경과 시간/메모리를 표시합니다. 프로그램 실행 시간을 LLM 추론 비용으로 환산하지 않습니다. 승자가 아닌 탐색도 유용한 근거를 제공할 수 있으므로 비당선 탐색 전체를 낭비로 간주하지 않고 실제 기여를 분류합니다.

소스 루트에서 실행할 **합성 로컬 워크로드 전용** 재현 명령입니다.

```sh
python3 -B tools/scale-bench/transport/bench_transport.py --source-dir skills/swarm-signal/scripts --repeats 3 > transport.json
python3 -B tools/scale-bench/supervisor/bench_supervisor.py --source-dir skills/swarm-signal/scripts --repeats 3 > supervisor.json
python3 -B tools/scale-bench/evidence/benchmark.py --base skills/swarm-signal/scripts > evidence.json
```

승인된 스크래치 공간에서 한 번에 하나씩 벤치마크를 실행합니다. 출력에 측정 데이터가 담길 수 있습니다. 실패한 경우 및 누락된 측정을 모두 확인하고 다른 분모를 동일한 것처럼 합치지 않습니다. [벤치마크 범위](../../tools/scale-bench/README.md)와 A7 실제 근거를 참고하세요.

### B9. 문제 해결 안내

|상황|점검 및 다음 행동|
|---|---|
|독립 작업자 실행 도구/남은 슬롯 없음|스킬을 이용한 하나의 유용한 시도 또는 실행 계획을 반환합니다. 가짜 작업자, 새 계정, 무단 슬롯 증가 금지.|
|failure-exchange에서 모듈 import 실패|위 저장소 상대 PYTHONPATH를 확인합니다. 추가 설치 불필요.|
|로컬 소켓/자식 프로세스가 허용되지 않음|허용된 프롬프트, 공유 작업공간 방식 또는 허용 범위 시험만 사용합니다. 통신 시험 미확인을 보고하며 샌드박스 제한을 우회하지 않습니다.|
|actor/매니페스트 불일치 또는 키/봉투 필드 오류|run ID, 정확한 매니페스트, actor 키 관리, 정규 해시, 스키마를 확인하고 원래 이벤트를 보존합니다. 충돌 신원을 새로 만들지 않습니다.|
|저널에 누락 또는 손상|신뢰 운영자가 원래 서명 이벤트의 앞부분을 복구하고 저장 일관성과 소스 동일성을 확인합니다. 성공시키려고 실 저널을 삭제·재생성하지 않습니다.|
|feed cursor 거부|actor/run, 저장한 불투명 cursor, 이력을 확인하고 검증된 앞부분을 복구합니다. 미확인 페이지를 건너뛰지 않습니다.|
|offer가 계획되거나 전송됐지만 수신 응답 없음|pending/UNKNOWN으로 유지합니다. 호스트의 멱등한 절차에서만 재시도하고 실제 수신을 관측합니다.|
|스코프나 근거 payload 없음|허용 가능 여부를 UNKNOWN으로 유지합니다. 정당한 호스트 pin과 실제 증거 바이트를 확보합니다. 경고로 권한을 확대하지 않습니다.|
|인증 issue/verify 결과 BLOCKED|누락, 실제 결과물 SHA, 모든 선언 기준, 모든 수신 의무의 receipt/disposition/verdict, 정확한 근거 집합, 키 및 별도 인증서 키, 예상 run ID를 확인합니다. 실제 확인 전 UNVERIFIED 유지.|
|네이티브 소스/결과물/진단 pin 불일치|Python 기본 경로를 사용합니다. 검증되지 않은 바이너리나 pin 우회 금지. 현재 preflight는 별도 검토 재구성 필요.|
|승자 선정 후 실제 호스트 상태 불명|실제 작업 ID를 기록하고 호스트에 조회하며 허용된 중지 절차를 사용합니다. 이미 중지된 것으로 추정하거나 중복 시작하거나 배포 완료로 보고하지 않습니다.|
|토큰·비용·제공자 revision 미제공|UNKNOWN과 사유를 적습니다. 측정한 일부 합계는 별도 표시하고 누락을 0으로 처리하지 않습니다.|
|작업자 증가가 결과를 개선하지 않음|독립성, 문제 난이도, 고정 예산에서의 깊이, 조율 부하, 다음으로 가치 있는 가설을 재검토합니다. 인원 증가 자체가 아니라 측정상 최선의 방법을 사용합니다.|

호환되는 기존 로컬 **경쟁 데이터베이스**가 있다면(임의의 저널 파일은 아님), 아래 읽기 전용 CLI로 관측된 상태를 볼 수 있습니다.

```sh
python3 -B skills/swarm-signal/scripts/swarm_cli.py --db /path/to/existing-competition.sqlite --redact report
python3 -B skills/swarm-signal/scripts/swarm_cli.py --db /path/to/existing-competition.sqlite --redact pending
```

실제 경로로 대체합니다. 경로가 없다고 이 CLI가 DB를 새로 만들지 않습니다. 제한된 redaction은 목표·증거·요약 문자열을 숨기는 기능으로, 출력 전체의 민감 정보 유무를 반드시 검토해야 합니다. 로컬 무결성/관측 도구이지 글로벌 감사 또는 실제 외부 호스트 상태를 검증하는 도구가 아닙니다. [이벤트 계층과 CLI](../../skills/swarm-signal/references/event-layer.md)

### B10. 사용 가능한 결과로 마무리

완료 보고에는 최소한 다음 사항을 포함합니다.

```text
결과물: 실제 결과물 및 정확한 SHA-256.
상태: 사용 가능 / 차단 / 보류; CERTIFIED 또는 UNVERIFIED 별도 기록.
합격 확인: 실제 검증자, 고정 시험, 통과/실패 근거.
기여: 유용한 독립 발견, 채택한 상대 근거, 중복, 기각/미확인/보류.
측정: 이름이 명시된 기준, 품질, 측정 시간/자원, 누락 값.
실제 호스트 상태: 작업자 ID 및 관측된 중지/남은 작업.
다음 행동: 허용된 통합 또는 구체적인 남은 장애.
```

실제 결과물과 해시, 사용 가능 여부, 인증 여부, 독립 검증자와 시험 결과, 유용한 독립 발견/채택/중복/기각/미확인, 측정 및 누락, 실제 호스트 상태 및 종료, 다음 허용된 행동을 구분합니다.

발행·공개, 외부 메시지, 운영 변경, 라이선스, 지출은 기술적 성공과 별도이며 소유자 승인 범위가 적용됩니다. 이 저장소의 어느 도구도 이러한 권한을 부여하지 않습니다.

결과가 유용하고 적절한 수준으로 검증되어 사용자에게 전달됐다면 목적을 달성한 것입니다. 점수 증가나 많은 작업자를 사용했다는 이유를 정당화하기 위해 불필요하게 계속 실행하지 않습니다.

---

## 관련 문서

- [한국어 첫 소개](README.md)
- [영어 기술 아키텍처 원문](../technical/architecture.md)
- [영어 AI 연동 가이드 원문](../technical/AI-INTEGRATION.md)
- [스킬 원문](../../skills/swarm-signal/SKILL.md)
- [실행 호스트에서의 완료 인증](../../skills/swarm-signal/references/certified-workflow.md)
- [선택적 공유 절차](../../skills/swarm-signal/references/selective-sharing.md)
- [합성 난문 탐색 비교 근거](../hard-problem-scaling-evidence.md)
