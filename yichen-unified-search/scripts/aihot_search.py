#!/usr/bin/env python3
"""Read AI HOT's public API and emit unified-search candidate envelopes."""

from __future__ import annotations

import argparse
import hashlib
import ipaddress
import json
import re
import sys
from pathlib import Path

# `python3 -I` drops the script directory from sys.path; the sibling modules
# are part of this Skill, so load them from here rather than from the working directory.
_SCRIPT_DIR = str(Path(__file__).resolve().parent)
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

from public_urls import is_public_http_url
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

try:
    import idna as _idna_uts46
except ImportError:  # Fail closed for non-ASCII hosts when the helper is absent.
    _idna_uts46 = None


BASE_URL = "https://aihot.news"
USER_AGENT = "yichen-unified-search/1.0 (+https://github.com/mcncarl/yichen-skills)"
CATEGORIES = ("ai-models", "ai-products", "industry", "paper", "tip", "opinion")
CATEGORY_BY_DAILY_LABEL = {
    "模型发布/更新": "ai-models",
    "产品发布/更新": "ai-products",
    "行业动态": "industry",
    "论文研究": "paper",
    "技巧与观点": "tip",
    "教程": "tip",
    "观点": "opinion",
}
AI_SUMMARY_LIMITATION = (
    "AI HOT summaries may be AI-generated discovery text; verify the original URL "
    "before citing facts."
)
UNKNOWN_CATEGORY = "unknown"
UNKNOWN_CATEGORY_LIMITATION = (
    "AI HOT returned a category outside the known set; it is recorded as unknown."
)
MAX_RESPONSE_BYTES = 4_000_000
PAGE_SIZE = 100  # AI HOT caps `limit` at 100 per page
MAX_PAGES = 20


class RejectRedirects(HTTPRedirectHandler):
    """Keep the fixed AI HOT origin from redirecting requests elsewhere."""

    def redirect_request(self, request, file_pointer, code, message, headers, new_url):
        return None


AIHOT_OPENER = build_opener(RejectRedirects())


def _normalize_host_uts46(raw_host: str) -> str:
    """Normalize a URL host without legacy IDNA2003 target changes."""

    host_input = raw_host.rstrip(".")
    if not host_input or "%" in host_input:
        raise ValueError("URL host is malformed")
    try:
        literal = ipaddress.ip_address(host_input)
    except ValueError:
        literal = None
    if literal is not None:
        return str(literal).lower()
    if _idna_uts46 is None:
        if any(ord(character) > 0x7F for character in host_input):
            raise ValueError("URL host is malformed")
        try:
            return host_input.encode("ascii").decode("ascii").lower()
        except UnicodeError:
            raise ValueError("URL host is malformed") from None
    try:
        return _idna_uts46.encode(
            host_input,
            uts46=True,
            transitional=False,
            std3_rules=True,
        ).decode("ascii").lower()
    except (UnicodeError, ValueError):
        raise ValueError("URL host is malformed") from None


def validate_public_http_url(value: object) -> str:
    """Return a literal public HTTP(S) URL without performing DNS resolution."""

    if not isinstance(value, str) or not value.strip():
        raise ValueError("a public HTTP(S) URL is required")
    cleaned = value.strip()
    if not is_public_http_url(cleaned):
        raise ValueError("URL does not identify a public HTTP(S) address")
    if any(ord(character) <= 0x20 or ord(character) == 0x7F for character in cleaned):
        raise ValueError("URL contains unsafe whitespace or control characters")
    try:
        parsed = urlsplit(cleaned)
        hostname = parsed.hostname
        port = parsed.port
    except ValueError:
        raise ValueError("URL is malformed") from None
    if parsed.scheme.lower() not in {"http", "https"} or not hostname:
        raise ValueError("URL is not HTTP(S)")
    if parsed.username is not None or parsed.password is not None:
        raise ValueError("URL contains user information")
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("URL port is invalid")

    host = _normalize_host_uts46(hostname)
    if not host or len(host) > 253:
        raise ValueError("URL host is malformed")
    if host == "localhost" or host.endswith(".localhost") or host.endswith(".local"):
        raise ValueError("URL does not identify a public host")
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        address = None
    if address is not None and not address.is_global:
        raise ValueError("URL does not identify a public host")
    if address is None:
        if "." not in host:
            raise ValueError("URL host must be a fully qualified public name")
        labels = host.split(".")
        if all(re.fullmatch(r"(?:0x[0-9a-f]+|[0-9]+)", label) for label in labels):
            raise ValueError("URL contains an ambiguous numeric host")
        if any(
            re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", label)
            is None
            for label in labels
        ):
            raise ValueError("URL host is malformed")
    return cleaned


