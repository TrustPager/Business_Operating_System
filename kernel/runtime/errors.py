"""Errors — the vendor-neutral base exception for the BOS kernel.

`BOSError` carries a friendly, user-facing message. Drivers and tools raise it
for any failure that an end user (not just a developer) should read.
"""

from __future__ import annotations


class BOSError(Exception):
    """Friendly, user-facing error. The message is intended for end users.

    `status` is the HTTP status code when the error came from an API reply
    (403 for "this key may not do that", 404 for "not found"), else None. Use it
    to decide what to do; never match on the message text, which can change.
    """

    def __init__(self, message: str = "", status: int | None = None) -> None:
        super().__init__(message)
        self.status = status
