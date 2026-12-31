# 万卷源 · SRT 字幕 → transcript.md 正文段（带 t= 锚点）
#
# 用法: python normalize_sub.py <srt_path> <transcript_md_path>
# 行为: 保留 transcript.md 第一个 <!-- t= 之前的部分（frontmatter + 头部说明），
#       正文替换为字幕分段，每段前置 <!-- t=HH:MM:SS -->。
# 切段规则（平台 AI 字幕通常没有标点，所以不能只靠句号）:
#   1. 行尾是句末标点 → 切
#   2. 段长 ≥ SOFT 秒，且与下一行之间有 ≥ GAP 秒停顿 → 切
#   3. 段长 ≥ SOFT 秒，且下一行以转折词开头（那/但是/首先/然后…）→ 切（AI 字幕行首尾相接、没有停顿时靠这条）
#   4. 段长 ≥ HARD 秒 → 强制切
import io, re, sys

SOFT, HARD, GAP = 15.0, 30.0, 0.3
TURN = re.compile(r'^(那|但是|但|首先|其次|然后|接下来|而且|另外|所以|最后|比如|同时|不过|当然)')
TS = r'(\d+):(\d+):(\d+)[,.](\d+)'

def sec(h, m, s, frac):
    return int(h) * 3600 + int(m) * 60 + int(s) + float('0.' + frac)

def parse(raw):
    raw = raw.lstrip('\ufeff').replace('\r\n', '\n')
    out = []
    for block in re.split(r'\n\s*\n', raw.strip()):
        m = re.search(TS + r'\s*-->\s*' + TS, block)
        if not m:
            continue
        text = ' '.join(l.strip() for l in block[m.end():].strip().split('\n') if l.strip())
        if text:
            g = m.groups()
            out.append((sec(*g[:4]), sec(*g[4:]), text))
    return out

def join(a, b):
    return a + (' ' if a and re.match(r'[A-Za-z0-9]', b) and re.search(r'[A-Za-z0-9]$', a) else '') + b

def segment(items):
    segs, buf, t0 = [], '', None
    for i, (st, en, txt) in enumerate(items):
        if t0 is None:
            t0 = st
        buf = join(buf, txt)
        nxt = items[i + 1][0] if i + 1 < len(items) else None
        nxt_txt = items[i + 1][2] if nxt is not None else ''
        span = en - t0
        if (re.search(r'[。！？!?]$', txt) or span >= HARD
                or (span >= SOFT and nxt is not None and (nxt - en >= GAP or TURN.match(nxt_txt)))
                or nxt is None):
            segs.append((t0, buf)); buf, t0 = '', None
    return segs

def ts(x):
    return f'{int(x // 3600):02d}:{int(x % 3600 // 60):02d}:{int(x % 60):02d}'

def main():
    srt_path, md_path = sys.argv[1], sys.argv[2]
    segs = segment(parse(io.open(srt_path, encoding='utf-8').read()))
    body = ''.join(f'<!-- t={ts(t)} -->\n\n{b}\n\n' for t, b in segs)
    head = io.open(md_path, encoding='utf-8').read().split('<!-- t=')[0]
    io.open(md_path, 'w', encoding='utf-8').write(head + body)
    print(f'segments: {len(segs)} | chars: {sum(len(b) for _, b in segs)}')

if __name__ == '__main__':
    main()
