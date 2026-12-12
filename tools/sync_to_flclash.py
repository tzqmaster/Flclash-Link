#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
把仓库 main.js 一键同步到本机 FlClash，绕开「脚本 URL 不变 → 缓存不重下」的坑。

为什么需要它：
FlClash 的 URL 型覆写脚本按 URL 缓存（scripts/<hash>.js）。只要 URL 没变，
即使 GitHub 上的 main.js 更新了、你在 UI 里反复"更新订阅"，脚本缓存也不会重下，
于是运行配置永远停在旧版规则。

用法：
  python3 tools/sync_to_flclash.py            # 同步脚本缓存 + 热加载运行配置
  python3 tools/sync_to_flclash.py --dry-run  # 只看会做什么
"""

import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request

APP_DIR = os.path.expanduser("~/Library/Application Support/com.follow.clash")
CONFIG = os.path.join(APP_DIR, "config.yaml")
SCRIPTS_DIR = os.path.join(APP_DIR, "scripts")
DB = os.path.join(APP_DIR, "database.sqlite")
API = "http://127.0.0.1:9090"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAIN_JS = os.path.join(ROOT, "main.js")


def log(msg):
    print(msg, flush=True)


def extract_js_rules(path):
    s = io.open(path, encoding="utf-8").read()
    blk = s.split("var RULES = [", 1)[1].split("];", 1)[0]
    return re.findall(r'"([^"]+)"', blk)


def find_script_files():
    """返回 scripts 表里登记的脚本 id -> 缓存文件路径"""
    out = {}
    if not os.path.exists(DB):
        return out
    try:
        con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
        for sid, url in con.execute("SELECT id, url FROM scripts"):
            out[str(sid)] = (url, os.path.join(SCRIPTS_DIR, "%s.js" % sid))
        con.close()
    except Exception as e:
        log("  ! 读 scripts 表失败: %s" % e)
    return out


def http_json(method, path, payload=None, timeout=20):
    url = API + path
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        body = r.read().decode("utf-8", "ignore")
        return r.status, body


def main():
    dry = "--dry-run" in sys.argv

    if not os.path.exists(MAIN_JS):
        log("✗ 找不到 %s" % MAIN_JS)
        return 1
    js_rules = extract_js_rules(MAIN_JS)
    log("仓库 main.js: %d 条规则" % len(js_rules))

    # ---------- 1. 同步脚本缓存 ----------
    scripts = find_script_files()
    if not scripts:
        log("✗ 没找到 FlClash 脚本登记（scripts 表为空或客户端未运行过）")
    src_hash = hashlib.md5(io.open(MAIN_JS, "rb").read()).hexdigest()
    for sid, (url, cache) in scripts.items():
        old_n = 0
        old_hash = ""
        if os.path.exists(cache):
            try:
                old_n = len(extract_js_rules(cache))
            except Exception:
                old_n = -1
            old_hash = hashlib.md5(open(cache, "rb").read()).hexdigest()
        log("  脚本 %s" % sid)
        log("    URL   : %s" % url)
        log("    缓存  : %s (%s 条)" % (cache, old_n))
        if dry:
            same = old_hash == src_hash
            log("    [dry-run] %s" % ("内容已一致" if same else "将覆盖为 %d 条" % len(js_rules)))
            continue
        if old_hash == src_hash:
            log("    内容一致，跳过")
            continue
        if os.path.exists(cache):
            shutil.copy2(cache, cache + ".bak-%s" % time.strftime("%Y%m%d-%H%M%S"))
        shutil.copy2(MAIN_JS, cache)
        log("    ✓ 已覆盖为 %d 条" % len(js_rules))

    # ---------- 2. 同步运行配置 config.yaml ----------
    if not os.path.exists(CONFIG):
        log("✗ 找不到 config.yaml，跳过运行配置同步")
        return 0

    raw = io.open(CONFIG, encoding="utf-8").read()
    # 提取 config 里已存在的 DIRECT 域（带引号列表项）
    have = set()
    for m in re.finditer(r'^\s*-\s*"DOMAIN-SUFFIX,([^,]+),DIRECT"', raw, re.M):
        have.add(m.group(1).strip().lower())

    # 需要前置的直连域（全部从 main.js 里取 DISPLAY 层：只挑在国内直连段前的）
    geo_idx = js_rules.index("GEOSITE,cn,DIRECT") if "GEOSITE,cn,DIRECT" in js_rules else len(js_rules)
    want = []
    for r in js_rules[:geo_idx]:
        m = re.match(r"DOMAIN-SUFFIX,(.+),DIRECT$", r)
        if m:
            want.append(m.group(1).strip())

    add = [d for d in want if d.lower() not in have]
    if not add:
        log("运行配置已包含全部前置直连域，无需改动")
    else:
        log("运行配置缺 %d 条前置直连域: %s" % (len(add), ", ".join(add[:8]) + (" ..." if len(add) > 8 else "")))
        if not dry:
            lines = raw.split("\n")
            anchor = '  - "GEOSITE,cn,DIRECT"'
            idx = next((i for i, l in enumerate(lines) if l.strip() == anchor.strip()), None)
            if idx is None:
                log("  ! 锚点 %s 未找到，跳过" % anchor)
            else:
                shutil.copy2(CONFIG, CONFIG + ".bak-%s" % time.strftime("%Y%m%d-%H%M%S"))
                ins = ['  # ---- 显式直连（防 geosite 漏网走代理，由 sync 脚本维护）----']
                ins += ['  - "DOMAIN-SUFFIX,%s,DIRECT"' % d for d in add]
                lines[idx:idx] = ins
                io.open(CONFIG, "w", encoding="utf-8").write("\n".join(lines))
                log("  ✓ 已插入 %d 条" % len(add))

    # ---------- 3. 热加载 ----------
    if dry:
        log("[dry-run] 跳过热加载")
        return 0
    try:
        st, body = http_json("PUT", "/configs?force=true", {"path": CONFIG}, timeout=30)
        log("热加载: HTTP %d %s" % (st, body[:120]))
    except Exception as e:
        log("热加载失败（不影响下次启动生效）: %s" % e)
        return 0

    time.sleep(2)
    try:
        st, body = http_json("GET", "/rules")
        n = len(json.loads(body).get("rules", []))
        log("✓ 运行配置现有 %d 条规则" % n)
    except Exception as e:
        log("校验失败: %s" % e)
    return 0


if __name__ == "__main__":
    sys.exit(main())