def optional_text(value: object, *, field: str) -> str | None:
    """Normalize one optional upstream string, rejecting type confusion."""

    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field} must be a string")
    cleaned = value.strip()
    return cleaned or None


def required_text(value: object, *, field: str) -> str:
    cleaned = optional_text(value, field=field)
    if cleaned is None:
        raise ValueError(f"{field} is required")
    return cleaned


def optional_timestamp(value: object, *, field: str) -> str | None:
    """Normalize an optional timezone-aware ISO-8601 timestamp."""

    cleaned = optional_text(value, field=field)
    if cleaned is None:
        return None
    try:
        parsed = datetime.fromisoformat(cleaned.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"{field} must be an ISO-8601 timestamp") from None
    if parsed.tzinfo is None:
        raise ValueError(f"{field} must include a timezone")
    return iso_z(parsed)


def optional_source_id(value: object) -> str | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError("id must be a string or integer")
    cleaned = str(value).strip()
    return cleaned or None


def normalize_raw_candidate(
    raw: object, *, category: str | None = None
) -> dict[str, object]:
    """Validate one AI HOT row before it can enter a public candidate envelope."""

    if not isinstance(raw, dict):
        raise ValueError("candidate must be an object")
    aihot_url = None
    if "links" in raw:
        links = raw["links"]
        if not isinstance(links, dict):
            raise ValueError("links must be an object")
        url = validate_public_http_url(links.get("original"))
        if links.get("aihot") is not None:
            aihot_url = validate_public_http_url(links["aihot"])
    else:
        # Retain normalization of previously saved, pre-v1 responses.
        url = validate_public_http_url(raw.get("url") or raw.get("sourceUrl"))
    source = raw.get("source", raw.get("sourceName"))
    if isinstance(source, dict):
        source = required_text(source.get("name"), field="source.name")
    attribution = raw.get("attribution")
    if attribution is not None:
        if not isinstance(attribution, dict):
            raise ValueError("attribution must be an object")
        attribution = {
            "name": required_text(attribution.get("name"), field="attribution.name"),
            "url": validate_public_http_url(attribution.get("url")),
        }
    title = required_text(raw.get("title"), field="title")
    raw_category = raw.get("category", category)
    category_raw = None
    if raw_category is None:
        resolved_category = None
    elif isinstance(raw_category, str) and raw_category.strip() in CATEGORIES:
        resolved_category = raw_category.strip()
    elif isinstance(raw_category, str) and not raw_category.strip():
        resolved_category = None
    else:
        # An unrecognized category is metadata drift, not an unsafe row: keep the
        # candidate and expose the upstream label for review.
        resolved_category = UNKNOWN_CATEGORY
        if isinstance(raw_category, str):
            category_raw = raw_category.strip()[:100]
    return {
        "id": optional_source_id(raw.get("id")),
        "title": title,
        "title_en": optional_text(raw.get("title_en"), field="title_en"),
        "original_title": optional_text(raw.get("originalTitle"), field="originalTitle"),
        "url": url,
        "aihot_url": aihot_url,
        "attribution": attribution,
        "summary": optional_text(raw.get("summary"), field="summary"),
        "source": optional_text(source, field="source"),
        "published_at": optional_timestamp(raw.get("publishedAt"), field="publishedAt"),
        "discovered_at": optional_timestamp(raw.get("discoveredAt"), field="discoveredAt"),
        "category": resolved_category,
        "category_raw": category_raw,
    }


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def iso_z(value: datetime) -> str:
    return value.astimezone(timezone.utc).isoformat(timespec="seconds").replace(
        "+00:00", "Z"
    )


