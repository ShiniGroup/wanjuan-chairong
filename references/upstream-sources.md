# 上游清单：每个源型靠谁、怎么跟随升级

> 万卷源自己只路由和归一。这张表登记所有被委托的上游：**repo、安装方式、跟随方式、责任范围、我们从它那借了什么设计**。
> 维护规则：① 上游换首选 → 改本表一行，不改代码；② 每季度或出问题时跑一次"版本核对"（见文末）；③ 引用必须留名——借鉴的设计点在下表标注来源。

## 一、skill 型上游（跟随方式：零成本自动跟随 —— 每次调用读的是上游当前版 SKILL.md）

| 上游 | 责任范围 | 来源/安装 | 本地状态 | 借用的设计 |
|---|---|---|---|---|
| `baoyu-youtube-transcript` | YouTube 字幕+封面+章节+说话人 | `jimliu/baoyu-skills@baoyu-youtube-transcript`（skills.sh 23.2K 装） | ✅ 已装 `~/.agents/skills/` | 封面随字幕一并下载；多语言字幕优先级 |
| `baoyu-url-to-markdown` | 通用网页→md（Chrome CDP + defuddle 系 adapter：X/YouTube/HN） | `jimliu/baoyu-skills@baoyu-url-to-markdown`（31K 装） | ✅ 已装 | defuddle 剥正文（实测省 ~70% 上下文）；`.md` 链接别过它 |
| `baoyu-danger-x-to-markdown` | X/Twitter 备选 | 同上仓库 | ✅ 已装 | 逆向 API 需用户确认 |
| `podcast-transcript` | 播客逐字稿（本机旧链，备选） | 本机已装 | ✅ 已装 | 多源确定性解析思路 |
| `xhs-extract` | 小红书单帖正文/图/视频转录 | 本机已装 | ✅ 已装 | 扫码登录通道（登录态不绕，请用户扫码） |
| `douyin-collect` | 抖音搜索/数据向 | 本机已装 | ✅ 已装 | 视频正文走 ASR，不走它的采集链 |

## 二、npx skills 托管上游（跟随方式：`npx skills update` 批量升级）

| 上游 | 责任范围 | 安装命令 | 登记版本 | 借用的设计 |
|---|---|---|---|---|
| `podcast-transcript-txt` | 播客/小宇宙/Apple/音频直链：A→B→C→D 确定性降级 | `npx skills add KingJing1/podcast-transcript-txt-skill` | ✅ 已装 2026-11-23 | **核心借鉴**：确定性降级链、`meta.json.attempts[]` 留痕、滚动字幕去重、`[Name]:`/`[?]:` 说话人稿不覆盖原稿、不绕登录/DRM、"转写稿需强模型校对"交付声明、Scripod/Apple 解析器 |
| `bilibili-subtitle` | B站字幕（BBDown，能吃 AI 字幕） | ~~`npx skills add`~~ **SKILL.md 缺 frontmatter 装不了** → 直装 BBDown 二进制 | ❌ npx 失败；BBDown 1.6.3 直装可用，但 ⚠️ 2026-11 实测其扫码登录拿不到 SESSDATA → 已不作 B站链路（改用自有 `bili_login.py`） | FATAL/RECOVERABLE 错误码分级；登录态错误→请用户扫码，不绕。**冒烟实测**：未登录拿不到 AI 字幕，与 yt-dlp 一致 |
| `wechat-article-extractor` | 公众号正文+元信息+封面（专吃微信风控） | `npx skills add freestylefly/wechat-article-extractor-skill` | ✅ 已装 2026-11-23 | 17 个错误码（被删/违规/迁移/频繁）；`shouldFollowTransferLink` 迁移跟随；`msg_type` 区分 post/video/image/voice |
| `video-transcript-downloader`（vtd.js） | YouTube 备选链：youtube-transcript-plus → yt-dlp | `npx skills add steipete/agent-scripts@video-transcript-downloader` | 1.1K 装 | 双器兜底：`youtube-transcript-plus` 优先，yt-dlp 字幕兜底；默认干净段落、`--timestamps` 可选、`[Music]` 类提示剥离 |

