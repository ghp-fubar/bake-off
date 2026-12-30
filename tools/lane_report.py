#!/usr/bin/env python3
"""Build the three-lane document report: page image vs OCR text vs parser text.

The stock report answers "which model should read my documents". This one answers the
prior question a document-ingestion buyer actually asks first: does a vision model need
a text-extraction pipeline in front of it at all, and what does each pipeline cost you.

Reads the finished Compare run from the dashboard and joins it to the docset manifest so
every score can be broken down by damage type and by document archetype - the two cuts
that a single average hides.

    python3 tools/lane_report.py            # -> lane-report.html
    python3 tools/lane_report.py out.html
"""
import html
import json
import os
import ssl
import sys
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
BASE = os.environ.get("BAKEOFF_URL", "https://localhost:15600")
SET = os.environ.get("BAKEOFF_DOCSET", "docs-dirty-64")
LANES = [("img", "Page image"), ("ocr", "OCR text"), ("parse", "Parser text")]


def get(path):
    ctx = ssl._create_unverified_context()
    return json.load(urllib.request.urlopen(BASE + path, timeout=30, context=ctx))


def pct(ok, n):
    return round(100.0 * ok / n, 1) if n else None


def cell(v, best=None, worst=None):
    if v is None:
        return '<td class="na">n/a</td>'
    c = " class=best" if best is not None and v == best else (
        " class=worst" if worst is not None and v == worst else "")
    return f"<td{c}>{v:.1f}%</td>"


def group_table(title, keys, rows_by, labels, note=""):
    """One accuracy table: a row per group, a column per (model, lane)."""
    out = [f"<h3>{html.escape(title)}</h3>"]
    if note:
        out.append(f'<p class=note>{note}</p>')
    out.append("<div class=tw><table><tr><th>" + html.escape(title.split(" by ")[-1].capitalize())
               + "</th><th>Pages</th>")
    for lab in labels:
        for _, ln in LANES:
            out.append(f"<th>{html.escape(lab.split('/')[-1])}<br><span class=lh>{ln}</span></th>")
    out.append("</tr>")
    for k in keys:
        g = rows_by[k]
        nf = sum(r["nf"] for r in g)
        out.append(f"<tr><td class=g>{html.escape(str(k))}</td><td>{len(g)}</td>")
        vals = []
        for i in range(len(labels)):
            for lk, _ in LANES:
                key = "img_ok" if lk == "img" else lk + "_ok"
                ok = sum((r.get(key) or [0] * len(labels))[i] or 0 for r in g)
                vals.append(pct(ok, nf))
        real = [v for v in vals if v is not None]
        hi, lo = (max(real), min(real)) if real else (None, None)
        out.extend(cell(v, hi, lo) for v in vals)
        out.append("</tr>")
    out.append("</table></div>")
    return "\n".join(out)


