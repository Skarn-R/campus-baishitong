# -*- coding: utf-8 -*-
"""问答主流程：检索 → 组装材料 → 生成 → 校验引用 → 出卡片。"""
import json
import os
import re
import time
from collections import Counter

from . import ingest, llm
from .index import Index
from .text import split_sentences, tokenize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PROMPT_DIR = os.path.join(ROOT, "prompts")
MATTERS_PATH = os.path.join(ROOT, "data", "matters.json")


def load_system_prompt():
    path = os.path.join(PROMPT_DIR, "system.txt")
    with open(path, "r", encoding="utf-8") as f:
        return f.read()


def load_matters():
    if not os.path.exists(MATTERS_PATH):
        return []
    with open(MATTERS_PATH, "r", encoding="utf-8-sig") as f:
        return json.load(f).get("matters", [])


def containment(sentence_tokens, chunk_tokens):
    """句子的 token 有多少比例能在材料里找到（0~1）。"""
    if not sentence_tokens:
        return 0.0
    pool = Counter(chunk_tokens)
    hit = 0
    for t in sentence_tokens:
        if pool.get(t, 0) > 0:
            hit += 1
    return hit / len(sentence_tokens)


class Engine:
    def __init__(self, cfg):
        self.cfg = cfg
        self.chunks = []
        self.index = None
        self.matters = load_matters()
        self.system_prompt = load_system_prompt()
        self.latencies = []
        self.recent = []
        self.reload()

    # ------------------------------------------------------------ 状态
    def reload(self):
        self.chunks = ingest.load_chunks()
        self.index = Index(self.chunks) if self.chunks else None
        self.matters = load_matters()
        return {"chunks": len(self.chunks)}

    def stats(self):
        docs = ingest.load_docs()
        lat = self.latencies[-50:]
        return {
            "docs": len(docs.get("docs", [])),
            "chunks": len(self.chunks),
            "built_at": docs.get("built_at"),
            "llm": llm.available(),
            "model": self.cfg.get("model"),
            "avg_latency_ms": int(sum(lat) / len(lat)) if lat else None,
            "recent": self.recent[-8:],
            "errors": docs.get("errors", []),
        }

    # ------------------------------------------------------------ 检索
    def search(self, query, top_k=None):
        if not self.index:
            return []
        top_k = top_k or int(self.cfg.get("top_k", 5))
        return self.index.search(query, top_k=top_k,
                                  recall_n=int(self.cfg.get("recall_n", 20)))

    def match_matter(self, query):
        best, best_hits = None, 0
        for m in self.matters:
            hits = sum(1 for k in m.get("keywords", []) if k in query)
            if hits > best_hits:
                best, best_hits = m, hits
        return best if best_hits > 0 else None

    # ------------------------------------------------------------ 生成
    def _materials(self, hits):
        lines = []
        for i, c in enumerate(hits, 1):
            loc = "第 %s 页" % c["page"] if c.get("page") else "原文"
            head = "《%s》%s" % (c["doc_title"], loc)
            if c.get("section"):
                head += "｜" + c["section"]
            lines.append("[%d] %s\n%s" % (i, head, c["text"][:800]))
        return "\n\n".join(lines)

    def _extractive(self, query, hits):
        """无 Key 时的兜底：从材料里挑最相关的句子，标注出处。"""
        qt = set(tokenize(query))
        cands = []
        for i, c in enumerate(hits[:3], 1):
            for s in split_sentences(c["text"]):
                s = s.strip()
                if len(s) < 12 or len(s) > 170:
                    continue
                if s.endswith(("：", "，")):
                    continue
                # 跳过纯标题行（“第四章 报销时限与材料”这类）
                if re.match(r"^(第[一二三四五六七八九十百]+[条章]|[一二三四五六七八九十]+、)", s) and len(s) < 22:
                    continue
                # 没有标点的短行基本都是标题
                if not re.search(r"[。！？；，]", s) and len(s) < 26:
                    continue
                st = set(tokenize(s))
                hit = sum(1 for t in qt if t in st)
                if hit:
                    cands.append((hit, len(s), i, s))
        if not cands:
            return "这个我暂时没查到相关规定，建议直接咨询相关部门。", [], "low"
        cands.sort(key=lambda x: (-x[0], -x[1]))
        picked, seen = [], []
        best_hit = cands[0][0]
        for hit, _, idx, s in cands:
            need = 2 if best_hit >= 2 else 1
            if s in seen or hit < need:
                continue
            toks = set(tokenize(s))
            dup = False
            for pt in seen:
                common = len(toks & pt)
                if common / max(1, min(len(toks), len(pt))) > 0.7:
                    dup = True
                    break
            if dup:
                continue
            seen.append(toks)
            body = s.rstrip("。；！？")
            picked.append("%s [%d]。" % (body, idx))
            if len(picked) == 3:
                break
        if not picked:
            return "这个我暂时没查到相关规定，建议直接咨询相关部门。", [], "low"
        if len(picked) == 1:
            return "我查到这条：\n" + picked[0], [1], "medium"
        body = "".join("%d. %s\n" % (n + 1, p) for n, p in enumerate(picked))
        return "我查到这些内容：\n" + body.rstrip(), list(range(1, len(picked) + 1)), "medium"

    def _generate(self, query, hits):
        if llm.available() and hits:
            user = ("【材料】\n%s\n\n【用户问题】\n%s\n\n请只输出 JSON。" %
                    (self._materials(hits), query))
            text, err = llm.chat(
                [{"role": "system", "content": self.system_prompt},
                 {"role": "user", "content": user}], self.cfg)
            if text:
                raw = text.strip()
                m = re.search(r"\{.*\}", raw, re.S)
                if m:
                    try:
                        obj = json.loads(m.group())
                        return (obj.get("answer", "").strip(),
                                [int(x) for x in obj.get("used", []) if str(x).isdigit()],
                                obj.get("confidence", "medium"), None)
                    except json.JSONDecodeError:
                        pass
                return raw, list(range(1, min(3, len(hits)) + 1)), "medium", None
            return self._extractive(query, hits) + (err,)
        return self._extractive(query, hits) + (None,)

    # ------------------------------------------------------------ 校验
    def _verify(self, answer, hits):
        problems = []
        for sent in split_sentences(answer):
            idxs = [int(x) for x in re.findall(r"\[(\d+)\]", sent)]
            plain = re.sub(r"\[\d+\]", "", sent).strip()
            if len(plain) < 12 or (not plain.endswith(("。", "！", "？")) and len(plain) < 24):
                continue
            if not idxs:
                problems.append({"sentence": plain[:60], "reason": "没有标注出处"})
                continue
            best = 0.0
            for i in idxs:
                if 1 <= i <= len(hits):
                    best = max(best, containment(tokenize(plain), tokenize(hits[i - 1]["text"])))
            if best < 0.34:
                problems.append({"sentence": plain[:60], "reason": "标注的段落支撑不足"})
        return problems

    # ------------------------------------------------------------ 主入口
    def ask(self, query):
        t0 = time.time()
        query = (query or "").strip()
        if not query:
            return {"ok": False, "error": "问题是空的"}

        hits = self.search(query)
        if not hits:
            answer = "知识库里还没有内容。请先往 data/raw 放文件，然后在后台点“重新入库”。"
            return {
                "ok": True, "answer": answer, "citations": [], "checklist": [],
                "confidence": {"level": "low", "reason": "知识库为空"},
                "matter": None, "problems": [], "mode": "empty",
                "latency_ms": int((time.time() - t0) * 1000),
            }

        # 先判断“到底有没有相关材料”：两路分数都很低就拒答，避免拿不相关的内容硬答
        best_bm25 = max((c.get("bm25", 0) for c in hits[:3]), default=0)
        best_cos = max((c.get("cos", 0) for c in hits[:3]), default=0)
        if best_bm25 < float(self.cfg.get("refuse_min_bm25", 1.2)) and \
                best_cos < float(self.cfg.get("refuse_min_cos", 0.08)):
            latency = int((time.time() - t0) * 1000)
            self.latencies.append(latency)
            self.latencies.append(latency)
            self.recent.append({"q": query[:30], "ms": latency, "conf": "low"})
            return {
                "ok": True,
                "answer": "这个我暂时没查到相关规定。建议直接问一下相关部门的老师，"
                          "或者换个说法再问一次（比如把“咋整”换成“流程”）。",
                "citations": [], "checklist": [],
                "confidence": {"level": "low", "reason": "知识库里没有相关内容"},
                "matter": None, "problems": [], "mode": "refuse",
                "latency_ms": latency,
            }

        answer, used, conf, err = self._generate(query, hits)
        problems = self._verify(answer, hits)
        if len(problems) > max(1, len(split_sentences(answer)) // 2):
            conf = "low"

        matter = self.match_matter(query)
        citations = []
        for i, c in enumerate(hits, 1):
            citations.append({
                "idx": i,
                "chunk_id": c["chunk_id"],
                "doc_title": c["doc_title"],
                "section": c.get("section", ""),
                "page": c.get("page"),
                "source": c.get("source", ""),
                "snippet": c["text"][:400],
                "score": c.get("score"),
                "used": i in used,
            })

        checklist = []
        if matter:
            checklist = [{"item": m["item"], "where": m["where"], "done": False}
                         for m in matter.get("materials", [])]

        latency = int((time.time() - t0) * 1000)
        self.latencies.append(latency)
        self.recent.append({"q": query[:30], "ms": latency, "conf": conf})

        return {
            "ok": True,
            "answer": answer,
            "citations": citations,
            "checklist": checklist,
            "confidence": {
                "level": conf,
                "reason": ("%d 句中有 %d 句支撑不足" % (len(split_sentences(answer)), len(problems)))
                          if problems else "每一句都能在材料里找到依据",
            },
            "matter": {"id": matter["id"], "name": matter["name"],
                       "steps": matter.get("steps", []),
                       "deadline": matter.get("deadline", ""),
                       "office": matter.get("office", ""),
                       "phone": matter.get("phone", "")} if matter else None,
            "problems": problems,
            "mode": "llm" if (llm.available() and not err) else "extractive",
            "latency_ms": latency,
        }






