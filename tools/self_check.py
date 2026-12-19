#!/usr/bin/env python3
"""自检器 — 把 profile.md 里「答应记住的规则」变成会自己跑的检查。

## 为什么需要它

2026-09-15 的诊断：profile.md 739 行、24 条事故教训，但其中**大多数规则没有任何承载物**，
全靠「我记得」。后果已经出现过两次：

  · 期限溢价 ≥1.20 这条每天用于开仓裁定的规则，三周里从未被写进任何 skill 文件
  · profile 1.1j 立的「预测必须逐条记分」，从 2026-08-25 至今从未被执行过一次

> **一条规则在拿到承载物之前不算立住。承诺记住不是机制。**

本脚本承载可自动化的那部分；不可自动化的，至少要在这里被点名。

用法：
    python3 tools/self_check.py            # 全部检查
    python3 tools/self_check.py --quiet    # 只输出问题
"""
import os, sys, re, json, subprocess
from json_load import load_json

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
QUIET = "--quiet" in sys.argv
findings = []


def say(*a):
    if not QUIET:
        print(*a)


def flag(level, where, msg):
    findings.append((level, where, msg))


# ── C1 · Skill spoke 路径校验（profile R-E3，此前全靠人工） ──────────────────
def check_spokes():
    say("\n[C1] Skill spoke 路径校验  (R-E3)")
    skdir = os.path.join(REPO, ".claude/skills")
    n_ref = n_bad = 0
    for root, _, files in os.walk(skdir):
        if "SKILL.md" not in files:
            continue
        hub = os.path.join(root, "SKILL.md")
        txt = open(hub, encoding="utf-8").read()
        name = os.path.basename(root)
        for m in re.finditer(r"`(references/[A-Za-z0-9_\-./]+\.md)`", txt):
            n_ref += 1
            tgt = os.path.join(root, m.group(1))
            if not os.path.exists(tgt):
                n_bad += 1
                flag("P1", f"{name}/SKILL.md", f"spoke 路径不存在：{m.group(1)}")
        # hub 行数（CLAUDE.md 目标 ≤200）
        ln = len(txt.splitlines())
        if ln > 200:
            flag("P3", f"{name}/SKILL.md", f"hub {ln} 行，超 CLAUDE.md 的 200 行目标 {ln-200} 行")
        say(f"  {name:<24} hub {ln:>3} 行   spoke 引用 {len(re.findall(r'`references/', txt)):>2} 处")
    say(f"  合计 {n_ref} 处 spoke 引用，{n_bad} 处失效")


# ── C2 · 孤儿规则检测：profile 里有规则，仓库里没有承载物 ────────────────────
# 这是本脚本最「元」的一项：它检查的是改进机制本身有没有落地。
CARRIERS = [
    # (规则关键词, 规则名, 承载物判据 — 文件名片段或 None 表示「必须人工执行」)
    (r"逐条记分|必须逐条|不记分就学不到", "预测记分（1.1j）", "predictions.md"),
    (r"回放|触发率|一刀切.*触发",           "规则回放（1.1o）", "rule_replay.py"),
    (r"期权扫描前.*必须先.*(价格|缓存)",     "价格缓存刷新（R-D0）", "fetch-prices.yml"),
    (r"spoke 路径是否真实存在|主动验证所有 spoke", "spoke 路径校验（R-E3）", "self_check.py"),
    (r"自己先加一遍|分项加总",               "分项加总校验（1.1s）", "sum_check.py"),
    (r"OTM 漂移超 5pct|锚失效",             "IV 锚漂移判定（1.1w）", None),
    (r"print\(list\(d\.keys|先 `print",      "读 JSON 前打印键名（1.1u）", "jsonsafe.py"),
]


def check_orphan_rules():
    say("\n[C2] 孤儿规则检测：规则存在，但有没有承载物")
    prof = open(os.path.join(REPO, "memory/profile.md"), encoding="utf-8").read()
    inventory = []
    for d in ("tools", "scripts", ".github/workflows", "memory/state"):
        p = os.path.join(REPO, d)
        if os.path.isdir(p):
            inventory += os.listdir(p)
    blob = " ".join(inventory)
    for pat, name, carrier in CARRIERS:
        exists = bool(re.search(pat, prof))
        if not exists:
            say(f"  {name:<26} 规则未在 profile 中找到 — 跳过")
            continue
        if carrier is None:
            say(f"  {name:<26} ⚠ 人工执行（无法自动化，依赖每次自觉）")
            continue
        if carrier in blob:
            say(f"  {name:<26} ✅ 承载物 {carrier}")
        else:
            flag("P2", name, f"规则在 profile 中存在，但仓库里找不到承载物（预期 {carrier}）"
                             f" — 这条规则目前只靠「我记得」，历史上这类规则的失效率是 100%")


