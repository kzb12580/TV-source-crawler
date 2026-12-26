#!/usr/bin/env python3
"""
视频源爬虫/整理器

原则：
- 成人源与普通源同等保留，按类型拆分输出（不混丢）；
- 以 manual_sources.json 作为稳定种子，再合并活跃维护的远程开源配置；
- 自动解包第三方 CORS 中转代理（如 ?url=https://...），按真实 API 地址去重；
- 测活兼顾准确与速度：识别 HTML 伪装页/停放域名、支持 BOM、先测 videolist&pg=1 验证 m3u8；
- 输出格式兼容 LunaTV / MoonTV / VPSMoonTV（api_site）与 Base58 订阅。
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
import time
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse, urlunparse

import requests

REQUEST_TIMEOUT = 8
MAX_WORKERS = 30
CACHE_TIME = 9200
M3U8_TIMEOUT = 10
# 兜底 m3u8 搜索关键词（优先使用 ?ac=videolist&pg=1，仅在无结果时回退少量高命中关键词）
M3U8_NORMAL_FALLBACK_KEYWORDS = [
    "庆余年", "狂飙", "甄嬛传", "海贼王", "流浪地球",
]
M3U8_ADULT_FALLBACK_KEYWORDS = ["麻豆", "娜娜", "蜜桃"]
GITHUB_SEARCH_PER_PAGE = 30
GITHUB_SEARCH_MAX_ITEMS = 200
# 默认在 Actions 中允许尝试 code search，遇到 429/403 限流立即熔断不再空刷
GITHUB_ENABLE_CODE_SEARCH = os.environ.get("GITHUB_ENABLE_CODE_SEARCH", "true").lower() in {
    "1", "true", "yes"
}
# 默认启用 search/repositories 动态发现近期活跃的同类上游源库（Actions GITHUB_TOKEN 可稳定使用）
GITHUB_ENABLE_REPO_DISCOVERY = os.environ.get("GITHUB_ENABLE_REPO_DISCOVERY", "true").lower() in {
    "1", "true", "yes"
}
GITHUB_MAX_DISCOVERED_REPOS = int(os.environ.get("GITHUB_MAX_DISCOVERED_REPOS", "15"))
GITHUB_REPO_ACTIVE_DAYS = int(os.environ.get("GITHUB_REPO_ACTIVE_DAYS", "180"))
# conservative: 只输出实测可用；balanced: 输出可用+疑似可用；loose: 只剔除明显垃圾/示例源
STRICTNESS = os.environ.get("STRICTNESS", "balanced").lower()
# 默认要求接口返回有效 JSON 且支持 wd= 搜索（适配 VPSMoonTV / MoonTV / LunaTV）
REQUIRE_JSON_SEARCH = os.environ.get("REQUIRE_JSON_SEARCH", "true").lower() in {
    "1", "true", "yes"
}
TEST_KEYWORDS = ("热门", "电影")
SEARCH_TEST_NORMAL_KW = "电影"
SEARCH_TEST_ADULT_KW = "麻豆"
SEARCH_NONSENSE_KW = "zzqx998877nofound"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

ROOT = Path(__file__).resolve().parent
MANUAL_SOURCES = ROOT / "manual_sources.json"

# 已知远程源库（多生态聚合：LunaTV / MoonTV / OrionTV / TVBox / uzVideo / XPTV 等，均已实测有效）
SOURCE_REPOS = [
    # LunaTV 每日测活生态
    ("hafrey1/LunaTV-config", "LunaTV-config.json"),
    ("qianqikun/LunaTV-config", "LunaTV-config.json"),
    ("tel9980/LunaTV-config", "LunaTV-config.json"),
    ("kingiu/LunaTV-config", "LunaTV-config.json"),
    ("AndreFamiglietti/LunaTV-config", "LunaTV-config.json"),
    ("ysl970/LunaTV-config", "LunaTV-config.json"),
    ("snowyang228/lunatv-config", "config.json"),
    # MoonTV 聚合与自维护生态
    ("smallmain/moontv-aggr-config", "full-plus18.json"),
    ("fokeyou/moontv-aggregate-actions", "config.json"),
    ("shijianus/moontv-source", "config.json"),
    ("shijianus/moontv-source", "config-adults.json"),
    ("ciweihaha/moontv-asia", "config.json"),
    ("lyqnihao/m3u8", "MoonTV/config.json"),
    ("PAICNI/Videos_PLUS", "MoonTV视频源Plus版.json"),
    # OrionTV / TVBox / 综合与专项源
    ("yutian81/data-source", "OrionTV/config.json"),
    ("gxnas/TvBox", "moontv.json"),
    ("1837620622/ck_tv", "config.json"),
    ("vodtv/api", "LunaTV-config.json"),
    ("kouzhaobo/TVyuan", "sources.json"),
    ("YYDS678/uzVideo", "video_sources_default.json"),
    ("YYDS678/uzVideo", "video_sources_sese.json"),
    ("iphoneten/CNTV", "config_av.json"),
    ("kimballic/IPTV2", "小黃AV.txt"),
    ("sooyaaabo/VOD-CMS-Widgets", "XPTV/CMS/AV.json"),
]

# 动态发现同类活跃上游源库的仓库搜索词（配合 search/repositories，比 search/code 更不易限流）
GITHUB_REPO_DISCOVERY_QUERIES = [
    "LunaTV-config",
    "moontv-aggr-config",
    "moontv-aggregate",
    "moontv-source",
    "LunaTV 源",
]
DISCOVERY_CONFIG_FILENAMES = (
    "LunaTV-config.json",
    "full-plus18.json",
    "full.json",
    "config.json",
    "config-adults.json",
    "sources.json",
    "api.json",
    "moontv.json",
)

GITHUB_CODE_QUERIES = [
    '"api.php/provide/vod" "api_site"',
    '"api.php/provide/vod" "is_adult"',
    '"api.php/provide/vod" "AV-"',
    '"api.php/provide/vod" "采集"',
    '"inc/apijson" "api_site"',
]

API_URL_RE = re.compile(
    r"https?://[^\s'\"<>，,）)]+?(?:api\.php/provide(?:/vod)?|provide/vod|inc/api[^\s'\"<>，,）)]*\.php|inc/apijson[^\s'\"<>，,）)]*\.php|api/json\.php|api/json)",
    re.IGNORECASE,
)

ADULT_HINTS = (
    "AV-", "🔞", "成人", "福利", "麻豆", "番号", "伦理", "情色", "黄色", "黄黄",
    "老色", "色猫", "色南", "色嗨", "白嫖", "淫", "香奶", "奶香", "大奶", "杏吧",
    "小鸡", "桃花", "黑料", "黄av", "豆豆", "滴滴", "辣椒", "91", "souav", "gayapi",
    "sex", "xrbsp", "kxgav", "msnii", "gdlsp", "danaizi", "thzy", "heiliao",
    "semao", "hsck", "apilsbzy", "aosika", "jingpinx", "slapibf", "jkun",
    "apiyutu", "naixx", "shayuapi", "apilj", "douapi", "ddapi", "xingba",
    "lajiaozy", "11bat.com", "dadiapi.com/feifei", "ckzy",
)

# 需要单词边界匹配的关键词（避免 "av" 误匹配 "available"/"havfun" 等）
ADULT_HINTS_RE = re.compile(
    r"(?<![a-z])(?:av|sese|caoliu|cl2|91porn|nsfw|r18)(?![a-z])",
    re.IGNORECASE,
)

# 明显非接口页面 / 域名停放 / WAF 拦截特征
HTML_MARKERS = (
    "<!doctype html",
    "<html",
    "abovedomains.com/javascript/forsale",
    "just a moment...",
    "cf-browser-verification",
    "enable javascript and cookies to continue",
)

# 禁用搜索接口常见报错特征（如“暂不支持搜索”、“禁止搜索”、“err not serarch”）
SEARCH_DISABLED_MARKERS = (
    "暂不支持搜索",
    "不支持搜索",
    "禁止搜索",
    "搜索已关闭",
    "关闭搜索",
    "已禁用搜索",
    "err not serarch",
    "not serarch",
    "not search",
    "search disabled",
    "search is disabled",
    "search forbidden",
    "search not supported",
)

_thread_local = threading.local()
_github_code_search_blocked = False


def get_session() -> requests.Session:
    """线程局部复用 HTTP Session，提升测活速度并保持连接池。"""
    session = getattr(_thread_local, "session", None)
    if session is None:
        session = requests.Session()
        session.headers.update({"User-Agent": USER_AGENT, "Accept": "*/*"})
        _thread_local.session = session
    return session


def unwrap_proxy_url(api: str) -> str:
    """若 URL 是常见 CORS 中转代理（如 https://relay/?url=https://...），解包为真实源站。"""
    parsed = urlparse(api)
    qs = parse_qs(parsed.query)
    for key in ("url", "target", "api"):
        if key in qs and qs[key]:
            inner = unquote(qs[key][0]).strip()
            if inner.startswith(("http://", "https://")) and inner != api:
                return inner
    return api


