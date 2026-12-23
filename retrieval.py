"""Shared chunks and existing Caseleaf lexical ranking."""

import math
import re
from collections import Counter

from sklearn.feature_extraction.text import TfidfVectorizer


stop = set(
    "the this my is in to of a and on what which who how was are it for where i do does can has been when".split()
)


def tok(t):
    return [x for x in re.findall(r"[a-z0-9]+", t.lower()) if x not in stop]


aliases = {
    "insurer": "plan",
    "insurance": "plan",
    "beneficiary": "member",
    "identifier": "id",
    "clinic": "destination",
    "visit": "service",
    "appointment": "service",
    "permission": "consent",
    "reach": "contact",
    "send": "submission",
    "submit": "submission",
    "date": "date",
    "afternoon": "window",
    "time": "window",
    "provider": "office",
    "number": "id",
    "authorization": "consent",
    "communication": "contact",
}

CURRENT_MIN_SCORE = 0.15


def retrieval_chunks(documents, *, provenance=False):
    chunks = []
    for document in documents:
        for page_number, page in enumerate(document["body"].split("\f"), 1):
            for line_number, line in enumerate(page.splitlines(), 1):
                for start in range(0, len(line), 420):
                    text = line[start:start + 420].strip()
                    if text:
                        chunk = dict(
                            id=document["id"], page=page_number, text=text, kind=document["kind"],
                        )
                        if provenance:
                            chunk.update(cid=document["cid"], version=document["version"],
                                         line=line_number, source_text=line.strip())
                        chunks.append(chunk)
    return chunks


def rank(ds, q, mode):
    return rank_chunks(retrieval_chunks(ds), q, mode)


def current_rankings(chunks, question, *, minimum_score=float("-inf")):
    terms = set(tok(question))
    targets = [
        label for label, keys in [
            ("Destination", "going destination clinic"),
            ("Preferred contact window", "time window"),
            ("Contact preference", "reach preference"),
            ("Member ID", "identifier id"),
            ("Plan", "plan insurance insurer"),
            ("Requested service", "service appointment"),
            ("Referral date", "date"),
            ("Submission channel", "submit submission"),
            ("Consent recorded", "consent permission"),
            ("Referring office", "referring office"),
        ] if terms.intersection(keys.split())
    ]
    # Coverage questions require evidence for the specific requested attribute.
    details = terms.intersection({
        "deductible", "copay", "premium", "expiration", "coinsurance",
        "limit", "cost", "expires", "phone", "address",
    })
    target = targets[0] if targets and not details else None
    raw = _rank_chunks(chunks, target or question, "rerank", minimum_score)
    hits = [hit for hit in raw if hit["score"] >= CURRENT_MIN_SCORE]
    if details:
        hits = [hit for hit in hits if details.issubset(tok(hit["text"].split(":")[0]))]
    if target:
        hits = [hit for hit in hits if hit["text"].lower().startswith(target.lower() + ":")]
    return raw, hits


def rank_chunks(chunks, q, mode):
    if mode == "guarded":
        return current_rankings(chunks, q, minimum_score=CURRENT_MIN_SCORE)[1]
    return _rank_chunks(chunks, q, mode, CURRENT_MIN_SCORE)


def _rank_chunks(chunks, q, mode, minimum_score):
    if not chunks:
        return []
    words = [tok(x["text"]) for x in chunks]
    n = len(words)
    query = tok(q)
    if not query:
        return []
    if mode == "rerank":
        query += [aliases[x] for x in query if x in aliases]
    avg = sum(map(len, words)) / n or 1
    df = Counter(x for w in words for x in set(w))
    scores = [
        sum(
            math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
            * w.count(t)
            * 2.2
            / (w.count(t) + 1.2 * (0.25 + 0.75 * len(w) / avg))
            for t in query
            if t in w
        )
        for w in words
    ]
    top = max(scores) or 1
    if mode != "bm25":
        mat = TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5)).fit_transform(
            [x["text"] for x in chunks] + [q]
        )
        sim = (mat[:-1] @ mat[-1].T).toarray().ravel()
    hits = []
    for i, chunk in enumerate(chunks):
        score = scores[i] / top
        if mode != "bm25":
            score = 0.65 * score + 0.35 * float(sim[i])
        if mode == "rerank":
            score += 0.45 * len(set(query) & set(tok(chunk["text"].split(":")[0])))
        if score >= minimum_score:
            hits.append(dict(chunk, score=score))
    return sorted(hits, key=lambda hit: -hit["score"])[:3]