def stable_id(source_id: str | None, url: str) -> str:
    if source_id:
        return f"aihot:{source_id}"
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:20]
    return f"aihot:{digest}"


def content_type(category: str | None) -> str:
    return "ai_paper" if category == "paper" else "ai_news"


def candidate(
    *,
    raw: dict,
    query: str,
    rank: int,
    retrieved_at: str,
    category: str | None = None,
    daily_date: str | None = None,
) -> dict:
    url = raw["url"]
    resolved_category = raw.get("category") or category
    limitations = [AI_SUMMARY_LIMITATION]
    if resolved_category == UNKNOWN_CATEGORY:
        limitations.append(UNKNOWN_CATEGORY_LIMITATION)
    return {
        "candidate_id": stable_id(raw.get("id"), url),
        "query": query,
        "platform": "web",
        "backend": "aihot",
        "rank": rank,
        "title": raw["title"],
        "url": url,
        "canonical_url": url,
        "snippet": raw.get("summary"),
        "author": None,
        "published_at": raw.get("published_at"),
        "content_type": content_type(resolved_category),
        "language": None,
        "metrics": {
            "likes": None,
            "comments": None,
            "collects": None,
            "shares": None,
            "views": None,
        },
        "access": {"visibility": "public", "login_state_used": False},
        "verification": {
            "status": "candidate",
            "opened_original": False,
            "checked_at": None,
        },
        "provenance": {
            "source_id": raw.get("id"),
            "retrieved_at": retrieved_at,
            "route_reason": "ai_realtime_discovery",
        },
        "platform_fields": {
            "aihot": {
                "source_name": raw.get("source"),
                "category": resolved_category,
                "category_raw": raw.get("category_raw"),
                "title_en": raw.get("title_en"),
                "original_title": raw.get("original_title"),
                "aihot_url": raw.get("aihot_url"),
                "attribution": raw.get("attribution"),
                "discovered_at": raw.get("discovered_at"),
                "daily_date": daily_date,
            }
        },
        "limitations": limitations,
    }


def pagination(payload: dict) -> tuple[bool, str | None]:
    """Read v1 metadata, or the legacy shape for saved offline responses."""
    if "page" in payload or "schemaVersion" in payload:
        page = payload.get("page")
        if not isinstance(page, dict):
            raise ValueError("AI HOT items response is missing page metadata")
        has_more, cursor = page.get("hasMore"), page.get("nextCursor")
    else:
        has_more, cursor = payload.get("hasNext", False), payload.get("nextCursor")
    if not isinstance(has_more, bool):
        raise ValueError("AI HOT items response has invalid pagination state")
    if cursor is not None and (not isinstance(cursor, str) or not cursor):
        raise ValueError("AI HOT items response has an invalid nextCursor value")
    if has_more and not cursor:
        raise ValueError("AI HOT items response has more results but no nextCursor")
    return has_more, cursor


