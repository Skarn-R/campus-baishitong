# -*- coding: utf-8 -*-
"""混合检索：BM25（关键词） + TF-IDF 余弦（字面语义） + RRF 融合。

为什么两路：BM25 对“教〔2025〕7 号”“A 栋 302”这类编号/专名特别准；
TF-IDF 余弦对“报销 ~ 报账 ~ 费用核销”这类换说法更宽容。两路都只要几十行，
不需要向量模型、不需要联网，答辩时也讲得清楚。
"""
import math
from collections import Counter

from .text import tokenize

K1, B = 1.5, 0.75
RRF_K = 60


class Index:
    def __init__(self, chunks):
        self.chunks = chunks
        self.tfs = []
        self.lens = []
        df = Counter()
        for c in chunks:
            toks = tokenize(c["text"])
            tf = Counter(toks)
            self.tfs.append(tf)
            self.lens.append(len(toks))
            for t in tf:
                df[t] += 1
        self.N = len(chunks)
        self.avgdl = (sum(self.lens) / self.N) if self.N else 0.0
        self.idf = {t: math.log(1 + (self.N - n + 0.5) / (n + 0.5)) for t, n in df.items()}
        # TF-IDF 向量（稀疏 dict，已归一化）
        self.vecs = []
        for tf, ln in zip(self.tfs, self.lens):
            v = {}
            for t, n in tf.items():
                w = (1 + math.log(n)) * self.idf.get(t, 0.0)
                if w > 0:
                    v[t] = w
            norm = math.sqrt(sum(x * x for x in v.values())) or 1.0
            self.vecs.append({t: x / norm for t, x in v.items()})

    # ---------------------------------------------------------- BM25
    def bm25(self, query, top_n=20):
        q = [t for t in tokenize(query) if t in self.idf]
        if not q or not self.N:
            return []
        scores = [0.0] * self.N
        for t in q:
            idf = self.idf[t]
            for i, tf in enumerate(self.tfs):
                f = tf.get(t)
                if not f:
                    continue
                dl = self.lens[i]
                denom = f + K1 * (1 - B + B * dl / (self.avgdl or 1))
                scores[i] += idf * f * (K1 + 1) / denom
        order = sorted(range(self.N), key=lambda i: -scores[i])[:top_n]
        return [(i, scores[i]) for i in order if scores[i] > 0]

    # ---------------------------------------------------------- 余弦
    def cosine(self, query, top_n=20):
        toks = Counter(tokenize(query))
        if not toks or not self.N:
            return []
        q = {}
        for t, n in toks.items():
            w = (1 + math.log(n)) * self.idf.get(t, 0.0)
            if w > 0:
                q[t] = w
        norm = math.sqrt(sum(x * x for x in q.values())) or 1.0
        q = {t: x / norm for t, x in q.items()}
        scores = []
        for i, v in enumerate(self.vecs):
            s = 0.0
            for t, w in q.items():
                x = v.get(t)
                if x:
                    s += w * x
            if s > 0:
                scores.append((i, s))
        scores.sort(key=lambda x: -x[1])
        return scores[:top_n]

    # ---------------------------------------------------------- 融合
    def search(self, query, top_k=5, recall_n=20):
        bm = self.bm25(query, recall_n)
        vs = self.cosine(query, recall_n)
        fused = {}
        for rank, (i, _) in enumerate(bm, 1):
            fused.setdefault(i, {"bm25_rank": rank, "vec_rank": None, "rrf": 0.0})
            fused[i]["rrf"] += 1.0 / (RRF_K + rank)
        for rank, (i, _) in enumerate(vs, 1):
            e = fused.setdefault(i, {"bm25_rank": None, "vec_rank": None, "rrf": 0.0})
            e["vec_rank"] = rank
            e["rrf"] += 1.0 / (RRF_K + rank)
        ranked = sorted(fused.items(), key=lambda kv: -kv[1]["rrf"])[:top_k]
        bm25_map = dict(bm)
        vec_map = dict(vs)
        out = []
        for i, info in ranked:
            c = dict(self.chunks[i])
            c["score"] = round(info["rrf"], 5)
            c["bm25"] = round(bm25_map.get(i, 0.0), 3)
            c["cos"] = round(vec_map.get(i, 0.0), 3)
            c["bm25_rank"] = info["bm25_rank"]
            c["vec_rank"] = info["vec_rank"]
            out.append(c)
        return out
