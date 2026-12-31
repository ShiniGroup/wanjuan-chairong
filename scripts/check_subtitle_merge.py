#!/usr/bin/env python3
"""check_subtitle_merge.py — 滚动字幕合并质量机检。

用法:  python check_subtitle_merge.py <原始srt> <transcript.md>
检查:  ①重复残留：正文 10 字滑窗片段在全文出现 >1 次（排除锚点行）
       ②覆盖缺失：原 SRT 每个 cue 的尾部 8 字必须在正文中出现
退出码: 0=通过 1=有问题
"""
import re
import sys


def norm(s):
    return re.sub(r"[\s，。！？、；：""''（）【】《》…—-]", "", s)


def cues_from_srt(path):
    text = open(path, encoding="utf-8").read()
    cues = []
    for block in re.split(r"\n\s*\n", text):
        lines = [l for l in block.strip().splitlines() if l.strip()]
        content = [l for l in lines if not re.match(r"^\d+$", l) and "-->" not in l]
        if content:
            cues.append(" ".join(content))
    return cues


def transcript_body(path):
    text = open(path, encoding="utf-8").read()
    text = re.sub(r"^---.*?---\s*", "", text, flags=re.S)
    text = re.sub(r"^#.*$|^>.*$", "", text, flags=re.M)
    text = re.sub(r"<!--.*?-->", "", text)
    return text


def main():
    srt, transcript = sys.argv[1], sys.argv[2]
    cues = cues_from_srt(srt)
    body = transcript_body(transcript)
    nbody = norm(body)
    issues = []

    # ②覆盖：每个 cue 尾部 8 字（归一化后）必须出现
    missing = []
    for i, cue in enumerate(cues):
        tail = norm(cue)[-8:]
        if tail and tail not in nbody:
            missing.append((i + 1, tail, cue[-20:]))
    if missing:
        issues.append(("覆盖缺失", missing))

    # ①重复：正文归一化后滑窗 10 字，同一片段出现 2 次以上
    dups = []
    seen = {}
    W = 10
    for i in range(0, max(0, len(nbody) - W + 1), 5):
        frag = nbody[i:i + W]
        if len(frag) < W:
            break
        if frag in seen:
            if frag not in [d[0] for d in dups]:
                dups.append((frag, seen[frag], i))
        else:
            seen[frag] = i
    if dups:
        issues.append(("重复残留", dups))

    if not issues:
        print(f"PASS  覆盖 {len(cues)}/{len(cues)} cue 尾部全命中；无重复片段")
        sys.exit(0)
    for kind, items in issues:
        print(f"FAIL  {kind}（{len(items)} 处）")
        for it in items[:10]:
            print("   ", it)
    sys.exit(1)


if __name__ == "__main__":
    if len(sys.argv) < 3:
        print(__doc__)
        sys.exit(1)
    main()
