#!/usr/bin/env python3
"""Zero-dependency Protobuf wire decoder for NTQQ 40800 message payloads."""

from __future__ import annotations

import re


CONTENT_TYPE_LABELS = {
    1: "text",
    2: "image",
    3: "media",
    4: "voice",
    6: "face",
    7: "video",
    8: "file",
    22: "system",
    28: "sticker",
    48: "call",
}

SENSITIVE_QUERY_RE = re.compile(r"([?&](?:rkey|authkey|token|sig|secret)=)[^&\s]+", re.I)
XML_ENTITY_RE = re.compile(r"<!(?:DOCTYPE|ENTITY)\b", re.I)


def read_varint(buf: bytes, offset: int) -> tuple[int, int]:
    """Read an unsigned base-128 Protobuf varint."""
    value = 0
    shift = 0
    length = len(buf)
    while offset < length and shift < 64:
        byte = buf[offset]
        offset += 1
        value |= (byte & 0x7F) << shift
        if byte < 0x80:
            return value, offset
        shift += 7
    raise ValueError("invalid protobuf varint")


def _clean_text(text: str) -> str:
    cleaned = "".join(ch if ch in "\n\t" or ch.isprintable() else " " for ch in text)
    cleaned = re.sub(r"[ \t]+", " ", cleaned)
    cleaned = re.sub(r"\n{3,}", "\n\n", cleaned)
    return cleaned.strip()


def sanitize_url(url: str) -> str:
    if not url:
        return ""
    return SENSITIVE_QUERY_RE.sub(r"\1[REDACTED]", url.strip())


def _safe_utf8(raw: bytes) -> str:
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        return ""
    if "\x00" in text:
        return ""
    return _clean_text(text)


def extract_wire_strings(data: bytes, depth: int = 0) -> list[str]:
    """Recursively harvest safe UTF-8 strings from unknown Protobuf wire blobs."""
    if not data or depth > 4:
        return []
    offset = 0
    length = len(data)
    found: list[str] = []
    try:
        while offset < length:
            tag, offset = read_varint(data, offset)
            if tag == 0:
                return []
            wt = tag & 0x7
            if wt == 0:
                _, offset = read_varint(data, offset)
            elif wt == 1:
                offset += 8
            elif wt == 5:
                offset += 4
            elif wt == 2:
                seg_len, offset = read_varint(data, offset)
                if offset + seg_len > length:
                    return []
                seg = data[offset : offset + seg_len]
                offset += seg_len
                nested = extract_wire_strings(seg, depth + 1)
                if nested:
                    found.extend(nested)
                else:
                    text = _safe_utf8(seg)
                    if (
                        len(text) >= 1
                        and not XML_ENTITY_RE.search(text)
                        and not re.fullmatch(r"[0-9a-fA-F]{32,}", text)
                    ):
                        found.append(text)
            else:
                return []
            if offset > length:
                return []
    except (ValueError, IndexError):
        return []

    deduped: list[str] = []
    seen: set[str] = set()
    for item in found:
        if item and item not in seen:
            seen.add(item)
            deduped.append(item)
    return deduped