## 三、CLI 契约上游（跟随方式：只依赖"输入→输出"外部契约，工具自身升级不断链）

| 工具 | 用途 | 安装 | 契约（我们只依赖这些） |
|---|---|---|---|
| `yt-dlp` | **B站字幕主链**（配合 `bili_login.py` 的 cookies.txt）；音频下载；YouTube 兜底 | 已装 2026.03.17（⚠️ 超90天，`yt-dlp -U`） | `yt-dlp --cookies <cookies.txt> --write-subs --sub-langs ai-zh --sub-format srt --skip-download <url>`；`youtube:player_client=android`；`-x --audio-format mp3` |
| `BBDown` | B站官方/AI 字幕（不推荐） | 1.6.3（nilaoda release 2024-08） | ⚠️ 2026-11 实测扫码登录拿不到 SESSDATA；nightly 构建工件已过期下载不到。保留登记，等上游修复后复测 |
| `faster-whisper` | P4 本地 ASR 兜底 | `pip install faster-whisper` | `--model small|medium`，先告知取舍 |
| `ffmpeg` | 音频转码（ASR 前置） | `winget install ffmpeg` | `ffmpeg -i in out.wav` |

## 四、方法论借鉴来源（非上游，但设计出自这里，留名）

| 来源 | 借了什么 |
|---|---|
| 外部媒体绑定源模式（行业通行做法） | 固定降级链"平台字幕→自动字幕→音频转写"；`external-media-bound`（只留媒体身份与转写证据，原始媒体不进交付）；`transcript-aligned` 不冒充 `media-verified`；证据清单含 SHA-256 |
| `cangjie-skill` v2.5（本机已装） | 非书源字段映射：视频→时间戳/分P、播客→集数、课程→讲次；长稿分块每块 ≤5万字 + 全局锚点随块走（万卷策通篇模式同构） |
| kepano `obsidian-skills` / defuddle（公众号文章） | "网页剥正文"作为图文链默认方法；渐进披露（上游 skill 平时不占上下文） |
| LinkDigest 博客（wechat-article-links） | 微信长链撞验证码、短链 `s/xxxx` 形态更稳——路由时优先用短链 |

## 五、版本核对（定期维护动作）

```bash
npx skills update            # 升级所有 npx 托管上游
yt-dlp -U                    # CLI 自升级
# skill 型上游：重装或 git pull 对应 ~/.agents/skills/<name> 目录
```

核对后更新本表"登记版本"列。上游接口变更导致路由失败时，attempts[] 会留下"上游缺失/报错"——回这张表换备选链或升级上游。


## 自有资产（非上游，本 skill 产权）

- `scripts/bili_login.py`：B站 passport QR 登录+字幕直连。**截至 2026-11 实测，B站扫码登录的凭证走 Set-Cookie**（BBDown 1.6.3/bilibili-api-python 均失效），本脚本抓 session jar 拿真 SESSDATA，写 Netscape cookies.txt 供 yt-dlp/BBDown 复用。2026-11-23 实战验证取回 ai-zh 官方AI字幕。
- `scripts/bili_login.py sub`：字幕经 yt-dlp 下载 + 时长校验防串片（手工 player/v2 接口 2026-11-23 实测 3 次返回别的视频字幕）。凭证存 `~/.wanjuan-source/bilibili/`。
- `scripts/normalize_sub.py`：字幕 → transcript.md 归一化。AI 字幕行首尾相接、没有停顿也没有标点，按"≥15 秒 + 下一行以转折词开头"切段，30 秒强切。
- 商业模式注意：本 skill 是**调用不复制**的委托架构——不 vendored 上游代码，付费分发时没有捆绑上游许可证的义务；上游在终端用户机上以其自有条款安装。自有脚本（B站登录/归一）是本 skill 的差异化资产。
