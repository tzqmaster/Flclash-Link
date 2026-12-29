#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
从一份已调优的 FlClash / mihomo 配置反向生成覆写脚本 main.js
—— 保证脚本产出的策略组/规则与那份配置完全一致

用法:
  python gen_override_js.py [profile路径] [输出路径]
"""
import sys, json, yaml, datetime

SRC = sys.argv[1] if len(sys.argv) > 1 else \
    '/Users/zaiquantao/Library/Application Support/com.follow.clash/profiles/368389100727701504.yaml'
OUT = sys.argv[2] if len(sys.argv) > 2 else 'main.js'

d = yaml.safe_load(open(SRC, encoding='utf-8'))
rules = d['rules']
groups = d['proxy-groups']

TEST = {"url": "https://www.google.com/generate_204", "interval": 300, "lazy": False,
        "timeout": 8000, "expected-status": 204, "max-failed-times": 3}
URLTEST = dict(TEST, tolerance=50)

# 区域组：用正则从实际节点里挑，换节点 / 改名都不会失效
REGION = {
    '🇭🇰 香港优选':  ('url-test', r'🇭🇰', URLTEST),
    '🇯🇵 日本优选':  ('url-test', r'🇯🇵', URLTEST),
    '🇸🇬 新加坡优选': ('url-test', r'🇸🇬', URLTEST),
    '🇺🇸 美国优选':  ('url-test', r'🇺🇸', URLTEST),
    '🇬🇧 英国优选':  ('url-test', r'🇬🇧', URLTEST),
    '🇯🇵 日本专线':  ('url-test', r'🇯🇵.*专线', URLTEST),
    '🇸🇬 新加坡专线': ('url-test', r'🇸🇬.*专线', URLTEST),
    '🇭🇰 香港专线':  ('url-test', r'🇭🇰.*专线', URLTEST),
    '🇺🇸 美国流媒体': ('url-test', r'🇺🇸.*流媒体', URLTEST),
    '🇨🇳 台湾专线':  ('url-test', r'台湾.*专线', URLTEST),
}
ALL_GROUP = '♻️ 自动选择'
FB_GROUP = '🛡️ 故障转移'

# 线路分组：每个地区一个「可手选」的组，组内第一项是该区的自动优选组，
# 后面才是这条线路上所有具体节点 —— 用来在「那个场景走哪条线」时逐条挑。
LINE_GROUPS = [
    ('🇭🇰 香港线路', r'🇭🇰', '🇭🇰 香港优选'),
    ('🇯🇵 日本线路', r'🇯🇵', '🇯🇵 日本优选'),
    ('🇸🇬 新加坡线路', r'🇸🇬', '🇸🇬 新加坡优选'),
    ('🇺🇸 美国线路', r'🇺🇸', '🇺🇸 美国优选'),
    ('🇬🇧 英国线路', r'🇬🇧', '🇬🇧 英国优选'),
    ('🇨🇳 台湾线路', r'台湾', '🇨🇳 台湾专线'),
]
LINE_NAMES = [x[0] for x in LINE_GROUPS]
# 场景组的默认线路（放成员第一位 = 首次使用默认选中）
SCENARIO_DEFAULT = {
    '🐙 开发': '🇭🇰 香港优选',
    '🎯 Google': '🇭🇰 香港优选',
    '🐦 X/Twitter': '🇭🇰 香港优选',
    '🌐 未匹配': 'DIRECT',
}
NO_INJECT = {'🧪 节点测速'}
# 🌐 未匹配 不引用 🚀 节点选择——否则节点选择会被折叠、首页看不到
REMOVE_FROM = {'🌐 未匹配': ['🚀 节点选择']}
# 这两个 fallback 组原先写死了日本节点名，机场一改名就 Not find；
# 改为动态 pick 从实际订阅节点里取，后面只拼兜底的地区线路组。
JP_FALLBACK = {
    '🇯🇵 日本稳定': ["🇭🇰 香港线路", "🇯🇵 日本线路", "🇸🇬 新加坡线路",
                  "🇺🇸 美国线路", "🇬🇧 英国线路", "🇨🇳 台湾线路"],
    '🤖 AI': ["🇸🇬 新加坡优选", "🇭🇰 香港线路", "🇯🇵 日本线路", "🇸🇬 新加坡线路",
             "🇺🇸 美国线路", "🇬🇧 英国线路", "🇨🇳 台湾线路"],
}


def js(v):
    return json.dumps(v, ensure_ascii=False)


lines_head = []
lines_region = []
lines_line = []
lines_scene = []
for g in groups:
    name = g['name']
    if name in REGION:
        typ, pat, opts = REGION[name]
        lines_region.append("  grp(%s, '%s', pick(/%s/), %s);" % (js(name), typ, pat, js(opts)))
    elif name == ALL_GROUP:
        # 自动选择：全部节点 + 6 个地区线路组（组内含 fallback，选区即整区故障转移）
        lines_head.append("  grp(%s, 'url-test', names.slice().concat(%s), %s);" % (js(name), js(LINE_NAMES), js(URLTEST)))
    elif name == FB_GROUP:
        # 故障转移：全部节点 + 6 个地区线路组
        lines_head.append("  grp(%s, 'fallback', names.slice().concat(%s), %s);" % (js(name), js(LINE_NAMES), js(TEST)))
    else:
        members = list(g.get('proxies', []))
        for rm in REMOVE_FROM.get(name, []):
            if rm in members:
                members.remove(rm)
        if name not in NO_INJECT:
            dft = SCENARIO_DEFAULT.get(name)
            if dft:
                if dft in members:
                    members.remove(dft)
                members.insert(0, dft)
            for ln in LINE_NAMES:
                if ln not in members:
                    members.append(ln)
        extra = {}
        if g.get('include-all-proxies'):
            extra["include-all-proxies"] = True
        for k in ('url', 'interval', 'lazy', 'timeout', 'expected-status',
                  'max-failed-times', 'tolerance'):
            if k in g:
                extra[k] = g[k]
        if name in JP_FALLBACK:
            members_js = "pick(/🇯🇵.*专线/).concat(pick(/🇯🇵日本高速0[23]\\|BGP/), %s)" % js(JP_FALLBACK[name])
        else:
            members_js = js(members)
        lines_scene.append("  grp(%s, %s, %s%s);" % (
            js(name), js(g['type']), members_js,
            (", " + js(extra)) if extra else ""))

for gname, pat, auto in LINE_GROUPS:
    # fallback 组：成员 = 该地区全部节点（纯节点，不套 url-test 组），
    # sortFallback 把专线/流媒体/稳定类排前面、高速类兜底 —— 第一个可用即为主节点
    lines_line.append(
        "  grp(%s, 'fallback', sortFallback(pick(/%s/)), %s);" % (js(gname), pat, js(TEST)))

GROUPS_JS = "\n".join(lines_head + lines_region + lines_line + lines_scene)
TOTAL_GROUPS = len(groups) + len(LINE_GROUPS)
RULES_JS = "\n".join("  " + js(r) + "," for r in rules)
TODAY = datetime.date.today().isoformat()

TEMPLATE = """// =====================================================================
//  FlClash / mihomo 覆写脚本（由已调优配置自动生成）
//  生成日期: @TODAY@
//  作用: 剔除伪节点 -> 重建 @NG@ 个策略组 -> 覆盖 @NR@ 条规则 -> Apple 直连
//
//  用法一（最稳）: FlClash -> 配置 -> 选中订阅 -> 右上角「脚本」
//                -> 粘贴本文件全文 -> 保存 -> 重新拉取订阅
//  用法二: 填 raw 链接，设备拉订阅时自动获取最新版
//          https://raw.githubusercontent.com/tzqmaster/Flclash-Link/main/main.js
//
//  设计要点:
//   1. 区域组用正则从实际节点里挑，换节点 / 改名都不会失效
//   2. 规则整段覆盖，不依赖机场订阅自带的规则
//   3. 兜底 = 走代理；国内由 GEOSITE,cn / .cn / GEOIP,cn 三层拦回直连
//   4. 全文 ES5 写法（var / function / 无箭头函数），兼容各版本脚本引擎
// =====================================================================

