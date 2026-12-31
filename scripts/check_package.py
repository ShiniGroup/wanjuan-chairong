#!/usr/bin/env python3
"""check_package.py — 万卷源源材料包契约机检（确定性，不用 LLM）。

用法:  python check_package.py <源包目录> [...]
退出码: 0=全部通过 1=有 FAIL
"""
import hashlib
import json
import os
import re
import sys

FM_KEYS = ["标题","创作者","平台","来源URL","源ID","分P","发布时间","获取时间","时长","转写方式","锚点","timecode","完整度","语言","证据"]
META_KEYS = ["canonicalUrl","platform","sourceId","part","title","creator","publishedAt","fetchedAt","duration","toolchain","sha256","sha256Of","rawSha256","corrections","language","completeness","attempts"]
MEDIA_EXT = (".mp4",".mp3",".m4a",".wav",".flac",".mkv",".mov",".avi",".webm",".ogg",".aac",".opus")
# 赋值形态才算泄漏（KEY=value 且值 ≥8 位），裸词出现于说明性 prose 不算
SENSITIVE_RE = re.compile(
    r"(?:xsec_token|SESSDATA|bili_jct|sessdata|cookies?)"
    r"\s*[:=]\s*[\"']?[A-Za-z0-9_\-]{8,}",
    re.I,
)
HEX64 = re.compile(r"^[0-9a-f]{64}$")
T_ANCHOR = re.compile(r"<!-- t=(\d{2}):(\d{2}):(\d{2}) -->")
P_ANCHOR = re.compile(r"<!-- p\.(\d+) -->")


def sha256_of(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def check_package(pkg):
    results = []
    def rec(name, ok, evidence=""):
        results.append((name, bool(ok), evidence))

    tpath = os.path.join(pkg, "transcript.md")
    mpath = os.path.join(pkg, "meta.json")
    rec("transcript.md 存在", os.path.isfile(tpath))
    rec("meta.json 存在", os.path.isfile(mpath))
    if not os.path.isfile(tpath) or not os.path.isfile(mpath):
        return results

    text = open(tpath, encoding="utf-8").read()
    fm = re.search(r"^---\r?\n(.*?)\r?\n---", text, re.S)
    fmkeys = re.findall(r"^([^:\s#]+):", fm.group(1), re.M) if fm else []
    missing = [k for k in FM_KEYS if k not in fmkeys]
    rec("frontmatter 15 必填键", not missing, f"缺: {missing}" if missing else f"{len(fmkeys)} 键")

    try:
        meta = json.load(open(mpath, encoding="utf-8"))
    except Exception as e:
        rec("meta.json 可解析", False, str(e))
        return results
    rec("meta.json 可解析", True)
    mmissing = [k for k in META_KEYS if k not in meta]
    rec("meta 必填字段", not mmissing, f"缺: {mmissing}" if mmissing else "齐")

    sha = meta.get("sha256", "")
    rec("sha256 是 64 位小写 hex", bool(HEX64.match(sha)), sha[:16])
    rec("sha256Of == transcript.md", meta.get("sha256Of") == "transcript.md", str(meta.get("sha256Of")))
    actual = sha256_of(tpath)
    rec("sha256 与 transcript.md 重算一致", sha == actual, f"meta={sha[:12]} actual={actual[:12]}")

    rawsha = meta.get("rawSha256", {})
    if isinstance(rawsha, dict):
        bad = []
        for rel, h in rawsha.items():
            fp = os.path.join(pkg, rel)
            if not os.path.isfile(fp):
                bad.append(f"{rel} 不存在")
            elif not HEX64.match(h or ""):
                bad.append(f"{rel} 哈希非64hex")
            elif sha256_of(fp) != h:
                bad.append(f"{rel} 哈希不符")
        rec("rawSha256 文件存在且哈希一致", not bad, ";".join(bad) if bad else f"{len(rawsha)} 项")
    else:
        rec("rawSha256 文件存在且哈希一致", False, "rawSha256 非对象")

    # 锚点检查
    fmtext = fm.group(1) if fm else ""
    anchor_type = (re.search(r"^锚点:\s*(\S+)", fmtext, re.M) or [None,""])[1] if re.search(r"^锚点:\s*(\S+)", fmtext, re.M) else ""
    body = re.sub(r"^---.*?---\s*", "", text, flags=re.S)
    body = re.sub(r"^#.*$|^>.*$", "", body, flags=re.M)
    paras = [p.strip() for p in re.split(r"\n\s*\n", body) if p.strip()]
    t_anchors = [(int(a)*3600+int(b)*60+int(c)) for a,b,c in T_ANCHOR.findall(text)]
    p_anchors = [int(x) for x in P_ANCHOR.findall(text)]
    if anchor_type == "timestamp":
        rec("锚点单调不减", all(t_anchors[i] <= t_anchors[i+1] for i in range(len(t_anchors)-1)), f"{len(t_anchors)} 个 t 锚点")
        # 锚点可独立成行：内容段前面（隔行也算）出现过锚点即算带锚点
        violations = 0
        seen_anchor = False
        for pgh in paras:
            if re.fullmatch(r"<!-- [tp][.=][^>]*-->", pgh.strip()):
                seen_anchor = True
            elif pgh.startswith("<!--"):
                seen_anchor = True
            else:
                if not seen_anchor:
                    violations += 1
                seen_anchor = False
        rec("正文段落均带锚点", violations == 0, f"{violations} 段无锚点" if violations else "全覆盖")
    elif anchor_type == "paragraph":
        rec("锚点单调递增", all(p_anchors[i] < p_anchors[i+1] for i in range(len(p_anchors)-1)), f"{len(p_anchors)} 个 p 锚点")
    tc = re.search(r"^timecode:\s*(\S+)", fmtext, re.M)
    tcv = tc.group(1) if tc else ""
    rec("timecode 不为 media-verified", tcv != "media-verified", tcv)

    # 敏感串
    both = text + json.dumps(meta, ensure_ascii=False)
    hits = [m.group(0)[:18] + "…" for m in SENSITIVE_RE.finditer(both)]
    rec("无凭证/token 泄漏", not hits, f"命中: {hits}" if hits else "干净")

    # 媒体文件不进根目录
    root_media = [f for f in os.listdir(pkg) if f.lower().endswith(MEDIA_EXT) and os.path.isfile(os.path.join(pkg, f))]
    rec("音视频不进源包根目录", not root_media, f"违规: {root_media}" if root_media else "干净")

    # attempts 枚举
    att = meta.get("attempts", [])
    badenum = [a.get("result") for a in att if isinstance(a, dict) and a.get("result") not in ("success","failed","skipped","")]
    rec("attempts result 枚举合规", not badenum, f"非法值: {badenum}" if badenum else f"{len(att)} 条")

    return results


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    allok = True
    for pkg in sys.argv[1:]:
        print(f"== {pkg}")
        for name, ok, ev in check_package(pkg):
            print(f"  {'PASS' if ok else 'FAIL'}  {name}" + (f"  — {ev}" if ev else ""))
            allok = allok and ok
    sys.exit(0 if allok else 1)


if __name__ == "__main__":
    main()
