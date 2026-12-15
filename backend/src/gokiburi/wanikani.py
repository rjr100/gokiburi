import math
import time
from collections.abc import Callable
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx
from pydantic import BaseModel, ValidationError

from gokiburi.sync_errors import SyncError, SyncErrorCode
from gokiburi.wanikani_models import (
    AssignmentResource,
    CollectionName,
    CollectionPage,
    CollectionResource,
    ReviewStatisticResource,
    SubjectResource,
    UserResource,
)

API_ORIGIN = "https://api.wanikani.com"
API_REVISION = "20170710"
MAX_PAGES = 200
MAX_ATTEMPTS = 4
REQUEST_TIMEOUT = 10.0
SYNC_TIMEOUT = 120.0


class WaniKaniClient:
    def __init__(
        self,
        client: httpx.Client,
        token: str | None,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
    ):
        self._client = client
        self._headers = {"Wanikani-Revision": API_REVISION, "Accept": "application/json"}
        if token:
            self._headers["Authorization"] = f"Bearer {token}"
        self._monotonic = monotonic
        self._sleep = sleep
        self._now = now
        self._deadline = monotonic() + SYNC_TIMEOUT

    def get_user(self) -> UserResource:
        return self._get(httpx.URL(f"{API_ORIGIN}/v2/user"), UserResource)

    def get_subjects(self, updated_after: datetime | None) -> list[SubjectResource]:
        return self._collection("subjects", CollectionPage[SubjectResource], updated_after)

    def get_assignments(self, updated_after: datetime | None) -> list[AssignmentResource]:
        return self._collection("assignments", CollectionPage[AssignmentResource], updated_after)

    def get_review_statistics(self, updated_after: datetime | None) -> list[ReviewStatisticResource]:
        return self._collection("review_statistics", CollectionPage[ReviewStatisticResource], updated_after)

    def _collection[T: CollectionResource](
        self,
        name: CollectionName,
        page_model: type[CollectionPage[T]],
        updated_after: datetime | None,
    ) -> list[T]:
        path = f"/v2/{name}"
        url = httpx.URL(f"{API_ORIGIN}{path}")
        if updated_after is not None:
            stamp = updated_after.astimezone(UTC).isoformat().replace("+00:00", "Z")
            url = url.copy_merge_params({"updated_after": stamp})

        seen: set[httpx.URL] = set()
        records: dict[int, T] = {}
        while len(seen) < MAX_PAGES and url not in seen:
            seen.add(url)
            page = self._get(url, page_model)
            for record in page.data:
                previous = records.get(record.id)
                if previous is None or record.data_updated_at > previous.data_updated_at:
                    records[record.id] = record
            if page.pages.next_url is None:
                # A truncated collection must not look like a completed full refresh.
                if len(records) < page.total_count:
                    raise SyncError("wanikani_invalid_response")
                return list(records.values())
            url = self._page_url(page.pages.next_url, path)
        raise SyncError("wanikani_invalid_response")

    @staticmethod
    def _page_url(link: str, path: str) -> httpx.URL:
        try:
            url = httpx.URL(link)
        except httpx.InvalidURL:
            raise SyncError("wanikani_invalid_response") from None
        if (
            url.scheme != "https"
            or url.host != "api.wanikani.com"
            or url.port not in (None, 443)
            or url.userinfo
            or url.fragment
            or url.raw_path.partition(b"?")[0] != path.encode()
        ):
            raise SyncError("wanikani_invalid_response")
        return url

    def _get[T: BaseModel](self, url: httpx.URL, model: type[T]) -> T:
        for attempt in range(MAX_ATTEMPTS):
            remaining = self._deadline - self._monotonic()
            if remaining <= 0:
                raise SyncError("wanikani_unavailable")
            try:
                response = self._client.get(
                    url,
                    headers=self._headers,
                    follow_redirects=False,
                    timeout=min(remaining, REQUEST_TIMEOUT),
                )
            except httpx.TransportError:
                code: SyncErrorCode = "wanikani_unavailable"
                provider_delay = None
            else:
                if response.status_code == 200:
                    try:
                        return model.model_validate_json(response.content)
                    except ValidationError:
                        raise SyncError("wanikani_invalid_response") from None
                code = self._response_error(response.status_code)
                provider_delay = self._retry_after(response)

            delay = 2 ** attempt if provider_delay is None else provider_delay
            if attempt + 1 == MAX_ATTEMPTS or self._monotonic() + delay >= self._deadline:
                raise SyncError(code, retry_after=math.ceil(provider_delay) if provider_delay else None)
            self._sleep(delay)
        raise AssertionError("WaniKani attempt budget must be positive")

    @staticmethod
    def _response_error(status: int) -> SyncErrorCode:
        if status == 401:
            raise SyncError("wanikani_unauthorized")
        if status == 403:
            raise SyncError("wanikani_forbidden")
        if status == 429:
            return "wanikani_rate_limited"
        if 500 <= status < 600:
            return "wanikani_unavailable"
        raise SyncError("wanikani_invalid_response")

    def _retry_after(self, response: httpx.Response) -> float | None:
        now = self._now().timestamp()
        retry_after = response.headers.get("Retry-After")
        if retry_after is not None:
            try:
                seconds = float(retry_after)
            except ValueError:
                try:
                    seconds = parsedate_to_datetime(retry_after).timestamp() - now
                except (TypeError, ValueError, OverflowError, OSError):
                    seconds = math.nan
            if math.isfinite(seconds):
                return max(0.0, seconds)

        if response.status_code == 429:
            try:
                seconds = float(response.headers.get("RateLimit-Reset", "")) - now
            except ValueError:
                return None
            if math.isfinite(seconds):
                return max(0.0, seconds)
        return None