def normalize_api(api: str) -> str:
    api = (api or "").strip()
    if not api:
        return ""
    api = unwrap_proxy_url(api)
    if not api.startswith(("http://", "https://")):
        return ""
    parsed = urlparse(api)
    if not parsed.netloc:
        return ""
    # 折叠多余斜杠（如 //api.php/provide/vod）并去掉尾部斜杠
    clean_path = re.sub(r"/{2,}", "/", parsed.path).rstrip("/")
    scheme = parsed.scheme.lower()
    netloc = parsed.netloc.lower()
    return urlunparse((scheme, netloc, clean_path, parsed.params, parsed.query, ""))


def canonical_api_key(api: str) -> str:
    """用于去重的规范键：忽略协议、www 前缀和末尾 /at/json|/at/xml|/at/xmlsea。"""
    parsed = urlparse(api)
    host = parsed.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    path = re.sub(r"/at/(?:json|xmlsea|xml)$", "", parsed.path, flags=re.I).rstrip("/")
    return f"{host}{path}"


def _api_priority(api: str) -> tuple[int, int]:
    """同源多变体优先级：(https 优先, 非 xml 优先)。"""
    parsed = urlparse(api)
    https_score = 1 if parsed.scheme == "https" else 0
    path_lower = parsed.path.lower()
    fmt_score = 0 if path_lower.endswith(("/at/xml", "/at/xmlsea")) else (1 if path_lower.endswith("/at/json") else 2)
    return (https_score, fmt_score)


def normalize_detail(detail: str) -> str:
    detail = (detail or "").strip()
    if not detail:
        return ""
    if detail.startswith(("http://", "https://")):
        return detail.rstrip("/")
    # 兼容上游只填域名（如 dbzy.tv）的情况
    if re.match(r"^[a-z0-9.-]+\.[a-z]{2,}$", detail, re.I):
        return f"https://{detail}"
    return detail


def source_key(api: str, fallback: str, used: set[str]) -> str:
    parsed = urlparse(api)
    host = parsed.netloc.lower().replace("www.", "")
    base = re.sub(r"[^a-z0-9]+", "_", host.split(":")[0]).strip("_") or fallback or "api"
    key = base[:36]
    if key and key[0].isdigit():
        key = "s_" + key
    original = key or "api"
    i = 2
    while key in used:
        key = f"{original}_{i}"
        i += 1
    used.add(key)
    return key


def is_adult_source(item: dict[str, Any]) -> bool:
    if item.get("is_adult") is True:
        return True
    text = f"{item.get('name', '')} {item.get('api', '')} {item.get('detail', '')}".lower()
    if any(h.lower() in text for h in ADULT_HINTS):
        return True
    if ADULT_HINTS_RE.search(text):
        return True
    return False


def iter_items(data: Any):
    if isinstance(data, list):
        yield from (x for x in data if isinstance(x, dict))
        return

    if not isinstance(data, dict):
        return

    # 常见格式：api_site/sites/sources 是 dict 或 list。
    for key in ("api_site", "sites", "sources"):
        items = data.get(key)
        if isinstance(items, dict):
            for k, v in items.items():
                if isinstance(v, dict):
                    item = dict(v)
                    item.setdefault("id", k)
                    yield item
        elif isinstance(items, list):
            yield from (x for x in items if isinstance(x, dict))

    # 有些文件本身就是 {id: {api/name/detail}}
    if "api" not in data:
        for k, v in data.items():
            if isinstance(v, dict) and ("api" in v or "url" in v):
                item = dict(v)
                item.setdefault("id", k)
                yield item


