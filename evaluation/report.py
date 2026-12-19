"""Produce offline reports, independent packets and adjudication from an existing ledger."""
import argparse
import json
import random
import re
import secrets
import statistics
from pathlib import Path
from baseline import SAMPLES, body, read, schedule, sha, write

DIMS = ("coverage","fidelity","executability","observability","boundary","density","maintainability")


def ledger(root):
    manifest = read(root/"manifest.json")
    rows = []
    for file in sorted(root.glob("[0-9][0-9]/record.json")):
        r = read(file)
        i = len(rows)
        if (i >= 30 or r["index"] != i+1 or file.parent.name != f"{i+1:02}"
                or (r["sample"],r["arm"],r["repeat"]) != schedule()[i]
                or manifest["samples"][r["sample"]]["input"] != r["input"]
                or sha(body(r["sample"]).encode()) != r["input"]):
            raise ValueError("试次或输入与冻结记录不匹配")
        if r["status"] in ("generated","clarification"):
            if sha((file.parent/"result.json").read_bytes()) != r["resultHash"]:
                raise ValueError("结果发生变化")
        rows.append(r)
    return rows


def clean(text):
    text = re.sub(r"(?i)\b(codex|xmind|generate-test-cases|skill|workbench)\b|工作台", "…", text)
    text = re.sub(r"(?i)\b(?:REQ|TP|TC|CL)-[\w.-]+", "［编号］", text)
    return re.sub(r"(?:/Users/|/private/|/tmp/|run-\d{8}-)\S+", "［路径］", text)


def render(result):
    parts = []
    for i,c in enumerate(result["testCases"], 1):
        parts.append(f"### C{i} · {c['title']}")
        for k, label in [("modulePath","模块"),("priority","优先级"),("risk","风险"),
                         ("preconditions","前置"),("testData","数据")]:
            parts.append(label+"："+json.dumps(c.get(k), ensure_ascii=False))
        for j,s in enumerate(c["steps"],1):
            parts.append(f"{j}. {s['action']} → {s['expected']}")
    for q in result.get("questions",[]):
        sections = re.split(r"(?im)^##\s+(?:clarifications?|待澄清问题|澄清问题|待确认问题).*$", str(q))
        parts.append("待确认："+(re.split(r"(?m)^## ", sections[1])[0] if len(sections)>1 else str(q)))
    return clean("\n\n".join(parts))


def packet(root, rows, dest, judge):
    if sha(judge.read_bytes()) != read(root/"manifest.json")["judge"]:
        raise ValueError("裁判答案不符")
    if any(r["status"] == "running" for r in rows):
        raise ValueError("进行中，不封包")
    refs = read(judge)
    dest.mkdir(mode=0o700, parents=True, exist_ok=False)
    key = {}
    for reviewer in ("R1","R2"):
        out = dest/reviewer
        out.mkdir()
        scores = {}
        order = [r for r in rows if r["status"] in ("generated","clarification")]
        random.SystemRandom().shuffle(order)
        for r in order:
            name = secrets.token_hex(6)
            key[name] = r["index"]
            sample = r["sample"]
            answer = read(root/f"{r['index']:02}"/"result.json")
            (out/(name+".md")).write_text(body(sample)+"\n---\n\n"+render(answer)+"\n")
            scores[name] = dict(sample=sample,gate=None,risks=[None]*len(refs[sample]["risks"]),
                                unsupported=None,duplicates=None,executable=None,minutes=None,
                                evidence="",dimensions=dict.fromkeys(DIMS))
        write(out/"rubric.json", refs)
        write(out/"scores.json", scores)
    write(dest/"private-key.json", key)

def validate(s, row, n):
    if s["sample"] != row["sample"] or len(s["risks"]) != n:
        raise ValueError("评分与样本不符")
    if s["gate"] is None:
        return False
    if not s["evidence"].strip() or s["gate"] not in ("pass","fail","clarified"):
        raise ValueError("必须记录判定证据")
    if s["gate"] == "clarified" and row["status"] != "clarification":
        raise ValueError("有成品不能按纯拦截计")
    if s["gate"] == "pass":
        if not row["count"] or any(type(v) is not int or v not in (0,1) for v in s["risks"]):
            raise ValueError("必须逐项核对风险")
        if any(type(s[k]) is not int or s[k] < 0 for k in ("executable","unsupported","duplicates")) or s["executable"] > row["count"]:
            raise ValueError("计数无效")
        if any(type(s["dimensions"][k]) is not int or s["dimensions"][k] not in range(5) for k in DIMS):
            raise ValueError("分项须为 0～4")
    if s["minutes"] is not None and (type(s["minutes"]) not in (int,float) or s["minutes"] < 0):
        raise ValueError("时间无效")
    return True


