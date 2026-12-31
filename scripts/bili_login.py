# 万卷源 · B站扫码登录 + 官方/AI字幕获取（自有链路）
#
# 为什么自己写：截至 2026-11 实测，B站扫码登录成功后凭证经 Set-Cookie 下发，
# QR poll 返回的 data.url 里不再带 SESSDATA；BBDown 1.6.3 与 bilibili-api-python
# 均因此拿到空凭证。本脚本直接调 passport API，从 session cookie jar 取凭证。
#
# 用法:
#   python bili_login.py login                      扫码登录，凭证写入凭证目录
#   python bili_login.py check                      检查凭证是否仍有效（过期则需重新 login）
#   python bili_login.py sub <BV号|URL> [--out DIR] [--p N] [--lang ai-zh]
#                                                   下载字幕到 DIR/official.<lang>.srt
#
# 凭证目录: 环境变量 WANJUAN_CRED_DIR，默认 ~/.wanjuan-source/bilibili/
#   —— 故意不放在 skill 目录或源材料包里：skill 会被打包分发，源包会被分享。
# 依赖: requests、qrcode（pip install requests qrcode[pil]）；sub 优先用 yt-dlp（在 PATH 中时）。
import json, os, re, shutil, subprocess, sys, time, urllib.parse
import requests

CRED_DIR = os.environ.get("WANJUAN_CRED_DIR") or os.path.join(os.path.expanduser("~"), ".wanjuan-source", "bilibili")
COOKIES = os.path.join(CRED_DIR, "cookies.txt")
CRED_JSON = os.path.join(CRED_DIR, "bili-credential.json")
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0.0.0",
      "Referer": "https://www.bilibili.com"}
KEYS = ("SESSDATA", "bili_jct", "DedeUserID", "DedeUserID__ckMd5", "sid")

def log(msg):
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)

def session(with_cred=False):
    s = requests.Session(); s.headers.update(UA)
    if with_cred and os.path.exists(CRED_JSON):
        ck = json.load(open(CRED_JSON, encoding="utf-8"))
        s.cookies.update({k: v for k, v in ck.items() if k in KEYS and v})
    return s