def normalize_item(item: dict[str, Any], from_manual: bool = False) -> dict[str, Any] | None:
    raw_api = str(item.get("api") or item.get("url") or "")
    api = normalize_api(raw_api)
    if not api:
        return None
    name = str(
        item.get("name") or item.get("title") or item.get("id") or urlparse(api).netloc or "Unknown"
    ).strip()
    detail = normalize_detail(str(item.get("detail") or item.get("home") or ""))
    normalized: dict[str, Any] = {
        "name": name,
        "api": api,
        "detail": detail,
    }
    if from_manual and "is_adult" in item:
        normalized["_manual_adult"] = bool(item.get("is_adult"))
    normalized["is_adult"] = is_adult_source({**item, **normalized})
    return normalized


def _pick_better_name(old_name: str, new_name: str) -> str:
    if not new_name:
        return old_name
    if not old_name or old_name.startswith(("🎬", "发现源-")):
        return new_name
    if new_name.startswith(("TV-", "AV-")) and not old_name.startswith(("TV-", "AV-")):
        return new_name
    return old_name


def _matches_adult_api(item: dict[str, Any]) -> bool:
    text = f"{item.get('api', '')} {item.get('detail', '')}".lower()
    if any(h.lower() in text for h in ADULT_HINTS):
        return True
    return bool(ADULT_HINTS_RE.search(text))


def _merge_adult_flag(old: dict[str, Any], incoming: dict[str, Any]) -> bool:
    # 若 API/域名本身命中 ADULT_HINTS（如 ckzy、lajiaozy、11bat、dadiapi.com/feifei），始终视为成人源
    if _matches_adult_api(old) or _matches_adult_api(incoming):
        return True
    # 若本地 manual_sources.json 明确标注了 is_adult=false 且 API 未命中关键词，
    # 避免被嘈杂第三方源的 emoji/命名污染（如红牛、金鹰、豪华、快车）
    if old.get("_manual_adult") is False:
        return False
    if incoming.get("_manual_adult") is False:
        old["_manual_adult"] = False
        return False
    return bool(old.get("is_adult")) or bool(incoming.get("is_adult"))


def merge_source(pool: OrderedDict[str, dict[str, Any]], item: dict[str, Any], from_manual: bool = False) -> bool:
    normalized = normalize_item(item, from_manual=from_manual)
    if not normalized:
        return False
    api = normalized["api"]
    canon = canonical_api_key(api)
    old = pool.get(canon)
    if not old:
        pool[canon] = normalized
        return True

    # 选择更优的 URL（https > http、默认/json > xml）
    if _api_priority(api) > _api_priority(old["api"]):
        chosen = dict(normalized)
        chosen["is_adult"] = _merge_adult_flag(old, normalized)
        if "_manual_adult" in old and "_manual_adult" not in chosen:
            chosen["_manual_adult"] = old["_manual_adult"]
        if not chosen.get("detail") and old.get("detail"):
            chosen["detail"] = old["detail"]
        chosen["name"] = _pick_better_name(chosen.get("name", ""), old.get("name", ""))
        pool[canon] = chosen
        return False

    old["is_adult"] = _merge_adult_flag(old, normalized)
    if (not old.get("detail")) and normalized.get("detail"):
        old["detail"] = normalized["detail"]
    old["name"] = _pick_better_name(old.get("name", ""), normalized.get("name", ""))
    return False


def load_json_file(path: Path) -> Any | None:
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        print(f"   ❌ 读取失败 {path.name}: {exc}")
        return None


def fetch_url_text(url: str, quiet_404: bool = False) -> str | None:
    try:
        resp = get_session().get(url, timeout=REQUEST_TIMEOUT)
        if resp.status_code == 200 and resp.text.strip():
            return resp.text
        if not (quiet_404 and resp.status_code == 404):
            print(f"   ⚠️ {url}: HTTP {resp.status_code}")
    except Exception as exc:
        print(f"   ❌ {url}: {exc}")
    return None


def fetch_repo_file(repo: str, filename: str) -> str | None:
    """自动兼容 main / master 分支。"""
    for idx, branch in enumerate(("main", "master")):
        url = f"https://raw.githubusercontent.com/{repo}/{branch}/{filename}"
        text = fetch_url_text(url, quiet_404=(idx == 0))
        if text:
            return text
    return None


def extract_sources_from_text(text: str, default_name: str = "发现源") -> list[dict[str, Any]]:
    """从 txt/js/md/html 等公开配置文本里抓采集 API URL。"""
    found: OrderedDict[str, dict[str, Any]] = OrderedDict()
    for m in API_URL_RE.finditer(text or ""):
        raw_api = m.group(0).rstrip("/\\\"'，,。;；")
        api = normalize_api(raw_api)
        if not api:
            continue
        line_start = text.rfind("\n", 0, m.start()) + 1
        line_end = text.find("\n", m.end())
        if line_end == -1:
            line_end = min(len(text), m.end() + 120)
        line = text[line_start:line_end]
        name_match = re.search(r"[\"'“”]?name[\"'“”]?\s*[:=]\s*[\"'“”]([^\"'“”]{1,40})", line, re.I)
        name = name_match.group(1).strip() if name_match else default_name
        parsed = urlparse(api)
        if name == default_name:
            host = parsed.netloc.replace("www.", "")
            name = f"发现源-{host}"
        found[api] = {
            "name": name,
            "api": api,
            "detail": f"{parsed.scheme}://{parsed.netloc}",
        }
    return list(found.values())


def github_token() -> str | None:
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        return token
    try:
        return subprocess.check_output(["gh", "auth", "token"], text=True, timeout=5).strip()
    except Exception:
        return None


def github_api(path: str, params: dict[str, Any] | None = None) -> tuple[Any | None, int | None]:
    token = github_token()
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    url = f"https://api.github.com/{path.lstrip('/')}"
    try:
        resp = get_session().get(url, params=params, headers=headers, timeout=REQUEST_TIMEOUT)
        if resp.status_code == 200:
            return resp.json(), 200
        retry_after = resp.headers.get("Retry-After")
        remaining = resp.headers.get("X-RateLimit-Remaining")
        extra = ""
        if retry_after:
            extra += f" retry-after={retry_after}s"
        if remaining is not None:
            extra += f" remaining={remaining}"
        print(f"   ⚠️ GitHub {path}: HTTP {resp.status_code}{extra}")
        return None, resp.status_code
    except Exception as exc:
        print(f"   ❌ GitHub {path}: {exc}")
        return None, None


