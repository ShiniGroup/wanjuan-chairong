#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""extract_cover.py — 电子书封面提取（epub→md 转换同步步骤）

用法:
    python extract_cover.py <电子书路径> <输出图片路径（不带扩展名或带.jpg）>

行为:
    - .epub：直接解 zip，按 OPF 声明（cover-image property / meta name="cover"）
      定位封面；找不到则退回"文件名含 cover 的最大图"，再退到 images/ 下最大图。
    - .mobi/.azw3：纯 Python 解 PalmDB 记录结构，按图片魔数（JPEG/PNG/GIF）
      扫出图片记录，首图即封面（mobipocket 惯例）。零依赖。
    - .pdf：调 calibre 的 ebook-meta --get-cover；无 calibre 则记"未提取"。
      calibre 通过 PATH 或 Program Files 下的 Calibre* 目录自动探测。
    - 输出扩展名按真实内容（jpg/png/webp）写，与入参扩展名无关。
    - 成功打印提取出的文件路径；失败打印 FAIL 并 exit 1。封面失败不阻断拆解。
"""
import os, re, sys, zipfile, subprocess, shutil
from urllib.parse import unquote

def _find_ebook_meta():
    if shutil.which("ebook-meta"):
        return shutil.which("ebook-meta")
    import glob
    for root in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", "")):
        if not root:
            continue
        hits = glob.glob(os.path.join(root, "Calibre*", "ebook-meta.exe"))
        if hits:
            return hits[0]
    return None

def _ext(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return ".png"
    if data[:4] == b"RIFF":
        return ".webp"
    return ".jpg"

def _epub(ep, out_base):
    try:
        z = zipfile.ZipFile(ep)
    except Exception:
        return None
    names = z.namelist()
    try:
        cont = z.read("META-INF/container.xml").decode("utf-8", "replace")
        opf = re.search(r'full-path="([^"]+\.opf)"', cont).group(1)
    except Exception:
        opf = next((n for n in names if n.endswith(".opf")), None)
    if opf:
        xml = z.read(opf).decode("utf-8", "replace")
        base = os.path.dirname(opf).replace(os.sep, "/")
        m = (re.search(r'<item[^>]+properties="[^"]*cover-image[^"]*"[^>]*href="([^"]+)"', xml)
             or re.search(r'<item[^>]+href="([^"]+)"[^>]*properties="[^"]*cover-image[^"]*"', xml))
        if not m:
            mid = re.search(r'<meta\s+name="cover"\s+content="([^"]+)"', xml)
            if mid:
                m = re.search(r'<item[^>]+id="' + re.escape(mid.group(1)) + r'"[^>]*href="([^"]+)"', xml)
        if m:
            href = unquote(m.group(1))
            for cand in (base + "/" + href, href, unquote(base + "/" + href)):
                if cand in names:
                    data = z.read(cand)
                    out = out_base + _ext(data)
                    with open(out, "wb") as f:
                        f.write(data)
                    return out
    imgs = [(z.getinfo(n).file_size, n) for n in names
            if re.search(r"cover[^/]*\.(jpe?g|png|webp)$", unquote(n).lower())]
    if not imgs:
        imgs = [(z.getinfo(n).file_size, n) for n in names
                if re.search(r"\.(jpe?g|png)$", n.lower()) and z.getinfo(n).file_size > 15000]
    if imgs:
        data = z.read(max(imgs)[1])
        out = out_base + _ext(data)
        with open(out, "wb") as f:
            f.write(data)
        return out
    return None

def _mobi(ep, out_base):
    """PalmDB 图片记录提取：首条图片记录即封面（mobipocket 惯例）。"""
    import struct
    try:
        data = open(ep, "rb").read()
        nrec = struct.unpack(">H", data[76:78])[0]
        if nrec < 2 or len(data) < 78 + nrec * 8:
            return None
        offs = [struct.unpack(">I", data[78 + i * 8:82 + i * 8])[0] for i in range(nrec)]
        offs.append(len(data))
        for i in range(nrec):
            rec = data[offs[i]:offs[i + 1]]
            if rec[:2] == b"\xff\xd8":
                out = out_base + ".jpg"
            elif rec[:8] == b"\x89PNG\r\n\x1a\n":
                out = out_base + ".png"
            elif rec[:3] == b"GIF":
                out = out_base + ".gif"
            else:
                continue
            if len(rec) < 3000:
                continue
            with open(out, "wb") as f:
                f.write(rec)
            return out
    except Exception:
        pass
    return None

def _calibre(ep, out_base):
    em = _find_ebook_meta()
    if not em:
        return None
    tmp = out_base + ".tmp"
    try:
        subprocess.run([em, str(ep), "--get-cover", tmp],
                       capture_output=True, timeout=120)
        if os.path.exists(tmp) and os.path.getsize(tmp) > 3000:
            with open(tmp, "rb") as f:
                head = f.read(10)
            out = out_base + _ext(head)
            os.replace(tmp, out)
            return out
    except Exception:
        pass
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return None

def main():
    if len(sys.argv) < 3:
        print("用法: python extract_cover.py <电子书> <输出路径（无扩展名）>")
        sys.exit(2)
    ep, out_base = sys.argv[1], os.path.splitext(sys.argv[2])[0]
    os.makedirs(os.path.dirname(os.path.abspath(out_base)) or ".", exist_ok=True)
    low = ep.lower()
    if low.endswith(".epub"):
        r = _epub(ep, out_base)
    elif low.endswith((".mobi", ".azw3")):
        r = _mobi(ep, out_base) or _calibre(ep, out_base)
    else:
        r = _calibre(ep, out_base)
    if r is None:
        r = _epub(ep, out_base)  # 个别文件扩展名与实格式不符
    if r:
        print(r)
    else:
        print("FAIL")
        sys.exit(1)

if __name__ == "__main__":
    main()
