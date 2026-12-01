"""SageMaker-style classifier: sentiment + intent over passenger messages.

A from-scratch multinomial Naive Bayes classifier (standard library only)
with Laplace smoothing — the NLP, sentiment-analysis, and classification
work the posting names, implemented the way a small SageMaker-hosted
text classifier would be trained and evaluated: train/test split,
precision and recall per label, and a confusion summary.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict

_TOKEN = re.compile(r"[a-z]+")


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(text.lower())


class NaiveBayesClassifier:
    """Multinomial Naive Bayes with Laplace smoothing (alpha=1)."""

    def __init__(self) -> None:
        self.labels: list[str] = []
        self._log_prior: dict[str, float] = {}
        self._log_likelihood: dict[str, dict[str, float]] = {}
        self._vocab: set[str] = set()
        self._unknown_log_prob: dict[str, float] = {}

    def fit(self, texts: list[str], labels: list[str]) -> "NaiveBayesClassifier":
        counts = Counter(labels)
        total = len(labels)
        self.labels = sorted(counts)
        self._log_prior = {lab: math.log(counts[lab] / total) for lab in self.labels}
        word_counts: dict[str, Counter] = {lab: Counter() for lab in self.labels}
        for text, lab in zip(texts, labels):
            word_counts[lab].update(_tokens(text))
        self._vocab = set()
        for lab in self.labels:
            self._vocab.update(word_counts[lab])
        vocab_size = len(self._vocab)
        for lab in self.labels:
            denom = sum(word_counts[lab].values()) + vocab_size
            self._log_likelihood[lab] = {
                w: math.log((word_counts[lab][w] + 1) / denom) for w in self._vocab
            }
            self._unknown_log_prob[lab] = math.log(1 / denom)
        return self

    def predict(self, text: str) -> str:
        toks = _tokens(text)
        best_lab, best_score = None, float("-inf")
        for lab in self.labels:
            score = self._log_prior[lab]
            ll = self._log_likelihood[lab]
            unk = self._unknown_log_prob[lab]
            for tok in toks:
                score += ll.get(tok, unk)
            if score > best_score:
                best_lab, best_score = lab, score
        return best_lab  # type: ignore[return-value]

    def predict_proba(self, text: str) -> dict[str, float]:
        toks = _tokens(text)
        scores: dict[str, float] = {}
        for lab in self.labels:
            score = self._log_prior[lab]
            ll = self._log_likelihood[lab]
            unk = self._unknown_log_prob[lab]
            for tok in toks:
                score += ll.get(tok, unk)
            scores[lab] = score
        top = max(scores.values())
        exps = {lab: math.exp(s - top) for lab, s in scores.items()}
        total = sum(exps.values())
        return {lab: round(v / total, 4) for lab, v in exps.items()}


class MessageClassifier:
    """Joint sentiment + intent classification for passenger messages."""

    def __init__(self) -> None:
        self.sentiment = NaiveBayesClassifier()
        self.intent = NaiveBayesClassifier()

    def fit(self, labelled: list[tuple[str, str, str]]) -> "MessageClassifier":
        texts = [m for m, _, _ in labelled]
        self.sentiment.fit(texts, [s for _, s, _ in labelled])
        self.intent.fit(texts, [i for _, _, i in labelled])
        return self

    def classify(self, message: str) -> dict[str, str]:
        return {
            "sentiment": self.sentiment.predict(message),
            "intent": self.intent.predict(message),
        }


def evaluate(classifier: MessageClassifier,
             labelled: list[tuple[str, str, str]]) -> dict:
    """Precision/recall per label on a held-out set, plus accuracy."""
    results: dict = {"sentiment": {}, "intent": {}}
    for field, idx in (("sentiment", 1), ("intent", 2)):
        labels = sorted({row[idx] for row in labelled})
        tp = Counter()
        fp = Counter()
        fn = Counter()
        correct = 0
        for row in labelled:
            pred = classifier.classify(row[0])[field]
            true = row[idx]
            if pred == true:
                tp[true] += 1
                correct += 1
            else:
                fp[pred] += 1
                fn[true] += 1
        per_label = {}
        for lab in labels:
            prec = tp[lab] / (tp[lab] + fp[lab]) if tp[lab] + fp[lab] else 0.0
            rec = tp[lab] / (tp[lab] + fn[lab]) if tp[lab] + fn[lab] else 0.0
            per_label[lab] = {"precision": round(prec, 3), "recall": round(rec, 3)}
        results[field] = {
            "accuracy": round(correct / len(labelled), 3) if labelled else 0.0,
            "per_label": per_label,
        }
    return results