def github_search_files() -> list[tuple[str, str, str]]:
    """搜索公开 GitHub 代码，遇到 429/403 限流立即停止避免无谓空刷。"""
    global _github_code_search_blocked
    if not GITHUB_ENABLE_CODE_SEARCH or _github_code_search_blocked:
        print("   ℹ️ 已跳过 GitHub search/code")
        return []

    files: OrderedDict[tuple[str, str], str] = OrderedDict()
    rate_limit_hits = 0
    for query in GITHUB_CODE_QUERIES:
        data, status = github_api("search/code", {"q": query, "per_page": GITHUB_SEARCH_PER_PAGE})
        if status in {403, 429}:
            rate_limit_hits += 1
            if rate_limit_hits >= 1:
                _github_code_search_blocked = True
                print("   ℹ️ GitHub search/code 触发限流（常见于 Actions GITHUB_TOKEN），本轮提前停止搜索并依赖维护源库")
                break
        for item in (data or {}).get("items", []):
            repo = item.get("repository", {}).get("full_name")
            path = item.get("path")
            url = item.get("html_url", "")
            if repo and path:
                files[(repo, path)] = url
                if len(files) >= GITHUB_SEARCH_MAX_ITEMS:
                    return [(r, p, u) for (r, p), u in files.items()]
        time.sleep(2.5)
    return [(r, p, u) for (r, p), u in files.items()]


def fetch_github_file(repo: str, path: str) -> str | None:
    data, status = github_api(f"repos/{repo}/contents/{path}")
    if status in {403, 429} or not isinstance(data, dict):
        return None
    download_url = data.get("download_url")
    if download_url:
        return fetch_url_text(download_url)
    return None


def discover_upstream_repos(known_repos: set[str]) -> list[tuple[str, str, str]]:
    """通过 GitHub search/repositories 动态发现近期活跃的同类源库（返回 (repo, default_branch, filename)）。"""
    if not GITHUB_ENABLE_REPO_DISCOVERY:
        print("   ℹ️ 已跳过动态发现上游源库")
        return []

    cutoff = (datetime.now(timezone.utc) - timedelta(days=GITHUB_REPO_ACTIVE_DAYS)).strftime("%Y-%m-%d")
    found_repos: OrderedDict[str, str] = OrderedDict()
    for kw in GITHUB_REPO_DISCOVERY_QUERIES:
        data, status = github_api(
            "search/repositories",
            {"q": f"{kw} pushed:>{cutoff}", "sort": "updated", "per_page": 10},
        )
        if status in {403, 429}:
            print("   ℹ️ search/repositories 触发限流，本轮提前结束动态发现")
            break
        for it in (data or {}).get("items", []):
            repo = str(it.get("full_name") or "")
            if not repo or repo in known_repos or repo in found_repos:
                continue
            if it.get("archived") or repo.lower().startswith("kzb12580/"):
                continue
            found_repos[repo] = str(it.get("default_branch") or "main")
            if len(found_repos) >= GITHUB_MAX_DISCOVERED_REPOS:
                break
        if len(found_repos) >= GITHUB_MAX_DISCOVERED_REPOS:
            break
        time.sleep(0.6)

    discovered: list[tuple[str, str, str]] = []
    for repo, branch in found_repos.items():
        items, status = github_api(f"repos/{repo}/contents")
        if status in {403, 429}:
            break
        if not isinstance(items, list):
            continue
        names = {str(it.get("name")) for it in items if isinstance(it, dict) and it.get("type") == "file"}
        picked = 0
        for fn in DISCOVERY_CONFIG_FILENAMES:
            if fn in names:
                discovered.append((repo, branch, fn))
                picked += 1
                if picked >= 2:
                    break
        time.sleep(0.15)
    return discovered


def _ingest_text_into_pool(
    pool: OrderedDict[str, dict[str, Any]],
    text: str,
    default_name: str,
) -> int:
    parsed_count = 0
    try:
        data = json.loads(text.lstrip("\ufeff"))
        for item in iter_items(data):
            parsed_count += 1
            merge_source(pool, item)
    except Exception:
        for item in extract_sources_from_text(text, default_name=default_name):
            parsed_count += 1
            merge_source(pool, item)
    return parsed_count


def collect_sources() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    pool: OrderedDict[str, dict[str, Any]] = OrderedDict()
    upstream_report: list[dict[str, Any]] = []

    print("\n📥 步骤1: 加载本地稳定种子...")
    local = load_json_file(MANUAL_SOURCES)
    local_count = 0
    if local:
        for item in iter_items(local):
            local_count += int(merge_source(pool, item, from_manual=True))
    print(f"   ✅ manual_sources.json: +{local_count} 个源")
    upstream_report.append({
        "source": "manual_sources.json",
        "kind": "seed",
        "status": "ok" if local else "failed",
        "parsed": local_count,
        "added": local_count,
    })

    print(f"\n📥 步骤2: 合并固定上游源库（{len(SOURCE_REPOS)} 个）...")
    known_repos = {repo for repo, _ in SOURCE_REPOS}
    for repo, filename in SOURCE_REPOS:
        before = len(pool)
        text = fetch_repo_file(repo, filename)
        if text:
            parsed = _ingest_text_into_pool(pool, text, default_name=f"发现源-{repo}")
            added = len(pool) - before
            print(f"   ✅ {repo}/{filename}: 解析 {parsed} / +{added} 个新源")
            upstream_report.append({
                "source": f"{repo}/{filename}",
                "kind": "curated",
                "status": "ok",
                "parsed": parsed,
                "added": added,
            })
        else:
            print(f"   ⚠️ {repo}/{filename}: 未获取到内容")
            upstream_report.append({
                "source": f"{repo}/{filename}",
                "kind": "curated",
                "status": "failed",
                "parsed": 0,
                "added": 0,
            })
        time.sleep(0.2)

    print("\n🧭 步骤2.5: 动态发现同类活跃上游源库 (search/repositories)...")
    discovered = discover_upstream_repos(known_repos)
    print(f"   🔍 新发现候选配置: {len(discovered)} 个")
    for repo, branch, filename in discovered:
        before = len(pool)
        url = f"https://raw.githubusercontent.com/{repo}/{branch}/{filename}"
        text = fetch_url_text(url, quiet_404=True)
        if text:
            parsed = _ingest_text_into_pool(pool, text, default_name=f"发现源-{repo}")
            added = len(pool) - before
            print(f"   ✅ [自动发现] {repo}/{filename}: 解析 {parsed} / +{added} 个新源")
            upstream_report.append({
                "source": f"{repo}/{filename}",
                "kind": "discovered",
                "status": "ok",
                "parsed": parsed,
                "added": added,
            })
        else:
            upstream_report.append({
                "source": f"{repo}/{filename}",
                "kind": "discovered",
                "status": "failed",
                "parsed": 0,
                "added": 0,
            })
        time.sleep(0.15)

    print("\n🔎 步骤3: 搜索 GitHub 公开配置 (search/code，遇限流自动熔断)...")
    files = github_search_files()
    print(f"   🔍 命中文件: {len(files)} 个")
    github_new = 0
    for repo, path, _ in files:
        before = len(pool)
        text = fetch_github_file(repo, path)
        if text:
            _ingest_text_into_pool(pool, text, default_name=f"发现源-{repo}")
        added = len(pool) - before
        github_new += added
        if added:
            print(f"   ✅ {repo}/{path}: +{added}")
        time.sleep(0.2)
    print(f"   📦 GitHub 公开配置新增: {github_new} 个源")

    return list(pool.values()), upstream_report