def _decode_msg_content(body: bytes) -> dict:
    """Decode one MsgContent message inside 40800."""
    raw: dict = {}
    offset = 0
    length = len(body)

    while offset < length:
        tag, offset = read_varint(body, offset)
        if tag == 0:
            raise ValueError("zero tag")
        fid = tag >> 3
        wt = tag & 0x7

        if wt == 0:
            val, offset = read_varint(body, offset)
            if fid == 45002:
                raw["content_type"] = val
            elif fid == 45405:
                raw["filesize"] = val
            elif fid == 45411:
                raw["img_width"] = val
            elif fid == 45412:
                raw["img_height"] = val
            elif fid == 47401:
                raw["reply_msg_id"] = val
            elif fid == 48151:
                raw["call_type"] = val
            elif fid == 48152:
                raw["call_duration"] = val
        elif wt == 1:
            if offset + 8 > length:
                raise ValueError("fixed64 eof")
            offset += 8
        elif wt == 5:
            if offset + 4 > length:
                raise ValueError("fixed32 eof")
            offset += 4
        elif wt == 2:
            seg_len, offset = read_varint(body, offset)
            if offset + seg_len > length:
                raise ValueError("length-delimited eof")
            seg = body[offset : offset + seg_len]
            offset += seg_len

            if fid == 45101:
                raw["text"] = _safe_utf8(seg)
            elif fid == 45402:
                raw["filename"] = _safe_utf8(seg)
            elif fid == 45403:
                raw["filepath"] = _safe_utf8(seg)
            elif fid == 45419:
                raw["file_ext"] = _safe_utf8(seg)
            elif fid in (45802, 45803, 45804):
                url = sanitize_url(_safe_utf8(seg))
                if url:
                    raw.setdefault("cdn_urls", []).append(url)
            elif fid == 45812:
                raw["local_path"] = _safe_utf8(seg)
            elif fid == 47413:
                raw["reply_summary"] = _safe_utf8(seg)
            elif fid == 47901:
                raw["forward_meta"] = _safe_utf8(seg)
            elif fid == 48153:
                raw["call_desc"] = _safe_utf8(seg)
            elif fid == 80900:
                raw["sys_content"] = _safe_utf8(seg)
        else:
            raise ValueError(f"unsupported wire type {wt}")

    return raw


def _format_size(size: int | None) -> str:
    if not size or size <= 0:
        return ""
    if size < 1024:
        return f"{size}B"
    if size < 1024 * 1024:
        return f"{size / 1024:.1f}KB"
    return f"{size / (1024 * 1024):.1f}MB"


def _summarize_forward(meta: str) -> str:
    if not meta:
        return "[合并转发]"
    if XML_ENTITY_RE.search(meta):
        return "[合并转发]"
    titles = re.findall(r"<title[^>]*>([^<]{1,80})</title>", meta, re.I)
    if titles:
        return f"[合并转发: {_clean_text(titles[0])}]"
    if meta.startswith("{") and "prompt" in meta:
        match = re.search(r'"prompt"\s*:\s*"([^"]{1,80})"', meta)
        if match:
            return f"[卡片消息: {_clean_text(match.group(1))}]"
    if "<" in meta and ">" in meta:
        return "[合并转发/富文本卡片]"
    return f"[合并转发: {meta[:80]}]"


def _build_element(raw: dict) -> tuple[dict, str, dict | None]:
    ct = raw.get("content_type")
    kind = CONTENT_TYPE_LABELS.get(ct, "unknown")

    if raw.get("reply_summary") and (ct == 1 or ct is None):
        kind = "reply"
    elif raw.get("call_duration") is not None or raw.get("call_desc"):
        kind = "call"
    elif raw.get("sys_content"):
        kind = "system"
    elif raw.get("forward_meta"):
        kind = "forward"
    elif kind == "unknown":
        if raw.get("img_width") or raw.get("img_height"):
            kind = "image"
        elif raw.get("filename") or raw.get("filesize") or raw.get("local_path"):
            kind = "file"
        elif raw.get("text"):
            kind = "text"

    media = None
    if kind in ("image", "file", "video", "voice", "media"):
        filename = raw.get("filename") or raw.get("filepath") or ""
        media = {
            "kind": kind,
            "filename": filename,
            "filesize": raw.get("filesize"),
            "file_ext": raw.get("file_ext") or "",
            "width": raw.get("img_width"),
            "height": raw.get("img_height"),
            "local_path": raw.get("local_path") or "",
        }

    text_piece = ""
    if kind == "text":
        text_piece = raw.get("text") or ""
    elif kind == "reply":
        summary = raw.get("reply_summary") or ""
        body = raw.get("text") or ""
        prefix = f"[引用: {summary}]" if summary else "[引用]"
        text_piece = f"{prefix} {body}".strip()
    elif kind == "image":
        name = raw.get("filename") or ""
        text_piece = f"[图片: {name}]" if name else "[图片]"
    elif kind == "file":
        name = raw.get("filename") or raw.get("filepath") or "未命名文件"
        sz = _format_size(raw.get("filesize"))
        text_piece = f"[文件: {name} ({sz})]" if sz else f"[文件: {name}]"
    elif kind == "video":
        name = raw.get("filename") or ""
        text_piece = f"[视频: {name}]" if name else "[视频]"
    elif kind == "voice":
        text_piece = "[语音]"
    elif kind in ("face", "sticker"):
        label = raw.get("text") or ""
        text_piece = f"[表情: {label}]" if label else "[表情]"
    elif kind == "system":
        sys_text = raw.get("sys_content") or raw.get("text") or ""
        text_piece = f"[系统提示: {sys_text}]" if sys_text else "[系统提示]"
    elif kind == "call":
        desc = raw.get("call_desc") or ""
        dur = raw.get("call_duration")
        if desc:
            text_piece = f"[通话: {desc}]"
        elif dur is not None:
            text_piece = f"[通话: {dur}秒]"
        else:
            text_piece = "[通话]"
    elif kind == "forward":
        text_piece = _summarize_forward(raw.get("forward_meta") or "")
    else:
        text_piece = raw.get("text") or "[未知消息元素]"

    element = {"kind": kind, "text": text_piece}
    if raw.get("reply_msg_id") is not None:
        element["reply_msg_id"] = raw["reply_msg_id"]
    if media is not None:
        element["media"] = media
    return element, text_piece, media


