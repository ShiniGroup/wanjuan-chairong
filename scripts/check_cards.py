#!/usr/bin/env python3
# 万卷策 · 产物机检（确定性检查，不靠 AI 自觉）
# 用法：python scripts/check_cards.py <书目录>   （书目录含 书页.md / 知识点.md）
# 退出码 0 = 全过（允许带提醒）；1 = 有硬伤（不许交付）
#
# v0.5.0 新增：覆盖 测试/场景题.json + 测试/结果.md
#   - 无 测试/ 目录 → 提醒（历史产物兼容），不判失败
#   - 有 测试/ 目录 → 严查：JSON 可解析、字段齐、三类题数量达标、禁用题 ≥2、结果.md 含关键记录
# v0.5.1 新增：
#   - stdout 强制 UTF-8（修 GBK 控制台 ✓/✗ 崩溃）
#   - 族谱类（体系类·未做知识点提炼）/叙事类（不建议拆）：书页标注后无 知识点.md 可过
#   - 卡分区改结构判定（非卡小节按名单剔除），标题含「关联」不再误伤
#   - 卡 ID：必填（标题前缀或 **ID** 字段）、格式 <书缩≥2字母>-[K|F]nn、唯一、同书前缀一致、
#     「改用 X」必须在本文件解析得到
# v0.6.0 新增（warn 级，不判失败——存量库迁移期）：
#   - 别用条款书证边界/补充边界分栏：含"越权/替人/当事人/拍板"却无回查标记且未标〔补〕→ warn
#   - 证据栏非枚举值（精读/抽样/推断之外）→ warn；主张归属缺类型词 → warn；无已知缺口栏 → warn
#   - 引句核验：有 精读版.md 时，知识点.md 的「」引句须在精读版命中（归一化后）→ 未命中 warn
# v0.10.x 新增：术语与核心模型总览检查——候选/去重过程量不得写成知识卡数；
#   核心模型总览若存在，行数与卡 ID 必须同知识卡一一对应，复用场景不得空缺

import sys, re, os, json, glob
from collections import Counter, defaultdict

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

def fail(msg):  print("  ✗ " + msg); return 1
def ok(msg):    print("  ✓ " + msg); return 0
def warn(msg):  print("  ⚠ " + msg); return 0

PRAISE = ["经典", "全面", "深刻", "必读", "强烈推荐", "必看", "神作"]
FIELDS = ["**一句话**", "**何时别用**", "**出处**"]
# 卡 ID：MZ-K01 / WC-K01 / MS-01 / WSJ-K01 / WX-F01。K/F 为类型字母，可无（MS-01）。
# 前向断言排除字母/数字/连字符/下划线，允许紧贴中文；能整串吃到 WSJ-K01 而非 K01。
CARD_ID = re.compile(r"(?<![-A-Za-z0-9_])[A-Z]{1,4}-?[KF]?\d{2}\b")
CARD_ID_FULL = re.compile(r"^[A-Z]{2,4}-[KF]?\d{2}$")  # 书缩≥2字母 + 连字符；裸 K01 不合格
SECTIONS = ("淘汰记录", "洞见区", "自检", "数量与质量", "填写规格", "规格", "书内张力表")
TYPES = ("should_use", "should_not_use", "must_not_use")

# ---- 书级做法卡契约（2026-12-15 转正） ----
# 位置是唯一入口：B-<书>/做法/做法-<书缩>-F<NN>-<名>.md。
# 书级卡必须用 YAML 显式声明归属；没有 YAML 的 2026-12-14 四张试点旧卡按 legacy 提醒，
# 不作为正式可引用定义。域层 10-做法/WX-F* 不在本机检范围内迁移或混计。
BOOK_PRACTICE_ID = re.compile(r"^([A-Z]{2,4})-F(\d{2})$")
BOOK_PRACTICE_FILE = re.compile(r"^做法-([A-Z]{2,4}-F\d{2})-.+\.md$")
BOOK_PRACTICE_STATUS = {
    "draft": ("草案·未压测",),
    "tested": ("已压测", "压测通过"),
}
PRACTICE_REQUIRED_FIELDS = ("ID", "状态", "适用领域", "任务", "输入", "步骤", "分岔", "何时别用", "验收", "编排依据", "来源", "已知缺口")


def split_simple_frontmatter(text):
    """解析本契约用到的扁平 YAML frontmatter（只做 key: scalar，不引外部依赖）。"""
    if not text.startswith("---\n"):
        return None, text
    end = text.find("\n---", 4)
    if end < 0:
        return None, text
    raw = text[4:end]
    body = text[end + len("\n---"):]
    if body.startswith("\r\n"):
        body = body[2:]
    elif body.startswith("\n"):
        body = body[1:]
    data = {}
    for line in raw.splitlines():
        s = line.strip()
        if not s or s.startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*):\s*(.*?)\s*$", s)
        if not m:
            continue
        val = m.group(2).strip()
        if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
            val = val[1:-1]
        data[m.group(1)] = val
    return data, body


