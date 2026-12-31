#!/usr/bin/env python3
"""detect_source.py — 输入 URL 或文件路径，输出源型（对应 SKILL.md 路由表第 1 列）。

用法:  python detect_source.py <url或文件路径> [...]
输出:  每行 "<输入> -> <源型>"

v0.2.0（2026-11-28）：主机名精确匹配替代子串匹配——修复 x.com 漏判、
notbilibili.com 误判、htps:// 坏链误判（evals 用例 1/4 基线跑红证据）。
"""
import re
import sys

# 域名规则：按主机名精确匹配（host == 域名 或 host 以 ".域名" 结尾）
DOMAIN_RULES = [
    ("youtube",       ["youtube.com", "youtu.be", "m.youtube.com"]),
    ("bilibili",      ["bilibili.com", "b23.tv"]),
    ("xiaoyuzhou",    ["xiaoyuzhoufm.com"]),
    ("apple-podcast", ["podcasts.apple.com"]),
    ("wechat",        ["mp.weixin.qq.com", "weixin.sogou.com"]),
    ("x-twitter",     ["x.com", "twitter.com"]),
    ("xiaohongshu",   ["xiaohongshu.com", "xhslink.com"]),
    ("douyin",        ["douyin.com", "iesdouyin.com"]),
]

# 非主机名规则：裸 ID、CDN 路径、本地文件扩展名（在完整输入上匹配）
SPECIAL_RULES = [
    ("bilibili",       re.compile(r"^BV\w+$|^av\d+$", re.I)),
    ("xiaoyuzhou",     re.compile(r"xyzcdn\.net", re.I)),
    ("local-audio",    re.compile(r"\.(mp3|m4a|wav|flac|ogg|aac|opus)$", re.I)),
    ("local-video",    re.compile(r"\.(mp4|mkv|mov|avi|webm)$", re.I)),
    ("local-subtitle", re.compile(r"\.(srt|vtt|ttml|ass)$", re.I)),
    ("local-doc",      re.compile(r"\.(md|txt|epub|pdf|docx?)$", re.I)),
]

HOST_RE = re.compile(
    r"^(?:https?://)?([a-zA-Z0-9](?:[a-zA-Z0-9.-]*[a-zA-Z0-9])?\.[a-zA-Z]{2,})(?::\d+)?(?:[/\s?#]|$)"
)
SCHEME_RE = re.compile(r"^([a-zA-Z][a-zA-Z0-9+.-]*)://")


def detect(src: str) -> str:
    s = src.strip()
    # 畸形/不支持的 scheme（如 htps://）直接 unknown，不做任何域名匹配
    sm = SCHEME_RE.match(s)
    if sm and sm.group(1).lower() not in ("http", "https"):
        return "unknown"
    # 提取主机名（带 scheme 或裸域名均可），做精确/后缀边界匹配
    hm = HOST_RE.match(s)
    if hm:
        host = hm.group(1).lower()
        for kind, domains in DOMAIN_RULES:
            for d in domains:
                if host == d or host.endswith("." + d):
                    return kind
    # 裸 ID / CDN / 本地文件扩展名
    for kind, pat in SPECIAL_RULES:
        if pat.search(s):
            return kind
    # 合法 URL 但未命中任何平台
    if re.match(r"^https?://", s, re.I) or hm:
        return "generic-web"
    return "unknown"


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    for src in sys.argv[1:]:
        print(f"{src} -> {detect(src)}")
