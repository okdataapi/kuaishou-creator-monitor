#!/usr/bin/env python3
"""Track Kuaishou (快手) creators and their newest videos: followers, new uploads, and each video's views, likes,
comments and favorites over time.

Each run appends one row per creator to <out>/creators.csv (followers, videos, total likes) and one row per video
to videos.csv (views, likes, comments, favorites, shares, reposts), then reports how each creator's numbers moved
since the previous run, the videos uploaded since then, and the videos that gained the most views.

Data comes from the okdata API (https://okdata.online/?src=gh-kuaishou-creator-monitor): $0.02 per call; per
creator one call for the profile and one per page of uploads (about 20 videos). Python 3.9+, standard library
only. The key goes in the OKDATA_API_KEY environment variable.

    python3 monitor.py --creator 147812957 --creator 957714520
    python3 monitor.py --creator https://www.kuaishou.com/profile/147812957 --lang zh --dry-run
    python3 monitor.py --report-only --lang zh
"""
from __future__ import annotations

import argparse
import csv
import http.client
import json
import os
import re
import sys
import time
import unicodedata
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.error import HTTPError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

VERSION = "0.1.0"
SOURCE = "gh-kuaishou-creator-monitor"
API = os.environ.get("OKDATA_BASE_URL", "https://api.okdata.online").rstrip("/")
PROFILE = "kuaishou.users.get"
UPLOADS = "kuaishou.users.videos.list"
# Fallback prices (USD) if the free catalog cannot be read; the live catalog wins.
PRICES = {PROFILE: Decimal("0.02"), UPLOADS: Decimal("0.02")}
FIELDS = {
    "creators": ["run_at", "creator", "name", "followers", "videos", "likes", "fetched_at"],
    "videos": ["run_at", "creator", "video_id", "url", "text", "published_at", "views", "likes", "comments",
               "favorites", "shares", "reposts", "fetched_at"],
}
FILES = {"creators": "creators.csv", "videos": "videos.csv"}
LIST_PAGE = 20  # uploads on one page of a creator's video list
DEFAULT_VIDEOS = 20
CHINA = timezone(timedelta(hours=8))
FRESH_DAYS = 7  # on a first run, videos posted in the last 7 days are listed as new
STALE_MINUTES = 10  # numbers read longer than this before the run are marked "as of"
TITLE_LIMIT = 200  # characters of the caption kept in the CSV
SHOWN_TITLE = 60  # characters shown in the report
NAME_LIMIT = 100
# Errors that every later call would hit too, so the run stops instead of trying the next call.
STOP_CODES = {"unauthorized", "insufficient_balance", "key_budget_exceeded", "cost_cap_exceeded", "key_scope_denied",
              "account_suspended", "budget_reached"}
RETRY_STATUSES = {429, 500, 502, 503, 504}
WHITESPACE = re.compile("[\t\n\v\f\r    　]+")
MID = re.compile(r"[0-9]{1,20}")
PROFILE_URL = re.compile(r"kuaishou\.com/profile/([0-9]{1,20})(?:[/?#]|$)", re.IGNORECASE)
VIDEO_ID = re.compile(r"[0-9A-Za-z_-]{1,64}")
INTEGER = re.compile(r"-?[0-9]+")
AMOUNT = re.compile(r"[0-9]+(\.[0-9]+)?")
FORMULA_START = ("=", "+", "-", "@", "\t", "\r")

Row = Dict[str, str]