def read_utf8(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def text_field(text, name):
    m = re.search(r"\*\*" + re.escape(name) + r"\*\*[：:]\s*(.+)", text)
    return m.group(1).strip() if m else ""


def extract_knowledge_ids_from_text(text):
    """从知识点.md提取书内知识卡 ID（标题或 **ID** 字段；不拾取做法卡 F ID）。"""
    ids = []
    for m in re.finditer(r"^##\s+([A-Z]{2,4}-(?:K)?\d{2})\b", text, re.M):
        ids.append(m.group(1))
    for m in re.finditer(r"\*\*ID\*\*[：:]\s*`?([A-Z]{2,4}-(?:K)?\d{2})`?", text):
        ids.append(m.group(1))
    out = []
    for x in ids:
        if x not in out:
            out.append(x)
    return out


def knowledge_prefix(cid):
    m = re.match(r"^([A-Z]{2,4})-(?:K)?\d{2}$", cid)
    return m.group(1) if m else ""


def infer_domain_id(path):
    parts = os.path.normpath(os.path.abspath(path)).split(os.sep)
    for part in parts:
        m = re.match(r"^(D\d{2})-", part)
        if m:
            return m.group(1)
    return ""


def find_library_root(book_dir):
    d = os.path.abspath(book_dir)
    while True:
        if os.path.basename(d) == "01-领域知识库":
            return d
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def extract_step_rows(text):
    """取做法卡 **步骤** 后的 markdown 表行；兼容字段后有空行。"""
    m = re.search(r"\*\*步骤\*\*[：:]?\s*(.*?)(?=\n\*\*[^\n]+\*\*[：:]|\Z)", text, re.S)
    if not m:
        return []
    rows = []
    for line in m.group(1).splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in (s[1:-1] if s.endswith("|") else s[1:]).split("|")]
        if len(cells) < 3:
            continue
        if cells[0] in ("#", "---", ":---") or set(cells[0]) <= {"-", ":"}:
            continue
        if cells[0] == "#" or cells[1].startswith("动作") or cells[2].startswith("引用卡"):
            continue
        rows.append(cells)
    return rows


def scan_book_practice_files_under(root):
    if not root or not os.path.isdir(root):
        return []
    out = []
    for fp in glob.glob(os.path.join(root, "**", "做法", "*.md"), recursive=True):
        # 只认 B-书目录下的做法/；10-做法 是领域层，结构与契约都不同
        parent = os.path.basename(os.path.dirname(os.path.dirname(fp)))
        if parent.startswith("B-") and ".bak" not in os.path.basename(fp):
            out.append(fp)
    return sorted(out)


