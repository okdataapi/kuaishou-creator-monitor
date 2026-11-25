# kuaishou-creator-monitor: daily snapshots of Kuaishou creators and their videos, in a CSV

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/okdataapi/kuaishou-creator-monitor/blob/main/kuaishou_creator_monitor.ipynb)

[中文说明](#中文说明)

Track a few Kuaishou (快手) creators and their newest videos, day by day: **followers**, **video count** and **total likes** for each creator, plus the **views, likes, comments, favorites, shares and reposts** of their newest uploads. Every run adds one row per creator to `creators.csv` and one row per video to `videos.csv`, then prints a short report: how the follower numbers moved since the previous run, which videos were uploaded since then, and which gained the most views. One Python file, standard library only.

Part of [okdata](https://okdata.online/?src=gh-kuaishou-creator-monitor): Chinese social media data in English, for people and AI agents. No Kuaishou account, no Chinese phone number, no cookies, no browser automation. Run it by hand, from cron, or let the included GitHub Action take a snapshot every morning.

中文：每天记一遍关注的快手创作者：粉丝数、作品数、总获赞，以及最新视频的播放、点赞、评论、收藏和转发数。每次运行后 `creators.csv` 加创作者的一行，`videos.csv` 加视频的若干行，再打一份报告：粉丝和上次比怎么变的、有哪些新视频、哪些视频播放涨得最快。一个 Python 文件，只用标准库，本机跑、定时跑或让 GitHub Action 每天早上自动跑都行。

## Quick start

```bash
export OKDATA_API_KEY=okd_...  # get a key at okdata.online (free trial: $0.10 of free credit)
python3 monitor.py --creator 147812957 --creator 957714520 --creator 122239211 --creator 40300058
```

Saves the snapshot to `data/creators.csv` and `data/videos.csv`, then prints a report:

```console
Kuaishou creator monitor, run 2026-11-25 09:55 China time (first run)

Creators (change since their previous snapshot):
  creator                             ID         followers  change  videos  change  total likes
  面点小刚美食（每天下午两点半直播）  147812957  1,500,350       -   3,962       -    7,134,461
  薇姐美食                            957714520  1,231,929       -   6,203       -    4,471,932
  快手美食                            40300058   1,228,387       -   1,063       -    5,390,076
  农村二妮美食                        122239211  1,160,134       -   1,029       -    9,504,277

Videos posted in the last 7 days: 15
  农村二妮美食 · posted 2026-11-19 16:07 · 506,249 views · 4,521 likes · 766 comments · 1,041 favorites
    这回屋快装修好了家人们你看怎么样，再有几天就能住了，让俺大大和妈妈暖和的过冬 #记录生活 #家乡美食
    https://www.kuaishou.com/short-video/3x7hb7t6cej23s9
  农村二妮美食 · posted 2026-11-20 16:04 · 418,370 views · 3,853 likes · 574 comments · 734 favorites
    家人们你看好吧，这个红亮呀非得去乐乐妈妈家看看灯，去到又麻烦嫂子了 #记录真实生活
    https://www.kuaishou.com/short-video/3xi6v62biaaq4x9
  农村二妮美食 · posted 2026-11-21 16:16 · 368,827 views · 3,408 likes · 611 comments · 891 favorites
    把燕麦片打碎做馒头真香，家人们没事你也做做尝尝，明早八点都来哈 #记录生活 #馒头
    https://www.kuaishou.com/short-video/3xmwh562bam5rf2
  农村二妮美食 · posted 2026-11-21 12:26 · 158,299 views · 1,132 likes · 216 comments · 246 favorites
    家人们咱家燕麦片终于来喽，明天早上八点都来哈，俺熬燕麦糊豆你喝
    https://www.kuaishou.com/short-video/3x4ngn2x3p39h8i
  薇姐美食 · posted 2026-11-23 17:47 · 91,258 views · 781 likes · 28 comments · 899 favorites
    #杂粮玉米大饼
    https://www.kuaishou.com/short-video/3xn5ardd89a685i
  ...and 10 more in videos.csv

First snapshot saved. Run it again tomorrow to see new videos, the biggest movers and how followers changed.
```

**How much**: $0.02 per call; per creator one call for the profile and one per page of about 20 uploads. Four creators with their 20 newest videos each is 8 calls, $0.16. Run it once a day: the API may answer a repeat within a few hours from its cache, and `fetched_at` says when the numbers were read.

**Where the data comes from**: the okdata API ([okdata.online](https://okdata.online/?src=gh-kuaishou-creator-monitor), not affiliated with Kuaishou). The API key goes in the `OKDATA_API_KEY` environment variable. A new key comes with $0.10 of free credit.

**An actual run**: the report above was generated from one real run (8 calls, $0.16); the CSVs it saved are in [`examples/`](examples/).

## Options

```bash
python3 monitor.py --creator 147812957 --creator 957714520 --lang zh
python3 monitor.py --creator https://www.kuaishou.com/profile/147812957 --videos 40 --dry-run
python3 monitor.py --report-only --lang zh
```

- `--creator ID`: a creator's numeric ID (the number after `kuaishou.com/profile/` in the profile link) or the full link. Repeat for each creator you want to follow.
- `--videos N`: newest videos to record per creator, one call per 20 (default 20, max 100).
- `--out DIR`: folder for the CSV files (default `data`).
- `--top N`: new videos and movers to list in the report (default 5).
- `--lang en|zh`: language of the report (default `en`).
- `--budget USD`: refuse runs that could cost more (default 0.5).
- `--dry-run`: print the plan and the most it can cost, then stop.
- `--report-only`: print the report from the saved CSVs without calling anything.

## The CSVs

**`creators.csv`**: one row per creator per run, with the numbers as of that run.

| Column | Meaning |
|--------|---------|
| `run_at` | When this run happened (UTC, ISO 8601) |
| `creator` | The creator's numeric ID |
| `name` | Display name at snapshot time |
| `followers` | Follower count |
| `videos` | Total video count (posts) |
| `likes` | Total likes the creator has received |
| `fetched_at` | When these numbers were read from Kuaishou (a cached profile stays the same as an earlier run's) |

**`videos.csv`**: one row per video per run.

| Column | Meaning |
|--------|---------|
| `run_at` | When this run happened |
| `creator` | The creator's ID |
| `video_id` | The video's ID |
| `url` | Direct link to the video |
| `text` | Caption at snapshot time (Kuaishou videos have no separate title; up to 200 characters) |
| `published_at` | When the video was posted (UTC, ISO 8601) |
| `views` | View count |
| `likes` | Like count |
| `comments` | Comment count |
| `favorites` | Favorite count (收藏) |
| `shares` | Share count |
| `reposts` | Repost count |
| `fetched_at` | When these numbers were read |

Cells beginning with `=`, `+`, `-` or `@` are prefixed with `'` so spreadsheets show them instead of treating them as formulas.

A later run appends new rows; earlier rows are never changed.

## Tests

```bash
python3 -m unittest discover -s tests
```

The tests run against a local mock of the API (no network, no cost) and check that the saved [`examples/`](examples/) are what the tool generates from that data.

## Run it daily with a GitHub Action

Fork this repository, then go to **Settings → Secrets and variables → Actions → Variables** and add:

- `CREATORS`: space-separated creator IDs or kuaishou.com/profile links of the creators to follow, e.g. `147812957 957714520`
- `VIDEOS`: newest videos to record per creator (optional; default 20)
- `REPORT_LANG`: `en` or `zh` (optional; default `en`)

Under **Secrets**, add `OKDATA_API_KEY` with your key. The workflow runs every morning at 00:41 UTC (08:41 China time) and commits the updated CSVs back to the `data/` folder. Without a key it skips quietly. If you are tracking competitors, consider making the repository private.

## Run it in Colab

Open [`kuaishou_creator_monitor.ipynb`](kuaishou_creator_monitor.ipynb) in Colab or Kaggle: [![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/okdataapi/kuaishou-creator-monitor/blob/main/kuaishou_creator_monitor.ipynb)

Pick the creators to follow and run. It prints the report, the data as a table, and a chart of views.

## Let AI use it directly

The same Kuaishou endpoints are also available through okdata's remote MCP server (`https://api.okdata.online/mcp`) for Claude Code, Cursor, Dify and other agents, so you can ask "how is 薇姐美食's latest video doing on Kuaishou?" or "which of the creators I follow gained the most followers this week?" and have Claude build the report from live data. Setup: [okdata.online/mcp](https://okdata.online/mcp/?src=gh-kuaishou-creator-monitor).

## Notes

- A sample project by [okdata](https://okdata.online/?src=gh-kuaishou-creator-monitor), not affiliated with Kuaishou. The script only calls the okdata API.
- Public creators and public counts only. Use the data to study content and trends, not to build profiles of people.

---

## 中文说明

每天记一遍关注的快手创作者，把**粉丝数**、**作品数**、**总获赞**，以及最新视频的**播放量、点赞、评论、收藏、分享和转发数**存进 CSV，每次运行后打一份简短报告：粉丝和上次比怎么变的、有哪些新视频、哪些视频播放涨得最快。一个 Python 文件，只用标准库。

[okdata](https://okdata.online/zh/?src=gh-kuaishou-creator-monitor) 的示例项目（社交媒体数据的英文 API，给人和 AI 用）。不用快手账号、不用中国手机号、不用 Cookie、不用浏览器自动化。本机手动跑、定时任务跑，或让附带的 GitHub Action 每天早上自动跑一次。

## 快速开始

```bash
export OKDATA_API_KEY=okd_...  # 在 okdata.online 注册拿 Key，免费试用（$0.10 额度）
python3 monitor.py --creator 147812957 --creator 957714520 --creator 122239211 --creator 40300058 --lang zh
```

把快照存进 `data/creators.csv` 和 `data/videos.csv`，再打一份报告：

```console
快手创作者监控，2026-11-25 09:55（中国时间）运行，第一次运行

创作者（和它上一次的记录相比）：
  创作者                              ID              粉丝  变化   视频  变化     总获赞
  面点小刚美食（每天下午两点半直播）  147812957  1,500,350     -  3,962     -  7,134,461
  薇姐美食                            957714520  1,231,929     -  6,203     -  4,471,932
  快手美食                            40300058   1,228,387     -  1,063     -  5,390,076
  农村二妮美食                        122239211  1,160,134     -  1,029     -  9,504,277

最近 7 天发布的视频：15 个
  农村二妮美食 · 2026-11-19 16:07 发布 · 播放 506,249 · 点赞 4,521 · 评论 766 · 收藏 1,041
    这回屋快装修好了家人们你看怎么样，再有几天就能住了，让俺大大和妈妈暖和的过冬 #记录生活 #家乡美食
    https://www.kuaishou.com/short-video/3x7hb7t6cej23s9
  农村二妮美食 · 2026-11-20 16:04 发布 · 播放 418,370 · 点赞 3,853 · 评论 574 · 收藏 734
    家人们你看好吧，这个红亮呀非得去乐乐妈妈家看看灯，去到又麻烦嫂子了 #记录真实生活
    https://www.kuaishou.com/short-video/3xi6v62biaaq4x9
  农村二妮美食 · 2026-11-21 16:16 发布 · 播放 368,827 · 点赞 3,408 · 评论 611 · 收藏 891
    把燕麦片打碎做馒头真香，家人们没事你也做做尝尝，明早八点都来哈 #记录生活 #馒头
    https://www.kuaishou.com/short-video/3xmwh562bam5rf2
  农村二妮美食 · 2026-11-21 12:26 发布 · 播放 158,299 · 点赞 1,132 · 评论 216 · 收藏 246
    家人们咱家燕麦片终于来喽，明天早上八点都来哈，俺熬燕麦糊豆你喝
    https://www.kuaishou.com/short-video/3x4ngn2x3p39h8i
  薇姐美食 · 2026-11-23 17:47 发布 · 播放 91,258 · 点赞 781 · 评论 28 · 收藏 899
    #杂粮玉米大饼
    https://www.kuaishou.com/short-video/3xn5ardd89a685i
  ……另有 10 个，见 videos.csv

第一份快照已存下。明天再跑一次，就能看到新视频、播放涨得最多的视频和粉丝变化。
```

**价格**：每次调用 $0.02；每个创作者一次 profile 调用，再加上每页约 20 个作品一次 uploads 调用。4 个创作者各拿最新 20 个视频，8 次调用，$0.16。建议一天跑一次：几小时内重复的请求可能直接用缓存回答，`fetched_at` 写明数字是什么时候读的。

**数据来源**：okdata API（[okdata.online/zh](https://okdata.online/zh/?src=gh-kuaishou-creator-monitor)，和快手官方无关）。API Key 放在 `OKDATA_API_KEY` 环境变量里。新 Key 免费试用（$0.10 额度）。

**真实运行**：上面的报告从一次真实运行生成（8 次调用，$0.16）；存下的 CSV 在 [`examples/`](examples/)。

## 选项

```bash
python3 monitor.py --creator 147812957 --creator 957714520 --lang zh
python3 monitor.py --creator https://www.kuaishou.com/profile/147812957 --videos 40 --dry-run
python3 monitor.py --report-only --lang zh
```

- `--creator ID`：创作者的数字 ID（主页链接 `kuaishou.com/profile/` 后面的数字）或完整链接。每个要关注的创作者重复一次。
- `--videos N`：每个创作者记录最新几个视频，每 20 个一次调用（默认 20，最多 100）。
- `--out DIR`：CSV 文件的文件夹（默认 `data`）。
- `--top N`：报告里列出几个新视频和涨得最快的视频（默认 5）。
- `--lang en|zh`：报告语言（默认 `en`）。
- `--budget USD`：拒绝可能超过这个花费的运行（默认 0.5）。
- `--dry-run`：打印计划和最多会花多少钱，然后停下。
- `--report-only`：从已保存的 CSV 打印报告，不调用任何接口。

## CSV 文件

**`creators.csv`**：每个创作者每次运行一行，记录那次运行时的数字。

| 列 | 含义 |
|----|------|
| `run_at` | 这次运行的时间（UTC，ISO 8601） |
| `creator` | 创作者的数字 ID |
| `name` | 快照时的显示名称 |
| `followers` | 粉丝数 |
| `videos` | 总作品数（posts） |
| `likes` | 创作者收到的总获赞数 |
| `fetched_at` | 这些数字从快手读取的时间（缓存的 profile 和上一次运行的时间一样） |

**`videos.csv`**：每个视频每次运行一行。

| 列 | 含义 |
|----|------|
| `run_at` | 这次运行的时间 |
| `creator` | 创作者的 ID |
| `video_id` | 视频 ID |
| `url` | 视频链接 |
| `text` | 快照时的作品文案（快手视频没有单独的标题；最多 200 字符） |
| `published_at` | 视频发布时间（UTC，ISO 8601） |
| `views` | 播放量 |
| `likes` | 点赞数 |
| `comments` | 评论数 |
| `favorites` | 收藏数 |
| `shares` | 分享数 |
| `reposts` | 转发数 |
| `fetched_at` | 这些数字读取的时间 |

以 `=`、`+`、`-` 或 `@` 开头的格子会加一个 `'` 前缀，这样电子表格软件会显示它们而不是当成公式运行。

后续运行追加新行；之前的行不会改变。

## 测试

```bash
python3 -m unittest discover -s tests
```

测试用本地的 API mock 运行（不走网络，不花钱），检查保存的 [`examples/`](examples/) 是不是工具从那些数据生成的。

## 用 GitHub Action 每天自动跑

Fork 这个仓库，然后去 **Settings → Secrets and variables → Actions → Variables** 添加：

- `CREATORS`：空格分隔的创作者 ID 或 kuaishou.com/profile 链接，比如 `147812957 957714520`
- `VIDEOS`：每个创作者记录最新几个视频（可选，默认 20）
- `REPORT_LANG`：`en` 或 `zh`（可选，默认 `en`）

在 **Secrets** 下添加 `OKDATA_API_KEY`，填你的 Key。工作流每天早上 00:41 UTC（中国时间 08:41）运行一次，把更新后的 CSV 提交回 `data/` 文件夹。没配 Key 的话这个任务会直接跳过，不会报错。盯竞品的话，建议把仓库设成私有。

## 在 Colab 里跑

在 Colab 或 Kaggle 里打开 [`kuaishou_creator_monitor.ipynb`](kuaishou_creator_monitor.ipynb)：[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/okdataapi/kuaishou-creator-monitor/blob/main/kuaishou_creator_monitor.ipynb)

选要关注的创作者，然后运行。它会打印报告、数据表格和播放量的图表。

## 让 AI 直接用

同样的快手接口也可以通过 okdata 的远程 MCP（`https://api.okdata.online/mcp`）接进 Claude Code、Cursor、Dify，直接问「薇姐美食最新视频在快手表现怎么样？」「我关注的创作者里这周谁涨粉最多？」。接入方法见 [okdata.online/zh/mcp](https://okdata.online/zh/mcp/?src=gh-kuaishou-creator-monitor)。

## 说明

- 这是 [okdata](https://okdata.online/zh/?src=gh-kuaishou-creator-monitor) 的示例项目，和快手官方无关，脚本只调用 okdata 的接口。
- 只用公开创作者和公开的数字。请用来研究内容和趋势，不要用来给人建档案。

## License

MIT, see [LICENSE](LICENSE).