def normalize_items(
    payload: dict,
    *,
    query: str,
    limit: int,
    days: int,
    feed: str,
    retrieved_at: str,
    since: datetime | None = None,
) -> dict:
    """Normalize items; ``since`` re-checks the requested window locally."""
    raw_items = payload.get("items")
    if not isinstance(raw_items, list):
        raise ValueError("AI HOT items response is missing an items list")
    has_next, _ = pagination(payload)

    candidates: list[dict] = []
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    rejected_count = 0
    duplicate_count = 0
    accepted_count = 0
    outside_window_count = 0
    time_unverified_count = 0
    unknown_category_count = 0
    for raw in raw_items:
        try:
            normalized = normalize_raw_candidate(raw)
        except ValueError:
            rejected_count += 1
            continue
        if since is not None:
            published_at = normalized.get("published_at")
            # Match v1 by=published: unknown publication dates use receipt time
            # for windowing only, never as the candidate's publication date.
            window_at = published_at or normalized.get("discovered_at")
            if window_at and datetime.fromisoformat(window_at.replace("Z", "+00:00")) < since:
                outside_window_count += 1
                continue
            if published_at is None:
                time_unverified_count += 1
        candidate_id = stable_id(normalized.get("id"), normalized["url"])
        if candidate_id in seen_ids or normalized["url"] in seen_urls:
            duplicate_count += 1
            continue
        seen_ids.add(candidate_id)
        seen_urls.add(normalized["url"])
        accepted_count += 1
        if normalized.get("category") == UNKNOWN_CATEGORY:
            unknown_category_count += 1
        if len(candidates) >= limit:
            continue
        candidates.append(
            candidate(
                raw=normalized,
                query=query,
                rank=len(candidates) + 1,
                retrieved_at=retrieved_at,
            )
        )
    limitations = [
        "AI HOT is a curated discovery index, not an exhaustive web index.",
        AI_SUMMARY_LIMITATION,
        "The AI HOT items endpoint covers at most the latest 7 days.",
    ]
    if outside_window_count:
        limitations.append(
            f"{outside_window_count} returned item(s) were published before the requested "
            "since time and were dropped by the local window check."
        )
    if time_unverified_count:
        limitations.append(
            f"{time_unverified_count} returned item(s) have no publishedAt; they were kept "
            "using discoveredAt for local windowing where available, without "
            "publication-time verification."
        )
    result = envelope(
        query=query,
        requested_limit=limit,
        time_range={"days": days},
        mode=feed,
        candidates=candidates,
        raw_result_count=len(raw_items),
        rejected_count=rejected_count,
        duplicate_count=duplicate_count,
        truncated=has_next or accepted_count > limit,
        limitations=limitations,
        unknown_category_count=unknown_category_count,
    )
    if since is not None:
        result["request"]["time_range"]["since"] = iso_z(since)
        result["coverage"][0].update(
            outside_window_count=outside_window_count,
            time_unverified_count=time_unverified_count,
        )
    return result


def normalize_daily(
    payload: dict, *, query: str, limit: int, retrieved_at: str
) -> dict:
    if "report" in payload or "schemaVersion" in payload:
        payload = payload.get("report")
        if not isinstance(payload, dict):
            raise ValueError("AI HOT daily response is missing its report object")
    if "sections" not in payload and "flashes" not in payload:
        raise ValueError("AI HOT daily response is missing sections and flashes")
    sections = payload.get("sections", [])
    flashes = payload.get("flashes", [])
    highlights = payload.get("highlights", [])
    if not all(isinstance(rows, list) for rows in (sections, flashes, highlights)):
        raise ValueError("AI HOT daily sections, flashes and highlights must be lists")

    daily_date = optional_text(payload.get("date"), field="date")
    if daily_date is not None:
        try:
            datetime.strptime(daily_date, "%Y-%m-%d")
        except ValueError:
            raise ValueError("AI HOT daily date must use YYYY-MM-DD") from None
    window_start = optional_timestamp(payload.get("windowStart"), field="windowStart")
    window_end = optional_timestamp(payload.get("windowEnd"), field="windowEnd")

    raw_candidates: list[tuple[object, str | None]] = []
    structural_rejected_count = 0
    for section in sections:
        if not isinstance(section, dict):
            structural_rejected_count += 1
            continue
        label = section.get("label")
        if label is not None and not isinstance(label, str):
            structural_rejected_count += 1
            label = None
        category = CATEGORY_BY_DAILY_LABEL.get(label)
        section_items = section.get("items", [])
        if not isinstance(section_items, list):
            structural_rejected_count += 1
            continue
        raw_candidates.extend((raw, category) for raw in section_items)
    raw_candidates.extend((raw, None) for raw in flashes)
    raw_candidates.extend((raw, None) for raw in highlights)

    candidates: list[dict] = []
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()
    rejected_count = structural_rejected_count
    duplicate_count = 0
    accepted_count = 0
    unknown_category_count = 0
    for raw, category in raw_candidates:
        try:
            normalized = normalize_raw_candidate(raw, category=category)
        except ValueError:
            rejected_count += 1
            continue
        candidate_id = stable_id(normalized.get("id"), normalized["url"])
        if candidate_id in seen_ids or normalized["url"] in seen_urls:
            duplicate_count += 1
            continue
        seen_ids.add(candidate_id)
        seen_urls.add(normalized["url"])
        accepted_count += 1
        if normalized.get("category") == UNKNOWN_CATEGORY:
            unknown_category_count += 1
        if len(candidates) >= limit:
            continue
        candidates.append(
            candidate(
                raw=normalized,
                query=query,
                rank=len(candidates) + 1,
                retrieved_at=retrieved_at,
                category=category,
                daily_date=daily_date,
            )
        )

    time_range = {
        "date": daily_date,
        "window_start": window_start,
        "window_end": window_end,
    }
    return envelope(
        query=query,
        requested_limit=limit,
        time_range=time_range,
        mode="daily",
        candidates=candidates,
        raw_result_count=len(raw_candidates) + structural_rejected_count,
        rejected_count=rejected_count,
        duplicate_count=duplicate_count,
        truncated=accepted_count > limit,
        limitations=[
            "AI HOT daily reports are fixed UTC-day editorial snapshots, not rolling 24-hour windows.",
            AI_SUMMARY_LIMITATION,
        ],
        unknown_category_count=unknown_category_count,
    )


