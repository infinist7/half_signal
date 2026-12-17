# 반토막 신호 (half_signal)

주요국 대표 지수 15개가 **최고점 대비 -50%(반토막)에 닿았는가**를 보여주는 대시보드 + 알림.

- 대시보드: 지수별 당일 종가, 고점 대비 하락률. 고점 기준을 `역사상 / 최근 10년 / 최근 5년` 중 선택
  - 종가 ≤ 고점 -40% → 옅은 붉은색 (접근)
  - 당일 저가 ≤ 고점 -50% → 붉은색 (도달)
- 알림 (Slack, 이메일): 항상 역사상 최고점 기준, 메시지에 해당 지수의 대표 ETF 포함 (`config/watchlist.yaml`의 `etfs`)
  - 종가 -45% 돌파 → "대비" 1회, 저가 -50% 터치 → "도달" 1회
  - 종가가 -40% 위로 회복하면 재무장
- 고점 = 기간 내 **장중 고가** 최댓값

## 로컬 실행

```bash
uv sync
uv run pytest -q
uv run python -m half_signal.main --dry-run     # 알림은 콘솔 출력만, 상태 저장 안 함
uv run python -m http.server 8000 -d site       # http://localhost:8000
```

옵션: `--no-alerts` (알림 처리 생략), `--only KOSPI KOSDAQ` (일부만, 이 경우 data.json도 해당 항목만 포함), `-v`

## 구조

| 경로 | 내용 |
|---|---|
| `config/watchlist.yaml` | 감시 대상과 데이터 소스 우선순위 (항목 추가는 여기서) |
| `src/half_signal/` | `sources` 소스 어댑터 · `fetch` 캐시 병합 · `compute` 고점/하락률 · `alerts` 상태 머신 · `notify` Slack/SMTP · `main` |
| `data/cache/{id}.csv` | 지수별 OHLC 이력의 원천. 매 실행마다 최근분을 덧붙임 (커밋 대상) |
| `state/alert_state.json` | 알림 발송 상태 (커밋 대상) |
| `site/` | 정적 대시보드 (`data.json`은 실행 시 생성) |

## 배포 (GitHub Actions + Pages)

1. 저장소를 push (이 폴더가 저장소 루트)
2. Settings → Pages → Source: **GitHub Actions**
   Settings → Actions → General → Workflow permissions: **Read and write** (알림 상태·캐시 커밋용)
3. Settings → Secrets and variables → Actions
   - Secrets: `SLACK_WEBHOOK_URL`, `SMTP_HOST`, `SMTP_PORT`(기본 587, 465면 SSL), `SMTP_USER`, `SMTP_PASSWORD`, `ALERT_EMAIL_TO`(쉼표 구분)
   - Variables: `DASHBOARD_URL` (알림 메시지에 들어갈 Pages 주소)
   - 설정하지 않은 채널은 건너뜀
   - Slack webhook URL·SMTP 비밀번호는 **반드시 Secrets로만** 등록. 코드·설정 파일·`.env`에 넣고 커밋하지 말 것
4. Actions → half-signal → Run workflow 로 첫 실행. 첫 실행은 개별 알림 없이 **현재 상태 요약 1회**만 발송
5. 이후 평일 KST 20:00, 07:30 자동 실행

주의
- VN지수 소스(VNDirect)는 비공식 API — GitHub Actions(해외 IP)에서 접근되는지 첫 실행 로그로 확인
- 저장소 활동이 60일 없으면 GitHub가 schedule을 비활성화할 수 있음 → Actions 탭에서 다시 활성화
