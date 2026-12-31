#!/usr/bin/env python3
# 万卷策 · 卡面双视图导出
# 用法：python scripts/export_cards.py <书目录> [--out 目录] [--archive-card 卡号 | --archive-book]
#
# 产两份 JSON（v0.6.0 起，融合侧与盲测侧分离）：
#   <书名>-盲测面.json  → {cards:[{id,一句话,何时别用}]}  ——盲测/压测专用，与历史 卡面-B-*.json 同构
#   <书名>-融合面.json  → {cards:[{id,title,一句话,别用_书证[],别用_补充[],何时别用,
#                          出处,证据,主张归属,已知缺口,置信度,
#                          counterexamples[]（可缺省的反例摘录）}]} ——融合/共识计数输入
#
# 口径（SKILL.md 阶段5·11）：共识/元模型"N 书"只数 一句话 + 别用_书证；
# 〔补〕前缀条款及整栏标〔补〕的内容归入 别用_补充，是补充边界，不计书数。
# 未标〔补〕的条款全部进 别用_书证——存量库迁移期即"全部算书证"，标注随回填逐步精确。

import sys, os, re, json, argparse

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

SECTIONS = ("淘汰记录", "洞见区", "自检", "数量与质量", "填写规格", "规格", "书内张力表")
FIELD = re.compile(
    r"^[ \t]*(?:[-*][ \t]+)?\*\*([^\s*\[\]：:（(]+)(?:\[\])?(?:（[^）\n]*）)?\*\*"
    r"[ \t]*(〔补〕)?(?:（[^）\n]*）)?[ \t]*(〔补〕)?[ \t]*(?:[:：])?[ \t]*",
    re.M,
)
FIELD_END = re.compile(r"^[ \t]*(?:</?details>|<summary>|---[ \t]*$)", re.M)
LIST_ITEM = r"[-*][ \t]+|\d+(?:\.[ \t]+|、[ \t]*)"
MAX_COUNTEREXAMPLE_CHARS = 240
ARCHIVE_FIELDS = ("scope", "conditions", "boundaries", "examples", "counterexamples", "evidenceRefs")

def is_card(e):
    h = e.split("\n", 1)[0].strip()
    if any(h.startswith(s) for s in SECTIONS):
        return False
    if re.match(r"^关联(\s|·|$)", h):
        return False
    return True

def read_field(e, *names):
    """取字段内容与整栏标记；不跨下一个字段或折叠区边界。"""
    for m in FIELD.finditer(e):
        if m.group(1) in names:
            nxt = FIELD.search(e, m.end())
            stop = nxt.start() if nxt else len(e)
            end = FIELD_END.search(e, m.end(), stop)
            if end:
                stop = end.start()
            return e[m.end():stop].strip().rstrip(" \n\t-—─"), bool(m.group(2) or m.group(3))
    return "", False

def get_field(e, *names):
    return read_field(e, *names)[0]

def counterexample_preview(e):
    raw = get_field(e, "counterexamples")
    first = re.sub(rf"^(?:{LIST_ITEM})", "", raw)
    first = re.split(rf"\n[ \t]*(?:{LIST_ITEM})", first, maxsplit=1)[0]
    first = " ".join(first.split())
    if first.rstrip("。.") in ("", "无", "无反例", "暂无", "暂无反例", "未找到反例"):
        return []
    if len(first) > MAX_COUNTEREXAMPLE_CHARS:
        first = first[:MAX_COUNTEREXAMPLE_CHARS - 1].rstrip() + "…"
    return [first]

def get_id(e, title):
    m = re.search(r"\*\*ID\*\*[：:]\s*`?([A-Za-z0-9\-]+)`?", e)
    if m:
        return m.group(1)
    mh = re.match(r"([A-Z]{2,4}-[KF]?\d{2})\b", title)
    return mh.group(1) if mh else None

