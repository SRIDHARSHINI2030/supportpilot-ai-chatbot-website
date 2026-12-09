"""Tiny TF-IDF search over the FAQ knowledge base (pure Python, no ML libraries).

The chatbot uses it in two ways:
  * offline mode: return the best-matching FAQ answer if the match is strong enough
  * AI mode: pass the top matches to the language model as trusted context (RAG)
"""
import math
import re
from collections import Counter

STOPWORDS = set("""a an and are as at be but by can could do does for from have how i if in is it its
me my of on or our please should so that the their them then there these they this to us was we what
when where which who why will with would you your yours hi hello hey""".split())


def stem(word):
    for suffix in ("ing", "ed", "es", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            return word[: -len(suffix)]
    return word


def tokenize(text):
    words = re.findall(r"[a-z0-9]+", (text or "").lower())
    return [stem(w) for w in words if w not in STOPWORDS]


class FAQIndex:
    def __init__(self, faqs):
        """faqs: iterable of dicts/rows with id, question, answer, keywords."""
        self.faqs = [dict(f) for f in faqs]
        docs = []
        for f in self.faqs:
            # Questions and keywords describe intent best, so they count double.
            text = " ".join([f["question"]] * 2 + [f.get("keywords") or ""] * 2 + [f["answer"]])
            docs.append(Counter(tokenize(text)))
        n = len(docs)
        df = Counter(term for doc in docs for term in doc)
        self.idf = {t: math.log((n + 1) / (c + 1)) + 1 for t, c in df.items()}
        # Words the FAQs never use still count in the query, so "repair cars" is not a strong
        # match for a FAQ that only shares the word "repair".
        self.unknown_idf = math.log(n + 1) + 1
        self.vectors = [self._vector(doc) for doc in docs]

    def _vector(self, counts):
        vec = {t: (1 + math.log(c)) * self.idf.get(t, self.unknown_idf) for t, c in counts.items()}
        norm = math.sqrt(sum(v * v for v in vec.values())) or 1.0
        return {t: v / norm for t, v in vec.items()}

    def search(self, query, k=3):
        """Return up to k (score, faq) pairs, best first. Scores are cosine similarity 0..1."""
        q = self._vector(Counter(tokenize(query)))
        if not q:
            return []
        scored = []
        for faq, vec in zip(self.faqs, self.vectors):
            score = sum(w * vec.get(t, 0) for t, w in q.items())
            if score > 0:
                scored.append((round(score, 3), faq))
        scored.sort(key=lambda x: x[0], reverse=True)
        return scored[:k]