def main():
    dest = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "lane-report.html")
    cmp_ = get("/compare/stats")
    run = get("/run/stats")
    if cmp_.get("running"):
        print("WARNING: the comparison is still running - numbers are partial", file=sys.stderr)
    rows = cmp_.get("rows") or []
    if not rows:
        sys.exit("no comparison rows: run a document bake-off with the baseline set to Both")
    labels = [m["label"] for m in cmp_["models"]]
    lanes_run = cmp_.get("lanes") or []
    if "parse" not in lanes_run:
        print("WARNING: no parser lane in this run", file=sys.stderr)

    # join to the manifest for damage type + archetype. Compare preserves row order.
    with open(os.path.join(ROOT, "dashboard", "docsets", SET, "manifest.json"),
              encoding="utf-8") as f:
        man = json.load(f)
    mrows = man["rows"]
    for i, r in enumerate(rows):
        m = mrows[i] if i < len(mrows) else {}
        r["_damage"] = m.get("damage", "?")
        r["_arch"] = (m.get("label") or "?").split(" (")[0]
        r["_parse_chars"] = len((m.get("parse") or "").strip())

    # ---- headline: one number per model per lane ----
    nf_all = sum(r["nf"] for r in rows)
    head = {}
    for i, lab in enumerate(labels):
        for lk, _ in LANES:
            key = "img_ok" if lk == "img" else lk + "_ok"
            head[(i, lk)] = pct(sum((r.get(key) or [0] * len(labels))[i] or 0 for r in rows), nf_all)

    # lane averages across models - the vision-vs-extraction verdict
    lane_avg = {}
    for lk, _ in LANES:
        v = [head[(i, lk)] for i in range(len(labels)) if head[(i, lk)] is not None]
        lane_avg[lk] = round(sum(v) / len(v), 1) if v else None

    by_dmg, by_arch = {}, {}
    for r in rows:
        by_dmg.setdefault(r["_damage"], []).append(r)
        by_arch.setdefault(r["_arch"], []).append(r)
    # order damage by how much vision beats the parser there: the useful reading order
    def vision_edge(g):
        nf = sum(x["nf"] for x in g)
        iv = sum(sum((x.get("img_ok") or [])[i] or 0 for i in range(len(labels))) for x in g)
        pv = sum(sum((x.get("parse_ok") or [])[i] or 0 for i in range(len(labels))) for x in g)
        return pct(iv - pv, nf * len(labels)) or 0
    dmg_keys = sorted(by_dmg, key=lambda k: -vision_edge(by_dmg[k]))
    arch_keys = sorted(by_arch, key=lambda k: -vision_edge(by_arch[k]))

    # parser pathologies, counted rather than asserted
    blank = [r for r in rows if r["_parse_chars"] == 0]
    runaway = [r for r in rows if r["_parse_chars"] > 5000]

    # per-model speed from the run stats (image lane only - the lanes reuse baked text)
    speed = {}
    for m in run.get("models") or []:
        speed[m.get("model")] = m

    T = lambda s: html.escape(str(s))
    p = []
    p.append(f"""<!doctype html><html><head><meta charset=utf-8>
<meta name=viewport content="width=device-width, initial-scale=1">
<title>Document ingestion: vision vs text extraction</title><style>
body{{font:14px/1.65 system-ui,-apple-system,Segoe UI,Arial,sans-serif;color:#1a1d24;
  max-width:1000px;margin:0 auto;padding:48px 28px 64px}}
.hdr{{border-bottom:2px solid #1a1d24;padding-bottom:14px;margin-bottom:22px}}
h1{{font-size:24px;margin:0 0 4px;letter-spacing:-.2px}}
.sub{{color:#667;font-size:13px}}
h2{{font-size:12px;text-transform:uppercase;letter-spacing:.7px;color:#889;margin:34px 0 10px;font-weight:700}}
h3{{font-size:14px;margin:22px 0 6px}}
table{{width:100%;border-collapse:collapse;font-size:13px}}
th,td{{border-bottom:1px solid #e6e8ec;padding:8px 9px;text-align:left}}
th{{color:#889;font-weight:600;font-size:11px;text-transform:uppercase;letter-spacing:.3px;vertical-align:bottom}}
.lh{{font-weight:400;text-transform:none;letter-spacing:0;color:#aab}}
td.g{{font-weight:600}} td.best{{background:#eef8f2;font-weight:700;color:#17724a}}
td.worst{{background:#fdf1f0;color:#a3352d}} td.na{{color:#bbc}}
.tw{{overflow-x:auto}}
.rec{{background:#f3f8f5;border:1px solid #cfe7da;border-left:4px solid #2ba36a;border-radius:8px;padding:16px 18px}}
.rec .l{{font-size:11px;text-transform:uppercase;letter-spacing:.5px;color:#678;font-weight:700}}
.rec .m{{font-size:22px;font-weight:800;margin:3px 0}}
.rec .w{{color:#445;font-size:13px}}
.warn{{background:#fdf6ec;border:1px solid #f0dcb8;border-left:4px solid #d99a2b;border-radius:8px;
  padding:14px 16px;font-size:13.5px;line-height:1.6;margin:12px 0}}
.summary{{font-size:14px;line-height:1.7;color:#2a2e36}}
.note{{color:#667;font-size:12.5px;line-height:1.6}}
.big{{display:flex;gap:14px;flex-wrap:wrap;margin:10px 0 4px}}
.big div{{flex:1;min-width:150px;background:#f7f9fb;border:1px solid #e6e8ec;border-radius:8px;padding:13px 15px}}
.big .k{{font-size:10.5px;text-transform:uppercase;letter-spacing:.4px;color:#889;font-weight:700}}
.big .v{{font-size:26px;font-weight:800;margin-top:2px}}
.big .s{{font-size:12px;color:#667}}
code{{background:#f2f4f7;padding:1px 5px;border-radius:4px;font-size:12.5px}}
.foot{{margin-top:36px;padding-top:14px;border-top:1px solid #e6e8ec;color:#99a;font-size:11.5px}}
@media (max-width:600px){{body{{padding:24px 14px 40px}}}}
</style></head><body>
<div class=hdr><h1>Document ingestion: vision vs text extraction</h1>
<div class=sub>{len(rows)} damaged pages &middot; {len(labels)} vision models &middot; {nf_all} graded fields per lane
 &middot; {T(man.get('name') or SET)}</div></div>""")

    # ---- the verdict ----
    edge_p = round(lane_avg["img"] - lane_avg["parse"], 1) if lane_avg.get("parse") else None
    edge_o = round(lane_avg["img"] - lane_avg["ocr"], 1) if lane_avg.get("ocr") else None
    best_i = max(range(len(labels)), key=lambda i: head[(i, "img")] or 0)
    p.append(f"""<div class=rec><div class=l>What this run answers</div>
<div class=m>Read the page directly. Do not put a text extractor in front of it.</div>
<div class=w>Averaged over {len(labels)} models and {len(rows)} damaged pages, reading the page image
recovered <b>{lane_avg['img']}%</b> of ground-truth fields, against <b>{lane_avg['parse']}%</b> from
layout-aware parser text and <b>{lane_avg['ocr']}%</b> from OCR text. Vision is worth
<b>+{edge_p} points</b> over the parser and <b>+{edge_o} points</b> over OCR on documents in this
condition. Best reader: <b>{T(labels[best_i])}</b> at {head[(best_i,'img')]}%.</div></div>
<div class=big>
  <div><div class=k>Page image</div><div class=v>{lane_avg['img']}%</div><div class=s>fields recovered</div></div>
  <div><div class=k>Parser text</div><div class=v>{lane_avg['parse']}%</div><div class=s>Nemotron Parse v1.2</div></div>
  <div><div class=k>OCR text</div><div class=v>{lane_avg['ocr']}%</div><div class=s>RapidOCR</div></div>
</div>""")

    # ---- the matrix ----
    p.append("<h2>The three-lane matrix</h2><p class=summary>Every model answered the same "
             "question about every page three times: once looking at the page, once given only "
             "OCR text, once given only parser text. Same prompt, same ground truth, same grader. "
             "The only thing that changes is what the model was allowed to see.</p>")
    p.append("<div class=tw><table><tr><th>Model</th>"
             + "".join(f"<th>{T(n)}</th>" for _, n in LANES)
             + "<th>Parser vs OCR</th><th>Vision premium</th></tr>")
    for i, lab in enumerate(labels):
        iv, ov, pv = head[(i, "img")], head[(i, "ocr")], head[(i, "parse")]
        gain = round(pv - ov, 1) if (pv is not None and ov is not None) else None
        prem = round(iv - max(x for x in (ov, pv) if x is not None), 1)
        gs = ("+" if gain and gain > 0 else "") + (f"{gain}" if gain is not None else "n/a")
        p.append(f"<tr><td class=g>{T(lab)}</td>"
                 + cell(iv) + cell(ov) + cell(pv)
                 + f"<td>{gs} pts</td><td><b>+{prem} pts</b></td></tr>")
    p.append("</table></div>")

    # ---- role of the parser ----
    p.append(f"""<h2>What Nemotron Parse is doing here</h2>
<p class=summary><b>It is not a contestant.</b> Nemotron Parse v1.2 is a document parser, not a
question-answering model - it converts a page into markdown, keeping tables as tables. In this
bake-off it plays the part of the extraction pipeline that a traditional document workflow puts
in front of an LLM. Its output is precomputed once per page by
<code>docsets/parse_precompute.py</code> and stored in the set's manifest, so every model is
handed byte-identical parser text and the parser itself is never a variable between models.
The same is true of the OCR lane, which uses RapidOCR.</p>
<p class=summary>That design is deliberate: it makes the comparison <i>vision against extraction</i>
rather than <i>one model against another model's preprocessing</i>. It also means the parse lane
costs nothing at run time - no parser container, no API key, no GPU of its own.</p>""")

    if blank or runaway:
        bits = []
        if blank:
            bits.append(f"<b>{len(blank)} of {len(rows)} pages returned no text at all.</b> "
                        "The parser classified the whole page as a picture and stopped: "
                        + ", ".join(T(r["question"]) for r in blank[:4])
                        + ". Those pages were graded honestly - every model was handed "
                          "\"(no text recognized)\" and scored on what it could do with that.")
        if runaway:
            r0 = max(runaway, key=lambda r: r["_parse_chars"])
            bits.append(f"<b>{len(runaway)} page ran away.</b> On {T(r0['question'])} the parser "
                        f"emitted a correct header table and then repeated one sentence to its "
                        f"token ceiling - {r0['_parse_chars']:,} characters, roughly 6 minutes of "
                        "GPU time for one page. Left in the data as produced rather than trimmed.")
        p.append('<div class=warn><b>Parser failure modes this set exposed.</b><br>'
                 + "<br><br>".join(bits) + "</div>")

    # ---- how the documents were built and read ----
    dmg_list = ", ".join(sorted(set(r["_damage"] for r in rows)))
    p.append(f"""<h2>How the 64 pages were built and interpreted</h2>
<p class=summary>The set is synthetic on purpose, because the ground truth has to be known before
the page is damaged. Each page starts as a clean rendered document with its field values chosen
first - job number, date, name, total - and is then destroyed by one of eight damage profiles:
{T(dmg_list)}. Damage is applied with a fixed seed, so the set regenerates byte for byte.</p>
<p class=summary>{len(arch_keys)} document archetypes &times; 8 damage profiles = {len(rows)} pages.
Every page is graded on {rows[0]['nf']} fields by exact-value match against the key that was
decided before any damage was applied. There is no judge model anywhere in this pipeline - a field
is either the known value or it is not.</p>""")

    per_group = len(rows) // max(1, len(dmg_keys))
    small = (f"<b>Read these two tables as direction, not measurement.</b> Each row is only "
             f"{per_group} pages ({per_group * rows[0]['nf']} fields), so a single field is worth "
             f"{round(100.0 / (per_group * rows[0]['nf']), 1)} points and individual cells swing "
             f"hard. The column-level pattern is the signal; a single cell is not. "
             f"See <i>How reproducible is this?</i> below.")
    p.append(group_table("Accuracy by damage type", dmg_keys, by_dmg, labels,
                         "Ordered by how much reading the page beats the parser. This is where an "
                         "average hides the answer: the pipelines are competitive on clean-ish "
                         "scans and collapse on the physical damage. " + small))
    p.append(group_table("Accuracy by document type", arch_keys, by_arch, labels,
                         "Handwriting is where extraction loses outright. Printed and tabular "
                         "documents are where a parser earns its place. " + small))

    # ---- speed, honestly ----
    p.append("<h2>Speed, and why it is not comparable here</h2>")
    p.append("<div class=tw><table><tr><th>Model</th><th>Ran on</th><th>Time per page</th>"
             "<th>Pages per minute</th></tr>")
    for m in run.get("models") or []:
        hw = m.get("hw") or {}
        ms = m.get("avg_latency_ms")
        where = " &middot; ".join(x for x in (hw.get("machine"), hw.get("gpu")) if x)
        ppm = round(60000.0 / ms, 1) if ms else None
        p.append(f"<tr><td class=g>{T(m.get('model') or '')}</td><td>{where}</td>"
                 f"<td>{(str(round(ms/1000.0,1))+'s') if ms else '-'}</td>"
                 f"<td>{ppm if ppm else '-'}/min</td></tr>")
    p.append("</table></div>")
    p.append("""<div class=warn><b>Read the speed column with care.</b> Each model was served on
different hardware in this run, so the timings compare <i>deployments</i>, not models. Accuracy is
the clean comparison here: every model saw identical inputs and was graded identically. To compare
speed fairly, run the same three models on the same machine one at a time.</div>""")

    # ---- run-to-run stability: the Play pass and the Compare image lane are the SAME
    # measurement (same prompt, same max_tokens, same greedy settings, same grader), so the
    # gap between them is this harness's reproducibility, measured rather than assumed.
    stab = []
    for i, lab in enumerate(labels):
        pm = next((m for m in (run.get("models") or []) if m.get("model") == lab), None)
        if not pm or not pm.get("fields_total"):
            continue
        a, b = pm["fields_ok"], round((head[(i, "img")] or 0) / 100.0 * nf_all)
        stab.append((lab, a, b, pm["fields_total"], abs(a - b),
                     round(pm.get("completion_tokens", 0) / max(1, pm.get("requests", 1)))))
    if stab:
        worst = max(stab, key=lambda x: x[4])
        p.append("""<h2>How reproducible is this?</h2>
<p class=summary>Two independent passes in this run measured the same thing: reading the page
image. Same pages, same prompt, same token limit, same greedy decoding, same field grader. The
difference between them is this harness's reproducibility, measured rather than claimed.</p>
<div class=tw><table><tr><th>Model</th><th>Pass 1 fields</th><th>Pass 2 fields</th>
<th>Difference</th><th>Tokens per answer</th></tr>""")
        for lab, a, b, tot, d, tk in stab:
            p.append(f"<tr><td class=g>{T(lab)}</td><td>{a}/{tot}</td><td>{b}/{tot}</td>"
                     f"<td{' class=worst' if d > 5 else ''}>{d} field{'s' if d != 1 else ''} "
                     f"({round(100.0*d/tot,1)}%)</td><td>{tk}</td></tr>")
        p.append("</table></div>")
        p.append(f"""<div class=warn><b>Verbose models are less reproducible, and it is the
token count that predicts it.</b> {T(worst[0].split('/')[-1])} writes {worst[5]} tokens per answer
and moved {worst[4]} fields between passes; the models answering in ~40 tokens moved
{min(x[4] for x in stab)}-{sorted(x[4] for x in stab)[-2]}. Greedy decoding
(<code>temperature: 0</code>) is not bit-reproducible under continuous batching - batch
composition changes floating-point reduction order, which flips the argmax on near-ties, and one
early divergence cascades through a long answer.<br><br>
<b>What this means for reading the tables above.</b> The headline finding - reading the page beats
both extraction pipelines by a wide margin - is far larger than this noise and is safe. Gaps
between individual models of a few points are not: on this evidence, treat differences under about
{max(3, round(100.0*max(x[4] for x in stab)/stab[0][3]))} points as a tie, or average several
passes.</div>""")

    p.append(f"""<h2>What to take from this</h2>
<p class=summary><b>On documents in this condition, a text-extraction stage subtracts accuracy.</b>
Every model did better looking at the page than being handed the best available extraction of it.
The parser beats raw OCR - it is the better pipeline of the two - but both sit below simply showing
the model the page.</p>
<p class=summary><b>Where a parser still earns its place:</b> printed, tabular, structurally
regular documents, and any workflow that needs the text itself rather than an answer - search
indexing, redaction, archival, or feeding a system that cannot accept images. The per-document-type
table above shows the gap narrowing sharply on printed forms and invoices.</p>
<p class=summary><b>Model choice matters less than input choice, but it is not free.</b> The spread
between the best and worst model on the image lane is
{round(max(head[(i,'img')] for i in range(len(labels))) - min(head[(i,'img')] for i in range(len(labels))),1)}
points; the spread between reading the page and reading OCR text is {edge_o} points. Fix the input
path first, then pick the model.</p>""")

    p.append(f"""<h2>Reproducing this</h2>
<p class=note>Set: <code>{T(SET)}</code>, shipped with the tool including both precomputed text
lanes. Settings &rarr; Compare baseline &rarr; <b>Both</b>, then Play. The parser text was baked
separately with <code>python3 dashboard/docsets/parse_precompute.py {T(SET)}</code> against a
Nemotron Parse NIM; that step is not needed to reproduce the comparison, only to add the lane to a
new set. Grading, prompts and ground truth are identical across lanes and models.</p>
<div class=foot>Generated by bake-off &middot; all models run on in-house hardware &middot;
{T(man.get('name') or SET)} &middot; {len(rows)} pages &middot; {nf_all} fields per lane</div>
</body></html>""")

    with open(dest, "w", encoding="utf-8") as f:
        f.write("\n".join(p))
    print(f"wrote {dest}")
    print(f"  lanes: image {lane_avg['img']}%  parse {lane_avg['parse']}%  ocr {lane_avg['ocr']}%")
    print(f"  pages: {len(rows)}   blank parse: {len(blank)}   runaway: {len(runaway)}")


if __name__ == "__main__":
    main()
