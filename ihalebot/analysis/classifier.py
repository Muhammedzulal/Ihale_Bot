"""İhale metni sınıflandırma: TF-IDF + scikit-learn modelleri ve karşılaştırmalı deneyler."""
from __future__ import annotations

import json
import logging
import time
from collections import Counter

import numpy as np
from sklearn.calibration import CalibratedClassifierCV
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, classification_report, confusion_matrix, f1_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.naive_bayes import ComplementNB
from sklearn.pipeline import FeatureUnion, Pipeline
from sklearn.svm import LinearSVC

from .text import model_input

log = logging.getLogger(__name__)

# Ürün/hizmet içeriğini anlatmayan, ilan tipine dair kategoriler sınıflandırma hedefinden çıkarılır
NON_CONTENT = {"İhale Düzeltme (Zeyilname) Duyuruları", "İhale İptal Duyuruları", "Satılık", "Kiralık"}
MIN_CLASS_SIZE = 15


def _vec_word():
    return TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True, max_features=60000)


def _vec_char():
    return TfidfVectorizer(analyzer="char_wb", ngram_range=(3, 5), min_df=2, sublinear_tf=True, max_features=120000)


def candidate_models() -> dict[str, Pipeline]:
    return {
        "TF-IDF(kelime) + ComplementNB": Pipeline([("tfidf", _vec_word()), ("clf", ComplementNB(alpha=0.3))]),
        "TF-IDF(kelime) + LogisticRegression": Pipeline([("tfidf", _vec_word()),
                                                          ("clf", LogisticRegression(C=10, max_iter=3000))]),
        "TF-IDF(kelime) + LinearSVC": Pipeline([("tfidf", _vec_word()), ("clf", LinearSVC(C=1.0))]),
        "TF-IDF(kelime+karakter) + LinearSVC": Pipeline([
            ("tfidf", FeatureUnion([("w", _vec_word()), ("c", _vec_char())])),
            ("clf", LinearSVC(C=0.5)),
        ]),
    }


def build_dataset(records: list[dict], target: str, mode: str = "konu") -> tuple[list[str], list[str]]:
    X, y = [], []
    for r in records:
        label = r.get(target)
        if not label or label in NON_CONTENT or r.get("ihale_turu") in (None, "Satış", "Kiraya Verme") and target == "alt_kategori":
            continue
        X.append(model_input(r, mode))
        y.append(label.strip())
    counts = Counter(y)
    keep = {c for c, n in counts.items() if n >= MIN_CLASS_SIZE}
    pairs = [(x, l) for x, l in zip(X, y) if l in keep and x]
    return [p[0] for p in pairs], [p[1] for p in pairs]


def evaluate(records: list[dict], targets=("ihale_turu", "alt_kategori"), modes=("baslik", "konu", "tam"),
             folds: int = 5) -> dict:
    """Her hedef × girdi × model kombinasyonu için stratified k-fold CV sonuçları."""
    results = {"deneyler": [], "veri": {}}
    skf = StratifiedKFold(n_splits=folds, shuffle=True, random_state=42)
    for target in targets:
        for mode in modes:
            X, y = build_dataset(records, target, mode)
            results["veri"][target] = {"ornek": len(y), "sinif": len(set(y))}
            for name, model in candidate_models().items():
                t0 = time.time()
                pred = cross_val_predict(model, X, y, cv=skf, n_jobs=1)
                row = {
                    "hedef": target, "girdi": mode, "model": name, "ornek": len(y), "sinif": len(set(y)),
                    "accuracy": round(accuracy_score(y, pred), 4),
                    "macro_f1": round(f1_score(y, pred, average="macro"), 4),
                    "weighted_f1": round(f1_score(y, pred, average="weighted"), 4),
                    "sure_sn": round(time.time() - t0, 1),
                }
                log.info("%s", row)
                results["deneyler"].append(row)
    # Basit çoğunluk sınıfı tahmini (taban çizgisi)
    for target in targets:
        _, y = build_dataset(records, target, "konu")
        maj = Counter(y).most_common(1)[0][1] / len(y)
        results["veri"][target]["cogunluk_taban_accuracy"] = round(maj, 4)
    return results


def best_config(results: dict, target: str = "alt_kategori") -> dict:
    rows = [r for r in results["deneyler"] if r["hedef"] == target]
    return max(rows, key=lambda r: (r["macro_f1"], r["accuracy"]))


def detailed_report(records: list[dict], target: str, mode: str, model_name: str, folds: int = 5) -> dict:
    X, y = build_dataset(records, target, mode)
    model = candidate_models()[model_name]
    pred = cross_val_predict(model, X, y, cv=StratifiedKFold(folds, shuffle=True, random_state=42))
    labels = sorted(set(y))
    rep = classification_report(y, pred, labels=labels, output_dict=True, zero_division=0)
    cm = confusion_matrix(y, pred, labels=labels)
    confusions = []
    for i, a in enumerate(labels):
        for j, b in enumerate(labels):
            if i != j and cm[i, j] > 0:
                confusions.append({"gercek": a, "tahmin": b, "adet": int(cm[i, j])})
    confusions.sort(key=lambda c: -c["adet"])
    per_class = [{"sinif": c, "precision": round(rep[c]["precision"], 3), "recall": round(rep[c]["recall"], 3),
                  "f1": round(rep[c]["f1-score"], 3), "destek": int(rep[c]["support"])} for c in labels]
    return {"hedef": target, "girdi": mode, "model": model_name, "sinif_bazli": per_class,
            "en_cok_karisan": confusions[:15], "labels": labels, "confusion": cm.tolist()}


class CategoryModel:
    """Canlı kullanım için eğitilmiş kalibre edilmiş sınıflandırıcı (olasılık/güven verir)."""

    def __init__(self, target: str = "alt_kategori", mode: str = "konu", model_name: str | None = None):
        self.target, self.mode = target, mode
        self.model_name = model_name or "TF-IDF(kelime+karakter) + LinearSVC"
        self.pipe = None

    def fit(self, records: list[dict]) -> "CategoryModel":
        X, y = build_dataset(records, self.target, self.mode)
        base = candidate_models()[self.model_name]
        clf = base.steps[-1][1]
        if not hasattr(clf, "predict_proba"):
            base.steps[-1] = ("clf", CalibratedClassifierCV(clf, cv=3))
        self.pipe = base.fit(X, y)
        self.n_train, self.classes = len(y), list(self.pipe.classes_)
        return self

    def predict(self, records: list[dict]) -> list[tuple[str, float]]:
        X = [model_input(r, self.mode) for r in records]
        proba = self.pipe.predict_proba(X)
        idx = np.argmax(proba, axis=1)
        return [(self.pipe.classes_[i], float(proba[k, i])) for k, i in enumerate(idx)]

    def save(self, path) -> None:
        import joblib
        joblib.dump(self, path)

    @staticmethod
    def load(path) -> "CategoryModel":
        import joblib
        return joblib.load(path)


def dump(obj, path) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
