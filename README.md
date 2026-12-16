# 오늘의 AI·테크 브리핑 (Daily AI News)

긱뉴스(GeekNews), AI타임스(AI Times), 해외 AI 뉴스(TechCrunch AI · The Verge AI · OpenAI · Hugging Face)를 **매일 오전 8시 자동으로 수집·3줄 한글 요약**해서:
1. **틱톡처럼 위아래로 스와이프하는 모바일 카드 웹앱(PWA)**으로 보여주고,
2. **텔레그램 봇**으로 오늘의 핵심 TOP 5 + 웹앱 바로가기 알림을 보내는 무료 도구입니다.

---

## 폴더 구조

```text
daily-ai-news/
├── .github/workflows/daily-news.yml   # 매일 오전 8시(KST) 자동 실행
├── scripts/fetch_news.py              # RSS 수집 + Gemini 요약 + 텔레그램 발송 (외부 설치 0개)
└── docs/                              # GitHub Pages 모바일 웹앱 (PWA)
    ├── index.html / style.css / app.js
    ├── manifest.json / icon.svg
    └── data/latest.json               # 매일 자동 갱신되는 뉴스 데이터
```

---

## 5분 설정 가이드 (무료 배포 + 매일 아침 자동화)

### 1. GitHub 저장소 만들고 올리기
1. GitHub에서 새 저장소(예: `daily-ai-news`)를 **Public**으로 만듭니다. (GitHub Pages 무료 사용)
2. 이 폴더에서 터미널을 열고 푸시합니다:
   ```bash
   git init
   git add .
   git commit -m "feat: initial daily ai news app"
   git branch -M main
   git remote add origin https://github.com/<본인아이디>/daily-ai-news.git
   git push -u origin main
   ```

### 2. GitHub Pages 켜기 (모바일 웹앱 주소 생성)
1. GitHub 저장소 **Settings → Pages**로 이동합니다.
2. **Source**: `Deploy from a branch` 선택
3. **Branch**: `main`, 폴더: **`/docs`** 선택 후 **Save**
4. 1~2분 뒤 `https://<본인아이디>.github.io/daily-ai-news/` 주소로 핸드폰에서 접속할 수 있습니다.

### 3. AI 요약 키 연결 (OpenAI 또는 Gemini 중 하나)
1. GitHub 저장소 **Settings → Secrets and variables → Actions → Secrets**에서 **New repository secret** 추가:
   - **OpenAI 키 사용 시 (추천)**: Name `OPENAI_API_KEY`, Secret에 `sk-...` 키 붙여넣기 (기본 모델: `gpt-4o-mini`)
   - **Gemini 키 사용 시**: Name `GEMINI_API_KEY`, Secret에 [Google AI Studio](https://aistudio.google.com/apikey) 키 붙여넣기

> 키를 넣지 않아도 동작합니다(영문 자동 번역 + 원문 요약 모드로 동작).

### 4. 텔레그램 봇 연결 (매일 아침 8시 알림)
1. 텔레그램에서 `@BotFather`에게 `/newbot`을 보내 봇을 만들고 **Bot Token**을 복사합니다.
2. 새로 만든 봇을 열어 **시작(Start)** 버튼을 한 번 누르고 아무 메시지나 보냅니다.
3. 브라우저에서 `https://api.telegram.org/bot<내토큰>/getUpdates` 를 열어 `"chat":{"id": 123456789}` 숫자를 확인합니다.
4. GitHub 저장소 **Settings → Secrets and variables → Actions**:
   - **Secrets** 탭에 추가:
     - `TELEGRAM_BOT_TOKEN`: 봇 토큰
     - `TELEGRAM_CHAT_ID`: 위에서 확인한 숫자 ID
   - **Variables** 탭에 추가:
     - `SITE_URL`: `https://<본인아이디>.github.io/daily-ai-news/`

### 5. 바로 테스트 & 핸드폰 홈 화면 추가
1. GitHub 저장소 **Actions** 탭 → **Daily AI & Tech News Digest** → **Run workflow** 클릭!
2. 1분 내로 텔레그램에 알림이 오고, 웹앱에 오늘 뉴스가 채워집니다.
3. **핸드폰에서 앱처럼 쓰기**:
   - **아이폰(Safari)**: 공유 버튼 → **홈 화면에 추가**
   - **안드로이드(Chrome)**: 우측 상단 메뉴(⋮) → **홈 화면에 추가 / 앱 설치**

---

## PC에서 바로 테스트해 보기

```bash
# 1) 실제 뉴스 수집 테스트 (API 키 없이도 동작)
python scripts/fetch_news.py

# 2) 로컬 웹서버로 카드 피드 미리 보기
python -m http.server 8000 --directory docs
# 브라우저에서 http://localhost:8000 열기 (키보드 ↑/↓ 로 넘기기 가능)
```