# ── C3 · 阈值漂移：skill 里的数字 vs 工具里的数字 ────────────────────────────
def check_threshold_drift():
    say("\n[C3] 阈值漂移：工具与 skill 是否还在说同一套数")
    rr = os.path.join(REPO, "tools/rule_replay.py")
    sk = os.path.join(REPO, ".claude/skills/tail-risk-monitor/SKILL.md")
    if not (os.path.exists(rr) and os.path.exists(sk)):
        return
    rtxt, stxt = open(rr, encoding="utf-8").read(), open(sk, encoding="utf-8").read()
    lits = set(re.findall(r"\b(?:0\.95|1\.00|1\.20|140|150|100|120|20|25)\b",
                          rtxt.split("# ── 被测规则")[1].split("def ")[0]))
    bad = [l for l in sorted(lits) if l not in stxt]
    if bad:
        flag("P2", "rule_replay vs SKILL.md", f"工具使用的阈值在 SKILL.md 中找不到：{', '.join(bad)}")
    say(f"  被测阈值 {len(lits)} 个，漂移 {len(bad)} 个")


# ── C4 · 预测记分卡到期提醒（承载 1.1j） ─────────────────────────────────────
def check_predictions():
    say("\n[C4] 预测记分卡  (1.1j：不记分就学不到)")
    p = os.path.join(REPO, "memory/state/predictions.md")
    if not os.path.exists(p):
        flag("P2", "predictions.md", "记分卡不存在 — 1.1j 自 2026-08-25 立规至今从未执行")
        return
    txt = open(p, encoding="utf-8").read()
    # 只解析「## 明细」段：待验表另算，混在一起会把命中率算错
    detail = txt.split("## 明细")[1].split("## 待验")[0] if "## 明细" in txt else ""
    pend   = txt.split("## 待验")[1].split("## 登记规范")[0] if "## 待验" in txt else ""
    rows = re.findall(r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|(.+)$", detail, re.M)
    prows = re.findall(r"^\|\s*(\d{4}-\d{2}-\d{2})\s*\|(.+)$", pend, re.M)
    import datetime
    today = datetime.date.today().isoformat()
    due = [r for r in prows if r[0] <= today]
    scored = [r for r in rows if "待验" not in r[1] and "⊘" not in r[1]]
    hit = sum(1 for r in scored if "✅" in r[1])
    miss = sum(1 for r in scored if "❌" in r[1])
    say(f"  明细 {len(rows)} 条｜已记分 {len(scored)}（排除⊘）｜✅{hit} ❌{miss}"
        + (f"｜命中率 {hit/len(scored)*100:.1f}%" if scored else "") + f"｜待验 {len(prows)} 条")
    # 与文件里手写的汇总对账——自评偏差方向恒定，必须机器核
    m = re.search(r"命中率（✅ ÷ 已记分）\*\* \| \*\*([\d.]+)%", txt)
    if m and scored and abs(float(m.group(1)) - hit/len(scored)*100) > 0.5:
        flag("P1", "predictions.md",
             f"手写汇总命中率 {m.group(1)}% 与机器计算 {hit/len(scored)*100:.1f}% 不符 — "
             f"自评偏差方向恒定对自己有利，以机器为准")
    if due:
        flag("P1", "predictions.md",
             f"{len(due)} 条预测已到验证时点但仍标「待验」：" +
             "；".join(f"{d} {t.split('|')[0].strip()[:28]}" for d, t in due[:5]))
    else:
        say("  无到期未记分项")

    # ── 分档统计（承载登记规范第 10 条，2026-09-20 立）────────────────────
    # 为什么要机器做：第 10 条最容易被违反的方式不是忘记填，是**全填「高」**。
    # 白皮书 8.1 已论证：任务难度分布窄时校准是平凡满足的——
    # 全判高把握就能让高档看起来很准。所以配额检查必须是装置，不是叮嘱。
    TIER_COL = 3                 # 明细表把握列的位置（验证时点|预测|门槛|把握|结果|记分）
    TIERS = ("高", "中", "低")
    tally = {k: [0, 0, 0] for k in TIERS}        # 档 -> [已记分, ✅, ❌]
    unfiled = 0
    for d, rest in rows:
        cells = [c.strip() for c in ("|" + rest).split("|")]
        tier = cells[TIER_COL] if len(cells) > TIER_COL else ""
        if "待验" in rest or "⊘" in rest:
            continue
        if tier not in TIERS:
            unfiled += 1
            continue
        tally[tier][0] += 1
        tally[tier][1] += "✅" in rest
        tally[tier][2] += "❌" in rest
    n_tiered = sum(v[0] for v in tally.values())
    # 待验表里带把握档的条数 —— 这是新规则有没有被执行的**领先指标**。
    # 已记分那边要等验证时点到期才动，等它涨太慢；待验这边是当场就能看出来的。
    pend_tiered = sum(1 for _, rest in prows
                      if any(f"| {k} " in "|" + rest or f"**{k}**" in rest for k in TIERS))
    say(f"  分档：已分档 {n_tiered} 条｜建档前未分档 {unfiled} 条（不参与分档统计）")
    say(f"        待验 {len(prows)} 条中 {pend_tiered} 条已填把握档"
        + ("  ← 新登记都在填，规则在执行" if pend_tiered else
           "  ⚠ 一条都没填 —— 规则立了但没在执行"))
    for k in TIERS:
        n, h, m2 = tally[k]
        if n:
            say(f"    {k} 档  {n} 条｜✅{h} ❌{m2}｜命中率 {h/n*100:.1f}%")
    if n_tiered < 20:
        say(f"  样本 {n_tiered}/20，**不对分档有效性下任何结论**"
            f"（不到门槛就说「我高把握的准」是拿噪声当发现）")
    else:
        hi_share = tally["高"][0] / n_tiered
        if hi_share > 0.70:
            flag("P1", "predictions.md",
                 f"高档占比 {hi_share:.0%} > 70% — 分档失去区分度。"
                 f"若我不敢把任何一条标成「低」，这个分档就是装饰（登记规范第 10 条配额自检）")
        hi = tally["高"]; lo = tally["低"]
        if hi[0] and lo[0]:
            gap = hi[1]/hi[0] - lo[1]/lo[0]
            say(f"  高低档命中率落差 {gap*100:+.1f}pp — "
                + ("差得开，高档可据以行动" if gap > 0.15 else
                   "**差不开：我的自我评估没有信息量，所有判断应一视同仁打折**"))


# ── C8 · 键名静默失效防线（承载 1.1u，2026-09-20 由人工执行改为装置）────────
def check_keys_rule():
    say("\n[C8] 键名静默失效防线  (1.1u：.get() 对拼错的键不报错)")
    tool = os.path.join(REPO, "tools/key_check.py")
    if not os.path.exists(tool):
        flag("P1", "tools/key_check.py", "1.1u 的承载物不存在")
        return
    r = subprocess.run([sys.executable, tool, "--selftest"],
                       capture_output=True, text=True, cwd=REPO)
    o = r.stdout
    n_safe = o.count("✅ ") - o.count("✅ scripts/burry_13f.py  changes")
    n_raw = sum(1 for l in o.split("\n") if "仍用原生 json.load" in l)
    say(f"  严格加载器：已迁 {n_safe} 个脚本，未迁 {n_raw} 个（迁移是渐进的，不判失败）")
    guard_ok = "✅ scripts/burry_13f.py" in o and "未调用守卫" not in o
    say(f"  不可能值守卫在产出点：{'✅ 已接' if guard_ok else '⛔ 未接'}")
    if not guard_ok:
        flag("P1", "scripts/burry_13f.py", "汇总产出点未调用 impossible_shapes() 守卫（1.1u 第 2 条）")
    st = "自测通过" in o
    say(f"  自测（拿 2026-09-06 真实汇总回放）：{'✅ 抓得住且正常分布零误报' if st else '⛔ 失败'}")
    if not st:
        flag("P1", "tools/key_check.py", "1.1u 的守卫自测未通过 —— 它抓不住立规的那个案例")


# ── C9 · 期权候选全量登记（2026-10-01，借鉴 options-scanner）─────────────────
def check_candidate_ledger():
    say("\n[C9] 期权候选全量登记  (缓冲÷1σ 排序能否被结算检验)")
    ledger = os.path.join(REPO, "memory/state/options-candidates.jsonl")
    journal = os.path.join(REPO, "memory/state/options-journal.md")
    rows = []
    if os.path.exists(ledger):
        with open(ledger, encoding="utf-8") as f:
            rows = [json.loads(l) for l in f if l.strip() and not l.startswith("#")]
    last = max((r["logged"][:10] for r in rows), default=None)
    n_rej = sum(1 for r in rows if r["verdict"] == "否决")
    say(f"  已登记 {len(rows)} 条（否决 {n_rej}）｜最近登记 {last or '—'}")
    jtxt = open(journal, encoding="utf-8").read() if os.path.exists(journal) else ""
    scans = re.findall(r"^## (\d{4}-\d{2}-\d{2}).*扫描", jtxt, re.M)
    # 2026-10-31：红灯日按规则不扫新候选，账本本来就该是空的——不算漏登（否则误报，1.2m ③）。
    #   判据要求 journal 当天明写「红灯日不扫新候选」，不靠猜。
    red = set(re.findall(r"^## (\d{4}-\d{2}-\d{2})(?:(?!\n## ).)*?红灯日不扫新候选", jtxt, re.M | re.S))
    missed = sorted({d for d in scans if d >= "2026-10-01" and (last is None or d > last) and d not in red})
    if missed:
        flag("P2", "memory/state/options-candidates.jsonl",
             f"journal 有扫描但候选未登记：{', '.join(missed)}——漏登的那天无法事后补（不知道当时屏幕上有什么）")
    if rows and n_rej == 0:
        flag("P3", "memory/state/options-candidates.jsonl",
             "只登记了推荐项、零否决——这样的账本检验不了规则挡掉的是不是好单")


# ── C7 · 分项加总校验（承载 1.1s，2026-09-20 由人工执行改为装置）────────────
def check_sums():
    say("\n[C7] 分项加总校验  (1.1s：加不平就写明差额去向)")
    tool = os.path.join(REPO, "tools/sum_check.py")
    if not os.path.exists(tool):
        flag("P1", "tools/sum_check.py", "1.1s 的承载物不存在 —— 该规则退回人工自觉")
        return
    r = subprocess.run([sys.executable, tool, "--all", "--quiet"],
                       capture_output=True, text=True, cwd=REPO)
    tail = [l for l in r.stdout.strip().split("\n") if l.startswith("共 ")]
    say("  " + (tail[-1] if tail else "（无输出）"))
    gaps = [l.strip() for l in r.stdout.split("\n") if "⛔" in l]
    if r.returncode:
        flag("P1", "reports/", f"{len(gaps)} 处分项加总对不上且未写明差额（1.1s）：\n        "
             + "\n        ".join(g[:150] for g in gaps[:4]))
    else:
        say("  ✅ 无「加不平且未说明」的情形")
    # 声明覆盖率——这条检查最大的局限就在这里，必须可见
    decl = sum(1 for l in r.stdout.split("\n") if "声明关系" in l)
    none = sum(1 for l in r.stdout.split("\n") if "未声明任何加总关系" in l)
    say(f"  ⚠ 局限：只核**声明过**的关系。当前 {decl} 份数据表有声明、{none} 份没有。"
        f"\n     忘了声明就不会触发 —— 这是把「每次记得加一遍」降为「记得声明一次」，不是消灭自觉。")


# ── C6 · 「可证伪判断必须登记并带把握档」这条规则有没有承载物 ─────────────
# 2026-09-20 立。为什么需要它：predictions.md 的登记规范立了近一个月，
# 而 12 个会产出可证伪判断的 skill **零个引用它**——规则有了，
# 该触发它的东西都不知道它存在（profile 1.2a）。
# 解法是把规则写进 CLAUDE.md（永远加载），这个检查确保它不被某次编辑悄悄删掉，
# 且 predictions.md 的表结构与之匹配。
def check_forecast_rule():
    say("\n[C6] 可证伪判断的登记规则是否还有承载物")
    claude = os.path.join(REPO, "CLAUDE.md")
    ctxt = open(claude, encoding="utf-8").read() if os.path.exists(claude) else ""
    ok_rule = "把握档" in ctxt and "predictions.md" in ctxt
    say(f"  CLAUDE.md 含把握档规则   {'✅' if ok_rule else '❌ 规则已从 CLAUDE.md 消失'}")
    if not ok_rule:
        flag("P1", "CLAUDE.md",
             "「可证伪判断必须登记并带把握档」不在 CLAUDE.md 里 —— "
             "12 个 skill 没有一个自己引用 predictions.md，删掉这段等于这条规则失效")

    pf = os.path.join(REPO, "memory/state/predictions.md")
    ptxt = open(pf, encoding="utf-8").read() if os.path.exists(pf) else ""
    has_col = "| 把握 |" in ptxt
    say(f"  predictions.md 有把握列  {'✅' if has_col else '❌ 表结构与规则不符'}")
    if not has_col:
        flag("P1", "predictions.md", "待验/明细表缺「把握」列 —— C4 的分档统计会一直数出 0")

    # 会产出可证伪判断的 skill 清单——数量变了要知道（新装 skill 时提醒）
    skdir = os.path.join(REPO, ".claude/skills")
    pat = re.compile(r"目标价|三情景|内在价值|安全边际|PoP|定价缺口|领先.{0,6}季度")
    producers = [n for n in sorted(os.listdir(skdir))
                 if os.path.exists(os.path.join(skdir, n, "SKILL.md"))
                 and pat.search(open(os.path.join(skdir, n, "SKILL.md"), encoding="utf-8").read())]
    say(f"  产出可证伪判断的 skill   {len(producers)} 个，靠 CLAUDE.md 统一约束"
        f"（各自 SKILL.md 不重复写，避免 upstream 冲突）")


# ── C5 · 无触发词的 skill 必须在 CLAUDE.md 路由表里有一行 ───────────────────
# 2026-09-15 装 huashu-report 时发现的缺口：它的 frontmatter 零触发词，
# 而 Merlin/Earner/restaurant-research 都有，于是「帮我做个报告」永远被前三个截胡。
# 这类缺口在装任何第三方 skill 时都会重现，所以要检测而不是记住。
def check_skill_routing():
    say("\n[C5] 无触发词的 skill 是否已进 CLAUDE.md 路由表")
    claude = os.path.join(REPO, "CLAUDE.md")
    ctxt = open(claude, encoding="utf-8").read() if os.path.exists(claude) else ""
    skdir = os.path.join(REPO, ".claude/skills")
    n_no_trigger = 0
    for name in sorted(os.listdir(skdir)):
        hub = os.path.join(skdir, name, "SKILL.md")
        if not os.path.exists(hub):
            continue
        txt = open(hub, encoding="utf-8").read()
        # ⚠ 首跑假阳性修正（2026-09-15）：michael-polanyi 的触发短语写在 description 里，
        #   用「」逐个列举，只是没用「触发词」这三个字。只认字面串会误报。
        #   判据应是「有没有可匹配的短语」，不是「有没有用某个词来标注它们」。
        #   修检测器不改 skill（1.1p：宁可漏报也不要习惯性误报）。
        fm = txt.split("---")[1] if txt.count("---") >= 2 else txt
        quoted = re.findall(r"[「『][^」』]{2,20}[」』]", fm)
        has_trigger = ("触发词" in txt or "唤醒口令" in txt or len(quoted) >= 3)
        if has_trigger:
            continue
        n_no_trigger += 1
        routed = name in ctxt
        say(f"  {name:<24} 无触发词  {'✅ 已在 CLAUDE.md 路由表' if routed else '❌ 未进路由表'}")
        if not routed:
            flag("P2", name,
                 "该 skill 的 frontmatter 没有触发词，且 CLAUDE.md 里没有它的路由规则 — "
                 "它只能靠 description 语义匹配，会被有触发词的同类 skill 截胡。"
                 "解法：在 CLAUDE.md 路由表加一行（不要改第三方文件，upstream 更新会冲突）")
    if n_no_trigger == 0:
        say("  所有 skill 都有触发词，无需路由兜底")

    # ⚠ 2026-10-31 补：CLAUDE.md 一直写着「C5 会逐个核对表里的名字」，实际从未核对——
    #   路由表「单篇文章 → `design`」指向一个不存在的 skill，挂了一个多月没人发现（1.2i 的同一个坑，
    #   而且这次连检测器都只存在于文字里，1.2a）。只核对路由表那一节里反引号包住的名字。
    sec = ctxt.split("# 报告类任务的路由", 1)[-1].split("\n# ", 1)[0] if "# 报告类任务的路由" in ctxt else ""
    names = set()
    for line in sec.splitlines():
        if line.startswith("|") and line.count("|") >= 4:
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) >= 2:
                names.update(re.findall(r"`([a-z0-9][a-z0-9-]+)`", cells[1]))
    missing = sorted(n for n in names if not os.path.exists(os.path.join(skdir, n, "SKILL.md")))
    say(f"  路由表点名的 skill {len(names)} 个，不存在 {len(missing)} 个" + (f"：{', '.join(missing)}" if missing else ""))
    for n in missing:
        flag("P1", "CLAUDE.md 路由表", f"路由到不存在的 skill `{n}`——照着路由表叫会叫不中，看起来却像已经解决了（1.2i）")