def envelope(
    *,
    query: str,
    requested_limit: int,
    time_range: dict,
    mode: str,
    candidates: list[dict],
    raw_result_count: int,
    rejected_count: int,
    duplicate_count: int,
    truncated: bool,
    limitations: list[str],
    unknown_category_count: int = 0,
) -> dict:
    limitations = list(limitations)
    if unknown_category_count:
        limitations.append(
            f"{unknown_category_count} accepted item(s) had an unrecognized category and "
            "were kept with category=unknown."
        )
    errors: list[dict[str, str]] = []
    status = "completed"
    if rejected_count:
        status = "partial" if candidates else "failed"
        limitations.append(
            f"{rejected_count} returned item(s) were rejected because required public candidate fields were invalid."
        )
        errors.append(
            {
                "backend": "aihot",
                "category": "invalid_candidate",
                "message": "AI HOT returned item(s) that could not be safely normalized.",
            }
        )
    return {
        "schema_version": "1.0",
        "request": {
            "queries": [query],
            "platforms": ["web"],
            "time_range": time_range,
            "requested_limit": requested_limit,
        },
        "routes": [
            {
                "platform": "web",
                "backend": "aihot",
                "mode": mode,
                "login_state_used": False,
                "status": status,
                "limitations": limitations,
            }
        ],
        "candidates": candidates,
        "coverage": [
            {
                "backend": "aihot",
                "query_count": 1,
                "raw_result_count": raw_result_count,
                "returned_count": len(candidates),
                "rejected_count": rejected_count,
                "duplicate_count": duplicate_count,
                "unknown_category_count": unknown_category_count,
                "truncated": truncated,
                "login_state_used": False,
                "limitations": limitations,
            }
        ],
        "errors": errors,
    }


def error_envelope(query: str, category: str, message: str) -> dict:
    return {
        "schema_version": "1.0",
        "request": {
            "queries": [query],
            "platforms": ["web"],
            "time_range": None,
            "requested_limit": None,
        },
        "routes": [
            {
                "platform": "web",
                "backend": "aihot",
                "mode": "search",
                "login_state_used": False,
                "status": "failed",
                "limitations": [],
            }
        ],
        "candidates": [],
        "coverage": [],
        "errors": [{"category": category, "message": message}],
    }


def build_url(
    *,
    feed: str,
    days: int,
    limit: int,
    keyword: str | None,
    category: str | None,
    date: str | None,
    now: datetime,
    cursor: str | None = None,
) -> str:
    if feed == "daily":
        return f"{BASE_URL}/api/v1/dailies/{date or 'latest'}"
    params = {
        "mode": feed,
        "limit": str(min(limit, PAGE_SIZE)),
        "window": "24h" if days == 1 else "7d",
        "by": "published",
    }
    if keyword:
        params["q"] = keyword
    if category:
        params["category"] = category
    if cursor:
        # nextCursor is opaque: pass it back verbatim, never parse or derive it.
        params["cursor"] = cursor
    return f"{BASE_URL}/api/v1/items?{urlencode(params)}"