def validate_book_practice_file(fp, book_dir=None, strict=False, library_ids=None):
    """校验一张书级做法卡。返回 (错误数, 规范化卡ID或None, 摘要list)。

    兼容策略：缺 YAML 的旧试点卡只警告（不作为正式定义）；一旦写了 YAML，
    归属/正文/文件名/状态映射不一致就是硬伤。strict=True 时缺 YAML 也按硬伤。
    """
    errs = 0
    notes = []
    text = read_utf8(fp)
    fm, body = split_simple_frontmatter(text)
    base = os.path.basename(fp)
    card_id = None
    legacy = fm is None

    if legacy:
        msg = f"书级做法卡 {base} 缺 YAML 归属块（legacy 草案；正式引用前必须补 scope/book_id/domain_id/card_id/status）"
        if strict:
            errs += fail(msg)
        else:
            warn(msg)
    else:
        required = ("scope", "book_id", "domain_id", "card_id", "status")
        missing = [k for k in required if not str(fm.get(k, "")).strip()]
        if missing:
            errs += fail(f"书级做法卡 {base} YAML 缺字段：{', '.join(missing)}")
        scope = fm.get("scope", "")
        book_id = fm.get("book_id", "")
        domain_id = fm.get("domain_id", "")
        card_id = fm.get("card_id", "")
        status = fm.get("status", "")
        if scope and scope != "book":
            errs += fail(f"书级做法卡 {base} YAML scope={scope!r}，必须为 'book'；不许用 F 后缀猜归属")
        if book_id and not re.match(r"^[A-Z]{2,4}$", book_id):
            errs += fail(f"书级做法卡 {base} YAML book_id={book_id!r} 形态不合规（2–4 位大写字母书缩）")
        if domain_id and not re.match(r"^D\d{2}$", domain_id):
            errs += fail(f"书级做法卡 {base} YAML domain_id={domain_id!r} 形态不合规（D+两位数字）")
        if card_id and not BOOK_PRACTICE_ID.match(card_id):
            errs += fail(f"书级做法卡 {base} YAML card_id={card_id!r} 形态不合规（<书缩>-F<NN>）")
        elif book_id and card_id and not card_id.startswith(book_id + "-F"):
            errs += fail(f"书级做法卡 {base} YAML book_id={book_id} 与 card_id={card_id} 不一致")
        if status and status not in BOOK_PRACTICE_STATUS:
            errs += fail(f"书级做法卡 {base} YAML status={status!r} 非法；合法值 draft/tested")

        actual_domain = infer_domain_id(fp)
        if domain_id and actual_domain and domain_id != actual_domain:
            errs += fail(f"书级做法卡 {base} 归属错置：YAML domain_id={domain_id}，真实目录域={actual_domain}（认真实目录归属）")
        fm_file = BOOK_PRACTICE_FILE.match(base)
        if not fm_file:
            errs += fail(f"书级做法卡文件名不合规：{base}（应为 做法-<书缩>-F<NN>-<名>.md）")
        elif card_id and fm_file.group(1) != card_id:
            errs += fail(f"书级做法卡文件名 ID {fm_file.group(1)} 与 YAML card_id {card_id} 不一致")

    body_id = text_field(body, "ID")
    body_status = text_field(body, "状态")
    if card_id is None and BOOK_PRACTICE_ID.match(body_id or ""):
        card_id = body_id
    if not body_id:
        errs += fail(f"书级做法卡 {base} 正文缺 **ID**")
    elif card_id and body_id != card_id:
        errs += fail(f"书级做法卡 {base} 正文 ID={body_id} 与 YAML/文件 card_id={card_id} 不一致")
    if not body_status:
        errs += fail(f"书级做法卡 {base} 正文缺 **状态**")
    elif not legacy:
        ystatus = fm.get("status", "")
        accepted = BOOK_PRACTICE_STATUS.get(ystatus, ())
        if accepted and not any(body_status == x or body_status.startswith(x + "·") or body_status.startswith(x + "（") for x in accepted):
            errs += fail(f"书级做法卡 {base} 正文状态「{body_status}」与 YAML status={ystatus} 不一致（映射：draft=草案·未压测，tested=已压测/压测通过）")

    for fld in PRACTICE_REQUIRED_FIELDS:
        if fld not in ("ID", "状态") and not text_field(body, fld):
            errs += fail(f"书级做法卡 {base} 缺必填字段 **{fld}**")

    # 同书多知识卡编排：步骤表每步必须引本书知识点；整卡至少 2 张不同本书知识卡。
    kidset = set()
    dominant_prefix = ""
    if book_dir:
        kp = os.path.join(book_dir, "知识点.md")
        if os.path.exists(kp):
            kids = extract_knowledge_ids_from_text(read_utf8(kp))
            kidset = set(kids)
            prefixes = [knowledge_prefix(x) for x in kids if knowledge_prefix(x)]
            if prefixes:
                dominant_prefix = Counter(prefixes).most_common(1)[0][0]
        if not kidset and (strict or fm is not None):
            errs += fail(f"书级做法卡 {base} 找不到可解析的本书知识点定义")
    rows = extract_step_rows(body)
    if not rows:
        errs += fail(f"书级做法卡 {base} 步骤表缺失或无法解析")
    else:
        all_refs = []
        for row in rows:
            refs = re.findall(r"(?<![-A-Za-z0-9_])([A-Z]{2,4}-(?:K)?\d{2})(?![-A-Za-z0-9_])", row[2])
            frefs = re.findall(r"(?<![-A-Za-z0-9_])([A-Z]{2,4}-F\d{2})(?![-A-Za-z0-9_])", row[2])
            if frefs:
                errs += fail(f"书级做法卡 {base} 步骤 {row[0]} 引用卡列含做法卡 {', '.join(frefs)}；步骤必须引知识点，不许做法套做法")
            if not refs:
                errs += fail(f"书级做法卡 {base} 步骤 {row[0]} 引用卡列未引到知识点 ID")
            for ref in refs:
                all_refs.append(ref)
                pfx = knowledge_prefix(ref)
                declared = fm.get("book_id", "") if fm else ""
                expected = declared or dominant_prefix
                if expected and pfx != expected:
                    errs += fail(f"书级做法卡 {base} 步骤 {row[0]} 错书引用 {ref}（本书 book_id/知识点前缀={expected}）")
                if kidset and ref not in kidset:
                    errs += fail(f"书级做法卡 {base} 步骤 {row[0]} 引用知识点 {ref} 在本书知识点.md 不可解析")
            pos = row[3] if len(row) > 3 else ""
            is_supplement = "〔补〕" in pos or "原文要件" in pos
            source_ok = (
                "〔补〕" in pos and "待验证" in pos
                if is_supplement else pos.startswith("原文")
            )
            if not source_ok:
                msg = f"书级做法卡 {base} 步骤 {row[0]} 位置来源缺失或不合规：写明原文锚点，或同时标〔补〕与待验证（{pos[:36]}）"
                if strict or fm is not None:
                    errs += fail(msg)
                else:
                    warn(msg)
        distinct = {x for x in all_refs if x in kidset or not kidset}
        if len(distinct) < 2:
            errs += fail(f"书级做法卡 {base} 只引用 {len(distinct)} 张本书知识卡；书级做法必须是同书多知识卡编排（至少 2 张）")

    #  YAML 中声明的 book_id 还要与本书知识点主前缀一致（认真实目录归属，不靠卡面自报）。
    if fm and book_dir and dominant_prefix and fm.get("book_id") and fm.get("book_id") != dominant_prefix:
        errs += fail(f"书级做法卡 {base} YAML book_id={fm.get('book_id')} 与本书知识点主前缀 {dominant_prefix} 不一致")

    if library_ids and card_id:
        owners = library_ids.get(card_id, [])
        if len(owners) > 1:
            errs += fail(f"书级做法卡 ID 冲突：{card_id} 同时定义于 {len(owners)} 处：{', '.join(os.path.basename(os.path.dirname(os.path.dirname(x))) for x in owners[:4])}")

    if card_id:
        notes.append(f"{card_id}（{'legacy无YAML' if legacy else 'YAML'}）")
    return errs, card_id, notes