function main(config) {
  // ---------- 1. 剔除伪节点（"剩余流量""套餐到期"这类会被测速误选）----------
  var FAKE = /剩余流量|套餐到期|官网|过期|重置/;
  var proxies = (config.proxies || []).filter(function (p) {
    return p && p.name && !FAKE.test(p.name);
  });
  config.proxies = proxies;

  var names = [];
  for (var i = 0; i < proxies.length; i++) names.push(proxies[i].name);

  function pick(re) {
    return names.filter(function (n) { return re.test(n); });
  }

  // fallback 组内排序：专线/流媒体/稳定类优先（更稳、IP 不易变），高速类兜底
  function sortFallback(arr) {
    var prefer = /专线|流媒体|稳定|洛杉矶/;
    var head = [], tail = [];
    for (var i = 0; i < arr.length; i++) {
      if (prefer.test(arr[i])) head.push(arr[i]); else tail.push(arr[i]);
    }
    return head.concat(tail);
  }

  // ---------- 2. 重建策略组 ----------
  var groups = [];
  function grp(name, type, members, extra) {
    var g = { name: name, type: type, proxies: members };
    if (extra) {
      for (var k in extra) { if (extra.hasOwnProperty(k)) g[k] = extra[k]; }
    }
    if (!g.proxies.length) g.proxies = names.length ? [names[0]] : ['DIRECT'];
    groups.push(g);
  }

@GROUPS@

  config['proxy-groups'] = groups;

  // ---------- 3. 覆盖规则 ----------
  config.rules = RULES;

  // ---------- 4. Apple 直连补丁（DNS 侧）----------
  if (config.dns) {
    var apple = ['*.apple.com', '*.icloud.com', '*.mzstatic.com', '*.aaplimg.com',
                 '*.cdn-apple.com', '*.icloud-content.com', '*.itunes.com', '*.me.com'];
    var cur = config.dns['fake-ip-filter'] || [];
    for (var j = 0; j < apple.length; j++) {
      if (cur.indexOf(apple[j]) < 0) cur.push(apple[j]);
    }
    config.dns['fake-ip-filter'] = cur;
  }

  return config;
}

// ---------- 规则表（@NR@ 条）----------
var RULES = [
@RULES@
];
"""

out = (TEMPLATE.replace('@TODAY@', TODAY)
              .replace('@NG@', str(TOTAL_GROUPS))
              .replace('@NR@', str(len(rules)))
              .replace('@GROUPS@', GROUPS_JS)
              .replace('@RULES@', RULES_JS))

open(OUT, 'w', encoding='utf-8').write(out)
print('已生成 %s: %.1f KB | 组 %d | 规则 %d' % (OUT, len(out) / 1024, TOTAL_GROUPS, len(rules)))
