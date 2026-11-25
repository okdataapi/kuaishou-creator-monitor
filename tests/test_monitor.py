"""Runs monitor.py against a local mock of the okdata API that answers with the real data saved in examples/.
No network, no real key."""
from __future__ import annotations

import csv
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parent / "examples"
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))
os.environ["NO_PROXY"] = "*"

import monitor as tool  # noqa: E402
from mock_okdata import TEST_KEY, MockOkdata, error, ok  # noqa: E402


def rows(name: str) -> list:
    with (EXAMPLES / name).open(encoding="utf-8") as f:
        return [{k: tool.uncell(v) for k, v in r.items()} for r in csv.DictReader(f)]


CREATORS, VIDEOS = rows("creators.csv"), rows("videos.csv")
MIDS = [r["creator"] for r in CREATORS]
RUN = datetime.fromisoformat(CREATORS[0]["run_at"].replace("Z", "+00:00"))
LATER = RUN + timedelta(days=1)


def n(value: str):
    return int(value) if value else None


class MonitorTest(unittest.TestCase):
    def setUp(self) -> None:
        self.bump = 0  # views added to every video, to stand in for a day later
        self.api = MockOkdata({"/v1/kuaishou/users/get": self.profile,
                               "/v1/kuaishou/users/videos/list": self.uploads})
        tool.API = self.api.url
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "data"

    def tearDown(self) -> None:
        self.api.close()
        self.tmp.cleanup()

    def profile(self, q: dict) -> tuple:
        r = next((r for r in CREATORS if r["creator"] == q["id"]), None)
        if r is None:
            return 404, error("not_found")
        item = {"id": r["creator"], "name": r["name"], "followers": n(r["followers"]) + self.bump,
                "posts": n(r["videos"]), "likes": n(r["likes"])}
        return 200, ok(tool.PROFILE, item=item, amount="0.02")

    def uploads(self, q: dict) -> tuple:
        mine = [r for r in VIDEOS if r["creator"] == q["id"]]
        start = int(q.get("cursor") or 0)
        items = [{"id": r["video_id"], "url": r["url"], "type": "video", "text": r["text"],
                  "published_at": r["published_at"],
                  "metrics": {k: n(r[k]) + (self.bump if k == "views" else 0)
                              for k in ("views", "likes", "comments", "favorites", "shares", "reposts")}}
                 for r in mine[start:start + 10]]  # 10 per page here, so paging is exercised
        more = str(start + 10) if start + 10 < len(mine) else None
        return 200, ok(tool.UPLOADS, items=items, next_cursor=more, amount="0.02")

    def run_tool(self, *argv: str, key: str = TEST_KEY, now: datetime = RUN, out: Path = None) -> tuple:
        os.environ["OKDATA_API_KEY"] = key
        o, e = io.StringIO(), io.StringIO()
        with redirect_stdout(o), redirect_stderr(e):
            code = tool.main([*argv, "--out", str(out or self.out)], now=lambda: now)
        return code, o.getvalue(), e.getvalue()

    def args(self) -> list:
        return [a for m in MIDS for a in ("--creator", m)]

    def test_saved_reports_match_the_saved_csvs(self) -> None:
        for lang, name in (("en", "report-en.txt"), ("zh", "report-zh.txt")):
            code, out, _ = self.run_tool("--report-only", "--lang", lang, key="", out=EXAMPLES)
            self.assertEqual(code, 0)
            self.assertEqual(out, (EXAMPLES / name).read_text(encoding="utf-8"))
        self.assertEqual(self.api.requests, [])

    def test_a_run_saves_the_same_rows_as_the_real_run(self) -> None:
        code, out, log = self.run_tool(*self.args())
        self.assertEqual(code, 0, log)
        saved = [{k: v for k, v in r.items() if k != "fetched_at"} for r in tool.read_table(
            self.out / "videos.csv", tool.FIELDS["videos"])]
        self.assertEqual(saved, [{k: v for k, v in r.items() if k != "fetched_at"} for r in VIDEOS])
        self.assertEqual(len(self.api.paid()), len(MIDS) * 3)  # profile + 2 mock pages of 10
        self.assertTrue(all(r["headers"].get("idempotency-key") for r in self.api.paid()))
        self.assertTrue(all(r["query"].get("sort") == "latest" for r in self.api.paid() if "videos" in r["path"]))
        self.assertTrue(all("okd_" not in r["path"] + str(r["query"]) for r in self.api.paid()))
        self.assertIn(f"spent ${tool.usd(sum(tool.PRICES[tool.UPLOADS] for _ in self.api.paid()))}", log)

    def test_the_second_day_reports_movers(self) -> None:
        self.run_tool(*self.args())
        self.bump = 1000
        code, out, log = self.run_tool(*self.args(), now=LATER)
        self.assertEqual(code, 0, log)
        self.assertIn("Biggest movers by views since the previous run:", out)
        self.assertIn("+1,000 views", out)
        self.assertIn("New videos since the previous run: 0", out)
        self.assertIn("+1,000", out.splitlines()[4])  # followers moved too
        self.assertEqual(len(tool.read_table(self.out / "creators.csv", tool.FIELDS["creators"])), 2 * len(MIDS))

    def test_dry_run_needs_no_key_and_calls_nothing_paid(self) -> None:
        code, _, log = self.run_tool(*self.args(), "--dry-run", key="")
        self.assertEqual(code, 0, log)
        self.assertEqual(self.api.paid(), [])
        self.assertIn(f"at most {len(MIDS) * 2} call(s), $0.16", log)

    def test_over_budget_calls_nothing(self) -> None:
        code, _, log = self.run_tool(*self.args(), "--budget", "0.1")
        self.assertEqual(code, 3)
        self.assertEqual(self.api.paid(), [])

    def test_bad_key_stops_the_run(self) -> None:
        code, out, log = self.run_tool(*self.args(), key="okd_wrong")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("unauthorized", log)
        self.assertEqual(len(self.api.paid()), 1)

    def test_missing_key(self) -> None:
        code, _, log = self.run_tool(*self.args(), key="")
        self.assertEqual(code, 2)
        self.assertIn("OKDATA_API_KEY is not set", log)

    def test_unknown_creator_is_reported_and_the_rest_saved(self) -> None:
        code, _, log = self.run_tool("--creator", "1", "--creator", MIDS[0], "--videos", "1")
        self.assertEqual(code, 4, log)
        self.assertIn("1 profile: not_found", log)
        self.assertEqual(len(tool.read_table(self.out / "creators.csv", tool.FIELDS["creators"])), 1)

    def test_foreign_csv_is_refused_before_any_paid_call(self) -> None:
        self.out.mkdir(parents=True)
        (self.out / "videos.csv").write_text("a,b\n1,2\n", encoding="utf-8")
        code, _, log = self.run_tool(*self.args())
        self.assertEqual(code, 1)
        self.assertIn("other columns", log)
        self.assertEqual(self.api.paid(), [])