def request_api(api_url: str, params: dict[str, str], timeout: int = REQUEST_TIMEOUT) -> requests.Response:
    sep = "&" if "?" in api_url else "?"
    query = "&".join(f"{k}={quote(str(v), safe='')}" for k, v in params.items())
    return get_session().get(f"{api_url}{sep}{query}", timeout=timeout)


def is_obvious_junk(item: dict[str, Any]) -> bool:
    text = f"{item.get('name', '')} {item.get('api', '')} {item.get('detail', '')}".lower()
    junk = (
        "example.com", "your-api.com", "old-proxy.com", "adult.example.com",
        "测试", "示例", "cors-api", "corsapi", "localhost", "127.0.0.1",
    )
    if any(x in text for x in junk):
        return True
    host = urlparse(item.get("api", "")).hostname or ""
    if re.match(r"^(10\.|192\.168\.|172\.(1[6-9]|2\d|3[01])\.)", host):
        return True
    return False


def is_search_disabled_text(text: str) -> bool:
    lower = (text or "").lstrip("\ufeff").strip()[:500].lower()
    return any(m in lower for m in SEARCH_DISABLED_MARKERS)


def classify_payload(text: str, require_json: bool = False) -> tuple[str, str]:
    cleaned = (text or "").lstrip("\ufeff").strip()
    if not cleaned:
        return "failed", "empty"
    if is_search_disabled_text(cleaned):
        return "failed", "search-disabled"
    if len(cleaned) < 20:
        return "failed", "too-short"

    lower = cleaned[:2000].lower()
    if any(x in lower for x in ("404 not found", "502 bad gateway", "access denied")):
        return "failed", "error-page"

    # 先尝试 JSON 结构化解析
    try:
        data = json.loads(cleaned)
        if isinstance(data, dict):
            msg = str(data.get("msg") or "")
            if is_search_disabled_text(msg):
                return "failed", "search-disabled"
            if any(isinstance(data.get(k), list) and data[k] for k in ("list", "data", "class", "videos")):
                return "available", "structured-json"
            if any(k in data for k in ("list", "data", "class", "total", "page", "code", "msg")):
                return "maybe", "json-api-shape"
        elif isinstance(data, list) and data:
            return "available", "json-list"
        return "failed", "json-unrecognized"
    except Exception:
        pass

    # XML / MacCMS 老接口（VPSMoonTV/MoonTV 等仅解析 JSON，严格模式下剔除）
    if lower.startswith("<?xml") or any(tag in lower for tag in ("<rss", "<list ", "<list>", "<video>", "vod_name", "vod_id")):
        return ("failed", "xml-not-supported") if require_json else ("available", "xml-api")

    # 排除 HTML 伪装页、停放页、CF 盾页（避免正文含 maccms/api.php 被误判为 api-text）
    if any(marker in lower for marker in HTML_MARKERS):
        return "failed", "html-page"

    if require_json:
        return "failed", "non-json"
    if any(tag in lower for tag in ("provide/vod", "api.php", "maccms", "采集")):
        return "maybe", "api-text"
    if len(cleaned) >= 300:
        return "maybe", "non-empty"
    return "failed", "unrecognized"


def _is_valid_search_json(text: str) -> tuple[bool, bool, str]:
    """校验 wd= 搜索响应。返回 (是否有效JSON搜索接口, 是否有非空结果列表, 失败原因)。"""
    cleaned = (text or "").lstrip("\ufeff").strip()
    if not cleaned:
        return False, False, "empty"
    if is_search_disabled_text(cleaned):
        return False, False, "search-disabled"
    lower = cleaned[:500].lower()
    if lower.startswith("<?xml") or any(tag in lower for tag in ("<rss", "<list ", "<list>", "<video>")):
        return False, False, "xml-not-supported"
    if any(marker in lower for marker in HTML_MARKERS):
        return False, False, "html-page"
    try:
        data = json.loads(cleaned)
    except Exception:
        return False, False, "non-json"
    if isinstance(data, dict):
        msg = str(data.get("msg") or "")
        if is_search_disabled_text(msg):
            return False, False, "search-disabled"
        list_val = data.get("list")
        if list_val is None and isinstance(data.get("data"), list):
            list_val = data.get("data")
        if isinstance(list_val, list):
            return True, len(list_val) > 0, "ok" if list_val else "empty-list"
        return False, False, "json-no-list"
    if isinstance(data, list):
        return True, len(data) > 0, "ok" if data else "empty-list"
    return False, False, "json-unrecognized"


