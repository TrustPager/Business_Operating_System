"""Shared rules for turning a stored email into readable text.

Used by every script that shows email bodies (check-my-inbox, wrap-up-a-call), so a
received or sent email reads the same everywhere:

- The plain text body wins. With none, the HTML body is turned into text, keeping
  paragraph breaks (a paragraph or heading ends with a blank line, a line break with
  a new line), never one long run-on line. A plain text body that lost its paragraph
  breaks (no blank line anywhere) gives way to the HTML body when that one has them.
- A sent email the API stored without any body gets the thread's preview only when
  it is the thread's latest message (the preview is that message's text). Any other
  sent email without a body gets a short placeholder, so nobody quotes a preview
  that belongs to a different email.

Standard library only. No API calls: pass in the message and thread records you
already read.
"""

from __future__ import annotations

import html
import re
from datetime import datetime, timezone
from typing import Any

NO_SENT_BODY = "(sent, body not available from the API)"
NO_BODY = "(no text stored for this email)"

_TAG_RE = re.compile(r"<[^>]+>")
_DROP_BLOCK_RE = re.compile(r"<(script|style|head|title)\b.*?</\1\s*>", re.IGNORECASE | re.DOTALL)
_COMMENT_RE = re.compile(r"<!--.*?-->", re.DOTALL)
_LINE_BREAK_RE = re.compile(r"<br\b[^>]*>", re.IGNORECASE)
# Blocks that end a paragraph: a blank line after them.
_PARA_END_RE = re.compile(r"</(p|h[1-6]|blockquote|table|ul|ol)\s*>", re.IGNORECASE)
# Blocks that end a line: a new line after them.
_LINE_END_RE = re.compile(r"</(div|tr|li|dt|dd|section|article|header|footer)\s*>|<(li|tr)\b[^>]*>",
                          re.IGNORECASE)


def html_to_text(markup: Any) -> str:
    """HTML email markup as plain text with its paragraph breaks kept."""
    if not markup:
        return ""
    text = _COMMENT_RE.sub(" ", str(markup))
    text = _DROP_BLOCK_RE.sub(" ", text)
    text = _LINE_BREAK_RE.sub("\n", text)
    text = _PARA_END_RE.sub("\n\n", text)
    text = _LINE_END_RE.sub("\n", text)
    text = html.unescape(_TAG_RE.sub(" ", text))
    lines = [re.sub(r"[ \t\xa0​]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def clean_body(text: Any, cap: int = 30000, marker: str = " ...[truncated]") -> str:
    """Normalise line endings, trim, keep paragraph breaks, and cap the length."""
    if not text:
        return ""
    t = str(text).replace("\r\n", "\n").replace("\r", "\n").strip()
    t = re.sub(r"[ \t]+\n", "\n", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    if len(t) > cap:
        t = t[:cap] + marker
    return t


def _when(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    s = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        try:
            dt = datetime.fromisoformat(s[:19])
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def is_outbound(msg: dict[str, Any]) -> bool:
    return str(msg.get("direction") or "").lower() in ("outbound", "sent", "out")


def is_latest_sent(msg: dict[str, Any], thread: dict[str, Any] | None) -> bool:
    """True when this sent email is the thread's latest message, so the preview is its text."""
    if not thread or str(thread.get("last_message_direction") or "").lower() != "outbound":
        return False
    sent_at = _when(msg.get("sent_at")) or _when(msg.get("created_at"))
    last_at = _when(thread.get("last_message_at"))
    return bool(sent_at and last_at and abs((last_at - sent_at).total_seconds()) < 5)


def message_body(msg: dict[str, Any], thread: dict[str, Any] | None = None,
                 cap: int = 30000, marker: str = " ...[truncated]") -> tuple[str, str]:
    """(body text, where it came from) for one stored email.

    Where it came from is one of "text", "html", "preview" (a sent email with no stored
    body that is the thread's latest message) or "none" (the body is a placeholder).
    """
    text = clean_body(msg.get("text_body"), cap, marker)
    from_html = clean_body(html_to_text(msg.get("html_body")), cap, marker)
    # A stored plain text body often loses the paragraph breaks the HTML body still has
    # (every paragraph on its own line, no blank line between): then the HTML reads better.
    if text and not ("\n\n" not in text and "\n\n" in from_html):
        return text, "text"
    if from_html:
        return from_html, "html"
    if is_outbound(msg):
        preview = str((thread or {}).get("last_message_preview") or "").strip()
        if preview and is_latest_sent(msg, thread):
            return clean_body(preview, cap, marker), "preview"
        return NO_SENT_BODY, "none"
    return NO_BODY, "none"