def fetch_item_pages(first_url: str, next_url, fetch, timeout: int, max_pages: int) -> dict:
    """Follow opaque page cursors serially, rejecting broken/repeated cursors."""
    items: list = []
    seen_cursors: set[str] = set()
    payload = fetch(first_url, timeout)
    pages = 1
    while True:
        page_items = payload.get("items")
        if not isinstance(page_items, list):
            raise ValueError("AI HOT items response is missing an items list")
        items.extend(page_items)
        has_next, cursor = pagination(payload)
        if has_next and cursor in seen_cursors:
            raise ValueError("AI HOT items response repeated a pagination cursor")
        if not has_next or pages >= max_pages:
            break
        seen_cursors.add(cursor)
        payload = fetch(next_url(cursor), timeout)
        pages += 1
    return {"items": items, "page": {"hasMore": has_next, "nextCursor": cursor},
            "pages_fetched": pages}


def fetch_json(url: str, timeout: int, *, opener=None) -> dict:
    request = Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": "application/json"},
    )
    active_opener = opener or AIHOT_OPENER
    with active_opener.open(request, timeout=timeout) as response:
        raw = response.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError("AI HOT response exceeds the maximum allowed size")
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("AI HOT returned invalid UTF-8 JSON") from exc
    if not isinstance(payload, dict):
        raise ValueError("AI HOT returned a non-object JSON response")
    if type(payload.get("schemaVersion")) is not int or payload["schemaVersion"] != 1:
        raise ValueError("AI HOT returned an unsupported schemaVersion")
    return payload


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Search AI HOT and emit unified-search candidate JSON."
    )
    parser.add_argument("--query", required=True, help="Original user query")
    parser.add_argument(
        "--feed", choices=("selected", "all", "daily"), default="selected"
    )
    parser.add_argument("--days", type=int, default=1)
    parser.add_argument("--limit", type=int, default=20)
    parser.add_argument("--keyword", action="append", default=[], help="Repeat for up to 5 distinct AI HOT topics")
    parser.add_argument("--category", choices=CATEGORIES)
    parser.add_argument("--date", help="YYYY-MM-DD; only valid with --feed daily")
    parser.add_argument("--timeout", type=int, default=20)
    parser.add_argument(
        "--max-pages", type=int, default=1,
        help=f"Follow nextCursor serially up to this many pages (1-{MAX_PAGES}); items feeds only",
    )
    args = parser.parse_args()
    if not 1 <= args.max_pages <= MAX_PAGES:
        parser.error(f"--max-pages must be between 1 and {MAX_PAGES}")
    if args.max_pages > 1 and args.feed == "daily":
        parser.error("--max-pages only applies to the selected and all feeds")
    max_limit = PAGE_SIZE * args.max_pages
    if not 1 <= args.limit <= max_limit:
        parser.error(f"--limit must be between 1 and {max_limit}")
    if not 1 <= args.days <= 7:
        parser.error("--days must be between 1 and 7")
    if not 1 <= args.timeout <= 60:
        parser.error("--timeout must be between 1 and 60")
    if args.date:
        if args.feed != "daily":
            parser.error("--date requires --feed daily")
        try:
            datetime.strptime(args.date, "%Y-%m-%d")
        except ValueError:
            parser.error("--date must use YYYY-MM-DD")
    args.keyword = list(dict.fromkeys(word.strip() for word in args.keyword))
    if any(not word for word in args.keyword) or len(args.keyword) > 5:
        parser.error("--keyword accepts at most 5 non-empty distinct topics")
    if any(not 2 <= len(word) <= 200 for word in args.keyword):
        parser.error("--keyword topics must contain 2 to 200 characters")
    if args.feed == "daily" and (args.keyword or args.category):
        parser.error("--keyword and --category are not valid with --feed daily")
    return args


