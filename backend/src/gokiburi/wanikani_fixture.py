import json
from datetime import datetime
from importlib.resources import files

import httpx


def fixture_transport() -> httpx.MockTransport:
    data = json.loads(files("gokiburi").joinpath("fixtures/wanikani.json").read_text(encoding="utf-8"))

    def page(records: list[dict], request: httpx.Request) -> httpx.Response:
        params = request.url.params
        updated_after = params.get("updated_after")
        if updated_after:
            since = datetime.fromisoformat(updated_after)
            records = [row for row in records if datetime.fromisoformat(row["data_updated_at"]) > since]
        per_page = 2
        after = int(params.get("page_after_id", "0"))
        window = [row for row in records if row["id"] > after]
        entries = window[:per_page]
        next_url = (
            str(request.url.copy_merge_params({"page_after_id": entries[-1]["id"]}))
            if len(window) > per_page
            else None
        )
        return httpx.Response(200, json={
            "object": "collection",
            "pages": {"next_url": next_url, "per_page": per_page},
            "total_count": len(records),
            "data": entries,
        })

    def handle(request: httpx.Request) -> httpx.Response:
        name = request.url.path.removeprefix("/v2/")
        if request.method != "GET" or name not in data:
            return httpx.Response(404)
        if name == "user":
            return httpx.Response(200, json=data[name])
        return page(data[name], request)

    return httpx.MockTransport(handle)