TEXT = {
    "en": {
        "title": "Kuaishou creator monitor, run {run} China time ({previous})",
        "previous": "previous run {time}",
        "first": "first run",
        "no_data": "No data yet. Run it with --creator first.",
        "creators_head": "Creators (change since their previous snapshot):",
        "columns": ("creator", "ID", "followers", "change", "videos", "change", "total likes"),
        "as_of": "(as of {time})",
        "new_head": "New videos since the previous run: {n}",
        "new_first": "Videos posted in the last {days} days: {n}",
        "video": "  {name} · posted {posted} · {views} views · {likes} likes · {comments} comments · {favorites} favorites",
        "more": "  ...and {n} more in videos.csv",
        "movers_head": "Biggest movers by views since the previous run:",
        "no_movers": "  No video gained views since the previous run.",
        "mover": "  +{views} views ({percent}) · {name} · {now} now · +{comments} comments · +{favorites} favorites",
        "first_note": "First snapshot saved. Run it again tomorrow to see new videos, the biggest movers and how "
                      "followers changed.",
    },
    "zh": {
        "title": "快手创作者监控，{run}（中国时间）运行，{previous}",
        "previous": "上次运行 {time}",
        "first": "第一次运行",
        "no_data": "还没有数据，先带上 --creator 跑一次。",
        "creators_head": "创作者（和它上一次的记录相比）：",
        "columns": ("创作者", "ID", "粉丝", "变化", "视频", "变化", "总获赞"),
        "as_of": "（数据时间 {time}）",
        "new_head": "上次运行之后的新视频：{n} 个",
        "new_first": "最近 {days} 天发布的视频：{n} 个",
        "video": "  {name} · {posted} 发布 · 播放 {views} · 点赞 {likes} · 评论 {comments} · 收藏 {favorites}",
        "more": "  ……另有 {n} 个，见 videos.csv",
        "movers_head": "和上次运行相比，播放涨得最多的视频：",
        "no_movers": "  两次运行之间没有视频的播放在涨。",
        "mover": "  播放 +{views}（{percent}）· {name} · 现在 {now} · 评论 +{comments} · 收藏 +{favorites}",
        "first_note": "第一份快照已存下。明天再跑一次，就能看到新视频、播放涨得最多的视频和粉丝变化。",
    },
}


def links(lang: str) -> Tuple[str, str]:
    prefix = "/zh" if lang == "zh" else ""
    return (f"https://okdata.online{prefix}/signup/?src={SOURCE}", f"https://okdata.online{prefix}/console/?src={SOURCE}")


class ApiError(Exception):
    def __init__(self, code: str, message: str, *, charged: Optional[bool] = False, retry: str = "no",
                 retry_after: Optional[float] = None, amount: Any = None) -> None:
        super().__init__(f"{code}: {message}")
        self.code, self.charged, self.retry, self.retry_after = code, charged, retry, retry_after
        self.amount = amount


class OutputError(Exception):
    """A CSV cannot be used: other columns, or not a writable file."""