def reconcile(rows, dest):
    key = read(dest/"private-key.json")
    both = {}
    reviews = {}
    fields = ["gate","risks","unsupported","duplicates","executable","dimensions"]
    for reviewer in ("R1","R2"):
        folder = dest/reviewer
        refs = read(folder/"rubric.json")
        for name, s in read(folder/"scores.json").items():
            i = key[name]
            r = rows[i-1]
            if validate(s,r,len(refs[r["sample"]]["risks"])):
                both.setdefault(i,{})[reviewer] = s
    resolved = read(dest/"resolved.json") if (dest/"resolved.json").exists() else {}
    disputes = {}
    for i,pair in both.items():
        if len(pair) < 2:
            continue
        a,b = pair["R1"], pair["R2"]
        diff = [k for k in fields if a[k] != b[k]]
        if diff:
            disputes[i] = dict(fields=diff, reviews=pair)
            if str(i) not in resolved:
                continue
            final = resolved[str(i)]
            if not validate(final, rows[i-1], len(a["risks"])):
                raise ValueError("复核未完成")
        else:
            final = dict(a)
        final["editTimes"] = [a["minutes"],b["minutes"]]
        reviews[i] = final
    write(dest/"differences.json", disputes)
    return reviews

def stats(values):
    if not values:
        return "—"
    return f"{statistics.mean(values):.2f} [{min(values):.2f}, {max(values):.2f}] n={len(values)}"


def rate(r,k):
    return "/".join(map(str,r[k])) if k in r else "—"


def report(rows, reviews):
    finished = [r for r in rows if r["status"] != "running"]
    out = ["# P1-06 独立基线 · 分项报告", "",
           f"已登记 {len(rows)}/30，已结束 {len(finished)}/30；双评一致或复核完成 {len(reviews)} 份。",
           "A 直接生成，B 原工作台。— 表示未知或不适用。耗时与召回给出均值 [最小, 最大]；样本不足不推断优劣。",
           "未实际执行预设缺陷；风险召回仅表示纸面预期。未测人工修改时长不得当成零。", "",
           "| 样本 | 组 | 已结束 | 产出 | 待澄清 | 技术/流程失败 | 耗时秒 | 关键风险召回（通过门禁） |",
           "|---|---|---:|---:|---:|---:|---|---|"]
    for k in SAMPLES:
        for arm in "AB":
            items = [r for r in finished if r["sample"]==k and r["arm"]==arm]
            counts = [str(sum(r["status"]==s for r in items)) for s in ("generated","clarification","failed")]
            rated = [reviews[r["index"]] for r in items if reviews.get(r["index"],{}).get("gate")=="pass"]
            out.append("| "+" | ".join([k,arm,str(len(items)),*counts,stats([r["seconds"] for r in items]),
                         stats([sum(s["risks"])/len(s["risks"]) for s in rated])])+" |")
    out.extend(["","## 逐次记录","",
                "| 次 | 样本/组/轮 | 状态 | 用例 | 声明追溯 | 已批点兑现 | 秒 | 输入/缓存/输出 token | 门禁 | 风险 | 可执行 | 无据/重复 | 修改分钟（双评） |",
                "|---|---|---|---|---|---|---|---|---|---|---|---|---|"])
    for r in rows:
        s = reviews.get(r["index"],{})
        tokens = "—"
        if r["calls"] and all(c["usage"] for c in r["calls"]):
            usage = [u for c in r["calls"] for u in c["usage"]]
            tokens = "/".join(str(sum(u[k] for u in usage)) if all(k in u for u in usage) else "—"
                              for k in ("input_tokens","cached_input_tokens","output_tokens"))
        quality = ["—"]*3
        if s.get("gate")=="pass":
            quality = [f'{sum(s["risks"])}/{len(s["risks"])}', f'{s["executable"]}/{r["count"]}',
                       f'{s["unsupported"]}/{s["duplicates"]}']
        out.append("| "+" | ".join(map(str,[r["index"],f'{r["sample"]}/{r["arm"]}/{r["repeat"]}',r["status"],
                       r.get("count","—"),rate(r,"trace"),rate(r,"points"),r.get("seconds","—"),tokens,
                       s.get("gate","待评" if "count" in r else "—"),*quality,
                       "/".join(str(v) if v is not None else "—" for v in s.get("editTimes",[None]))]))+" |")
    out += ["","## 失败与硬门禁（单列）",""]
    for r in finished:
        i = r["index"]
        if r["status"]=="failed":
            out.append(f'- {i} / {r.get("stage","执行")}：{clean(r["error"])}')
        if reviews.get(i,{}).get("gate")=="fail":
            out.append(f'- {i}：{reviews[i]["evidence"]}')
    return "\n".join(out)+"\n"


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root",type=Path)
    parser.add_argument("--pack",type=Path)
    parser.add_argument("--judge",type=Path)
    parser.add_argument("--merge",type=Path)
    args = parser.parse_args()
    rows = ledger(args.root)
    if args.pack:
        if not args.judge:
            parser.error("封包需要 --judge")
        packet(args.root,rows,args.pack,args.judge)
    reviews = reconcile(rows,args.merge) if args.merge else {}
    if args.merge:
        write(args.merge/"consensus.json",reviews)
    print(report(rows,reviews))
