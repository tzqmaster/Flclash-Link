#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从当前已调优的 mihomo/Clash 配置生成 Stash 覆写文件（.stoverride）。

为什么需要它：
  - main.js 是 FlClash 的 JS 覆写，Stash（iOS）只吃 YAML，用不了。
  - 之前的 iOS 方案是「本地生成含节点凭据的完整 yaml + AirDrop」，
    凭据不能进公开仓库，每次规则更新都要重新 AirDrop，很麻烦。
  - Stash 官方支持 .stoverride 覆写文件（URL 订阅、#!replace 全量替换），
    可以只放 rules + proxy-groups、不放节点凭据 → 公开托管、自动更新。

关键前提：
  覆写里的 proxy-groups 按节点名引用机场节点。所以 Stash 里必须先导入
  「同一个机场订阅」并拉到最新，节点名与本文件一致，策略组才有节点可用。

用法：
  python3 tools/gen_stash_override.py <源配置.yaml> [输出.stoverride]
  python3 tools/gen_stash_override.py ~/Library/Application\ Support/com.follow.clash/config.yaml stash/Rules.stoverride
"""

import io
import os
import sys

import yaml

NAME = "胖猫分流规则 · 国内直连/国外代理"
DESC = (
    "白名单分流：国内服务直连，国外服务走节点；AI 固定日本稳定出口。"
    "需先在 Stash 导入你的机场订阅（与电脑端同一机场），拉到最新后再启用本覆写。"
)

HEADER = """# =====================================================================
#  Stash 覆写文件 (.stoverride)  ——  rules + proxy-groups，不含任何节点凭据
#  由 tools/gen_stash_override.py 生成  |  组: {n_groups} / 规则: {n_rules}
#
#  用法（Stash iOS）：
#    1) 先在 Stash「配置」导入你的机场订阅（含节点，与电脑端同一机场），拉到最新；
#    2) 再导入本覆写 URL：配置 → 右上 + → URL → 粘贴链接 → 下载后「启用覆写」；
#    3) 打开 VPN / TUN 授权。
#
#  ⚠️ 本覆写按「节点名」引用机场节点。机场更新节点名后，若策略组显示无节点，
#     重新拉一次机场订阅即可；仍不行则告诉我重新生成本文件。
#  ⚠️ 本文件不含 server/uuid/订阅地址，可公开托管；节点始终来自你自己的订阅。
# =====================================================================
"""


def build(src_path, out_path):
    with open(src_path, encoding="utf-8") as f:
        d = yaml.safe_load(f)

    groups = d.get("proxy-groups") or []
    rules = d.get("rules") or []
    if not groups or not rules:
        raise SystemExit("源配置缺少 proxy-groups 或 rules，无法生成")

    # 断言：规则目标都在组名内（或 DIRECT/REJECT），不能有悬空引用
    gnames = {g["name"] for g in groups}
    dangling = {}
    for r in rules:
        parts = [p for p in str(r).split(",") if p not in ("no-resolve", "")]
        if len(parts) < 2:
            continue
        tgt = parts[-1]
        if tgt not in gnames and tgt not in ("DIRECT", "REJECT"):
            dangling[tgt] = dangling.get(tgt, 0) + 1
    if dangling:
        raise SystemExit("规则存在悬空目标（源配置不完整）: %s" % dangling)

    # 断言：不含节点凭据（proxies 段不能被写进覆写）
    body_groups = yaml.safe_dump(groups, allow_unicode=True, sort_keys=False,
                                 width=4096, default_flow_style=False)
    for bad in ("ss://", "vmess://", "trojan://", "vless://", "hysteria"):
        if bad in body_groups.lower():
            raise SystemExit("策略组里疑似含节点凭据(%s)，拒绝生成" % bad)

    out = io.StringIO()
    out.write("name: '%s'\n" % NAME)
    out.write("desc: %s\n" % json_quote(DESC))
    out.write("proxy-groups: #!replace\n")
    for line in body_groups.splitlines():
        out.write("  " + line + "\n")  # safe_dump 顶格，缩进到 #!replace 下
    out.write("rules: #!replace\n")
    for r in rules:
        out.write("  - '%s'\n" % str(r).replace("'", "''"))

    header = HEADER.format(n_groups=len(groups), n_rules=len(rules))
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(header + out.getvalue())
    return len(groups), len(rules)


def json_quote(s):
    # 用双引号包住多行 desc，转义特殊字符
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(1)
    src = sys.argv[1]
    out = sys.argv[2] if len(sys.argv) > 2 else "Rules.stoverride"
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    n_g, n_r = build(src, out)
    size = os.path.getsize(out) / 1024
    print("已生成 %s  %.1f KB  |  组 %d / 规则 %d" % (out, size, n_g, n_r))


if __name__ == "__main__":
    main()