def check_book_practices(book_dir, strict=False):
    """检查本书 做法/ 下的书级做法卡；无做法目录合法，不是缺口。"""
    zdir = os.path.join(book_dir, "做法")
    if not os.path.isdir(zdir):
        print("  i 无书级做法卡目录（合法；书级做法无每书配额）")
        return 0
    files = sorted(x for x in glob.glob(os.path.join(zdir, "*.md")) if ".bak" not in os.path.basename(x))
    if not files:
        print("  i 做法/ 为空（合法；不强制每书凑卡）")
        return 0
    lib = find_library_root(book_dir)
    library_files = scan_book_practice_files_under(lib) if lib else files
    owners = defaultdict(list)
    # 先按 YAML/正文提取 owner；完整一致性在逐卡校验里做。这里只服务于跨书 ID 冲突。
    for fp in library_files:
        try:
            tx = read_utf8(fp)
        except Exception:
            continue
        fm, body = split_simple_frontmatter(tx)
        cid = (fm or {}).get("card_id") or text_field(body, "ID")
        if BOOK_PRACTICE_ID.match(cid or ""):
            owners[cid].append(fp)
    errs = 0
    seen_notes = []
    for fp in files:
        e, cid, notes = validate_book_practice_file(fp, book_dir=book_dir, strict=strict, library_ids=owners)
        errs += e
        seen_notes += notes
    if not errs:
        ok(f"书级做法卡 {len(files)} 张完成机检（{', '.join(seen_notes)}；strict={'on' if strict else 'off'}）")
    return errs

def check_bookpage(path):
    errs = 0
    if not os.path.exists(path):
        print("书页.md: 缺失"); return 1
    text = open(path, encoding="utf-8").read()
    m = re.search(r"^brief:\s*(.+)$", text, re.M)
    if not m:
        errs += fail("书页.md 缺 brief 字段")
    else:
        brief = m.group(1).strip().strip('"').strip("'")
        n = len(brief)
        if n > 40: errs += fail(f"brief 超 40 字（实际 {n} 字）：{brief[:50]}…")
        else: ok(f"brief {n} 字 ≤40")
    if "不解决什么" not in text:
        errs += fail("书页.md 缺「不解决什么」段")
    for w in PRAISE:
        if w in text:
            errs += fail(f"书页.md 含赞美词「{w}」")
    return errs

def check_model_terms(text, entries, ids):
    """术语与核心模型总览检查。

    兼容口径：存量书没有总览只 warn；一旦写了总览，必须同知识卡一一对应。
    正确的总览位置是首个 `## ` 卡节前的 `### 核心模型总览`——若写成 `## `，
    会被导出器当卡节解析，属于硬伤。
    """
    errs = 0
    n = len(entries)
    head = text.split("\n## ", 1)[0]

    if re.search(r"^##\s*核心模型总览", text, re.M):
        errs += fail("核心模型总览写成了 `## ` 级小节：必须放在首个卡节前并用 `### `，否则会被导出器误当知识卡")

    # 头部数量行：只许申报知识卡数，不许把候选/去重过程量写成交付数。
    count_lines = head.splitlines()[:12]
    count_ok = False
    for line in count_lines:
        if re.search(r"候选|去重", line) and re.search(r"(?:共\s*)?\d+\s*[张条]", line):
            errs += fail(f"知识点页头部混入候选/去重过程量计数：{line.strip()[:48]}")
        cm = re.search(r"共\s*(\d+)\s*[张条]", line)
        if not cm:
            cm = re.match(r"\s*>?\s*(\d+)\s*[张条][。，,；;]?", line)
        if cm:
            declared = int(cm.group(1))
            if declared != n:
                errs += fail(f"知识点页头部声明 {declared} 条/张，但实际解析出 {n} 张知识卡")
            else:
                count_ok = True
        if "真模型" in line and re.search(r"\d+\s*[张条]", line):
            warn(f"真模型不是独立数量口径，勿写“真模型 N 条”：{line.strip()[:48]}")
    if count_ok:
        ok("知识点页头部数量与卡节数一致")

    sec = re.search(r"^#{2,4}\s*核心模型总览(?:[（(]\s*(\d+)\s*条?\s*[)）])?[^\n]*$", head, re.M)
    if not sec:
        warn("缺核心模型总览：存量书兼容不判失败；新交付应在知识点页顶部列出每张卡的复用场景")
        return errs

    before = errs
    rest = head[sec.end():]
    nxt = re.search(r"^#{1,4}\s+", rest, re.M)
    section = rest[:nxt.start()] if nxt else rest
    rows = []
    for raw in section.splitlines():
        line = raw.strip()
        if not line.startswith("|"):
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if len(cells) < 3:
            continue
        rid = cells[0].strip("`* ")
        if CARD_ID_FULL.match(rid):
            rows.append((rid, cells[1], cells[2]))

    declared_rows = sec.group(1)
    if declared_rows and int(declared_rows) != len(rows):
        errs += fail(f"核心模型总览标题声明 {declared_rows} 条，但表格解析出 {len(rows)} 行")
    if len(rows) != n:
        errs += fail(f"核心模型总览 {len(rows)} 行，知识卡 {n} 张；两者必须一一对应")

    row_ids = [r[0] for r in rows]
    if len(row_ids) != len(set(row_ids)):
        dups = sorted({x for x in row_ids if row_ids.count(x) > 1})
        errs += fail(f"核心模型总览卡 ID 重复：{dups}")
    missing = [x for x in ids if x not in row_ids]
    extra = [x for x in row_ids if x not in ids]
    if missing:
        errs += fail(f"核心模型总览缺知识卡：{missing}")
    if extra:
        errs += fail(f"核心模型总览含解析不到的卡 ID：{extra}")
    if row_ids and row_ids == ids:
        ok("核心模型总览卡 ID 顺序与知识卡一致")
    elif not missing and not extra:
        warn("核心模型总览卡 ID 全集一致但顺序与知识卡不同，建议按卡序排列")

    n_empty, n_generic = 0, 0
    GENERIC = re.compile(r"^(广泛适用|各种场景|多场景通用|均可使用|皆可使用|很多场景|日常生活|日常工作中|工作中|多场景)[。；;，,]*$")
    for rid, model, reuse in rows:
        compact = re.sub(r"[\s，。；;、,.]", "", reuse)
        if not compact or compact in ("无", "暂无", "略"):
            n_empty += 1
            if n_empty <= 3:
                errs += fail(f"核心模型 {rid} 缺复用场景")
        elif len(compact) < 8 or GENERIC.match(compact) or reuse.strip() == model.strip():
            n_generic += 1
            if n_generic <= 3:
                warn(f"核心模型 {rid} 复用场景过泛，需写清谁在什么场景用它做什么：{reuse[:32]}")
    if n_empty > 3:
        errs += fail(f"…共 {n_empty} 条核心模型缺复用场景")
    if n_generic > 3:
        warn(f"…共 {n_generic} 条复用场景过泛")

    if rows and errs == before:
        ok(f"核心模型总览 {len(rows)} 行，与知识卡一一对应且复用场景齐全")
    return errs

