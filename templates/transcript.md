---
标题:
创作者:
平台:                # bilibili / youtube / xiaoyuzhou / wechat / x / xhs / douyin / web / local-audio
来源URL:             # 去跟踪参数后的规范 URL；本地文件填文件名
源ID:                # BV号 / 视频ID / 文章mid / 音频文件名
分P:                 # P1 / 全集 3/12 / 无
发布时间:            # 原页标注；没有写"未标注"
获取时间:            # 本次抓取时间
时长:                # 音视频时长 / 图文填估计字数
转写方式:            # 官方字幕 / 平台自动字幕 / ASR-small / ASR-medium / 页面正文 / 人工提供
锚点:                # timestamp / paragraph / none
timecode:            # transcript-aligned / none   （不许写 media-verified）
完整度:              # 完整 / 部分:缺第N段起 / 仅简介
语言:                # zh / en / mixed
证据:                # 精读可用 / 需校对（ASR与自动字幕默认需校对）
---

# <标题>

> 来源：<规范URL> ｜ 转写方式：<转写方式> ｜ 锚点：<锚点类型>

<!-- t=00:00:00 -->
（第一段正文。视频/播客每段开头打时间码注释；图文改用 <!-- p.N --> 段落号。）

<!-- t=00:01:23 -->
（第二段正文……）

<!-- 
归一化自检：
- [ ] 每段都有锚点（或 frontmatter 已标 anchor: none）
- [ ] 滚动字幕重叠行已合并
- [ ] 纯广告/纯订阅提醒已剥离，正文逐字保留
- [ ] 没有混入简介/评论/搜索摘要
- [ ] ASR 或自动字幕稿已在交付声明里建议"一次强模型校对"
-->