class Okdata:
    """The two okdata calls this script needs, with safe retries and a hard spending cap."""

    def __init__(self, key: Optional[str], budget: Optional[Decimal] = None,
                 sleep: Callable[[float], None] = time.sleep) -> None:
        self.key = key
        self.budget = budget
        self.sleep = sleep
        self.spent = Decimal("0")
        self.calls = 0
        self.caps = dict(PRICES)

    def _headers(self, idempotency_key: Optional[str]) -> Dict[str, str]:
        headers = {"Accept": "application/json", "User-Agent": f"{SOURCE}/{VERSION} (python)"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        if idempotency_key:
            headers["Idempotency-Key"] = idempotency_key
        return headers

    def prices(self) -> Dict[str, Decimal]:
        """Current prices from the free catalog (no key needed); the built-in table if it cannot be read."""
        try:
            data = request_json(f"{API}/v1/catalog", self._headers(None), self.sleep)["data"]
            live = {e["id"]: dollars(e.get("maxCharge")) for e in data["endpoints"]}
            self.caps = {k: live.get(k) or v for k, v in PRICES.items()}
        except (ApiError, KeyError, TypeError, AttributeError):
            self.caps = dict(PRICES)
        return self.caps

    def call(self, endpoint: str, **params: Any) -> Dict[str, Any]:
        cap = self.caps.get(endpoint, Decimal("0"))
        if self.budget is not None and self.spent + cap > self.budget:
            raise ApiError("budget_reached", f"the next call could cost ${usd(cap)} and pass the --budget of "
                                             f"${usd(self.budget)}")
        query = urlencode({k: v for k, v in params.items() if v is not None})
        url = f"{API}/v1/{endpoint.replace('.', '/')}?{query}"
        self.calls += 1
        try:
            body = request_json(url, self._headers(str(uuid.uuid4())), self.sleep)
        except ApiError as err:
            if err.charged is True:  # keep the spend in step with the amount the API reports
                self.spent += dollars(err.amount) or Decimal("0")
            raise
        self.spent += dollars(((body.get("meta") or {}).get("billing") or {}).get("amount")) or Decimal("0")
        return body


def _http_error(exc: HTTPError) -> ApiError:
    try:
        body = json.loads(exc.read().decode("utf-8"))
    except (ValueError, OSError, http.client.HTTPException):  # not JSON, or the body was cut off
        body = None
    if isinstance(body, dict) and "code" in body:
        return ApiError(str(body["code"]), str(body.get("message")), charged=body.get("charged", False),
                        retry=str(body.get("retry", "no")), retry_after=body.get("retry_after_seconds"),
                        amount=body.get("amount"))
    return ApiError(f"http_{exc.code}", str(exc.reason), charged=None,
                    retry="yes" if exc.code in RETRY_STATUSES else "no")


def request_json(url: str, headers: Dict[str, str], sleep: Callable[[float], None] = time.sleep) -> Dict[str, Any]:
    """GET with up to 2 retries that reuse the same Idempotency-Key, so a lost answer is replayed instead of run
    twice. After a lost answer the call may still be running on the server, so a rate_limited reply is waited out."""
    retries, waits, ambiguous = 0, 0, False
    while True:
        try:
            with urlopen(Request(url, headers=headers), timeout=90) as resp:
                body = json.loads(resp.read().decode("utf-8"))
            if isinstance(body, dict) and body.get("code") == "ok":
                return body
            err = (ApiError(str(body.get("code")), str(body.get("message"))) if isinstance(body, dict)
                   else ApiError("bad_response", "unexpected answer", charged=None, retry="same_key"))
        except HTTPError as exc:
            err = _http_error(exc)
        except (OSError, ValueError, http.client.HTTPException) as exc:  # network, timeout, cut-off or non-JSON
            err = ApiError("connection_error", str(exc), charged=None, retry="same_key")
        ambiguous = ambiguous or err.charged is None
        if ambiguous and err.code == "rate_limited" and waits < 5:
            waits += 1
            sleep(_wait(err.retry_after, 1.0))
            continue
        if err.retry not in ("yes", "same_key") or retries == 2:
            if ambiguous and err.charged is False:
                err.charged = None  # an earlier attempt may still finish
            raise err
        sleep(_wait(err.retry_after, 2.0 ** retries))
        retries += 1


def _wait(value: Any, default: float) -> float:
    """Seconds to sleep: the server's hint if it is a sane number, capped at 30."""
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        return default
    return min(max(seconds, 0.0), 30.0)


def use_utf8() -> None:
    """Chinese captions in and out, also on Windows consoles and pipes."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace" if stream is sys.stderr else "strict")


def dollars(value: Any) -> Optional[Decimal]:
    """An amount from the API ("0.02", 0.02 or 1e-8) as a Decimal; None if it is not a sane amount."""
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, ValueError, TypeError):
        return None
    return amount if amount.is_finite() and amount >= 0 else None


def usd(amount: Decimal) -> str:
    """0.020 -> "0.02", 1.50 -> "1.5"."""
    return format(amount.normalize(), "f")


def charged(err: ApiError) -> str:
    return {True: "yes", False: "no"}.get(err.charged, "unknown")  # type: ignore[arg-type]


def cell(value: Any) -> Any:
    """Text that starts like a spreadsheet formula gets a leading ' so Excel shows it instead of running it."""
    return "'" + value if isinstance(value, str) and value[:1] in FORMULA_START else value


def uncell(value: str) -> str:
    return value[1:] if value[:2] in {"'" + c for c in FORMULA_START} else value


def clip(text: Any, limit: int) -> str:
    """One line, at most `limit` characters, with … where it was cut."""
    line = str(text or "").encode("utf-16", "surrogatepass").decode("utf-16", "replace")
    line = WHITESPACE.sub(" ", line).strip(" ")
    return line if len(line) <= limit else line[: limit - 1].rstrip(" ") + "…"


def whole(value: Any) -> Optional[int]:
    """A count from the API as an int; None when there is none."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:
        return None
    return int(round(value))


def number(value: Any) -> Optional[int]:
    return int(value) if value is not None and INTEGER.fullmatch(str(value)) else None


def width(text: str) -> int:
    """Columns the text takes in a terminal: Chinese characters take two."""
    return sum(2 if unicodedata.east_asian_width(ch) in ("W", "F") else 1 for ch in text)


def as_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse_time(text: str) -> Optional[datetime]:
    try:
        moment = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
    except ValueError:
        return None
    return moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)


def china(text: str, minutes: bool = True) -> str:
    """An ISO time from the API or the CSV as China time: 2026-11-23 18:05, or the date alone."""
    moment = parse_time(text)
    if moment is None:
        return "?"
    return moment.astimezone(CHINA).strftime("%Y-%m-%d %H:%M" if minutes else "%Y-%m-%d")


# --- turning answers into rows -----------------------------------------------------------------------------------

def creator_row(body: Dict[str, Any], run_at: str, mid: str) -> Row:
    item = as_dict(as_dict(body.get("data")).get("item"))
    return {"run_at": run_at, "creator": mid, "name": clip(item.get("name"), NAME_LIMIT),
            "followers": whole(item.get("followers")), "videos": whole(item.get("posts")),
            "likes": whole(item.get("likes")), "fetched_at": fetched_at(body)}


def video_rows(body: Dict[str, Any], run_at: str, mid: str) -> List[Row]:
    """One row per upload on a page of the list (newest first); ids that look different are skipped."""
    rows: List[Row] = []
    for raw in as_dict(body.get("data")).get("items") or []:
        item = as_dict(raw)
        vid = str(item.get("id") or "")
        if not VIDEO_ID.fullmatch(vid):
            continue
        metrics = as_dict(item.get("metrics"))
        rows.append({"run_at": run_at, "creator": mid, "video_id": vid,
                     "url": f"https://www.kuaishou.com/short-video/{vid}", "text": clip(item.get("text"), TITLE_LIMIT),
                     "published_at": str(item.get("published_at") or ""),
                     "views": whole(metrics.get("views")), "likes": whole(metrics.get("likes")),
                     "comments": whole(metrics.get("comments")), "favorites": whole(metrics.get("favorites")),
                     "shares": whole(metrics.get("shares")), "reposts": whole(metrics.get("reposts")),
                     "fetched_at": fetched_at(body)})
    return rows


def fetched_at(body: Dict[str, Any]) -> str:
    return str(as_dict(body.get("meta")).get("fetched_at") or "")


# --- the CSV files -----------------------------------------------------------------------------------------------

def read_table(path: Path, fields: List[str]) -> List[Row]:
    if not path.exists() or path.stat().st_size == 0:
        return []
    with path.open(newline="", encoding="utf-8-sig") as f:  # -sig: also reads a file a spreadsheet saved
        reader = csv.DictReader(f, restval="")
        if reader.fieldnames != fields:
            raise OutputError(f"{path} has other columns than this script writes; use another --out")
        return [{k: uncell(v or "") for k, v in r.items() if k in fields} for r in reader]


def check_writable(path: Path) -> None:
    """Fail before any paid call if a CSV could not be written afterwards."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and not path.is_file():
        raise OutputError(f"{path} is not a file")
    if not os.access(path if path.exists() else path.parent, os.W_OK):
        raise OutputError(f"{path} is not writable")


def append_rows(path: Path, fields: List[str], rows: List[Row]) -> None:
    """Append rows, with the header first when the file is new. Earlier rows are never rewritten."""
    if not rows:
        return
    new = not path.exists() or path.stat().st_size == 0
    if not new:
        with path.open("rb") as f:
            f.seek(-1, os.SEEK_END)
            if f.read(1) != b"\n":  # a file a spreadsheet saved without a final newline
                new_line = True
            else:
                new_line = False
    with path.open("a", newline="", encoding="utf-8") as f:
        if not new and new_line:
            f.write("\n")
        writer = csv.DictWriter(f, fieldnames=fields, lineterminator="\n")
        if new:
            writer.writeheader()
        writer.writerows({k: "" if row.get(k) is None else cell(row[k]) for k in fields} for row in rows)


def as_text(row: Dict[str, Any]) -> Row:
    """A freshly fetched row as it reads back from the CSV."""
    return {k: "" if v is None else str(v) for k, v in row.items()}


# --- the report --------------------------------------------------------------------------------------------------

def count(value: Optional[int]) -> str:
    return "?" if value is None else f"{value:,}"


def signed(now: Optional[int], before: Optional[int]) -> str:
    if now is None or before is None:
        return "?"
    return f"{now - before:+,}"


def percent(gain: int, before: int) -> str:
    if before <= 0:
        return "new"
    tenths = (gain * 1000 + before // 2) // before
    return f"+{tenths // 10}.{tenths % 10}%"


def table(rows: List[Tuple[str, ...]], right: Tuple[bool, ...]) -> List[str]:
    widths = [max(width(r[i]) for r in rows) for i in range(len(right))]
    lines = []
    for r in rows:
        cells = [(" " * (widths[i] - width(c)) + c) if right[i] else (c + " " * (widths[i] - width(c)))
                 for i, c in enumerate(r[:len(right)])]
        lines.append(("  " + "  ".join(cells) + "  " + " ".join(r[len(right):])).rstrip())
    return lines


def stale(row: Row) -> Optional[str]:
    """The China time the numbers were read, when that was well before the run (an answer from the cache)."""
    run, read = parse_time(row["run_at"]), parse_time(row["fetched_at"])
    if run is None or read is None or run - read <= timedelta(minutes=STALE_MINUTES):
        return None
    return china(row["fetched_at"])


def creator_section(creators: List[Row], current: str, names: Dict[str, str], t: Dict[str, Any]) -> List[str]:
    rows = [t["columns"]]
    latest = [r for r in creators if r["run_at"] == current]
    latest.sort(key=lambda r: -(number(r["followers"]) or 0))
    for r in latest:
        before = [e for e in creators if e["creator"] == r["creator"] and e["run_at"] < current]
        old = before[-1] if before else None
        follower_change = signed(number(r["followers"]), number(old["followers"])) if old else "-"
        video_change = signed(number(r["videos"]), number(old["videos"])) if old else "-"
        when = stale(r)
        note = (t["as_of"].format(time=when),) if when else ()
        rows.append((names.get(r["creator"], r["creator"]), r["creator"], count(number(r["followers"])),
                     follower_change, count(number(r["videos"])), video_change, count(number(r["likes"]))) + note)
    return ["", t["creators_head"]] + table(rows, (False, False, True, True, True, True, True))


def title_lines(r: Row) -> List[str]:
    return [f"    {clip(r['text'], SHOWN_TITLE)}", f"    {r['url']}"]


def new_section(videos: List[Row], current: str, previous: Optional[str], names: Dict[str, str], top: int,
                t: Dict[str, Any]) -> List[str]:
    run = parse_time(current)
    earlier = [r for r in videos if r["run_at"] < current]
    seen, known = {r["video_id"] for r in earlier}, {r["creator"] for r in earlier}

    def recent(r: Row) -> bool:
        posted = parse_time(r["published_at"])
        return bool(run and posted and run - posted <= timedelta(days=FRESH_DAYS))

    fresh = [r for r in videos if r["run_at"] == current and r["video_id"] not in seen
             and (r["creator"] in known or recent(r))]
    fresh.sort(key=lambda r: (-(number(r["views"]) or 0), r["video_id"]))
    head = t["new_head"] if previous else t["new_first"]
    lines = ["", head.format(n=len(fresh), days=FRESH_DAYS)]
    for r in fresh[:top]:
        lines.append(t["video"].format(name=names.get(r["creator"], r["creator"]), posted=china(r["published_at"]),
                                       views=count(number(r["views"])), likes=count(number(r["likes"])),
                                       comments=count(number(r["comments"])), favorites=count(number(r["favorites"]))))
        lines += title_lines(r)
    if len(fresh) > top:
        lines.append(t["more"].format(n=len(fresh) - top))
    return lines


def mover_section(videos: List[Row], current: str, previous: str, names: Dict[str, str], top: int,
                  t: Dict[str, Any]) -> List[str]:
    before = {r["video_id"]: r for r in videos if r["run_at"] == previous}
    movers = []
    for r in (r for r in videos if r["run_at"] == current and r["video_id"] in before):
        now, old = number(r["views"]), number(before[r["video_id"]]["views"])
        if now is not None and old is not None and now > old:
            movers.append((now - old, old, r, before[r["video_id"]]))
    movers.sort(key=lambda m: (-m[0], m[2]["video_id"]))
    lines = ["", t["movers_head"]]
    if not movers:
        lines.append(t["no_movers"])
    for gain, old, r, b in movers[:top]:
        lines.append(t["mover"].format(views=f"{gain:,}", percent=percent(gain, old),
                                       name=names.get(r["creator"], r["creator"]), now=count(number(r["views"])),
                                       comments=gain_of(r, b, "comments"), favorites=gain_of(r, b, "favorites")))
        lines += title_lines(r)
    return lines


def gain_of(now: Row, before: Row, field: str) -> str:
    a, b = number(now[field]), number(before[field])
    return "?" if a is None or b is None else f"{a - b:,}"


def report(tables: Dict[str, List[Row]], top: int, lang: str = "en") -> str:
    """How each creator's numbers moved, the new videos, and the videos that gained the most views."""
    t = TEXT[lang]
    creators, videos = tables["creators"], tables["videos"]
    runs = sorted({r["run_at"] for r in creators + videos})
    if not runs:
        return t["no_data"] + "\n"
    current = runs[-1]
    previous = runs[-2] if len(runs) > 1 else None
    names = {r["creator"]: r["name"] for r in creators if r["name"]}
    when = t["previous"].format(time=china(previous)) if previous else t["first"]
    lines = [t["title"].format(run=china(current), previous=when)]
    lines += creator_section(creators, current, names, t)
    lines += new_section(videos, current, previous, names, top, t)
    if previous:
        lines += mover_section(videos, current, previous, names, top, t)
    else:
        lines += ["", t["first_note"]]
    return "\n".join(lines) + "\n"


# --- the command -------------------------------------------------------------------------------------------------

def hint(code: str, lang: str) -> str:
    sign_up, console = links(lang)
    return {
        "unauthorized": f"Check OKDATA_API_KEY, or get a key at {sign_up}",
        "insufficient_balance": f"Top up at {console} and run again.",
        "key_budget_exceeded": f"This key reached the spending limit set for it at {console}",
        "budget_reached": "Stopped at --budget.",
        "cost_cap_exceeded": "The account reached its daily spending allowance; it resets at the next UTC day.",
        "not_found": "Kuaishou has no public account with this ID.",
    }.get(code, "")


def plan_cost(caps: Dict[str, Decimal], creators: int, videos: int) -> Decimal:
    pages = -(-videos // LIST_PAGE) if videos else 0
    return creators * (caps[PROFILE] + pages * caps[UPLOADS])


def watch(ok: Okdata, mid: str, run_at: str, videos: int, paths: Dict[str, Path], tables: Dict[str, List[Row]],
          lang: str) -> Tuple[int, int, bool]:
    """One creator: profile, then pages of newest uploads. Rows are saved right after the calls that filled them.
    Returns (calls that worked, calls that failed, stopped)."""
    good = bad = 0

    def attempt(what: str, endpoint: str, **params: str) -> Optional[Dict[str, Any]]:
        nonlocal good, bad
        try:
            body = ok.call(endpoint, **params)
            good += 1
            return body
        except ApiError as err:
            bad += 1
            print(f"{mid} {what}: {err} (charged: {charged(err)}). {hint(err.code, lang)}".rstrip(), file=sys.stderr)
            if err.code in STOP_CODES:
                raise
            return None

    body = attempt("profile", PROFILE, id=mid)
    if body is not None:
        row = creator_row(body, run_at, mid)
        append_rows(paths["creators"], FIELDS["creators"], [row])
        tables["creators"].append(as_text(row))
        print(f"{mid} {row['name']}: {count(row['followers'])} followers", file=sys.stderr)
    rows: List[Row] = []
    cursor: Optional[str] = None
    while videos and len(rows) < videos:
        page = attempt("uploads", UPLOADS, id=mid, sort="latest", cursor=cursor)
        if page is None:
            break
        seen = {r["video_id"] for r in rows}
        rows += [r for r in video_rows(page, run_at, mid) if r["video_id"] not in seen]
        cursor = as_dict(page.get("page")).get("next_cursor")
        if not cursor:
            break
    rows = rows[:videos]
    append_rows(paths["videos"], FIELDS["videos"], rows)
    tables["videos"] += [as_text(r) for r in rows]
    if videos:
        print(f"{mid}: {len(rows)} of its newest videos", file=sys.stderr)
    return good, bad, False


def run(args: argparse.Namespace, ok: Okdata, now: Callable[[], datetime]) -> int:
    out = Path(args.out)
    paths = {kind: out / name for kind, name in FILES.items()}
    tables = {kind: read_table(paths[kind], FIELDS[kind]) for kind in FILES}  # refuses a foreign CSV up front
    if args.report_only:
        sys.stdout.write(report(tables, args.top, args.lang))
        return 0
    caps = ok.prices()
    most = plan_cost(caps, len(args.creator), args.videos)
    calls = len(args.creator) * (1 + (-(-args.videos // LIST_PAGE) if args.videos else 0))
    print(f"plan: {len(args.creator)} creator(s), {args.videos} newest videos each; at most {calls} call(s), "
          f"${usd(most)}", file=sys.stderr)
    for kind in FILES:
        print(f"  appends to {paths[kind]}", file=sys.stderr)
    if args.dry_run:
        return 0
    if most > args.budget:
        print(f"over the --budget of ${usd(args.budget)}; raise it or watch fewer creators or videos", file=sys.stderr)
        return 3
    if not ok.key:
        print(f"OKDATA_API_KEY is not set. Get a key at {links(args.lang)[0]}", file=sys.stderr)
        return 2
    for kind in FILES:
        check_writable(paths[kind])
    run_at = utc_text(now())
    good = bad = 0
    try:
        for mid in args.creator:
            g, b, _ = watch(ok, mid, run_at, args.videos, paths, tables, args.lang)
            good, bad = good + g, bad + b
    except ApiError:
        print(f"spent ${usd(ok.spent)} on {ok.calls} call(s)", file=sys.stderr)
        return 1
    if good:
        sys.stdout.write(report(tables, args.top, args.lang))
    print(f"spent ${usd(ok.spent)} on {ok.calls} call(s)", file=sys.stderr)
    if not good:
        return 1
    return 4 if bad else 0


def creator(value: str) -> str:
    """A numeric creator ID or a kuaishou.com/profile link, as the ID."""
    text = value.strip()
    if MID.fullmatch(text):
        return str(int(text))
    found = PROFILE_URL.search(text)
    if found:
        return str(int(found.group(1)))
    raise argparse.ArgumentTypeError(f"not a Kuaishou creator ID or kuaishou.com/profile link: {value!r}")


def money(value: str) -> Decimal:
    if not AMOUNT.fullmatch(value.strip()):
        raise argparse.ArgumentTypeError(f"not an amount in USD: {value!r}")
    return Decimal(value.strip())


def between(low: int, high: int) -> Callable[[str], int]:
    def whole_number(value: str) -> int:
        if not re.fullmatch(r"[0-9]+", value.strip()) or not low <= int(value) <= high:
            raise argparse.ArgumentTypeError(f"must be {low} to {high}")
        return int(value)
    return whole_number


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        allow_abbrev=False,
        description="Track Kuaishou creators and their newest videos: followers, new uploads, views, likes, "
                    "comments and favorites over time (okdata API, $0.02 per call).")
    p.add_argument("--creator", action="append", type=creator, metavar="ID",
                   help="a creator's numeric ID or kuaishou.com/profile link (repeat for more)")
    p.add_argument("--videos", type=between(0, 100), default=DEFAULT_VIDEOS, metavar="N",
                   help=f"newest videos to record per creator, one call per {LIST_PAGE} (default {DEFAULT_VIDEOS})")
    p.add_argument("--out", default="data", metavar="DIR", help="folder for the CSV files (default data)")
    p.add_argument("--top", type=between(1, 100), default=5, metavar="N",
                   help="new videos and movers to list (default 5)")
    p.add_argument("--budget", type=money, default=Decimal("0.5"), metavar="USD",
                   help="refuse runs that could cost more (USD, default 0.5)")
    p.add_argument("--lang", choices=tuple(TEXT), default="en", help="language of the report: en or zh (default en)")
    p.add_argument("--dry-run", action="store_true", help="print the plan and the most it can cost, then stop")
    p.add_argument("--report-only", action="store_true",
                   help="print the report from the saved CSVs without calling anything")
    args = p.parse_args(argv)
    if not (args.creator or args.report_only):
        p.error("give at least one --creator")
    args.creator = list(dict.fromkeys(args.creator or []))
    return args


def main(argv: Optional[List[str]] = None,
         now: Callable[[], datetime] = lambda: datetime.now(timezone.utc)) -> int:
    use_utf8()
    args = parse_args(argv)
    ok = Okdata(os.environ.get("OKDATA_API_KEY", "").strip() or None, budget=args.budget)
    try:
        return run(args, ok, now)
    except (OutputError, OSError) as err:
        print(f"error: {err}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