def login():
    import qrcode
    os.makedirs(CRED_DIR, exist_ok=True)
    qr_png = os.path.join(CRED_DIR, "bili-qr.png")
    s = session()
    deadline = time.time() + 900
    while time.time() < deadline:
        g = s.get("https://passport.bilibili.com/x/passport-login/web/qrcode/generate", timeout=20).json()["data"]
        qrcode.make(g["url"]).save(qr_png)
        log(f"QR_READY {qr_png}  （用B站App扫码，并在手机上点“确认登录”；约180秒过期，过期自动换新码）")
        end = time.time() + 180
        while time.time() < end:
            time.sleep(3)
            p = s.get("https://passport.bilibili.com/x/passport-login/web/qrcode/poll",
                      params={"qrcode_key": g["qrcode_key"]}, timeout=20).json()["data"]
            code = p["code"]
            log("QR_STATE " + {0: "done", 86038: "expired", 86090: "scanned-wait-confirm", 86101: "wait"}.get(code, str(code)))
            if code == 86038:
                break
            if code == 0:
                q = urllib.parse.parse_qs(urllib.parse.urlparse(p.get("url", "")).query)
                ck = {k: q[k][0] for k in KEYS if k in q}
                jar = s.cookies.get_dict()
                ck.update({k: jar[k] for k in KEYS if jar.get(k) and not ck.get(k)})
                ck["refresh_token"] = p.get("refresh_token", "")
                if not ck.get("SESSDATA"):
                    raise SystemExit("LOGIN_FAIL 扫码成功但未拿到 SESSDATA（B站登录流程可能又变了，回报 upstream-sources.md）")
                json.dump(ck, open(CRED_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
                lines = ["# Netscape HTTP Cookie File", ""]
                lines += [f".bilibili.com\tTRUE\t/\tFALSE\t{int(time.time()) + 180 * 86400}\t{k}\t{ck[k]}" for k in KEYS if ck.get(k)]
                open(COOKIES, "w", encoding="utf-8").write("\n".join(lines) + "\n")
                os.remove(qr_png)
                log(f"CRED_SAVED {CRED_DIR}  SESSDATA={ck['SESSDATA'][:8]}***")
                return
    raise SystemExit("LOGIN_TIMEOUT 15分钟内未完成扫码")

def check():
    if not os.path.exists(CRED_JSON):
        log("CRED_MISSING 未登录，先运行: python bili_login.py login"); return False
    d = session(True).get("https://api.bilibili.com/x/web-interface/nav", timeout=20).json().get("data") or {}
    if d.get("isLogin"):
        log(f"CRED_OK uid={d.get('mid')}"); return True
    log("CRED_EXPIRED 凭证已失效，重新运行: python bili_login.py login"); return False

def srt_end(path):
    stamps = re.findall(r"-->\s*(\d+):(\d+):(\d+)[,.](\d+)", open(path, encoding="utf-8").read())
    return max((int(h) * 3600 + int(m) * 60 + int(s) for h, m, s, _ in stamps), default=0)

def sub(target, out, page, lang):
    if "b23.tv" in target:
        target = requests.get(target if target.startswith("http") else "https://" + target,
                              headers=UA, timeout=20, allow_redirects=True).url
    bvid = re.search(r"BV[0-9A-Za-z]{10}", target)
    if not bvid:
        raise SystemExit("SUB_FAIL 没有识别到 BV 号")
    bvid = bvid.group(0)
    view = session().get("https://api.bilibili.com/x/web-interface/view", params={"bvid": bvid}, timeout=20).json()["data"]
    pg = view["pages"][page - 1]
    duration, cid = pg["duration"], pg["cid"]
    os.makedirs(out, exist_ok=True)
    dst = os.path.join(out, f"official.{lang}.srt")
    if shutil.which("yt-dlp") and os.path.exists(COOKIES):
        url = f"https://www.bilibili.com/video/{bvid}/?p={page}"
        subprocess.run(["yt-dlp", "--cookies", COOKIES, "--write-subs", "--sub-langs", lang, "--sub-format", "srt",
                        "--skip-download", "-o", os.path.join(out, "official"), url], check=False,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        method = "yt-dlp"
    else:
        # 兜底：手工接口。实测该接口偶发返回其他视频的字幕，下面的时长校验专门拦这种情况。
        d = session(True).get("https://api.bilibili.com/x/player/v2",
                              params={"aid": view["aid"], "cid": cid}, timeout=20).json().get("data") or {}
        tracks = d.get("subtitle", {}).get("subtitles", [])
        pick = next((x for x in tracks if x.get("lan") == lang), None)
        if pick:
            u = pick["subtitle_url"]
            body = session(True).get("https:" + u if u.startswith("//") else u, timeout=30).json().get("body", [])
            f = lambda x: f"{int(x // 3600):02d}:{int(x % 3600 // 60):02d}:{int(x % 60):02d},{int(x % 1 * 1000):03d}"
            open(dst, "w", encoding="utf-8").write("\n".join(
                f"{i + 1}\n{f(e['from'])} --> {f(e['to'])}\n{e['content']}\n" for i, e in enumerate(body)))
        method = "player/v2"
    if not os.path.exists(dst):
        raise SystemExit(f"SUB_FAIL 无 {lang} 字幕（未登录/凭证过期/该视频无字幕）——按降级链走 P4 ASR")
    end = srt_end(dst)
    if not (duration * 0.7 <= end <= duration + 5):
        bad = dst + ".suspect"
        os.replace(dst, bad)
        raise SystemExit(f"SUB_MISMATCH 字幕结束于 {end}s，视频时长 {duration}s，疑似串片，已改名 {bad}——不要使用")
    log("SUB_DONE " + json.dumps({"file": dst, "lang": lang, "method": method, "bvid": bvid, "cid": cid,
                                  "duration": duration, "subEnd": end}, ensure_ascii=False))

def main():
    a = sys.argv[1:]
    if not a or a[0] not in ("login", "check", "sub"):
        print(__doc__ if __doc__ else open(__file__, encoding="utf-8").read().split("import json")[0]); return
    if a[0] == "login":
        login()
    elif a[0] == "check":
        sys.exit(0 if check() else 1)
    else:
        opt = lambda k, d: a[a.index(k) + 1] if k in a else d
        sub(a[1], opt("--out", os.getcwd()), int(opt("--p", 1)), opt("--lang", "ai-zh"))

if __name__ == "__main__":
    main()