def parse_40800(blob: bytes | None) -> dict:
    """Decode NTQQ 40800 column into structured elements, media list, and clean text."""
    if not blob:
        return {"status": "empty", "text": "", "elements": [], "media": []}

    data = bytes(blob)
    segments: list[bytes] = []
    offset = 0
    length = len(data)
    top_ok = True

    try:
        while offset < length:
            tag, offset = read_varint(data, offset)
            if tag == 0:
                top_ok = False
                break
            fid = tag >> 3
            wt = tag & 0x7
            if wt == 2:
                seg_len, offset = read_varint(data, offset)
                if offset + seg_len > length:
                    top_ok = False
                    break
                seg = data[offset : offset + seg_len]
                offset += seg_len
                if fid == 40800:
                    segments.append(seg)
            elif wt == 0:
                _, offset = read_varint(data, offset)
            elif wt == 1:
                if offset + 8 > length:
                    top_ok = False
                    break
                offset += 8
            elif wt == 5:
                if offset + 4 > length:
                    top_ok = False
                    break
                offset += 4
            else:
                top_ok = False
                break
    except (ValueError, IndexError):
        top_ok = False

    if not top_ok or not segments:
        try:
            single = _decode_msg_content(data)
            if single:
                elem, text_piece, media = _build_element(single)
                return {
                    "status": "typed_single",
                    "text": text_piece,
                    "elements": [elem],
                    "media": [media] if media else [],
                }
        except ValueError:
            pass

        strings = extract_wire_strings(data)
        if strings:
            return {
                "status": "wire_fallback",
                "text": " ".join(strings[:12]),
                "elements": [{"kind": "fallback", "text": s} for s in strings[:12]],
                "media": [],
            }
        return {
            "status": "invalid",
            "text": f"[无法解析消息体 {len(data)} 字节]",
            "elements": [],
            "media": [],
        }

    elements: list[dict] = []
    pieces: list[str] = []
    media_items: list[dict] = []

    for seg in segments:
        try:
            raw = _decode_msg_content(seg)
            if not raw:
                fallback_strings = extract_wire_strings(seg)
                if fallback_strings:
                    piece = " ".join(fallback_strings[:6])
                    elements.append({"kind": "fallback", "text": piece})
                    pieces.append(piece)
                continue
            elem, text_piece, media = _build_element(raw)
            elements.append(elem)
            if text_piece:
                pieces.append(text_piece)
            if media is not None:
                media_items.append(media)
        except ValueError:
            fallback_strings = extract_wire_strings(seg)
            if fallback_strings:
                piece = " ".join(fallback_strings[:6])
                elements.append({"kind": "fallback", "text": piece})
                pieces.append(piece)

    return {
        "status": "typed" if elements else "empty",
        "text": " ".join(p for p in pieces if p).strip(),
        "elements": elements,
        "media": media_items,
    }