# ── C10 · COO 流水线点名的 skill 必须真实存在；运行记录不能烂尾 ─────────────────
# 2026-10-28 建 COO 总调度时同步建。两个失效方式都是静默的：
#   ① 流水线写错 skill 名（同 1.2i 路由表写错名）——照着叫叫不中，看起来却像串好了；
#   ② 运行记录停在「进行中」——跨会话续跑的依据烂在那里，没人知道有活没做完。
# 用声明不用猜（1.2m）：每个 pipeline spoke 第一行声明 <!-- skills: a, b -->，只核声明。
def run_record_state(text):
    """Read 状态： wherever it sits. A bullet used to be reported as 未写状态.

    Only the exact tokens 完成 and 放弃 are closed. 扫描完成 stays open.
    """
    match = re.search(r"状态：\s*(\S+)", text)
    if not match:
        return "未写状态"
    state = match.group(1)
    if state.endswith("。"):
        state = state[:-1]
    return state or "未写状态"


def check_coo_pipelines():
    say("\n[C10] COO 流水线引用与运行记录")
    import datetime
    refdir = os.path.join(REPO, ".claude/skills/coo/references")
    skdir = os.path.join(REPO, ".claude/skills")
    if not os.path.isdir(refdir):
        say("  未安装 coo，跳过")
        return
    for fn in sorted(os.listdir(refdir)):
        if not fn.startswith("pipeline-"):
            continue
        txt = open(os.path.join(refdir, fn), encoding="utf-8").read()
        m = re.search(r"<!--\s*skills:\s*([^>]*?)\s*-->", txt)
        if not m:
            say(f"  {fn:<26} ❌ 无 skills 声明")
            flag("P2", f"coo/{fn}", "流水线没有 <!-- skills: … --> 声明，C10 无法核对它调用的 skill 是否存在")
            continue
        names = [n.strip() for n in m.group(1).split(",") if n.strip()]
        bad = [n for n in names if not os.path.exists(os.path.join(skdir, n, "SKILL.md"))]
        say(f"  {fn:<26} {'✅' if not bad else '❌'} {len(names)} 个 skill" + (f"，不存在：{', '.join(bad)}" if bad else ""))
        if bad:
            flag("P1", f"coo/{fn}", f"流水线点名的 skill 不存在：{', '.join(bad)} — 照着叫会叫不中（1.2i）")
    # 期权基本面反向名单的复核时效（position-discipline 第 17 条，2026-11-05）
    scr = os.path.join(REPO, "memory/state/options-screen.json")
    if os.path.exists(scr):
        rv = load_json(scr).get("reviewed", "1970-01-01")
        age = (datetime.date.today() - datetime.date.fromisoformat(rv)).days
        say(f"  期权基本面名单：上次复核 {rv}（{age} 天前）")
        if age > 35:
            flag("P2", "memory/state/options-screen.json", f"基本面反向名单 {age} 天未复核——用 buffett-analyst / burry 复核后更新 reviewed")
    rundir = os.path.join(REPO, "memory/state/runs")
    if not os.path.isdir(rundir):
        say("  运行记录：0 份")
        return
    today = datetime.date.today()
    stale, n = [], 0
    for fn in sorted(os.listdir(rundir)):
        if not fn.endswith(".md"):
            continue
        n += 1
        txt = open(os.path.join(rundir, fn), encoding="utf-8").read()
        state = run_record_state(txt)
        try:
            d = datetime.date.fromisoformat(fn[:10])
        except ValueError:
            d = today
        if state not in ("完成", "放弃") and (today - d).days > 2:
            stale.append(f"{fn}（{state}，{(today - d).days} 天）")
    say(f"  运行记录：{n} 份｜超过 2 天未完成 {len(stale)} 份")
    for s_ in stale:
        flag("P2", "memory/state/runs", f"运行记录烂尾：{s_} — 续跑或标「放弃」")