def _ignores_search_keyword(api: str, matched_text: str) -> bool:
    """用不存在的随机词校验接口是否真正生效 wd= 搜索过滤（防止直接吐出全库列表）。"""
    try:
        resp_bad = request_api(api, {"ac": "videolist", "wd": SEARCH_NONSENSE_KW})
        if resp_bad.status_code != 200:
            return False
        ok_bad, has_bad_items, _ = _is_valid_search_json(resp_bad.text)
        if not ok_bad or not has_bad_items:
            return False
        data_bad = json.loads((resp_bad.text or "").lstrip("\ufeff").strip())
        bad_list = (
            data_bad.get("list") or data_bad.get("data")
            if isinstance(data_bad, dict)
            else data_bad
        )
        if not isinstance(bad_list, list) or len(bad_list) < 2:
            return False
        bad_total = 0
        if isinstance(data_bad, dict):
            try:
                bad_total = int(data_bad.get("total") or 0)
            except (TypeError, ValueError):
                bad_total = 0
        bad_names = [
            str(x.get("vod_name") or "").strip()
            for x in bad_list[:20]
            if isinstance(x, dict)
        ]
        if bad_names and all(SEARCH_NONSENSE_KW not in n.lower() for n in bad_names):
            if len(bad_list) >= 5 or bad_total >= 50:
                return True
            try:
                data_ok = json.loads((matched_text or "").lstrip("\ufeff").strip())
                ok_list = (
                    data_ok.get("list") or data_ok.get("data")
                    if isinstance(data_ok, dict)
                    else data_ok
                )
                ok_names = {
                    str(x.get("vod_name") or "").strip()
                    for x in (ok_list or [])[:20]
                    if isinstance(x, dict)
                }
                if ok_names and set(bad_names[:5]).issubset(ok_names):
                    return True
            except Exception:
                pass
    except Exception:
        return False
    return False


def test_api(item: dict[str, Any]) -> tuple[dict[str, Any], str, str, int, bool]:
    """测活并返回 (item, status, reason, latency_ms, m3u8_hit_from_probe)。"""
    if is_obvious_junk(item):
        return item, "failed", "obvious-junk", 0, False

    api = item["api"]
    errors = []
    saw_http_200 = False
    saw_cloudflare = False
    latency_ms = 0
    m3u8_hit = False

    if REQUIRE_JSON_SEARCH:
        # 第一步直接测真实 wd= 搜索（同时验证 JSON 格式、未禁用搜索、并复用响应测 m3u8）
        search_kw = SEARCH_TEST_ADULT_KW if item.get("is_adult") else SEARCH_TEST_NORMAL_KW
        started = time.monotonic()
        try:
            resp = request_api(api, {"ac": "videolist", "wd": search_kw})
            elapsed = int((time.monotonic() - started) * 1000)
            saw_http_200 = resp.status_code == 200
            if resp.status_code in {403, 429, 500, 520, 521, 522, 523, 524, 525}:
                saw_cloudflare = True
            if resp.status_code == 200:
                valid_json_search, has_items, reason = _is_valid_search_json(resp.text)
                if not valid_json_search:
                    errors.append(reason)
                    # 搜索明确禁用 / XML / HTML / 非 JSON：直接淘汰（无需再测 pg=1）
                    return item, "failed", reason, elapsed, False
                latency_ms = elapsed
                if has_items:
                    if _ignores_search_keyword(api, resp.text):
                        return item, "failed", "search-ignored", latency_ms, False
                    m3u8_hit = _payload_has_m3u8(resp.text)
                    return item, "available", "json-search", latency_ms, m3u8_hit
                # 搜索返回了合法 JSON 但 list 为空：补测 pg=1 确认不是空壳站
                try:
                    resp2 = request_api(api, {"ac": "videolist", "pg": "1"})
                    if resp2.status_code == 200:
                        status2, reason2 = classify_payload(resp2.text, require_json=True)
                        if status2 == "available":
                            m3u8_hit = _payload_has_m3u8(resp2.text)
                            return item, "available", "json-search+pg1", latency_ms, m3u8_hit
                        errors.append(reason2)
                    else:
                        errors.append(f"pg1-HTTP {resp2.status_code}")
                except Exception as exc2:
                    errors.append(f"pg1-{type(exc2).__name__}")
            else:
                errors.append(f"HTTP {resp.status_code}/{len(resp.text)}")
        except Exception as exc:
            errors.append(type(exc).__name__)

        joined = ";".join(errors[-3:])
        if STRICTNESS == "loose" and saw_http_200 and "search-disabled" not in joined and "xml-not-supported" not in joined:
            return item, "maybe", joined or "loose-keep", latency_ms, False
        if STRICTNESS == "balanced" and (saw_cloudflare or any(e in joined for e in ("ReadTimeout", "ConnectTimeout", "SSLError"))):
            return item, "maybe", joined or "balanced-keep", latency_ms, False
        return item, "failed", joined, latency_ms, False

    # 非严格模式（REQUIRE_JSON_SEARCH=false）：保留旧行为兼容 XML 接口
    if STRICTNESS == "conservative":
        attempts = [{"ac": "list"}, {"ac": "videolist", "pg": "1"}]
    else:
        attempts = [
            {"ac": "list"},
            {"ac": "videolist", "pg": "1"},
            {"ac": "videolist", "wd": TEST_KEYWORDS[0]},
        ]
    for idx, params in enumerate(attempts):
        started = time.monotonic()
        try:
            resp = request_api(api, params)
            elapsed = int((time.monotonic() - started) * 1000)
            saw_http_200 = saw_http_200 or resp.status_code == 200
            if resp.status_code in {403, 429, 500, 520, 521, 522, 523, 524, 525}:
                saw_cloudflare = True
            if resp.status_code == 200:
                status, reason = classify_payload(resp.text, require_json=False)
                if status == "available":
                    latency_ms = elapsed
                    m3u8_hit = _payload_has_m3u8(resp.text)
                    return item, "available", reason, latency_ms, m3u8_hit
                errors.append(reason)
                if reason in {"html-page", "search-disabled"}:
                    break
                continue
            errors.append(f"HTTP {resp.status_code}/{len(resp.text)}")
            if STRICTNESS == "conservative" and idx == 0 and resp.status_code in {403, 404, 410, 429, 502, 521, 522, 523, 526}:
                break
        except Exception as exc:
            err_name = type(exc).__name__
            errors.append(err_name)
            if STRICTNESS == "conservative" and idx == 0 and err_name in {
                "ConnectionError", "ConnectTimeout", "ReadTimeout", "SSLError", "InvalidURL", "MissingSchema"
            }:
                break

    joined = ";".join(errors[-3:])
    if STRICTNESS == "loose" and not is_obvious_junk(item):
        if saw_http_200 or not any(e in joined for e in ("InvalidURL", "MissingSchema")):
            return item, "maybe", joined or "loose-keep", latency_ms, False
    if STRICTNESS == "balanced":
        if saw_http_200 or saw_cloudflare or any(e in joined for e in ("ReadTimeout", "ConnectTimeout", "SSLError")):
            return item, "maybe", joined or "balanced-keep", latency_ms, False
    return item, "failed", joined, latency_ms, False


