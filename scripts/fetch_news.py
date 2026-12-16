#!/usr/bin/env python3
"""
Daily AI & Tech News Collector
- 긱뉴스(GeekNews), AI타임스(AI Times), 해외 AI 뉴스 RSS 수집
- Gemini API로 중요도 평가 + 3줄 한글 요약 생성 (API 키 없으면 원문 요약 폴백)
- docs/data/latest.json 및 날짜별 아카이브 저장
- 텔레그램 봇으로 매일 아침 핵심 요약 + 웹앱 링크 발송

외부 패키지 설치 없이 Python 3 표준 라이브러리만으로 동작한다.
"""

from __future__ import annotations

import datetime as dt
import email.utils
import html
import json
import os
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path
from typing import Any

# KST (UTC+9)
KST = dt.timezone(dt.timedelta(hours=9))

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "docs" / "data"

USER_AGENT = "DailyAINewsBot/1.0 (+https://github.com)"

# 수집 대상 RSS 피드 목록 (4개 카테고리: ainews, library, github, tech)
SOURCES: list[dict[str, Any]] = [
    # 1) AI 뉴스 (AI타임스 + 해외 AI 주요 매체 통합)
    {
        "category": "ainews",
        "source_name": "AI타임스",
        "lang": "ko",
        "urls": [
            "https://www.aitimes.com/rss/allArticle.xml",
            "https://cdn.aitimes.com/rss/gn_rss_allArticle.xml",
        ],
        "limit": 6,
    },
    {
        "category": "ainews",
        "source_name": "테크크런치 AI",
        "lang": "en",
        "urls": ["https://techcrunch.com/category/artificial-intelligence/feed/"],
        "limit": 3,
    },
    {
        "category": "ainews",
        "source_name": "더버지 AI",
        "lang": "en",
        "urls": ["https://www.theverge.com/rss/ai-artificial-intelligence/index.xml"],
        "limit": 3,
    },
    {
        "category": "ainews",
        "source_name": "오픈AI 공식",
        "lang": "en",
        "urls": ["https://openai.com/news/rss.xml"],
        "limit": 2,
    },
    {
        "category": "ainews",
        "source_name": "허깅페이스",
        "lang": "en",
        "urls": ["https://huggingface.co/blog/feed.xml"],
        "limit": 2,
    },
    # 2) GitHub 공식 블로그 (+ GitHub 급상승 API)
    {
        "category": "github",
        "source_name": "GitHub 블로그",
        "lang": "en",
        "urls": ["https://github.blog/feed/"],
        "limit": 3,
    },
    # 3) 기술 (엔비디아 · AWS · 구글 AI · 긱뉴스)
    {
        "category": "tech",
        "source_name": "NVIDIA 공식",
        "lang": "en",
        "urls": ["https://blogs.nvidia.com/feed/"],
        "limit": 4,
    },
    {
        "category": "tech",
        "source_name": "AWS AI/ML",
        "lang": "en",
        "urls": ["https://aws.amazon.com/blogs/machine-learning/feed/"],
        "limit": 4,
    },
    {
        "category": "tech",
        "source_name": "Google AI",
        "lang": "en",
        "urls": ["https://blog.google/technology/ai/rss/"],
        "limit": 3,
    },
    {
        "category": "tech",
        "source_name": "긱뉴스",
        "lang": "ko",
        "urls": ["https://news.hada.io/rss/news"],
        "limit": 5,
    },
]

MAX_FINAL_CARDS = 24
MAX_ARCHIVE_DAYS = 30