# ── C11 · 反馈台账（2026-11-06 改造）：已修的必须有回归测试或写明为什么没有；未关闭的点名 ─────
def check_feedback():
    say("\n[C11] 反馈台账 memory/state/feedback.jsonl")
    fp = os.path.join(REPO, "memory/state/feedback.jsonl")
    if not os.path.exists(fp):
        flag("P2", "memory/state/feedback.jsonl", "反馈台账不存在")
        return
    rows = [json.loads(l) for l in open(fp, encoding="utf-8") if l.strip()]
    opened = [r for r in rows if r.get("status") == "open"]
    say(f"  {len(rows)} 条｜未关闭 {len(opened)}｜已修有测试 {sum(1 for r in rows if r.get('status') == 'fixed' and r.get('test'))}")
    for r in rows:
        if r.get("status") != "fixed":
            continue
        t = r.get("test")
        if not t:
            if not r.get("no_test_reason"):
                flag("P2", r["id"], "已修但没有回归测试，也没写 no_test_reason——同类问题会再来")
            continue
        path, _, name = t.partition("::")
        src = os.path.join(REPO, path)
        if not os.path.exists(src) or not re.search(rf"def {re.escape(name)}\b", open(src, encoding="utf-8").read()):
            flag("P1", r["id"], f"指向的测试不存在：{t}（测试被删或改名，修复失去保护）")
    for r in opened:
        flag("P3", r["id"], f"未关闭：{r['problem'][:60]}｜{r.get('fix', '')[:50]}")