def _payload_has_m3u8(text: str) -> bool:
    """检查 JSON 或 XML 响应中是否包含有效的 m3u8 播放地址（扫描全部播放器线路）。"""
    cleaned = (text or "").lstrip("\ufeff").strip()
    if not cleaned:
        return False
    if ".m3u8" not in cleaned.lower():
        return False

    try:
        data = json.loads(cleaned)
    except Exception:
        # XML/FeiFei 等非 JSON 接口若本身含 .m3u8 且非 HTML 页即视为支持
        lower = cleaned[:500].lower()
        return not any(marker in lower for marker in HTML_MARKERS)

    if not isinstance(data, dict):
        return False
    vods = data.get("list") or data.get("data") or []
    if not isinstance(vods, list):
        return False
    for vod in vods[:10]:
        if not isinstance(vod, dict):
            continue
        play_url = str(vod.get("vod_play_url") or "")
        if not play_url or ".m3u8" not in play_url.lower():
            continue
        for source_part in play_url.split("$$$"):
            for ep in source_part.split("#")[:15]:
                play_item = ep.rsplit("$", 1)[-1].strip().lower()
                if ".m3u8" in play_item and play_item.startswith(("http://", "https://")):
                    return True
    return False


def test_m3u8(item: dict[str, Any], fallback_keywords: list[str]) -> bool:
    """优先用 videolist&pg=1 单请求测 m3u8；仅无结果时回退少量关键词。"""
    api = item.get("api", "")
    attempts = [{"ac": "videolist", "pg": "1"}] + [
        {"ac": "videolist", "wd": kw} for kw in fallback_keywords
    ]
    for params in attempts:
        try:
            resp = request_api(api, params, timeout=M3U8_TIMEOUT)
            if resp.status_code != 200:
                continue
            if _payload_has_m3u8(resp.text):
                return True
        except Exception:
            continue
    return False


def base58_encode_utf8(text: str) -> str:
    alphabet = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
    data = text.encode("utf-8")
    if not data:
        return ""

    zeroes = 0
    while zeroes < len(data) and data[zeroes] == 0:
        zeroes += 1

    digits = [0]
    for byte in data[zeroes:]:
        carry = byte
        for i in range(len(digits)):
            carry += digits[i] << 8
            digits[i] = carry % 58
            carry //= 58
        while carry:
            digits.append(carry % 58)
            carry //= 58

    return alphabet[0] * zeroes + "".join(alphabet[d] for d in reversed(digits))


