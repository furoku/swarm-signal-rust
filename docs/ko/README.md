# Swarm Signal — Rust-first v1.1.1 (한국어)

**AI가 서로 다른 경로를 탐색하고, 유용한 실패가 성공에 기여하게 합니다.**

[English](../../README.md) · [日本語](../ja/README.md) · [한국어](README.md) · [简体中文](../zh-CN/README.md) · [繁體中文（台灣）](../zh-TW/README.md)

![독립 탐색, 선택적 증거 공유, 독립 검증](../../assets/swarm-overview-ko.svg)

[상세 흐름도](../../assets/runtime-flow-ko.svg) · [한국어 기술 문서](TECHNICAL.md)

**v1.1.1**　AGY는 재개 이력과 신고된 예산을 읽기 전용으로 검사하는 도구를, Gemini Web은 모호한 인계 입력을 거부하는 도구를 추가했습니다. Youray가 두 기여를 통합하고 검증했습니다. Linux x86_64에서 Python 테스트 571개를 통과했습니다. Apple Silicon은 크로스 타깃 검사만 수행했습니다. 아래 Mac 실기 테스트 결과는 v1.1.0의 기록입니다. `LOCAL_DIAGNOSIS_ONLY`

## 바로 실행해 보기

네 AI가 서로 다른 경로를 탐색하고 셋이 실패하더라도, 재현 가능한 실패의 증거가 넷째 AI의 성공을 돕는다면 탐색이 낭비된 것은 아닙니다. Swarm Signal은 독립 가설, 대상별 증거 공유, 실제 수신과 채택, 독립 검증을 기록하는 로컬 도구와 AI 스킬입니다.

Linux x86_64 실행 파일이 포함된 패키지를 풀고 루트에서:

```sh
./swarm-signal doctor
./swarm-signal demo --lanes 4
```

`backend=rust`를 확인하세요. 데모는 네 개의 논리적 탐색 경로를 오프라인으로 모의 실행하며 실제 AI를 시작하지 않습니다. 모델 API 키도 필요 없습니다.

소스에서 빌드하는 경우 (Linux x86_64, Apple Silicon macOS):

```sh
git clone https://github.com/furoku/swarm-signal-rust.git
cd swarm-signal-rust
./swarm-signal build
./swarm-signal doctor
./swarm-signal demo --lanes 4
```

기존 Rust 도구 및 시스템 라이브러리가 필요합니다. Linux에서는 SQLite와 OpenSSL libcrypto를, macOS에서는 시스템 암호화 라이브러리와 SQLite를 사용합니다. Windows 및 Intel Mac은 검증하지 않았습니다. 네이티브 실행 파일이 없거나 무결성 검사에 실패하면 자동 Python 전환 없이 중단됩니다. 이전 데모는 명시적으로 `./swarm-signal legacy demo --lanes 4`로 비교할 수 있습니다.

## AI 스킬 사용 프롬프트

기존의 허가된 AI 호스트에 [SKILL.md](../../skills/swarm-signal/SKILL.md)를 읽게 하고, 지원하는 경우 스킬로 등록합니다.

```text
Swarm Signal을 사용하고 skills/swarm-signal/SKILL.md를 읽어 주세요.
과제: [어려운 문제와 실제로 사용할 결과]

독립적인 수용 기준, 예산, 기한을 먼저 고정합니다.
가능하면 단일 AI, 독립 Best-of-N, Swarm을 같은 조건으로 비교합니다.
호스트가 허용하면 최대 네 경로부터 독립 탐색을 시작하여
공유 이전에 서로 다른 가설을 기록합니다.
새롭고 재현 가능한 증거만 관련 경로에 전달하며 실제 수신,
채택 및 검증된 개선을 기록합니다. 소수 가설을 성급히 폐기하지 말고
독립 검증자가 실제 결과물을 시험합니다.
목표형 작업은 첫 합격 결과를 선택하고, 최적화는 효율적인 단계에
최소 5개의 서로 다른 완결 루프 또는 1시간의 실작업을 집중합니다.
허용된 예산과 중지 조건이 우선이며 검증된 개선만 누적 점수로 인정합니다.
인증 저널과 완료 검증에는 Rust CLI를 사용합니다.
사용 가능한 결과, 증거, 측정한 시간·비용·품질, 미확인 사항을 보고합니다.
실제 에이전트 실행이나 검증을 가장하지 마세요.
```

실제 AI 실행은 허가된 기존 호스트가 제공해야 합니다. 이 스킬은 새 권한, 외부 연결 또는 유료 API 사용을 부여하지 않습니다.

## 이전 버전과 차이

- 데모, 수신·라우팅 원장, HMAC 인증 및 영속 저널, 범위별 page/feed: Rust 네이티브
- 로컬 클라이언트·서버 및 파일 인증서 발급·검증: Rust 네이티브, 동시 수용 작업자 8명
- AI 호스트 연동, 계획·평가 등의 보조 도구: 기존 스킬과 명시적인 Python 호환 도구 유지
- `./swarm-signal ledger DB`, `serve`, `client`, `issue`, `verify`는 실제 Rust 실행입니다. 모든 Python 보조 기능을 변환한 것은 아닙니다.

예를 들어 느린 브라우저 확장의 렌더링, 메모리, 데이터 요청, 대체 구현을 독립적으로 조사한 뒤 재현 가능한 병목 증거만 관련 경로에 제공합니다. 전송, 수신, 채택, 독립 검증은 서로 다른 단계입니다. 점수로 회귀나 안전 실패를 덮을 수 없습니다.

## 확인한 결과와 한계

**실제 AI 에이전트 검증 범위** 실제 AI 에이전트를 사용한 검증은 저희 Codex 환경에서 별도의 비공개 개발 버전으로 에이전트 4개를 실행한 경우에 한정됩니다. 다른 에이전트 실행 환경이나 더 많은 실제 AI 에이전트를 사용한 경우는 검증하지 않았습니다. 아래는 공개 버전 v1.1.0의 Rust 엔진 동작 시험과 100개 행위자를 모사한 합성 부하 시험 결과입니다.

Linux x86_64에서 새 CLI를 통한 서명 로컬 통신, 범위별 feed, 저장 후 재개, 감사, 인증서 발급·검증과 증거 변조 차단을 실제 실행했습니다. 기존 Python 557개 시험과 독립 Rust 비교 시험을 통과했습니다. Apple Silicon macOS의 네이티브 빌드, 공개 CLI의 8개 통합 검사 및 이식성 메타데이터 시험 8/8도 확인했습니다.

100개 합성 행위자의 **순차 로컬 부하**에서 선택적 recent-idle 모드는 인증 스냅숏 재구축을 중앙값 8→1로 줄였고, 읽기 쌍 비교 중앙값 1.89배, 전체 1.55배였습니다. 호스트 부하에 따라 시간은 달라집니다. 혼합 동시 부하와 실제 AI 100/1000개는 검증하지 않았으며 기본 정책은 FIFO입니다.

[기술 문서](TECHNICAL.md) · [연동 가이드](../technical/AI-INTEGRATION.md) · [검증 근거](../RELEASE-EVIDENCE.md) · [MIT 라이선스](../../LICENSE) · [제3자 고지](../../THIRD-PARTY-NOTICES.md)