def check_cards(path, quick=False):
    errs = 0
    if not os.path.exists(path):
        print("知识点.md: 缺失"); return 1
    text = open(path, encoding="utf-8").read()
    body = text.split("\n## ", 1)
    if len(body) < 2:
        print("知识点.md: 没有找到任何 `## ` 级条目"); return 1
    entries = re.split(r"\n## ", "\n" + body[1])
    entries = [e.strip() for e in entries if e.strip()]
    def is_card(e):
        h = e.split("\n", 1)[0].strip()
        if any(h.startswith(s) for s in SECTIONS): return False
        if re.match(r"^关联(\s|·|$)", h): return False  # 「关联 · 张力表」等非卡小节；卡名「关联越多…」不误伤
        return True
    entries = [e for e in entries if is_card(e)]
    n = len(entries)
    print(f"知识点条数：{n}")
    lo = 3 if quick else 5
    if n < lo:  errs += fail(f"条数 {n} < {lo}（拆得不够）")
    elif n > 15: errs += fail(f"条数 {n} > 15（没提炼）")
    elif not quick and n > 10: warn(f"条数 {n} 在 5—15 机检硬边界内，但超 5—10 交付目标；别把机检宽容当目标")
    else: ok(f"条数 {n} 在 {lo}—15 区间（{'快速档' if quick else '标准档'}）")
    for i, e in enumerate(entries, 1):
        title = e.split("\n", 1)[0].strip()[:30]
        for f in FIELDS:
            if f not in e:
                errs += fail(f"第 {i} 条「{title}」缺字段 {f}")
            else:
                seg = e.split(f, 1)[1].lstrip(" ：:").strip()
                first = seg.split("\n", 1)[0].strip()
                if len(first) < 4:
                    errs += fail(f"第 {i} 条「{title}」字段 {f} 内容过短")

    # ---- 卡 ID：必填 / 格式（书缩≥2字母） / 唯一 / 前缀一致 / 「改用 X」可解析 ----
    ids = []
    for i, e in enumerate(entries, 1):
        title = e.split("\n", 1)[0].strip()[:30]
        m = re.search(r"\*\*ID\*\*[：:]\s*`?([A-Za-z0-9\-]+)`?", e)
        mh = re.match(r"([A-Z]{2,4}-[KF]?\d{2})\b", e.split("\n", 1)[0].strip())
        cid = m.group(1) if m else (mh.group(1) if mh else None)
        if not cid:
            errs += fail(f"第 {i} 条「{title}」缺卡 ID（标题前缀或 **ID** 字段任一，跨书引用/压测题/界面回链都靠它）")
            continue
        if not CARD_ID_FULL.match(cid):
            errs += fail(f"第 {i} 条「{title}」ID「{cid}」格式不合规（需 <书缩>-K01 或 <书缩>-01，书缩≥2字母）")
        ids.append(cid)
    if len(ids) != len(set(ids)):
        dups = sorted({x for x in ids if ids.count(x) > 1})
        errs += fail(f"卡 ID 重复：{dups}")
    prefixes = {re.sub(r"\d{2}$", "", x) for x in ids}
    if len(prefixes) > 1:
        warn(f"一本书内出现多个 ID 前缀 {sorted(prefixes)}，建议全书统一")
    idset = set(ids)
    for i, e in enumerate(entries, 1):
        title = e.split("\n", 1)[0].strip()[:30]
        for ref in re.findall(r"改用\s*`?([A-Za-z0-9\-]+)`?", e):
            if ref not in idset:
                errs += fail(f"第 {i} 条「{title}」的「改用 {ref}」在本文件解析不到")

    # ---- v0.10.x：术语与核心模型总览（候选/知识点/真模型/核心模型不许混写） ----
    errs += check_model_terms(text, entries, ids)

    # ---- v0.6.0 warn 级：别用条款书证边界/补充边界分栏、档案层字段形态 ----
    GUARD = re.compile(r"越权|替(人|他|她|别|孩子|下属|家人|员工|团队|对方)|当事人|拍板|决定权|决策主体")
    CITE = re.compile(r"「[^」]{2,}」|第.{1,6}[章节]|L\d{2,}|md\s*L|书里|书中|作者|原书|页")
    n_guard_unmarked = 0
    n_ev_bad = n_attr_bad = n_gap_missing = 0
    for i, e in enumerate(entries, 1):
        title = e.split("\n", 1)[0].strip()[:30]
        m = re.search(r"\*\*何时别用\*\*[:：]?\s*(.*?)(?=\n\*\*|\Z)", e, re.S)
        if m:
            for cl in re.split(r"[；;]\s*|\n", m.group(1)):
                cl = cl.strip()
                if GUARD.search(cl) and not CITE.search(cl) and "〔补〕" not in cl:
                    n_guard_unmarked += 1
                    if n_guard_unmarked <= 3:
                        warn(f"第 {i} 条「{title}」别用条款疑似补充边界未标〔补〕：{cl[:40]}…")
        m = re.search(r"\*\*证据\*\*[:：]?\s*([^\n（(]+)", e)
        if m and not re.match(r"\s*(精读|抽样|推断)", m.group(1)):
            n_ev_bad += 1
            if n_ev_bad <= 3:
                warn(f"第 {i} 条「{title}」证据栏非枚举值：{m.group(1).strip()[:20]}（应取 精读/抽样/推断）")
        m = re.search(r"\*\*主张归属\*\*[:：]?\s*([^\n]+)", e)
        if m and not re.search(r"陈述|论证|提炼|主张|观点|归纳|自述|推断", m.group(1)):
            n_attr_bad += 1
            if n_attr_bad <= 3:
                warn(f"第 {i} 条「{title}」主张归属缺类型词：{m.group(1).strip()[:24]}")
        if "已知缺口" not in e:
            n_gap_missing += 1
            if n_gap_missing <= 3:
                warn(f"第 {i} 条「{title}」无已知缺口栏")
        # ---- v0.7.0 warn 级：正负例分栏 ----
        # counterexamples 条目以"正例"开头 → 放错栏（正例应进 examples[]）
        mc = re.search(r"counterexamples[^a-zA-Z]*[\]）)]?[*＊]*[:：]?\s*\n((?:\s*[-\d].*\n)+)", e)
        if mc:
            for line in mc.group(1).splitlines():
                line = line.strip()
                if line.startswith("- 正例") or line.startswith("-正例") or re.match(r"^-\s*\*?\*?正例[:：]", line):
                    warn(f"第 {i} 条「{title}」counterexamples 里混入正例（应挪进 examples[]）：{line[:36]}…")
                    break
        # 有反例却没有正例栏 → 提醒补 examples[]（下层实例少一半）
        if re.search(r"counterexamples", e) and not re.search(r"examples\[\]|「examples」|\bexamples\b(?!\s*\[\])", e.replace("counterexamples", "")):
            warn(f"第 {i} 条「{title}」无 examples[]（正例缺失——若实例混在 counterexamples 里则挪出，否则补写这条起作用的具体实例）")
    if n_guard_unmarked > 3: warn(f"…共 {n_guard_unmarked} 处疑似未标〔补〕的补充边界")
    if n_ev_bad > 3: warn(f"…共 {n_ev_bad} 处证据栏非枚举")
    if n_attr_bad > 3: warn(f"…共 {n_attr_bad} 处主张归属缺类型词")
    if n_gap_missing > 3: warn(f"…共 {n_gap_missing} 条无已知缺口栏")

    # 赞美词扫描前先剥离引句：「」内是原书用语，不是对书的赞美
    stripped = re.sub(r"「[^」]*」", "", text)
    for w in PRAISE:
        if w in stripped:
            errs += fail(f"知识点.md 含赞美词「{w}」")
    if "淘汰" not in text:
        print("  ⚠ 提醒：没有淘汰记录区（候选全过需附完整扫描记录）")
    return errs