def main() -> None:
    started_all = time.monotonic()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    print("=" * 50)
    print(f"🎬 视频源爬虫 - {now}")
    print("=" * 50)

    all_sources, upstream_report = collect_sources()
    total_adult = sum(1 for s in all_sources if s.get("is_adult"))
    print(f"\n📊 去重后: {len(all_sources)} 个源，其中成人源 {total_adult} 个")

    print(f"\n🧪 步骤4: 测试可用性 (strictness={STRICTNESS})...")
    available: list[dict[str, Any]] = []
    maybe: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futures = {ex.submit(test_api, s): s for s in all_sources}
        for f in as_completed(futures):
            item, status, reason, latency_ms, m3u8_hit = f.result()
            item = dict(item)
            item["status"] = status
            item["reason"] = reason
            if m3u8_hit:
                item["m3u8_tested"] = True
            if latency_ms:
                item["latency_ms"] = latency_ms
            if status == "available":
                available.append(item)
                print(f"   ✅ {item['name']} ({latency_ms}ms)")
            elif status == "maybe":
                maybe.append(item)
                print(f"   🟡 {item['name']} ({reason})")
            else:
                failed.append(item)
                print(f"   ❌ {item['name']} ({reason})")

    included = available + maybe if STRICTNESS in {"balanced", "loose"} else available

    # ========== 步骤5: 测试 m3u8 可用性（复用步骤4已命中的结果，避免重复请求） ==========
    print("\n🧪 步骤5: 测试 m3u8 可用性（优先复用搜索响应，未命中再补测）...")
    normal_included = [x for x in included if not x.get("is_adult")]
    adult_included = [x for x in included if x.get("is_adult")]

    def run_m3u8_batch(items: list[dict[str, Any]], keywords: list[str], label: str) -> int:
        passed = 0
        pending = []
        for s in items:
            if s.get("m3u8_tested"):
                passed += 1
            else:
                pending.append(s)
        if pending:
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futures = {ex.submit(test_m3u8, s, keywords): s for s in pending}
                for f in as_completed(futures):
                    s = futures[f]
                    try:
                        ok = bool(f.result())
                    except Exception:
                        ok = False
                    s["m3u8_tested"] = ok
                    if ok:
                        passed += 1
                        print(f"   ✅ m3u8 [{label}] {s['name']}")
        print(f"   {label} m3u8 通过: {passed}/{len(items)}（其中 {len(items) - len(pending)} 个直接复用步骤4响应）")
        return passed

    normal_m3u8_count = run_m3u8_batch(normal_included, M3U8_NORMAL_FALLBACK_KEYWORDS, "普通源")
    adult_m3u8_count = run_m3u8_batch(adult_included, M3U8_ADULT_FALLBACK_KEYWORDS, "成人源")

    # 稳定排序：普通源在前，成人源在后；实测可用优先、m3u8 通过优先、HTTPS 优先、响应越快越靠前。
    included.sort(
        key=lambda x: (
            bool(x.get("is_adult")),
            0 if x.get("status") == "available" else 1,
            0 if x.get("m3u8_tested") else 1,
            0 if str(x.get("api", "")).startswith("https://") else 1,
            int(x.get("latency_ms", 99999)),
            x.get("name", ""),
        )
    )

    used_keys: set[str] = set()
    api_site: OrderedDict[str, dict[str, Any]] = OrderedDict()
    for item in included:
        key = source_key(item["api"], item.get("name", "api"), used_keys)
        entry: dict[str, Any] = {
            "name": item.get("name", "Unknown"),
            "api": item["api"],
            "detail": item.get("detail", ""),
            "is_adult": bool(item.get("is_adult")),
            "status": item.get("status", "available"),
        }
        if item.get("latency_ms"):
            entry["latency_ms"] = int(item["latency_ms"])
        if item.get("m3u8_tested"):
            entry["m3u8_tested"] = True
        if item.get("status") == "maybe":
            entry["reason"] = item.get("reason", "maybe")
        api_site[key] = entry

    normal_api_site = OrderedDict((k, v) for k, v in api_site.items() if not v.get("is_adult"))
    adult_api_site = OrderedDict((k, v) for k, v in api_site.items() if v.get("is_adult"))
    m3u8_api_site = OrderedDict((k, v) for k, v in api_site.items() if v.get("m3u8_tested"))
    m3u8_normal_api_site = OrderedDict((k, v) for k, v in normal_api_site.items() if v.get("m3u8_tested"))
    m3u8_adult_api_site = OrderedDict((k, v) for k, v in adult_api_site.items() if v.get("m3u8_tested"))

    def build_result(api_site_dict, count_adult, count_normal):
        return OrderedDict([
            ("cache_time", CACHE_TIME),
            ("strictness", STRICTNESS),
            ("api_site", api_site_dict),
            ("update_date", now),
            ("total_sources", len(api_site_dict)),
            ("total_available", len(available)),
            ("total_maybe", len(maybe)),
            ("total_included", len(api_site_dict)),
            ("total_adult", count_adult),
            ("total_normal", count_normal),
        ])

    def build_compact(api_site_dict):
        compact = OrderedDict()
        for key, item in api_site_dict.items():
            compact[key] = {
                "name": item["name"],
                "api": item["api"],
                "detail": item.get("detail", ""),
            }
            if item.get("is_adult") is True:
                compact[key]["is_adult"] = True
        return compact

    def write_json(path, data):
        (ROOT / path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    def write_compact(path, compact_dict):
        text = json.dumps(
            OrderedDict([
                ("cache_time", CACHE_TIME),
                ("api_site", compact_dict),
                ("update_date", now),
                ("total_sources", len(compact_dict)),
            ]),
            ensure_ascii=False,
            separators=(",", ":"),
        )
        (ROOT / path).write_text(text + "\n", encoding="utf-8")

    def write_base58(path, compact_dict):
        text = json.dumps(compact_dict, ensure_ascii=False, separators=(",", ":"))
        (ROOT / path).write_text(base58_encode_utf8(text) + "\n", encoding="utf-8")

    def write_bundle(prefix: str, site_dict, count_adult: int, count_normal: int, extra: dict[str, Any] | None = None):
        result = build_result(site_dict, count_adult, count_normal)
        if extra:
            result.update(extra)
        compact = build_compact(site_dict)
        write_json(f"{prefix}.json", result)
        write_compact(f"{prefix}.compact.json", compact)
        write_base58(f"{prefix}.base58.txt", compact)

    # ========== 输出全部订阅包 ==========
    write_bundle(
        "sources",
        api_site,
        len(adult_api_site),
        len(normal_api_site),
        extra={
            "m3u8_total": len(m3u8_api_site),
            "m3u8_normal": normal_m3u8_count,
            "m3u8_adult": adult_m3u8_count,
        },
    )
    write_bundle("sources.normal", normal_api_site, 0, len(normal_api_site))
    write_bundle("sources.adult", adult_api_site, len(adult_api_site), 0)
    write_bundle("sources.m3u8", m3u8_api_site, adult_m3u8_count, normal_m3u8_count)
    write_bundle("sources.m3u8.normal", m3u8_normal_api_site, 0, len(m3u8_normal_api_site))
    write_bundle("sources.m3u8.adult", m3u8_adult_api_site, len(m3u8_adult_api_site), 0)

    (ROOT / "maybe_sources.json").write_text(json.dumps(maybe, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (ROOT / "failed_sources.json").write_text(json.dumps(failed, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    elapsed_all = time.monotonic() - started_all
    rate = len(included) / max(len(all_sources), 1) * 100
    curated_ok = sum(1 for r in upstream_report if r["kind"] == "curated" and r["status"] == "ok")
    curated_total = sum(1 for r in upstream_report if r["kind"] == "curated")
    discovered_ok = sum(1 for r in upstream_report if r["kind"] == "discovered" and r["status"] == "ok")
    report_lines = [
        "",
        "## 上游源库状态",
        "",
        f"- 固定上游库: {curated_ok}/{curated_total} 正常",
        f"- 本轮动态发现活跃库: {discovered_ok} 个",
        "",
        "| 来源 | 类型 | 状态 | 解析条数 | 去重后新增 |",
        "|------|------|------|----------|------------|",
    ]
    for r in upstream_report:
        badge = "✅" if r["status"] == "ok" else "⚠️"
        report_lines.append(
            f"| `{r['source']}` | {r['kind']} | {badge} {r['status']} | {r['parsed']} | +{r['added']} |"
        )
    stats = (
        "# 视频源统计\n\n"
        f"- 更新时间: {now}\n"
        f"- 耗时: {elapsed_all:.1f}s\n"
        f"- 测活模式: {STRICTNESS} (REQUIRE_JSON_SEARCH={REQUIRE_JSON_SEARCH})\n"
        f"- 候选源数: {len(all_sources)}\n"
        f"- 实测可用: {len(available)}\n"
        f"- 疑似可用/慢源: {len(maybe)}\n"
        f"- 输出源数: {len(included)}（合并在一个文件 `sources.json`，含成人源）\n"
        f"- 普通输出源: {len(normal_api_site)}（`sources.normal.json`）\n"
        f"- 成人输出源: {len(adult_api_site)}（`sources.adult.json`）\n"
        f"- m3u8整合源: {len(m3u8_api_site)}（普通 {len(m3u8_normal_api_site)} + 成人 {len(m3u8_adult_api_site)}）\n"
        f"- 纯净 m3u8 普通源: {len(m3u8_normal_api_site)}（`sources.m3u8.normal.json`）\n"
        f"- 明确失效/垃圾: {len(failed)}\n"
        f"- 输出率: {rate:.1f}%\n"
        + "\n".join(report_lines)
        + "\n"
    )
    (ROOT / "STATS.md").write_text(stats, encoding="utf-8")

    print("\n" + "=" * 50)
    print(f"✅ 完成! 用时 {elapsed_all:.1f}s")
    print(f"📊 候选: {len(all_sources)}")
    print(f"✅ 实测可用: {len(available)}")
    print(f"🟡 疑似可用: {len(maybe)}")
    print(f"📦 输出: {len(included)} (普通 {len(normal_api_site)} / 成人 {len(adult_api_site)})")
    print(f"🎞️ m3u8: {len(m3u8_api_site)} (普通 {len(m3u8_normal_api_site)} / 成人 {len(m3u8_adult_api_site)})")
    print("=" * 50)


if __name__ == "__main__":
    main()