def http_get(url: str, timeout: int = 15) -> bytes:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def http_post_json(
    url: str,
    payload: dict[str, Any],
    timeout: int = 45,
    extra_headers: dict[str, str] | None = None,
) -> dict[str, Any]:
    body = json.dumps(payload).encode("utf-8")
    headers = {
        "Content-Type": "application/json; charset=utf-8",
        "User-Agent": USER_AGENT,
    }
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(
        url,
        data=body,
        headers=headers,
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def load_dotenv() -> None:
    """로컬 테스트용 .env 파일이 있으면 환경변수로 불러온다."""
    env_path = ROOT_DIR / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        v = v.strip().strip('"').strip("'")
        if k and k not in os.environ:
            os.environ[k] = v


def strip_html(raw: str) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    # 블록 태그를 줄바꿈으로 치환
    text = re.sub(r"<(br|p|div|li|h[1-6])[^>]*>", "\n", text, flags=re.IGNORECASE)
    # 나머지 태그 제거
    text = re.sub(r"<[^>]+>", " ", text)
    # 불필요한 공백 정리
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n", text)
    return text.strip()


def parse_datetime(raw: str | None) -> dt.datetime | None:
    if not raw:
        return None
    raw = raw.strip()
    # RFC 2822 (RSS pubDate)
    try:
        parsed = email.utils.parsedate_to_datetime(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(KST)
    except Exception:
        pass
    # ISO 8601 (Atom published/updated)
    try:
        iso = raw.replace("Z", "+00:00")
        parsed = dt.datetime.fromisoformat(iso)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=dt.timezone.utc)
        return parsed.astimezone(KST)
    except Exception:
        pass
    return None


def local_tag(tag: str) -> str:
    """XML 네임스페이스 제거 후 태그명 반환."""
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def find_child_text(elem: ET.Element, names: tuple[str, ...]) -> str:
    for child in elem:
        if local_tag(child.tag) in names:
            if child.text and child.text.strip():
                return child.text.strip()
    return ""


def find_atom_link(elem: ET.Element) -> str:
    fallback = ""
    for child in elem:
        if local_tag(child.tag) == "link":
            href = child.attrib.get("href", "").strip()
            rel = child.attrib.get("rel", "alternate").strip()
            if href:
                if rel == "alternate":
                    return href
                if not fallback:
                    fallback = href
            elif child.text and child.text.strip():
                if not fallback:
                    fallback = child.text.strip()
    return fallback


def find_rss_image(elem: ET.Element, raw_html: str = "") -> str:
    """RSS/Atom 항목에서 대표 이미지 URL을 추출한다."""
    for child in elem:
        tag = local_tag(child.tag)
        if tag in ("content", "thumbnail", "enclosure"):
            url = child.attrib.get("url", "").strip()
            ctype = child.attrib.get("type", "").lower()
            if url.startswith("http") and (not ctype or "image" in ctype or tag == "thumbnail"):
                return url
    if raw_html:
        m = re.search(r'<img[^>]+src=["\'](https?://[^"\']+)["\']', raw_html, flags=re.IGNORECASE)
        if m:
            return html.unescape(m.group(1))
    return ""


def fetch_article_enrichment(url: str) -> tuple[str, str]:
    """기사 원문 페이지에서 대표 이미지(og:image)와 본문 텍스트 일부를 추출한다."""
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
                "Accept": "text/html,application/xhtml+xml,*/*;q=0.8",
                "Accept-Language": "ko-KR,ko;q=0.9,en;q=0.8",
            },
        )
        with urllib.request.urlopen(req, timeout=7) as resp:
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "html" not in ctype and "xml" not in ctype:
                return "", ""
            raw = resp.read(250_000)
        page = raw.decode("utf-8", errors="replace")

        # 1) og:image / twitter:image 추출
        img_url = ""
        for pat in (
            r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
            r'<meta[^>]+name=["\']twitter:image["\'][^>]+content=["\']([^"\']+)["\']',
            r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+name=["\']twitter:image["\']',
        ):
            m = re.search(pat, page, flags=re.IGNORECASE)
            if m:
                cand = html.unescape(m.group(1).strip())
                if cand.startswith("//"):
                    cand = "https:" + cand
                elif cand.startswith("/"):
                    parsed = urllib.parse.urlparse(url)
                    cand = f"{parsed.scheme}://{parsed.netloc}{cand}"
                if cand.startswith("http") and not any(
                    bad in cand.lower() for bad in ("logo", "favicon", "icon-192", "default_og")
                ):
                    img_url = cand
                    break

        # 2) 본문 <p> 문단 텍스트 추출 (정확한 팩트 보강용)
        cleaned = re.sub(r"<(script|style|noscript|header|footer|nav|aside)[^>]*>.*?</\1>", " ", page, flags=re.IGNORECASE | re.DOTALL)
        paragraphs = re.findall(r"<p[^>]*>(.*?)</p>", cleaned, flags=re.IGNORECASE | re.DOTALL)
        good_paras: list[str] = []
        for p in paragraphs:
            txt = strip_html(p)
            if len(txt) < 40:
                continue
            if re.search(r"^(발행|작성|출처|입력|수정)\s", txt):
                continue
            if re.search(r"(PST|EST|UTC|GMT|KST)\s*·|\b\d{1,2}:\d{2}\s*(AM|PM)\b", txt, flags=re.IGNORECASE):
                continue
            if any(
                noise in txt
                for noise in ("무단 전재", "재배포 금지", "기자 =", "Copyright", "All rights reserved", "구독", "로그인", "https://news.hada.io")
            ):
                continue
            good_paras.append(txt)
            if sum(len(x) for x in good_paras) >= 1600:
                break

        # og:description도 보조로 확보
        if not good_paras:
            m_desc = re.search(
                r'<meta[^>]+(?:property=["\']og:description["\']|name=["\']description["\'])[^>]+content=["\']([^"\']+)["\']',
                page,
                flags=re.IGNORECASE,
            )
            if m_desc:
                good_paras.append(strip_html(m_desc.group(1)))

        return img_url, "\n".join(good_paras)[:1600]
    except Exception:
        return "", ""


def enrich_items_parallel(items: list[dict[str, Any]]) -> None:
    """선별 대상 기사들의 대표 이미지와 본문을 병렬로 보강한다."""
    targets = [it for it in items if not it.get("skip_enrichment")]
    with ThreadPoolExecutor(max_workers=8) as pool:
        future_map = {pool.submit(fetch_article_enrichment, it["url"]): it for it in targets}
        img_ok = 0
        body_ok = 0
        for fut in as_completed(future_map):
            it = future_map[fut]
            try:
                img_url, body_text = fut.result()
                if img_url and not it.get("image_url"):
                    it["image_url"] = img_url
                    img_ok += 1
                # 긱뉴스는 RSS 자체가 이미 정제된 요약이므로 본문으로 덮어쓰지 않음
                if body_text and it.get("source") != "긱뉴스":
                    it["article_text"] = body_text
                    if len(it.get("raw_summary", "")) < 140:
                        it["raw_summary"] = body_text[:1200]
                    body_ok += 1
            except Exception:
                pass
        print(f"[시각·본문 보강] 이미지 {img_ok}건, 본문 {body_ok}건 확보")


def extract_metrics_fallback(text: str) -> list[dict[str, str]]:
    """본문/요약에서 핵심 수치(비교·비율·시간·금액 등)를 최대 2개 자동 추출한다."""
    if not text:
        return []
    metrics: list[dict[str, str]] = []
    seen_vals: set[str] = set()

    # 1) A에서 B로 변화 패턴 (예: 6분에서 1분 50초로)
    m_arrow = re.search(
        r"(\d+(?:\.\d+)?\s?(?:분|초|시간|%|배|억|만|달러|원))\s*(?:에서|→|->)\s*(\d+(?:\.\d+)?\s?(?:분\s?\d+초|분|초|시간|%|배|억|만|달러|원))",
        text,
    )
    if m_arrow:
        val = f"{m_arrow.group(1)} → {m_arrow.group(2)}"
        metrics.append({"label": "변화", "value": val})
        seen_vals.add(m_arrow.group(1))
        seen_vals.add(m_arrow.group(2))

    # 2) 주요 숫자+단위 추출 (단순 발행연도·시각 잡음 제외)
    for m in re.finditer(
        r"(\d+(?:,\d{3})*(?:\.\d+)?\s?(?:배|%|조\s?원|억\s?달러|억\s?원|만\s?명|만\s?개|GB|TB|시간|분|초|개월))",
        text,
    ):
        val = m.group(1).strip()
        if val in seen_vals or len(val) > 16:
            continue
        prefix = text[max(0, m.start() - 18) : m.start()].strip()
        if any(bad in prefix for bad in ("오전", "오후", "PST", "EST", "KST", "시 ")):
            continue
        words = re.findall(r"[가-힣A-Za-z]{2,8}", prefix)
        label = words[-1] if words else "핵심 수치"
        metrics.append({"label": label, "value": val})
        seen_vals.add(val)
        if len(metrics) >= 2:
            break
    return metrics


def parse_feed(xml_bytes: bytes, category: str, source_name: str, limit: int) -> list[dict[str, Any]]:
    # 가끔 BOM이나 잘못된 제어문자가 포함될 수 있어 정리
    text = xml_bytes.decode("utf-8", errors="replace").lstrip("\ufeff \t\r\n")
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", text)
    root = ET.fromstring(text)
    root_name = local_tag(root.tag)

    items: list[dict[str, Any]] = []

    if root_name == "feed":
        # Atom 피드 (긱뉴스, The Verge 등)
        for entry in root:
            if local_tag(entry.tag) != "entry":
                continue
            title = strip_html(find_child_text(entry, ("title",)))
            link = find_atom_link(entry)
            raw_desc = find_child_text(entry, ("content", "summary", "description"))
            img_url = find_rss_image(entry, raw_desc)
            desc = strip_html(raw_desc)
            pub_raw = find_child_text(entry, ("published", "updated"))
            pub_dt = parse_datetime(pub_raw)
            if title and link:
                items.append(
                    {
                        "category": category,
                        "source": source_name,
                        "title": title,
                        "url": link,
                        "image_url": img_url,
                        "raw_summary": desc[:900],
                        "article_text": "",
                        "published_at": pub_dt.isoformat() if pub_dt else "",
                        "published_ts": pub_dt.timestamp() if pub_dt else 0,
                    }
                )
            if len(items) >= limit:
                break
    else:
        # RSS 2.0 (AI타임스, TechCrunch, OpenAI 등)
        channel = None
        for child in root:
            if local_tag(child.tag) == "channel":
                channel = child
                break
        target = channel if channel is not None else root
        for item in target:
            if local_tag(item.tag) != "item":
                continue
            title = strip_html(find_child_text(item, ("title",)))
            link = find_child_text(item, ("link", "guid"))
            raw_desc = find_child_text(item, ("description", "encoded", "summary"))
            img_url = find_rss_image(item, raw_desc)
            desc = strip_html(raw_desc)
            pub_raw = find_child_text(item, ("pubdate", "date", "published", "updated"))
            pub_dt = parse_datetime(pub_raw)
            if title and link:
                items.append(
                    {
                        "category": category,
                        "source": source_name,
                        "title": title,
                        "url": link,
                        "image_url": img_url,
                        "raw_summary": desc[:900],
                        "article_text": "",
                        "published_at": pub_dt.isoformat() if pub_dt else "",
                        "published_ts": pub_dt.timestamp() if pub_dt else 0,
                    }
                )
            if len(items) >= limit:
                break

    return items


def has_korean(text: str) -> bool:
    """한글 문자가 2자 이상 포함되어 있는지 확인한다."""
    return len(re.findall(r"[가-힣]", text or "")) >= 2


def needs_translation(text: str) -> bool:
    """영어 등 비한글 문장인지 판별한다."""
    if not text or not text.strip():
        return False
    ko_count = len(re.findall(r"[가-힣]", text))
    en_count = len(re.findall(r"[A-Za-z]", text))
    return en_count > 6 and ko_count < max(3, en_count * 0.2)


def translate_to_ko(text: str) -> str:
    """영어 문장을 한국어로 번역한다 (API 키 불필요한 폴백 번역)."""
    text = (text or "").strip()
    if not text or not needs_translation(text):
        return text
    try:
        query = urllib.parse.urlencode(
            {"client": "gtx", "sl": "auto", "tl": "ko", "dt": "t", "q": text[:900]}
        )
        url = f"https://translate.googleapis.com/translate_a/single?{query}"
        raw = http_get(url, timeout=10)
        data = json.loads(raw.decode("utf-8"))
        translated = "".join(part[0] for part in data[0] if part and part[0]).strip()
        return translated or text
    except Exception as exc:
        print(f"[번역 실패] {exc}", file=sys.stderr)
        return ""


def format_star_count(stars: int) -> str:
    if stars >= 1000:
        return f"⭐ {stars / 1000:.1f}k"
    return f"⭐ {stars}"


def collect_github_repos(category: str, source_name: str, query: str, limit: int = 6) -> list[dict[str, Any]]:
    """GitHub Search API로 최신 MCP/라이브러리 및 급상승 신기술 저장소를 수집한다."""
    encoded_q = urllib.parse.quote(query, safe=":><+")
    url = f"https://api.github.com/search/repositories?q={encoded_q}&sort=stars&order=desc&per_page={limit}"
    try:
        req = urllib.request.Request(
            url,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/vnd.github+json",
            },
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        repos = data.get("items") or []
        items: list[dict[str, Any]] = []
        for repo in repos:
            full_name = repo.get("full_name") or ""
            html_url = repo.get("html_url") or ""
            desc = (repo.get("description") or "").strip()
            if not full_name or not html_url or not desc:
                continue
            stars = int(repo.get("stargazers_count") or 0)
            forks = int(repo.get("forks_count") or 0)
            lang = repo.get("language") or ""
            topics = (repo.get("topics") or [])[:4]
            pushed_dt = parse_datetime(repo.get("pushed_at") or repo.get("created_at"))

            preset_metrics = [{"label": "GitHub 스타", "value": format_star_count(stars)}]
            if lang:
                preset_metrics.append({"label": "주요 언어", "value": lang})
            elif forks > 0:
                preset_metrics.append({"label": "포크", "value": f"{forks:,}회"})

            topic_line = f"관련 분야: {', '.join(topics)}." if topics else ""
            raw_summary = "\n".join(
                x
                for x in (
                    desc,
                    f"현재 {stars:,}개의 스타와 {forks:,}개의 포크를 기록 중인 오픈소스 프로젝트입니다.",
                    topic_line,
                )
                if x
            )
            items.append(
                {
                    "category": category,
                    "source": source_name,
                    "title": f"{full_name} — {desc}",
                    "url": html_url,
                    "image_url": f"https://opengraph.githubassets.com/1/{full_name}",
                    "raw_summary": raw_summary,
                    "article_text": "",
                    "preset_metrics": preset_metrics,
                    "repo_full_name": full_name,
                    "repo_lang": lang,
                    "repo_topics": topics,
                    "skip_enrichment": True,
                    "published_at": pushed_dt.isoformat() if pushed_dt else "",
                    "published_ts": pushed_dt.timestamp() if pushed_dt else 0,
                }
            )
        print(f"[수집 완료] {source_name}: {len(items)}건 (GitHub API)")
        return items
    except Exception as exc:
        print(f"[수집 실패] {source_name} (GitHub API): {exc}", file=sys.stderr)
        return []


def collect_all_news() -> list[dict[str, Any]]:
    collected: list[dict[str, Any]] = []
    seen_urls: set[str] = set()

    for src in SOURCES:
        fetched: list[dict[str, Any]] = []
        for url in src["urls"]:
            try:
                raw = http_get(url)
                fetched = parse_feed(raw, src["category"], src["source_name"], src["limit"])
                if fetched:
                    print(f"[수집 완료] {src['source_name']}: {len(fetched)}건 ({url})")
                    break
            except Exception as exc:
                print(f"[수집 실패] {src['source_name']} ({url}): {exc}", file=sys.stderr)

        for item in fetched:
            norm_url = item["url"].split("#")[0].rstrip("/")
            if norm_url in seen_urls:
                continue
            seen_urls.add(norm_url)
            collected.append(item)

    # 1) 라이브러리 카테고리: MCP · AI 에이전트 스킬 · 오픈소스 도구 (최근 14일 활발한 프로젝트)
    now_utc = dt.datetime.now(dt.timezone.utc)
    since_14d = (now_utc - dt.timedelta(days=14)).strftime("%Y-%m-%d")
    since_21d = (now_utc - dt.timedelta(days=21)).strftime("%Y-%m-%d")

    lib_items = collect_github_repos(
        "library",
        "MCP · 라이브러리",
        f"(mcp OR model-context-protocol OR ai-agent OR agent-skills) pushed:>{since_14d} stars:>200",
        limit=6,
    )
    # 2) GitHub 카테고리: 최근 3주 내 새로 탄생해 급상승 중인 최전방 신기술 프로젝트
    gh_items = collect_github_repos(
        "github",
        "GitHub 급상승",
        f"created:>{since_21d} stars:>80",
        limit=6,
    )

    for item in lib_items + gh_items:
        norm_url = item["url"].split("#")[0].rstrip("/")
        if norm_url in seen_urls:
            continue
        seen_urls.add(norm_url)
        collected.append(item)

    return collected


# 어려운 IT/AI 용어를 쉬운 한국어로 풀어주는 사전 (API 키 없는 폴백 모드용)
EASY_GLOSSARY: list[tuple[str, str]] = [
    (r"\bmcp\b|model context protocol", "MCP는 AI가 내 파일·앱·외부 도구를 직접 연결해 쓸 수 있게 해주는 '공용 어댑터' 같은 기술이에요."),
    (r"\brsi\b|재귀적 자기개선", "RSI는 AI가 사람 도움 없이 스스로 더 똑똑한 다음 세대 AI를 만들어내는 기술을 말해요."),
    (r"\bci\b|빌드 시간|파이프라인", "CI는 개발자가 코드를 고칠 때마다 자동으로 오류를 검사하고 테스트해 주는 자동화 과정이에요."),
    (r"에이전트|agent", "AI 에이전트는 질문에만 답하는 챗봇을 넘어, 스스로 계획을 세우고 여러 작업을 끝까지 대신 처리하는 AI 비서예요."),
    (r"사이버\s?공격|취약점|보안|해킹|security", "보안·취약점 소식은 해커가 노릴 수 있는 프로그램의 빈틈을 미리 막거나 사고를 분석하는 내용이에요."),
    (r"nvidia|엔비디아|gpu|블랙웰|cuda", "엔비디아(GPU)는 AI를 학습시키고 빠르게 돌리는 데 꼭 필요한 'AI 전용 엔진 칩'을 만드는 핵심 회사예요."),
    (r"\baws\b|아마존|클라우드|bedrock|sagemaker", "AWS는 내 컴퓨터 대신 인터넷 너머의 초대형 서버를 빌려 AI 서비스를 쉽게 만들고 운영하게 해주는 플랫폼이에요."),
    (r"오픈소스|open[\s-]?source|github|스타", "오픈소스는 누구나 무료로 코드를 열어보고, 내 프로젝트에 가져다 쓰거나 함께 발전시킬 수 있게 공개한 프로그램이에요."),
    (r"llm|대형 언어|초지능|gpt|클로드|제미나이|모델", "AI 모델은 방대한 글·이미지·코드를 학습해 사람처럼 이해하고 만들어내는 인공지능 두뇌를 말해요."),
    (r"로봇|자율주행|피지컬", "피지컬 AI는 화면 속 챗봇을 넘어 실제 로봇이나 자동차가 현실 세계를 보고 움직이게 하는 기술이에요."),
    (r"투자|평가액|모금|펀딩|달러|인수", "이 소식은 AI 스타트업이나 기술 기업이 시장에서 얼마나 큰 기대와 투자를 받고 있는지 보여줘요."),
    (r"가상\s?머신|virtual[\s-]?machine|ios|android", "가상 머신은 한 기기 안에서 다른 운영체제(예: 안드로이드 안에서 아이폰 앱)를 실행할 수 있게 해주는 기술이에요."),
]


def generate_easy_explain_fallback(card_category: str, source: str, title: str, text: str) -> str:
    """API 키 없이도 기사 속 어려운 용어와 맥락을 쉬운 말 1~2문장으로 풀어준다."""
    combined = f"{title} {text}".lower()
    matched: list[str] = []
    for pattern, desc in EASY_GLOSSARY:
        if re.search(pattern, combined, flags=re.IGNORECASE):
            matched.append(desc)
        if len(matched) >= 2:
            break

    if matched:
        return " ".join(matched)

    if card_category == "library":
        return "개발자나 AI 사용자가 바로 설치해서 작업 속도를 높일 수 있는 최신 도구·라이브러리 소식이에요."
    if card_category == "github":
        return "최근 전 세계 개발자들 사이에서 빠르게 주목받으며 급상승 중인 따끈따끈한 오픈소스 신기술이에요."
    if card_category == "tech":
        return f"{source}에서 공개한 최신 AI·개발 기술 동향으로, 앞으로 서비스와 개발 환경이 어떻게 바뀌는지 보여줘요."
    return "지금 AI 업계에서 가장 주목받는 핵심 흐름과 변화를 한눈에 짚어주는 소식이에요."


def generate_how_to_use_fallback(orig: dict[str, Any], title_ko: str, text: str) -> list[str]:
    """직접 설치하거나 사용해 볼 수 있는 도구·오픈소스·서비스인 경우 사용 방법을 생성한다."""
    repo_name = orig.get("repo_full_name") or ""
    repo_lang = (orig.get("repo_lang") or "").lower()
    topics = [str(t).lower() for t in (orig.get("repo_topics") or [])]
    url = orig.get("url") or ""
    combined = f"{title_ko} {text}".lower()

    # 1) GitHub 오픈소스 저장소 (라이브러리 / GitHub 급상승)
    if repo_name:
        steps = [f"저장소 복제: `git clone https://github.com/{repo_name}.git`"]
        if any("mcp" in t for t in topics) or "mcp" in combined:
            steps.append("MCP 클라이언트(Claude Desktop, Cursor 등)의 MCP 설정 파일에 이 서버를 등록해 바로 연결합니다.")
        elif repo_lang == "python":
            steps.append("폴더로 이동 후 가상환경에서 `pip install -r requirements.txt` 또는 `uv sync`로 패키지를 설치합니다.")
        elif repo_lang in ("typescript", "javascript"):
            steps.append("폴더로 이동 후 `npm install` (또는 `pnpm install`)을 실행해 의존성을 설치합니다.")
        elif repo_lang in ("go", "rust", "c++", "c"):
            steps.append("GitHub 릴리즈(Releases) 페이지에서 내 운영체제용 실행 파일을 내려받거나 소스에서 빌드합니다.")
        else:
            steps.append("GitHub 저장소의 README 안내에 따라 설치 및 실행 명령을 따라 합니다.")
        steps.append(f"자세한 설정 옵션과 예제는 하단 '원문 보기'({url})에서 확인하세요.")
        return steps

    # 2) 일반 기사 중 실제 써볼 수 있는 AI 도구/모델/프레임워크/오픈소스인 경우
    usable_keywords = ("출시", "공개", "오픈소스", "무료", "도구", "플러그인", "라이브러리", "모델", "에이전트", "sdk", "api", "mcp", "앱")
    if any(k in combined for k in usable_keywords):
        if "오픈ai" in combined or "openai" in combined or "chatgpt" in combined:
            return [
                "ChatGPT 웹/앱 또는 OpenAI API 플랫폼(platform.openai.com)에 로그인합니다.",
                "기사에서 소개된 새 기능이나 모델명을 선택해 바로 테스트해 볼 수 있습니다.",
                "자세한 적용 방법과 요금은 하단 '원문 보기' 공식 안내를 참고하세요.",
            ]
        if "허깅페이스" in orig.get("source", "") or "huggingface" in combined:
            return [
                "하단 '원문 보기'로 Hugging Face 모델/스페이스 페이지에 접속합니다.",
                "웹 데모(Spaces)에서 바로 체험하거나, `transformers` 라이브러리로 모델을 불러와 사용합니다.",
            ]
        if "aws" in combined:
            return [
                "AWS 콘솔(Bedrock / SageMaker 등 해당 서비스)에 접속해 리전을 선택합니다.",
                "공식 블로그의 아키텍처 예시와 샘플 코드를 참고해 테스트 환경에 먼저 적용해 보세요.",
            ]
        if "nvidia" in combined or "엔비디아" in combined:
            return [
                "NVIDIA 개발자 포털(build.nvidia.com 또는 NGC 카탈로그)에서 관련 모델·SDK를 확인합니다.",
                "무료 웹 체험(NIM) 또는 Docker 컨테이너로 내 GPU 환경에서 실행할 수 있습니다.",
            ]
        if orig.get("category") in ("library", "github"):
            return [
                "하단 '원문 보기'에서 공식 문서나 설치 명령어를 확인합니다.",
                "로컬 테스트 환경에서 예제 코드를 먼저 실행해 본 뒤 내 프로젝트에 적용하세요.",
            ]

    return []


def fallback_summary_lines(raw_summary: str, title: str) -> list[str]:
    """문장 중간을 자르지 않고 완결된 문장 2~3개를 깔끔하게 추출한다."""
    if not raw_summary:
        return [f"{title}", "원문 링크에서 자세한 내용을 확인할 수 있습니다."]

    cleaned = re.sub(r"상세보기\s*", " ", raw_summary)
    cleaned = re.sub(r"\s*추천이유\s*", " ", cleaned)

    candidates: list[str] = []
    for block in cleaned.split("\n"):
        block = block.strip(" -•·\t")
        if not block or len(block) < 15:
            continue
        if re.search(r"^(발행|작성|출처|입력|수정)\s", block):
            continue
        if re.search(r"(PST|EST|UTC|GMT|KST)\s*·|\b\d{1,2}:\d{2}\s*(AM|PM)\b", block, flags=re.IGNORECASE):
            continue
        # 문장 끝(. ! ? 다. 요.) 기준으로 완결 문장 분리
        sentences = re.split(r"(?<=[.!?])\s+|(?<=다\.)\s*|(?<=요\.)\s*", block)
        for s in sentences:
            s = s.strip()
            if len(s) >= 18 and s != title.strip():
                candidates.append(s)

    if not candidates:
        return [title]

    # 중복/너무 긴 문장 피하며 최대 3개의 완결 문장 선택 (절대 중간을 ...으로 자르지 않음)
    lines: list[str] = []
    for s in candidates:
        if len(s) > 190:
            continue
        if s not in lines:
            lines.append(s)
        if len(lines) >= 3:
            break

    if not lines:
        lines = [candidates[0]]
    return lines


def build_curator_prompt(items: list[dict[str, Any]]) -> str:
    compact_input = [
        {
            "id": idx,
            "category": it["category"],
            "source": it["source"],
            "title": it["title"],
            "snippet": (it.get("article_text") or it["raw_summary"])[:700],
        }
        for idx, it in enumerate(items)
    ]
    return (
        "너는 틱톡·인포그래픽 스타일 모바일 뉴스 큐레이터다.\n"
        "아래 뉴스 목록에서 오늘 꼭 봐야 할 중요 뉴스 최대 24건을 선별해, 정확한 수치·팩트 중심으로 정리하라.\n"
        "규칙:\n"
        "1. AI 뉴스(ainews), 라이브러리·MCP(library), GitHub 신기술(github), 엔비디아·AWS 등 기술(tech)이 각 6건씩 골고루 포함되게 하라.\n"
        "2. 중복 주제나 광고성 기사는 제외하라.\n"
        "3. 모든 제목·요약·수치 라벨·태그는 반드시 100% 쉬운 한국어로 작성하라. 영어 문장을 남기지 마라.\n"
        "4. easy_explain은 중학생도 3초 만에 이해할 수 있는 아주 쉬운 한국어 비유·설명 1~2문장(60~110자)으로 쓰라. 전문 용어(MCP, CI, RSI, LLM, GPU 등)가 나오면 반드시 쉬운 일상 말로 풀어서 설명하라.\n"
        "5. one_liner는 카드 맨 위 핵심 결론 1줄(38자 이내)로, 가장 중요한 숫자나 키워드 1개를 **강조**하라.\n"
        "6. summary_lines는 정확히 3개의 구체적 팩트 문장(각 25~48자)으로 쓰라: [1) 무슨 일인가 2) 구체적 수치·근거 3) 왜 중요한가]. 핵심 키워드를 **강조**하라.\n"
        "7. metrics는 기사에 나온 실제 핵심 수치/팩트 0~2개([{\"label\": \"빌드 시간\", \"value\": \"6분 → 1분 50초\"}]). 기사에 없는 숫자는 절대 지어내지 마라.\n"
        "8. how_to_use는 실제로 설치하거나 직접 써볼 수 있는 도구·라이브러리·오픈소스·AI 서비스일 때만 2~3단계 사용 방법 문자열 배열로 작성하라(예: [\"1. ...\", \"2. ...\"]). 단순 사건·정책·투자 뉴스라면 반드시 빈 배열 []로 두라.\n"
        "9. importance는 1(낮음)~5(매우 중요) 정수로 매겨라.\n"
        "10. tags는 짧은 한국어 키워드 2~3개(예: ['인공지능', '보안']).\n"
        '반드시 아래 형태의 JSON 객체만 반환하라: {"items": [{"id": 0, "importance": 5, "title_ko": "...", '
        '"easy_explain": "...", "one_liner": "...", "metrics": [{"label": "...", "value": "..."}], '
        '"summary_lines": ["...", "...", "..."], "how_to_use": ["...", "..."], "tags": ["...", "..."]}]}\n\n'
        f"입력 뉴스:\n{json.dumps(compact_input, ensure_ascii=False)}"
    )


def parse_ai_json(text: str) -> list[dict[str, Any]] | None:
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    parsed = json.loads(text)
    if isinstance(parsed, dict) and isinstance(parsed.get("items"), list):
        return parsed["items"]
    if isinstance(parsed, list):
        return parsed
    return None


def summarize_with_openai(items: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """OpenAI API(gpt-4o-mini)로 중요도 선별 + 3줄 한국어 요약을 생성한다."""
    api_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not api_key:
        return None

    model = os.environ.get("OPENAI_MODEL", "gpt-4o-mini").strip() or "gpt-4o-mini"
    payload = {
        "model": model,
        "temperature": 0.3,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": "반드시 순수 JSON 객체만 출력하는 한국어 뉴스 큐레이터다."},
            {"role": "user", "content": build_curator_prompt(items)},
        ],
    }

    try:
        res = http_post_json(
            "https://api.openai.com/v1/chat/completions",
            payload,
            timeout=60,
            extra_headers={"Authorization": f"Bearer {api_key}"},
        )
        text = res["choices"][0]["message"]["content"]
        parsed = parse_ai_json(text)
        if parsed:
            print(f"[OpenAI 요약 완료] {len(parsed)}건 선별 (모델: {model})")
        return parsed
    except Exception as exc:
        print(f"[OpenAI 호출 실패] {exc}", file=sys.stderr)
        return None


def summarize_with_gemini(items: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Gemini API로 중요도 선별 + 3줄 한국어 요약을 생성한다."""
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return None

    model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash").strip() or "gemini-2.5-flash"
    endpoint = (
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        f"?key={urllib.parse.quote(api_key)}"
    )

    payload = {
        "contents": [{"parts": [{"text": build_curator_prompt(items)}]}],
        "generationConfig": {
            "temperature": 0.3,
            "responseMimeType": "application/json",
        },
    }

    try:
        res = http_post_json(endpoint, payload, timeout=60)
        text = res["candidates"][0]["content"]["parts"][0]["text"]
        parsed = parse_ai_json(text)
        if parsed:
            print(f"[Gemini 요약 완료] {len(parsed)}건 선별 (모델: {model})")
        return parsed
    except Exception as exc:
        print(f"[Gemini 호출 실패] {exc}", file=sys.stderr)
        return None


def summarize_with_ai(items: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    result = summarize_with_openai(items)
    if result:
        return result
    result = summarize_with_gemini(items)
    if result:
        return result
    print("[안내] OPENAI_API_KEY / GEMINI_API_KEY가 없어 자동 번역·원문 요약 모드로 동작합니다.")
    return None


def build_cards(raw_items: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], bool]:
    # 먼저 카테고리별 후보군을 추려 대표 이미지·본문을 병렬 보강
    enrich_items_parallel(raw_items)
    ai_results = summarize_with_ai(raw_items)
    cards: list[dict[str, Any]] = []

    if ai_results:
        by_id = {idx: it for idx, it in enumerate(raw_items)}
        for row in ai_results:
            idx = row.get("id")
            if idx not in by_id:
                continue
            orig = by_id[idx]
            lines = row.get("summary_lines") or fallback_summary_lines(orig["raw_summary"], orig["title"])
            lines = [str(x).strip() for x in lines if str(x).strip()][:3]
            tags = [str(t).strip().lstrip("#") for t in (row.get("tags") or []) if str(t).strip()][:3]
            importance = int(row.get("importance") or 3)
            importance = max(1, min(5, importance))
            title_ko = str(row.get("title_ko") or orig["title"]).strip()
            if not has_korean(title_ko):
                continue
            raw_metrics = row.get("metrics") if isinstance(row.get("metrics"), list) else []
            metrics = [
                {"label": str(m.get("label", "")).strip()[:16], "value": str(m.get("value", "")).strip()[:22]}
                for m in raw_metrics
                if isinstance(m, dict) and m.get("value")
            ][:2]
            if not metrics:
                metrics = orig.get("preset_metrics") or extract_metrics_fallback(" ".join([title_ko, *lines]))
            easy_explain = str(row.get("easy_explain") or "").strip()
            if not easy_explain:
                easy_explain = generate_easy_explain_fallback(orig["category"], orig["source"], title_ko, " ".join(lines))
            raw_how = row.get("how_to_use") if isinstance(row.get("how_to_use"), list) else []
            how_to_use = [str(x).strip() for x in raw_how if str(x).strip()][:4]
            if not how_to_use:
                how_to_use = generate_how_to_use_fallback(orig, title_ko, " ".join(lines))
            cards.append(
                {
                    "id": f"{orig['category']}-{idx}",
                    "category": orig["category"],
                    "source": orig["source"],
                    "title": title_ko,
                    "original_title": orig["title"],
                    "url": orig["url"],
                    "image_url": orig.get("image_url", ""),
                    "easy_explain": easy_explain,
                    "how_to_use": how_to_use,
                    "metrics": metrics,
                    "summary_lines": lines,
                    "one_liner": str(row.get("one_liner") or (lines[0] if lines else orig["title"])).strip(),
                    "tags": tags,
                    "importance": importance,
                    "published_at": orig["published_at"],
                }
            )
        cards.sort(key=lambda c: (-c["importance"], c["category"]))
        return cards[:MAX_FINAL_CARDS], True

    # 폴백 모드: 4개 카테고리별로 각 출처가 섞이도록 균형 있게 선별
    cat_order = ("ainews", "library", "github", "tech")
    by_cat: dict[str, list[dict[str, Any]]] = {c: [] for c in cat_order}
    for it in raw_items:
        by_cat.setdefault(it["category"], []).append(it)

    # 같은 카테고리 안에서도 출처(예: NVIDIA, AWS, 긱뉴스)가 골고루 섞이도록 라운드로빈 정렬
    for cat, cat_list in by_cat.items():
        by_src: dict[str, list[dict[str, Any]]] = {}
        for item in sorted(cat_list, key=lambda x: -x["published_ts"]):
            by_src.setdefault(item["source"], []).append(item)
        mixed: list[dict[str, Any]] = []
        src_keys = list(by_src.keys())
        idx_s = 0
        while any(by_src.values()):
            k = src_keys[idx_s % len(src_keys)]
            if by_src[k]:
                mixed.append(by_src[k].pop(0))
            idx_s += 1
        by_cat[cat] = mixed

    selected: list[dict[str, Any]] = []
    max_per_cat = 6
    for i in range(max_per_cat):
        for cat in cat_order:
            if i < len(by_cat[cat]):
                selected.append(by_cat[cat][i])

    for idx, orig in enumerate(selected[:MAX_FINAL_CARDS]):
        title_ko = translate_to_ko(orig["title"])
        if not has_korean(title_ko):
            continue
        source_text = orig.get("article_text") or orig["raw_summary"]
        raw_lines = fallback_summary_lines(source_text, orig["title"])
        lines: list[str] = []
        for ln in raw_lines:
            t_ln = translate_to_ko(ln)
            if t_ln and has_korean(t_ln):
                lines.append(t_ln)
        if not lines:
            lines = [title_ko]
        metrics = orig.get("preset_metrics") or extract_metrics_fallback(" ".join([title_ko, *lines]))
        easy_explain = generate_easy_explain_fallback(
            orig["category"], orig["source"], title_ko, " ".join([orig["title"], *lines])
        )
        how_to_use = generate_how_to_use_fallback(orig, title_ko, " ".join([orig["title"], *lines]))
        cards.append(
            {
                "id": f"{orig['category']}-{idx}",
                "category": orig["category"],
                "source": orig["source"],
                "title": title_ko,
                "original_title": orig["title"],
                "url": orig["url"],
                "image_url": orig.get("image_url", ""),
                "easy_explain": easy_explain,
                "how_to_use": how_to_use,
                "metrics": metrics,
                "summary_lines": lines,
                "one_liner": lines[0],
                "tags": [orig["source"]],
                "importance": 4 if idx < 3 else 3,
                "published_at": orig["published_at"],
            }
        )
    return cards, False


def save_outputs(cards: list[dict[str, Any]], ai_summarized: bool) -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(KST)
    date_str = now.strftime("%Y-%m-%d")

    payload = {
        "date": date_str,
        "updated_at": now.isoformat(),
        "ai_summarized": ai_summarized,
        "count": len(cards),
        "cards": cards,
    }

    latest_path = DATA_DIR / "latest.json"
    archive_path = DATA_DIR / f"{date_str}.json"

    for path in (latest_path, archive_path):
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # 날짜 인덱스 갱신 (최근 MAX_ARCHIVE_DAYS일 유지)
    date_files = sorted(
        [p.stem for p in DATA_DIR.glob("20??-??-??.json")],
        reverse=True,
    )
    for old_date in date_files[MAX_ARCHIVE_DAYS:]:
        old_file = DATA_DIR / f"{old_date}.json"
        if old_file.exists():
            old_file.unlink()
    date_files = date_files[:MAX_ARCHIVE_DAYS]

    dates_path = DATA_DIR / "dates.json"
    dates_path.write_text(
        json.dumps({"dates": date_files, "latest": date_str}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"[저장 완료] {latest_path} ({len(cards)}건)")
    return payload


def send_telegram_digest(payload: dict[str, Any]) -> None:
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat_id = os.environ.get("TELEGRAM_CHAT_ID", "").strip()
    site_url = os.environ.get("SITE_URL", "").strip()

    if not token or not chat_id:
        print("[안내] TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID가 없어 텔레그램 발송을 건너뜁니다.")
        return

    cards = payload.get("cards", [])
    if not cards:
        print("[안내] 발송할 카드가 없습니다.")
        return

    top_cards = cards[:5]
    cat_emoji = {
        "ainews": "🟣",
        "library": "🟢",
        "github": "🚀",
        "tech": "🟠",
    }

    lines = [
        f"<b>⚡ 오늘의 AI·테크 브리핑 ({payload['date']})</b>",
        f"총 {len(cards)}건 중 핵심 TOP {len(top_cards)}",
        "",
    ]
    for i, c in enumerate(top_cards, start=1):
        emoji = cat_emoji.get(c["category"], "📰")
        safe_title = html.escape(c["title"])
        safe_one = html.escape(c.get("one_liner", ""))
        safe_url = html.escape(c["url"], quote=True)
        safe_src = html.escape(c["source"])
        lines.append(f"{i}. {emoji} <b>[{safe_src}]</b> <a href=\"{safe_url}\">{safe_title}</a>")
        if safe_one:
            lines.append(f"   └ {safe_one}")
        lines.append("")

    if site_url:
        lines.append(f"📱 <a href=\"{html.escape(site_url, quote=True)}\">카드 피드에서 스와이프로 전체 보기 →</a>")

    body: dict[str, Any] = {
        "chat_id": chat_id,
        "text": "\n".join(lines).strip(),
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    if site_url:
        body["reply_markup"] = {
            "inline_keyboard": [[{"text": "📱 틱톡식 카드 피드 열기", "url": site_url}]]
        }

    endpoint = f"https://api.telegram.org/bot{token}/sendMessage"
    try:
        res = http_post_json(endpoint, body, timeout=20)
        if res.get("ok"):
            print("[텔레그램 발송 완료]")
        else:
            print(f"[텔레그램 발송 오류] {res}", file=sys.stderr)
    except Exception as exc:
        print(f"[텔레그램 발송 실패] {exc}", file=sys.stderr)


def main() -> int:
    load_dotenv()
    raw_items = collect_all_news()
    if not raw_items:
        print("[오류] 수집된 뉴스가 없습니다.", file=sys.stderr)
        return 1

    cards, ai_summarized = build_cards(raw_items)
    payload = save_outputs(cards, ai_summarized)
    send_telegram_digest(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