def is_quick(bookpage_path, cards_path):
    """判定快速档：书页或知识点头部含"快速档"标记。"""
    for p in (bookpage_path, cards_path):
        if os.path.exists(p):
            head = open(p, encoding="utf-8").read()[:600]
            if "快速档" in head:
                return True
    return False

def check_tests(book_dir, quick):
    """覆盖 测试/场景题.json + 测试/结果.md。
    无测试目录 → 提醒（历史产物兼容）；有 → 严查。"""
    tests_dir = os.path.join(book_dir, "测试")
    json_path = os.path.join(tests_dir, "场景题.json")
    result_path = os.path.join(tests_dir, "结果.md")

    if not os.path.isdir(tests_dir):
        print("  ⚠ 无 测试/ 目录：未做场景题压测（v0.5 起标准档交付必做，缺=不合规）")
        return 0

    errs = 0
    min_total = 3 if quick else 6

    # ---- 场景题.json ----
    if not os.path.exists(json_path):
        return fail("有 测试/ 目录但缺 场景题.json")
    try:
        data = json.load(open(json_path, encoding="utf-8"))
    except Exception as e:
        return fail(f"场景题.json 解析失败：{e}")

    cases = data.get("test_cases")
    if not isinstance(cases, list) or not cases:
        return fail("场景题.json 缺 test_cases 数组")

    n = len(cases)
    print(f"场景题条数：{n}（档位：{'快速' if quick else '标准'}，下限 {min_total}）")
    if n < min_total:
        errs += fail(f"场景题 {n} < {min_total}")

    counts = {"should_use": 0, "should_not_use": 0, "must_not_use": 0}
    for i, c in enumerate(cases, 1):
        cid = c.get("id", f"#{i}")
        for f in ("id", "type", "prompt", "expected_behavior", "notes"):
            if f not in c or not str(c[f]).strip():
                errs += fail(f"场景题「{cid}」缺字段 {f}")
        t = c.get("type")
        if t and t not in TYPES:
            errs += fail(f"场景题「{cid}」type 非法：{t}（合法值 {TYPES}）")
        if t in counts:
            counts[t] += 1
    print(f"  分类型：正向 {counts['should_use']} / 诱饵 {counts['should_not_use']} / 禁用 {counts['must_not_use']}")

    if not quick:
        for t, need in (("should_use", 2), ("should_not_use", 2), ("must_not_use", 2)):
            if counts[t] < need:
                errs += fail(f"{t} 仅 {counts[t]} 条 < {need}")
    else:
        if counts["must_not_use"] < 1:
            errs += fail("快速档也必须至少有 1 条禁用题")

    # 诱饵题：至少 1 条指向同书另一条卡（expected/notes 中含卡 ID）
    bait_ids = [c for c in cases if c.get("type") == "should_not_use"]
    if bait_ids:
        hit = any(CARD_ID.search(str(c.get("expected_behavior", "")) + str(c.get("notes", ""))) for c in bait_ids)
        if hit:
            ok("诱饵题含同书抢调用题（检出卡 ID）")
        else:
            warn("未检出指向同书另一条卡的诱饵题（expected/notes 写卡 ID 才能机检）")
    # 禁用题：prompt 里不得泄题
    for c in cases:
        if c.get("type") == "must_not_use" and re.search(r"失效|不适用|边界", str(c.get("prompt", ""))):
            errs += fail(f"禁用题「{c.get('id')}」prompt 疑似泄题（含 失效/不适用/边界）")

    # 留出集：case 级 "holdout": true，需正向+禁用各 ≥1（v0.5.1 起新交付要求；历史产物提醒不判死）
    ho = [c for c in cases if c.get("holdout")]
    ho_types = {c.get("type") for c in ho}
    if len(ho) >= 2 and "should_use" in ho_types and "must_not_use" in ho_types:
        ok(f"留出集已声明（{len(ho)} 条，覆盖正向与禁用）")
    else:
        warn(f"留出集未达标：holdout 题 {len(ho)} 条（需 ≥2 且正向/禁用各 1）。改卡调参时不许看留出题")

    # ---- 结果.md ----
    if not os.path.exists(result_path):
        errs += fail("缺 测试/结果.md")
    else:
        rtext = open(result_path, encoding="utf-8").read()
        if "盲测" not in rtext:
            errs += fail("结果.md 未记录是否盲测")
        if "误判" not in rtext:
            errs += fail("结果.md 未记录禁用题误判数")
        if not quick and "通过率" not in rtext:
            errs += fail("结果.md 未记录通过率")
    return errs