def run_items(args: argparse.Namespace, now: datetime, fetch=None) -> dict:
    """Fetch each requested topic, preserve coverage, and merge by source URL."""
    fetch = fetch or fetch_json
    results = []
    for topic in args.keyword or [None]:
        url = build_url(feed=args.feed, days=args.days, limit=args.limit,
                        keyword=topic, category=args.category, date=None, now=now)
        max_pages = getattr(args, "max_pages", 1)

        def next_url(cursor, topic=topic):
            return build_url(feed=args.feed, days=args.days, limit=args.limit, keyword=topic,
                             category=args.category, date=None, now=now, cursor=cursor)

        try:
            if max_pages > 1:
                payload = fetch_item_pages(url, next_url, fetch, args.timeout, max_pages)
            else:
                payload = fetch(url, args.timeout)
            result = normalize_items(payload, query=args.query, limit=args.limit, days=args.days,
                                     feed=args.feed, retrieved_at=iso_z(utc_now()),
                                     since=(now - timedelta(days=args.days)).replace(microsecond=0))
            if "pages_fetched" in payload:
                result["coverage"][0]["pages_fetched"] = payload["pages_fetched"]
        except HTTPError as exc:
            result = error_envelope(args.query, "http_error", f"AI HOT returned HTTP {exc.code}")
        except (URLError, TimeoutError, OSError):
            result = error_envelope(args.query, "network_error", "AI HOT request failed")
        except (ValueError, TypeError):
            result = error_envelope(args.query, "invalid_response", "AI HOT returned an invalid items response")
        for route in result["routes"]:
            route["topic"] = topic
        if not result["coverage"]:
            result["coverage"] = [{"backend": "aihot", "query_count": 1, "returned_count": 0,
                                   "status": "failed", "login_state_used": False}]
        for coverage in result["coverage"]:
            coverage.update(topic=topic, status=result["routes"][0]["status"])
        for candidate_record in result["candidates"]:
            candidate_record["provenance"]["matched_topics"] = [topic] if topic else []
        results.append(result)
    merged = envelope(query=args.query, requested_limit=args.limit, time_range={"days": args.days},
                      mode=args.feed, candidates=[], raw_result_count=0, rejected_count=0, duplicate_count=0, truncated=False,
                      limitations=[AI_SUMMARY_LIMITATION])
    merged["request"]["topics"] = args.keyword
    merged["routes"] = [route for result in results for route in result["routes"]]
    merged["coverage"] = [coverage for result in results for coverage in result["coverage"]]
    merged["errors"] = [error for result in results for error in result["errors"]]
    seen = {}
    # Round-robin selection avoids letting the first topic occupy the whole limit.
    for index in range(max((len(result["candidates"]) for result in results), default=0)):
        for result in results:
            if index >= len(result["candidates"]):
                continue
            item = result["candidates"][index]
            if item["canonical_url"] in seen:
                existing = seen[item["canonical_url"]]
                topics = existing["provenance"]["matched_topics"] + item["provenance"]["matched_topics"]
                existing["provenance"]["matched_topics"] = list(dict.fromkeys(topics))
            else:
                seen[item["canonical_url"]] = item
    candidates = list(seen.values())
    merged["candidates"] = candidates[:args.limit]
    for rank, item in enumerate(merged["candidates"], start=1):
        item["rank"] = rank
    for coverage in merged["coverage"]:
        coverage["selected_count"] = sum(coverage["topic"] in item["provenance"]["matched_topics"]
                                         for item in merged["candidates"]) if coverage["topic"] else len(merged["candidates"])
    merged["coverage"].append({"backend": "aihot", "stage": "merge", "query_count": len(results),
                               "unique_count": len(candidates), "returned_count": len(merged["candidates"]),
                               "truncated": len(candidates) > args.limit,
                               "login_state_used": False})
    return merged


def main() -> int:
    args = parse_args()
    now = utc_now()
    if args.feed != "daily":
        result = run_items(args, now)
    else:
        url = build_url(feed=args.feed, days=args.days, limit=args.limit, keyword=None,
                        category=None, date=args.date, now=now)
        try:
            result = normalize_daily(fetch_json(url, args.timeout), query=args.query,
                                     limit=args.limit, retrieved_at=iso_z(utc_now()))
        except HTTPError as exc:
            result = error_envelope(args.query, "http_error", f"AI HOT returned HTTP {exc.code}")
        except (URLError, TimeoutError, OSError):
            result = error_envelope(args.query, "network_error", "AI HOT request failed")
        except (ValueError, TypeError):
            result = error_envelope(args.query, "invalid_response", "AI HOT returned an invalid daily response")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 2 if result["errors"] else 0


if __name__ == "__main__":
    raise SystemExit(main())