def split_clauses(text):
    """何时别用拆条款：按 ；或换行切，保留条款原文。"""
    parts = re.split(r"[；;]\s*|\n\s*(?=[①-⑳\d（(〔\-])", text)
    out = []
    for p in parts:
        p = re.sub(r"^[①-⑳\d]+[、．.]?\s*", "", p.strip())
        if p:
            out.append(p)
    return out

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("book_dir")
    ap.add_argument("--out", default=None, help="输出目录（默认书目录下 _导出/）")
    archive = ap.add_mutually_exclusive_group()
    archive.add_argument("--archive-card", action="append", default=[], metavar="ID", help="只取指定卡的档案，可重复")
    archive.add_argument("--archive-book", action="store_true", help="取本次增量新书的档案")
    a = ap.parse_args()
    default_out = os.path.join(a.book_dir, "_导出")
    out = a.out or default_out
    if (a.archive_card or a.archive_book) and os.path.realpath(out) == os.path.realpath(default_out):
        ap.error("深取请另设 --out，避免覆盖默认精简导出")
    kp = os.path.join(a.book_dir, "知识点.md")
    if not os.path.exists(kp):
        print("✗ 知识点.md 缺失"); sys.exit(1)
    text = open(kp, encoding="utf-8").read()
    body = text.split("\n## ", 1)
    entries = [e.strip() for e in re.split(r"\n## ", "\n" + body[1]) if e.strip()] if len(body) > 1 else []
    cards = [e for e in entries if is_card(e)]
    wanted = set(a.archive_card)
    if wanted:
        ids = [get_id(e, e.split("\n", 1)[0].strip()) for e in cards]
        bad = sorted(cid for cid in wanted if ids.count(cid) != 1)
        if bad:
            ap.error("档案卡 ID 缺失或不唯一：" + "、".join(bad))

    blind, fusion = [], []
    for e in cards:
        title = e.split("\n", 1)[0].strip()
        cid = get_id(e, title) or title[:12]
        one = get_field(e, "一句话")
        dont, all_supplement = read_field(e, "何时别用")
        src_side, add_side = [], []
        for c in split_clauses(dont):
            if all_supplement:
                text = c.replace("〔补〕", "").strip()
                if text:
                    add_side.append(text)
                continue
            head, marker, tail = c.partition("〔补〕")
            if head.strip() == "**":
                head, tail = "", tail.replace("**", "", 1)
            source = head.rstrip("；;，,——- ") if marker else head
            if source.strip():
                src_side.append(source)
            if tail.strip():
                add_side.append(tail.strip("；;，, "))
        if all_supplement and dont and not dont.startswith("〔补〕"):
            dont = "〔补〕" + dont
        blind.append({"id": cid, "一句话": one, "何时别用": dont})
        card = {
            "id": cid, "title": title, "一句话": one,
            "别用_书证": src_side, "别用_补充": add_side, "何时别用": dont,
            "出处": get_field(e, "出处"), "证据": get_field(e, "证据"),
            "主张归属": get_field(e, "主张归属"), "已知缺口": get_field(e, "已知缺口"),
            "置信度": get_field(e, "置信度"),
        }
        preview = counterexample_preview(e)
        if preview:
            card["counterexamples"] = preview
        if a.archive_book or cid in wanted:
            fields = {name: get_field(e, name) for name in ARCHIVE_FIELDS}
            if any(fields.values()):
                card["archive"] = {name: text for name, text in fields.items() if text}
        fusion.append(card)

    book = os.path.basename(a.book_dir.rstrip("/\\")).replace("B-", "")
    os.makedirs(out, exist_ok=True)
    p1 = os.path.join(out, f"卡面-{book}-盲测面.json")
    p2 = os.path.join(out, f"卡面-{book}-融合面.json")
    json.dump({"book": book, "view": "blind", "cards": blind}, open(p1, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    json.dump({"book": book, "view": "fusion", "cards": fusion}, open(p2, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    n_add = sum(len(c["别用_补充"]) for c in fusion)
    print(f"✓ {book}: {len(blind)} 卡 → 盲测面（3字段）+ 融合面；〔补〕条款 {n_add} 条")
    print(f"  {p1}\n  {p2}")

if __name__ == "__main__":
    main()