class UnitTest(unittest.TestCase):
    def test_creators(self) -> None:
        self.assertEqual(tool.creator("147812957"), "147812957")
        self.assertEqual(tool.creator("https://www.kuaishou.com/profile/147812957?fid=1"), "147812957")
        self.assertEqual(tool.creator("kuaishou.com/profile/40300058"), "40300058")
        for bad in ("", "abc", "https://www.kuaishou.com/short-video/3x4wqx7furmfbte"):
            with self.assertRaises(Exception):
                tool.creator(bad)

    def test_real_sample_answers(self) -> None:
        sample = json.loads((HERE / "fixtures" / "ks-sample.json").read_text(encoding="utf-8"))
        row = tool.creator_row(sample["user"], "2026-11-25T01:55:00Z", "147812957")
        self.assertEqual((row["followers"], row["videos"], row["likes"]), (1500350, 3962, 7134461))
        videos = tool.video_rows(sample["videos"], "2026-11-25T01:55:00Z", "147812957")
        self.assertEqual([v["video_id"] for v in videos], ["3x4wqx7furmfbte", "3xs9dfdpb6szjha"])
        self.assertEqual((videos[0]["views"], videos[0]["comments"], videos[0]["favorites"]), (5303, 30, 74))
        self.assertTrue(videos[1]["text"].startswith("面粉沾满木盆"))

    def test_csv_is_safe_for_spreadsheets(self) -> None:
        self.assertEqual(tool.cell("=SUM(A1)"), "'=SUM(A1)")
        self.assertEqual(tool.uncell("'=SUM(A1)"), "=SUM(A1)")

    def test_numbers(self) -> None:
        self.assertEqual([tool.percent(g, b) for g, b in ((1, 3), (5, 1000), (1, 0))], ["+33.3%", "+0.5%", "new"])
        self.assertEqual(tool.signed(10, 12), "-2")
        self.assertEqual(tool.china("2026-11-23T10:00:00Z"), "2026-11-23 18:00")


if __name__ == "__main__":
    unittest.main()