# ── C12 · 扫描报告必须经 verify_scan 核对，且核对后未再改动（2026-11-06 改造） ─────────────
def check_scan_reports():
    import hashlib
    say("\n[C12] 扫描报告核对 memory/state/scans")
    d = os.path.join(REPO, "memory/state/scans")
    if not os.path.isdir(d):
        say("  暂无扫描底稿")
        return
    n = 0
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".md") or fn.endswith(".draft.md"):
            continue
        n += 1
        jp = os.path.join(d, fn[:-3] + ".json")
        txt = open(os.path.join(d, fn), encoding="utf-8").read()
        v = load_json(jp).get("verification") if os.path.exists(jp) else None
        if not v:
            flag("P1", f"scans/{fn}", "报告没跑过 verify_scan——python3 tools/scan.py verify <报告>")
        elif v.get("report_sha256") != hashlib.sha256(txt.encode()).hexdigest():
            flag("P1", f"scans/{fn}", "报告在核对后被改过——重跑 verify")
        elif not v.get("pass"):
            flag("P1", f"scans/{fn}", "核对未通过：" + ", ".join(c["id"] for c in v["checks"] if not c["pass"]))
    say(f"  已交付报告 {n} 份")


# ── C13 · 报告交付前必须过 report_check，且检查后未改（2026-11-06 推广到报告线）─────────────
def check_report_records():
    import hashlib
    say("\n[C13] 报告机械检查记录 memory/state/report_checks.jsonl")
    rec = {}
    fp = os.path.join(REPO, "memory/state/report_checks.jsonl")
    if os.path.exists(fp):
        for l in open(fp, encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                rec[r["file"]] = r  # 同一文件以最后一次为准
    out = subprocess.run(["git", "log", "--since=2026-11-07", "--name-only", "--format=", "--", "reports/"],
                         capture_output=True, text=True, cwd=REPO).stdout.split()
    changed = sorted({f for f in out if f.endswith(".html") and os.path.exists(os.path.join(REPO, f))})
    say(f"  11/07 起改动的报告 {len(changed)} 份｜有检查记录 {sum(1 for f in changed if f in rec)}")
    for f in changed:
        r = rec.get(f)
        sha = hashlib.sha256(open(os.path.join(REPO, f), encoding="utf-8", errors="ignore").read().encode("utf-8", "ignore")).hexdigest()
        if not r:
            flag("P1", f, "交付的报告没跑过 report_check --record（Critic Step 0）")
        elif r["sha256"] != sha:
            flag("P1", f, "报告在检查后被改过——重跑 report_check --record")
        elif not r["pass"]:
            flag("P1", f, "report_check 有 FAIL 仍交付：" + ", ".join(c["id"] for c in r["checks"] if not c["pass"] and c["level"] == "FAIL"))


# ── C14 · 筛选器产物不变量（2026-11-06 推广到 burry / sleeper）──────────────────────────
def check_screens():
    say("\n[C14] 筛选器产物不变量 tools/screen_check.py")
    sys.path.insert(0, os.path.join(REPO, "tools"))
    import screen_check as sc
    for name, fn, f in (("burry", sc.check_burry, "burry_screen.json"), ("ses", sc.check_ses, "ses_screen.json")):
        p = os.path.join(REPO, f)
        if not os.path.exists(p):
            continue
        rs = fn(load_json(p))
        bad = [c for c in rs if not c["pass"] and c["level"] == "FAIL"]
        say(f"  {name}：{len(rs)} 项，FAIL {len(bad)}")
        for c in bad:
            flag("P1", f, f"{c['id']} {c['check']}｜{c['evidence']}")


# ── C15 · 宏观日历覆盖（2026-11-06：三份手抄副本合一后，过期不能再静默）──────────────────
def check_macro_calendar():
    import datetime as dt
    say("\n[C15] 宏观日历 memory/state/macro_calendar.json")
    p = os.path.join(REPO, "memory/state/macro_calendar.json")
    if not os.path.exists(p):
        flag("P1", "macro_calendar.json", "统一宏观日历不存在——option_quote 的利率敏感拦截与 scan 事件闸门会失效")
        return
    cal = load_json(p)
    today = dt.date.today()
    horizon = (today + dt.timedelta(days=45)).isoformat()
    for name in ("CPI", "NFP", "PPI"):
        ds = [d for d in (cal.get("manual") or {}).get(name, []) if today.isoformat() <= d <= horizon]
        say(f"  {name} 未来 45 天：{ds}")
        if not ds:
            flag("P2", "macro_calendar.json", f"{name} 未来 45 天无日期——从 BLS 发布日程补到 manual 段（持有期 20–45 天的事件判断依赖它）")
    fut = [m["date"] for m in cal.get("fomc", []) if m["date"] >= today.isoformat()]
    src = cal.get("fomc_source") or {}
    say(f"  FOMC 未来 {len(fut)} 次｜来源 {src.get('fetched_at')}｜错误 {src.get('error')}")
    if len(fut) < 2 or src.get("error"):
        flag("P2", "macro_calendar.json", f"FOMC 日历不足或抓取失败：{src.get('error')}")


# ── C16 · 天道决策卡过了复核日仍 open（2026-11-08：没有复盘的决策卡等于没有卡）────────────────
def check_tiandao_cards():
    import datetime as dt
    import glob
    say("\n[C16] 天道决策卡 memory/state/tiandao/cards/")
    today = dt.date.today().isoformat()
    n = 0
    for p in sorted(glob.glob(os.path.join(REPO, "memory/state/tiandao/cards/*.md"))):
        if os.path.basename(p) == "README.md":
            continue
        n += 1
        head = open(p, encoding="utf-8").read()[:600]
        st = re.search(r"status:\s*(\w+)", head)
        rd = re.search(r"review_date:\s*(\d{4}-\d{2}-\d{2})", head)
        if not st or not rd:
            flag("P2", os.path.relpath(p, REPO), "决策卡首部缺 status / review_date，复盘无从提醒")
        elif st.group(1) == "open" and rd.group(1) < today:
            flag("P2", os.path.relpath(p, REPO), f"复核日 {rd.group(1)} 已过仍 open：下次涉及同类决策时先问这张卡的结果")
    say(f"  共 {n} 张")


# ── C17 · 工作流写回只有 scripts/commit_back.sh ──────────────────────────────
def check_workflow_push():
    say("\n[C17] 工作流写回 scripts/commit_back.sh")
    import workflow_push_check as wp
    bad = wp.scan(REPO)
    for where, msg in bad:
        flag("P1", where, msg)
    if not bad:
        say("  ✅ 没有内联 git commit / pull / push")


def main():
    print("自检器 · " + subprocess.run(["date", "-u", "+%Y-%m-%d %H:%M UTC"],
                                     capture_output=True, text=True).stdout.strip())
    print("=" * 74)
    check_spokes()
    check_orphan_rules()
    check_threshold_drift()
    check_predictions()
    check_skill_routing()
    check_forecast_rule()
    check_sums()
    check_keys_rule()
    check_candidate_ledger()
    check_coo_pipelines()
    check_feedback()
    check_scan_reports()
    check_report_records()
    check_screens()
    check_macro_calendar()
    check_tiandao_cards()
    check_workflow_push()
    print("\n" + "=" * 74)
    if not findings:
        print("全部通过。")
        return 0
    order = {"P1": 0, "P2": 1, "P3": 2}
    findings.sort(key=lambda f: order.get(f[0], 9))
    print(f"发现 {len(findings)} 项：\n")
    for lv, where, msg in findings:
        print(f"  [{lv}] {where}\n        {msg}\n")
    return 1


if __name__ == "__main__":
    sys.exit(main())
