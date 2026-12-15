from typing import Literal

from pydantic import BaseModel

SyncErrorCode = Literal[
    "sync_in_progress",
    "wanikani_token_missing",
    "wanikani_unauthorized",
    "wanikani_forbidden",
    "wanikani_rate_limited",
    "wanikani_unavailable",
    "wanikani_invalid_response",
    "wanikani_account_mismatch",
    "sync_cache_unavailable",
    "sync_cache_version_unsupported",
]

ERRORS: dict[SyncErrorCode, tuple[int, str]] = {
    "sync_in_progress": (409, "A WaniKani sync is already running."),
    "wanikani_token_missing": (503, "Set WANIKANI_API_TOKEN before syncing in live mode."),
    "wanikani_unauthorized": (502, "WaniKani rejected the API token. Check it and try again."),
    "wanikani_forbidden": (502, "WaniKani denied access. Check the token and account permissions."),
    "wanikani_rate_limited": (503, "WaniKani is rate limiting requests. Try again shortly."),
    "wanikani_unavailable": (503, "WaniKani is temporarily unavailable. Try again shortly."),
    "wanikani_invalid_response": (502, "WaniKani returned incomplete or unexpected data. Try syncing again."),
    "wanikani_account_mismatch": (409, "This cache belongs to another WaniKani account. Use a different GOKIBURI_DATA_DIR."),
    "sync_cache_unavailable": (503, "The local WaniKani cache is unavailable. Check the data directory and try again."),
    "sync_cache_version_unsupported": (503, "The local WaniKani cache uses a different schema version. Use a compatible app version or a different data directory."),
}


class SyncErrorDetail(BaseModel):
    code: SyncErrorCode
    message: str

    @classmethod
    def from_code(cls, code: SyncErrorCode) -> "SyncErrorDetail":
        return cls(code=code, message=ERRORS[code][1])


class SyncError(Exception):
    def __init__(self, code: SyncErrorCode, *, retry_after: int | None = None):
        super().__init__(ERRORS[code][1])
        self.code = code
        self.retry_after = retry_after

