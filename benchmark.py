import time, math

queries = [
    ("What is the member ID?", "Member ID"),
    ("Where is the referral going?", "Destination"),
    ("What plan is listed?", "Plan"),
    ("Which clinic?", "Destination"),
    ("What is the insurance name?", "Plan"),
    ("What service was requested?", "Requested service"),
    ("What is the beneficiary identifier?", "Member ID"),
    ("How do I reach them?", "Contact preference"),
    ("Was consent recorded?", "Consent recorded"),
    ("What time should we contact them?", "Preferred contact window"),
    ("Who is the referring office?", "Referring office"),
    ("How do I submit?", "Submission channel"),
    ("What is the referral date?", "Referral date"),
    ("What is the copay?", None),
    ("Which pharmacy?", None),
    ("What is the insurance deductible?", None),
]


def run(fixture, rank, choose, prompt):
    ds = [
        dict(id=str(i), kind=k, body=t)
        for i, (k, t) in enumerate(
            zip(
                ["Referral", "Coverage", "Intake"],
                fixture(9000, "Demo", "Review", "Demo Center", "Test Blue"),
            )
        )
    ]
    results = []
    for mode in (
        ["bm25", "hybrid", "rerank", "guarded"] if prompt == "off" else ["guarded"]
    ):
        rows = []
        start = time.perf_counter()
        tokens = 0
        for q, label in queries:
            hits = rank(ds, q, mode)
            if prompt != "off" and hits:
                pick, count = choose(q, hits, prompt)
                tokens += count
                hits = [pick] if pick else []
            texts = [h["text"] for h in hits]
            pos = next(
                (
                    i
                    for i, x in enumerate(texts, 1)
                    if label and x.startswith(label + ":")
                ),
                0,
            )
            rows.append(
                dict(
                    q=q,
                    label=label or "Abstain",
                    top=texts[0] if texts else "Abstained",
                    pos=pos,
                    ok=pos == 1 if label else not hits,
                )
            )
        pos = [r["pos"] for r in rows if r["label"] != "Abstain"]
        tp = sum(p == 1 for p in pos)
        results.append(
            dict(
                mode=mode if prompt == "off" else prompt,
                rows=rows,
                tokens=tokens,
                ms=round(1000 * (time.perf_counter() - start) / len(rows), 2),
                precision=tp / max(1, sum(r["top"] != "Abstained" for r in rows)),
                recall=sum(bool(p) for p in pos) / len(pos),
                mrr=sum(1 / p for p in pos if p) / len(pos),
                ndcg=sum(1 / math.log2(p + 1) for p in pos if p) / len(pos),
                completion=sum(r["ok"] for r in rows) / len(rows),
            )
        )
    return results
