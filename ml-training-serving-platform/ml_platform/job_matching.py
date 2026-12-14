"""Job-matching text model: dataset prep, TF-IDF training, inference, monitoring.

Synthetic seeded data only. Pure Python (no sklearn/torch claim): tokenizes
job/resume text pairs, builds TF-IDF features, trains logistic regression by
gradient descent, evaluates AUC/precision/recall, ranks candidates at
inference, and monitors score drift with PSI.
"""
import math, random, re
from collections import Counter

STOP = {"the","a","and","for","with","in","of","to","on","at","is","are"}
SKILLS = ["python","sql","spark","aws","docker","kubernetes","statistics",
          "regression","pipeline","testing","linux","java","tableau","risk"]

def tokenize(text):
    return [t for t in re.findall(r"[a-z][a-z0-9+#]*", text.lower()) if t not in STOP]

def generate_pairs(n=400, seed=42):
    rng = random.Random(seed); pairs = []
    for _ in range(n):
        job = rng.sample(SKILLS, rng.randint(3, 6))
        overlap = rng.randint(0, len(job))
        resume = rng.sample(job, overlap) + rng.sample(
            [s for s in SKILLS if s not in job], rng.randint(0, 3))
        rng.shuffle(resume)
        label = 1 if overlap >= max(2, len(job) - 2) else 0
        pairs.append({"job": " ".join(job), "resume": " ".join(resume),
                      "label": label, "overlap": overlap})
    return pairs

class Tfidf:
    def fit(self, docs):
        df = Counter()
        for d in docs:
            df.update(set(tokenize(d)))
        self.vocab = sorted(df)
        self.idf = {t: math.log((1 + len(docs)) / (1 + df[t])) + 1 for t in self.vocab}
        return self
    def transform(self, doc):
        counts = Counter(tokenize(doc)); total = max(1, sum(counts.values()))
        vec = [counts.get(t, 0) / total * self.idf[t] for t in self.vocab]
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

def _sigmoid(z):
    return 1 / (1 + math.exp(-max(-35, min(35, z))))

class JobMatchModel:
    def __init__(self):
        self.tfidf = Tfidf(); self.w = []; self.b = 0.0; self.threshold = 0.5
    def _features(self, pair, fit=False):
        docs = [pair["job"], pair["resume"]]
        if fit:
            self.tfidf.fit(docs)
        j, r = (self.tfidf.transform(d) for d in docs)
        overlap = sum(a * b for a, b in zip(j, r))  # cosine of TF-IDF vectors
        return j + r + [overlap]
    def fit(self, pairs, epochs=300, lr=0.5):
        corpus = [p["job"] + " " + p["resume"] for p in pairs]
        self.tfidf.fit(corpus)
        X = [self._features(p) for p in pairs]; y = [p["label"] for p in pairs]
        self.w = [0.0] * len(X[0]); self.b = 0.0
        for _ in range(epochs):
            gw = [0.0] * len(self.w); gb = 0.0
            for xi, yi in zip(X, y):
                err = _sigmoid(sum(w * v for w, v in zip(self.w, xi)) + self.b) - yi
                for k, v in enumerate(xi):
                    gw[k] += err * v
                gb += err
            for k in range(len(self.w)):
                self.w[k] -= lr * gw[k] / len(X)
            self.b -= lr * gb / len(X)
        return self
    def predict_proba(self, pair):
        x = self._features(pair)
        return _sigmoid(sum(w * v for w, v in zip(self.w, x)) + self.b)
    def rank(self, job_text, resumes):
        scored = [(self.predict_proba({"job": job_text, "resume": r}), r) for r in resumes]
        return sorted(scored, reverse=True)

def auc(scores, labels):
    pos = [s for s, y in zip(scores, labels) if y == 1]
    neg = [s for s, y in zip(scores, labels) if y == 0]
    if not pos or not neg:
        return 0.5
    wins = sum(1.0 if p > n else 0.5 if p == n else 0.0 for p in pos for n in neg)
    return wins / (len(pos) * len(neg))

def evaluate(model, pairs):
    scores = [model.predict_proba(p) for p in pairs]
    labels = [p["label"] for p in pairs]
    pred = [1 if s >= model.threshold else 0 for s in scores]
    tp = sum(1 for p, y in zip(pred, labels) if p == y == 1)
    fp = sum(1 for p, y in zip(pred, labels) if p == 1 and y == 0)
    fn = sum(1 for p, y in zip(pred, labels) if p == 0 and y == 1)
    return {"auc": auc(scores, labels),
            "precision": tp / (tp + fp) if tp + fp else 0.0,
            "recall": tp / (tp + fn) if tp + fn else 0.0,
            "accuracy": sum(1 for p, y in zip(pred, labels) if p == y) / len(labels)}

def tune_threshold(model, pairs):
    best, best_f1 = 0.5, -1.0
    for t in [i / 20 for i in range(1, 20)]:
        model.threshold = t; m = evaluate(model, pairs)
        f1 = 2 * m["precision"] * m["recall"] / (m["precision"] + m["recall"] or 1)
        if f1 > best_f1:
            best, best_f1 = t, f1
    model.threshold = best
    return best

def score_psi(baseline, current, bins=5):
    def shares(vals):
        counts = [0] * bins
        for v in vals:
            counts[min(bins - 1, int(v * bins))] += 1
        return [max(c, 0.5) / len(vals) for c in counts]
    b, c = shares(baseline), shares(current)
    return sum((ci - bi) * math.log(ci / bi) for bi, ci in zip(b, c))

def run_job_matching(seed=42):
    pairs = generate_pairs(400, seed)
    train, test = pairs[:300], pairs[300:]
    model = JobMatchModel().fit(train)
    tune_threshold(model, train)
    metrics = evaluate(model, test)
    drift = score_psi([model.predict_proba(p) for p in train],
                      [model.predict_proba(p) for p in test])
    return {"metrics": metrics, "threshold": model.threshold, "score_psi": drift}
