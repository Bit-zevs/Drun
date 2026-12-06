import datetime as dt
import json
import os
import re
import urllib.parse
from pathlib import Path

from .core import request
from .workspace import Workspace


class MCP:
    def __init__(self, config):
        self.url = config["url"]
        self.headers = {"Accept": "application/json, text/event-stream", **config.get("headers", {})}
        self.serial = 0
        result = self.rpc("initialize", {"protocolVersion": "2025-03-26",
                                        "capabilities": {}, "clientInfo": {"name": "Drun", "version": "1.0"}})
        self.headers["MCP-Protocol-Version"] = result["protocolVersion"]
        self.rpc("notifications/initialized", {}, notification=True)

    def rpc(self, method, params, notification=False):
        payload = {"jsonrpc": "2.0", "method": method, "params": params}
        if not notification:
            self.serial += 1
            payload["id"] = self.serial
        body, headers = request(self.url, payload, self.headers)
        session = headers.get("Mcp-Session-Id")
        if session:
            self.headers["Mcp-Session-Id"] = session
        if notification:
            return
        if "text/event-stream" in headers.get("Content-Type", ""):
            replies = (json.loads(line[5:].strip()) for line in body.splitlines() if line.startswith("data:"))
            result = next((item for item in replies if item.get("id") == self.serial), {})
        else:
            result = json.loads(body)
        if "result" not in result:
            raise ValueError(f"MCP: {result.get('error', 'нет ответа')}")
        return result["result"]

    def tools(self):
        params = {}
        while True:
            page = self.rpc("tools/list", params)
            yield from page["tools"]
            if not page.get("nextCursor"):
                return
            params = {"cursor": page["nextCursor"]}


def search(query):
    url = "https://api.search.brave.com/res/v1/web/search?" + urllib.parse.urlencode({"q": query, "count": 5})
    body, _ = request(url, headers={"X-Subscription-Token": os.environ["BRAVE_API_KEY"]})
    return [{key: item.get(key) for key in ("title", "url", "description")}
            for item in json.loads(body).get("web", {}).get("results", [])]


def github(repository):
    if (not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repository)
            or any(part in {".", ".."} for part in repository.split("/"))):
        raise ValueError("Укажи owner/repo")
    headers = {"User-Agent": "Drun", "Accept": "application/vnd.github+json"}
    if os.getenv("GITHUB_TOKEN"):
        headers["Authorization"] = "Bearer " + os.environ["GITHUB_TOKEN"]
    body, _ = request("https://api.github.com/repos/" + repository + "/issues?per_page=10", headers=headers)
    return [{key: item[key] for key in ("number", "title", "html_url", "state")}
            for item in json.loads(body) if "pull_request" not in item]


def calendar(source, date):
    from icalendar import Calendar
    import recurring_ical_events
    from zoneinfo import ZoneInfo

    zone = ZoneInfo(os.getenv("DRUN_TZ", "UTC"))
    day = dt.date.fromisoformat(date)
    start = dt.datetime.combine(day, dt.time.min, zone)
    key = {"personal": "PERSONAL_ICS", "external": "EXTERNAL_ICS"}[source]
    feed = os.environ[key]
    if feed.startswith("webcal://"):
        feed = "https://" + feed[len("webcal://"):]
    if feed.startswith("https://"):
        body, _ = request(feed)
    else:
        body = Path(feed).read_text(encoding="utf-8-sig")
    events = recurring_ical_events.of(Calendar.from_ical(body)).between(start, start + dt.timedelta(days=1))

    def local(value):
        if isinstance(value, dt.datetime) and value.tzinfo:
            value = value.astimezone(zone)
        return value.isoformat()

    return [{"title": str(item.get("SUMMARY", "")),
             "start": local(item.decoded("DTSTART")),
             "end": local(item.decoded("DTEND"))} for item in events[:100]]