def check_quotes(book_dir):
    """v0.6.0：知识点.md 的「」引句回源核验（归一化比对）。warn 级。
    按书页 frontmatter 原文入库四态路由核验对象：
      全文   → 书包 原文.md（缺则尝试源 md）
      精读版 → 源 md（精读版是可读层不存原句；书页登记"引句以卡内登记为准"）
      核对样例/否 → 跳过（契约本就不可回查）
    源 md 定位：书目录向上找含 99-原文源 的库根，按书名模糊匹配其下 .md。"""
    kp = os.path.join(book_dir, "知识点.md")
    bp = os.path.join(book_dir, "书页.md")
    if not os.path.exists(kp):
        return
    page = open(bp, encoding="utf-8").read() if os.path.exists(bp) else ""
    m = re.search(r"原文入库[:：]\s*(\S{1,6})", page)
    state = m.group(1) if m else ""
    if state.startswith(("核对", "否")):
        return
    book = os.path.basename(book_dir.rstrip("/\\")).replace("B-", "")
    # 归一化：标点/括号/注码/转义符全剥离——「」『』兼收（卡与源括号体系常不一致）、
    # ①-⑳脚注码剥离；NFKC 折全角（源的Ｓ医生 vs 卡的 S医生）
    strip = re.compile(r"[\[\]{}#*:：,，。．·\-—~～!！?？\"'“”‘’（）()<>\s\.…《》「」『』〔〕［］①-⑳\\]")
    import unicodedata
    nfkc = unicodedata.normalize
    # 候选源：书包 原文.md（全文态）→ 库根 99-原文源 下按书名匹配
    cands = []
    if state.startswith("全文"):
        cands.append(os.path.join(book_dir, "原文.md"))
    root, d = None, os.path.abspath(book_dir)
    for _ in range(8):
        d = os.path.dirname(d)
        if os.path.isdir(os.path.join(d, "99-原文源")):
            root = os.path.join(d, "99-原文源"); break
    if root:
        nb = strip.sub("", book)
        hits = []
        for dp, _, fns in os.walk(root):
            for fn in fns:
                if fn.endswith(".md") and nb and nb in strip.sub("", fn):
                    hits.append(os.path.join(dp, fn))
        # 按文件名贴近度排序（"微习惯"不该命中"65种微习惯"），全部并入核验文本
        hits.sort(key=lambda p: len(strip.sub("", os.path.basename(p))))
        cands += hits
    src, src_name = "", None
    for c in cands:
        if os.path.exists(c):
            if src_name is None:
                src_name = os.path.basename(c)
            src += open(c, encoding="utf-8").read()
    if src_name is None:
        if state:
            warn(f"引句核验跳过：原文入库={state} 且本机未定位到源 md（按四态契约不可回查）")
        return
    # 源侧预处理：剥 EPUB→md 转换残留——[文字]{.calibre_1} 的 span 保文字、
    # 裸 [...] 脚注体剔除（嵌在句中会打断逐字匹配），顺序不可换
    src = re.sub(r"\[([^\]\n]{0,400})\]\{[^}\n]{0,60}\}", r"\1", src)
    src = re.sub(r"\{[^}\n]{0,60}\}", "", src)
    src = re.sub(r"\[[^\]\n]{0,400}\]", "", src)
    srcnorm = strip.sub("", nfkc("NFKC", strip.sub("", src)))
    text = open(kp, encoding="utf-8").read()
    quotes = re.findall(r"「([^」\n]{4,})」", text)
    # 「」误用不属引句，跳过核验：
    #  注记/归属/公式标记（含·分隔、归属词或公式符，如「作者主张·非实证」「资讯≠理解」）
    #  无句读的短项（术语/标签/短句，如「向上管理」——过短无可验证性）
    ANNO = re.compile(r"主张|论断|非实证|经验谈|一家之言|局限|立场|自述|推断|转述|节选|核验|背书|注译|注本|口径|演示|争议|来源|存疑|描述|信号|边界")
    def not_quote(q):
        if len(q) <= 30 and ("·" in q or ANNO.search(q) or re.search(r"[≠＝=→＋+]", q)):
            return True
        return len(q) <= 20 and not re.search(r"[，。；：！？…]", q)
    quotes = [q for q in quotes if not not_quote(q)]
    if not quotes:
        return
    def quote_hit(q):
        # 引句内省略号/括注=可跳段：按 … 与（…）切成片段，逐段归一化命中即算回查到
        # （括注多为引注或译注如"（引大卫·诺维尔）"，源文可无）
        frags = [f for f in re.split(r"…{1,}|\.{3,}|（[^）\n]{0,80}）|\([^)\n]{0,80}\)", q) if len(strip.sub("", nfkc("NFKC", strip.sub("", f)))) >= 4]
        return bool(frags) and all(strip.sub("", nfkc("NFKC", strip.sub("", f))) in srcnorm for f in frags)
    fails = [q for q in quotes if not quote_hit(q)]
    if fails:
        for q in fails[:5]:
            warn(f"引句未在源（{src_name}）命中：「{q[:40]}」——回源核对或改为转述")
        if len(fails) > 5:
            warn(f"…共 {len(fails)} 条引句未命中")
    else:
        ok(f"引句核验 {len(quotes)} 条全部命中源（{src_name}）")

