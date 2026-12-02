import hashlib
import html
import re
from functools import lru_cache
from threading import Lock

import numpy as np
import pandas as pd
from sklearn.decomposition import NMF
from sklearn.feature_extraction.text import TfidfVectorizer

LABELS = ("positive", "negative", "neutral")
MODEL = "ProsusAI/finbert"
DEMO_MODEL = "Demo lexicon"
MODEL_LOCK = Lock()
TOKEN = re.compile(r"\b[a-z][a-z'-]+\b", re.I)
POSITIVE = set("beat beats growth gains gained rises strong expands expansion wins improved improves upgrade higher rebound record".split())
NEGATIVE = set("miss misses weak losses loss falls drop drops decline declines cut cuts warning slowdown pressure reduced investigation".split())


def clean(text):
    text = html.unescape(str(text or ""))
    text = re.sub(r"<[^>]*>", " ", text)
    text = re.sub(r"https?://\S+", " ", text)
    return " ".join(text.split())


def tokens(text):
    return TOKEN.findall(text.lower())


def content_key(text):
    return hashlib.sha256(clean(text).casefold().encode()).hexdigest()


def prediction(values):
    probs = dict(zip(LABELS, map(float, values), strict=True))
    return {**probs, "label": max(probs, key=probs.get), "score": probs["positive"] - probs["negative"]}


def demo_scores(texts):
    for text in texts:
        terms = tokens(text)
        counts = np.array([sum(t in POSITIVE for t in terms), sum(t in NEGATIVE for t in terms), 0.9])
        weights = np.exp(np.minimum(counts, 8))
        yield prediction(weights / weights.sum())


@lru_cache(maxsize=1)
def finbert():
    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.set_num_threads(2)
    tokenizer = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModelForSequenceClassification.from_pretrained(MODEL).eval()
    return tokenizer, model


def finbert_scores(texts):
    with MODEL_LOCK:
        tokenizer, model = finbert()
        import torch

        labels = {name.lower(): idx for idx, name in model.config.id2label.items()}
        for start in range(0, len(texts), 16):
            batch = tokenizer(texts[start:start + 16], return_tensors="pt", padding=True, truncation=True, max_length=256)
            with torch.inference_mode():
                probabilities = model(**batch).logits.softmax(dim=-1).tolist()
            for values in probabilities:
                yield prediction([values[labels[name]] for name in LABELS])


def topics(scored):
    frame = scored.copy()
    frame["topic"] = "Unassigned"
    if len(frame) < 5:
        return frame, [], []
    try:
        tfidf = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), max_features=1800, min_df=2)
        matrix = tfidf.fit_transform((frame["headline"] + " " + frame["text"]).tolist())
    except ValueError as error:
        if "empty vocabulary" in str(error) or "After pruning" in str(error):
            return frame, [], []
        raise
    words = tfidf.get_feature_names_out()
    weights = np.asarray(matrix.sum(axis=0)).ravel()
    keywords = [str(words[i]) for i in weights.argsort()[-12:][::-1]]
    model = NMF(n_components=min(5, len(frame) // 3, len(words)), init="nndsvda", random_state=23, max_iter=500, tol=0.001)
    mixture = model.fit_transform(matrix)
    names = [" · ".join(words[component.argsort()[-2:][::-1]]) for component in model.components_]
    frame["topic"] = [names[row.argmax()] if row.max() > 0 else "Unassigned" for row in mixture]
    summary = []
    for name, group in frame.groupby("topic"):
        summary.append({"topic": name, "count": len(group), "score": group["score"].mean(),
                        **{label: int(group["label"].eq(label).sum()) for label in LABELS}})
    return frame, sorted(summary, key=lambda row: -row["count"]), keywords
