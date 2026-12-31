#!/usr/bin/env python3
# 万卷策 · 通篇拆解分块器
# 把整本书 md 按 `## ` 级标题切成章级块，供逐章通读。
# 用法：python scripts/split_book.py <书.md> [输出目录（默认 <书目录>/_chunks/）]
# 产物：每章一个 part_NNN.md + 00-索引.md（含每块行数/字符数/标题）

import sys, re, os

def main():
    if len(sys.argv) < 2:
        print("用法：python scripts/split_book.py <书.md> [输出目录]"); sys.exit(2)
    src = sys.argv[1]
    outdir = sys.argv[2] if len(sys.argv) > 2 else os.path.join(os.path.dirname(os.path.abspath(src)), "_chunks")
    text = open(src, encoding="utf-8").read()
    lines = text.split("\n")
    # 找 ## 级标题位置
    heads = [i for i, l in enumerate(lines) if re.match(r"^##\s", l)]
    if not heads:
        print("没有找到 `## ` 级标题，无法分章"); sys.exit(1)
    os.makedirs(outdir, exist_ok=True)
    blocks = []
    # 前言块（标题前的内容，若有实质内容）
    if heads[0] > 5:
        pre = "\n".join(lines[:heads[0]]).strip()
        if len(pre) > 200:
            blocks.append(("前置", pre))
    for i, h in enumerate(heads):
        end = heads[i+1] if i+1 < len(heads) else len(lines)
        title = re.sub(r"^##\s*", "", lines[h]).strip()
        title = re.sub(r"<[^>]+>", "", title).strip()  # 去 HTML 标签
        body = "\n".join(lines[h:end]).strip()
        blocks.append((title, body))
    idx = ["# 分章索引", "", f"源文件：{os.path.basename(src)}", f"块数：{len(blocks)}", "",
           "| 块 | 标题 | 行数 | 字符数 |", "|---|---|---|---|"]
    total_chars = 0
    for i, (title, body) in enumerate(blocks):
        fn = f"part_{i:03d}.md"
        open(os.path.join(outdir, fn), "w", encoding="utf-8").write(body + "\n")
        nlines = body.count("\n") + 1
        nchars = len(body)
        total_chars += nchars
        idx.append(f"| {i:03d} | {title[:40]} | {nlines} | {nchars} |")
    idx.append(f"| | **合计** | | **{total_chars}** |")
    open(os.path.join(outdir, "00-索引.md"), "w", encoding="utf-8").write("\n".join(idx) + "\n")
    print(f"分块完成：{len(blocks)} 块 → {outdir}")
    print(f"合计字符：{total_chars}")

if __name__ == "__main__":
    main()