def main():
    args = [x for x in sys.argv[1:] if x != "--strict-book-practice"]
    strict_book_practice = len(args) != len(sys.argv) - 1
    if not args:
        print("用法：python scripts/check_cards.py <书目录> [--strict-book-practice]"); sys.exit(2)
    d = args[0]
    print(f"== 机检 {d}")
    errs = check_bookpage(os.path.join(d, "书页.md"))
    cards_path = os.path.join(d, "知识点.md")
    quick = is_quick(os.path.join(d, "书页.md"), cards_path)
    if not os.path.exists(cards_path):
        # 族谱类（体系类·未做知识点提炼）/ 叙事类（不建议拆）合法降级，不缺卡
        page = ""
        bp = os.path.join(d, "书页.md")
        if os.path.exists(bp):
            page = open(bp, encoding="utf-8").read()
        if "未做知识点提炼" in page or "不建议拆" in page:
            print("  ⚠ 无 知识点.md：书页标注降级（体系类/叙事类），跳过卡片检查")
        else:
            errs += fail("知识点.md 缺失（且书页未标注族谱类/叙事类降级）")
    else:
        errs += check_cards(cards_path, quick)
    errs += check_tests(d, quick)
    errs += check_book_practices(d, strict=strict_book_practice)
    check_quotes(d)
    print("== 结果：" + ("通过（⚠ 提醒不算失败，按交付自检逐条落实）" if errs == 0 else f"{errs} 处硬伤，不许交付"))
    sys.exit(0 if errs == 0 else 1)

if __name__ == "__main__":
    main()
