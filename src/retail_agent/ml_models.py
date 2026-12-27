"""课程“机器学习/不确定性推理”单元落地模块（仅用 NumPy 实现，无需额外安装 sklearn）。

包含：
1. TF-IDF + Softmax 逻辑回归意图分类器（对比关键词规则基线）；
2. K-means++ 客户 RFM 聚类（轮廓系数自动选 K，并与静态 CRM 标签计算 ARI）；
3. 带季节项的多元线性回归需求预测（与 3 个月移动平均基线做滚动回测 MAE/RMSE/MAPE）；
4. 基于中位数绝对偏差（MAD）的稳健异常检测。
"""
from __future__ import annotations

import json
import math
import re
from pathlib import Path
from collections import Counter

import numpy as np

INTENT_LABELS = ["metric_query", "trend_forecast", "customer_segment", "anomaly_check", "scenario_sim"]
INTENT_CN = {
    "metric_query": "经营指标问数",
    "trend_forecast": "需求趋势预测",
    "customer_segment": "客户分群分析",
    "anomaly_check": "经营异常检测",
    "scenario_sim": "经营情景模拟",
}


def extract_char_features(text: str) -> list[str]:
    clean = re.sub(r"\s+", "", text.lower())
    feats = [clean[i] for i in range(len(clean))]
    feats += [clean[i:i+2] for i in range(len(clean) - 1)]
    feats += [clean[i:i+3] for i in range(len(clean) - 2)]
    return feats


class IntentClassifier:
    """基于 TF-IDF 与 Softmax 回归的多分类器。"""

    def __init__(self, data_path: Path | str):
        self.data_path = Path(data_path)
        self.vocab: dict[str, int] = {}
        self.idf = np.zeros(0)
        self.w: np.ndarray | None = None
        self.classes = INTENT_LABELS
        self.train_info = {}
        self._fit()

    def _vectorize(self, texts: list[str], fit: bool = False) -> np.ndarray:
        df = Counter()
        tokenized = []
        for t in texts:
            cnt = Counter(extract_char_features(t))
            tokenized.append(cnt)
            for k in cnt:
                df[k] += 1
        if fit:
            common = [k for k, v in sorted(df.items()) if v >= 2]
            self.vocab = {k: i for i, k in enumerate(common)}
            n = len(texts)
            self.idf = np.array([math.log((1 + n) / (1 + df[k])) + 1 for k in common])
        X = np.zeros((len(texts), len(self.vocab)), dtype=float)
        for r, cnt in enumerate(tokenized):
            for k, v in cnt.items():
                if k in self.vocab:
                    X[r, self.vocab[k]] = v
        # TF-IDF 与 L2 归一化
        X = X * self.idf[None, :]
        norms = np.linalg.norm(X, axis=1, keepdims=True)
        return X / np.maximum(norms, 1e-9)

    def _fit(self):
        rows = json.loads(self.data_path.read_text(encoding="utf-8"))
        texts = [r["text"] for r in rows]
        y = np.array([self.classes.index(r["label"]) for r in rows])
        rng = np.random.default_rng(42)
        idx = rng.permutation(len(rows))
        split = int(len(rows) * 0.8)
        tr, va = idx[:split], idx[split:]
        X = self._vectorize(texts, fit=True)
        # 只用训练集 idf 的近似：重新以全量词表向量化后仅拟合训练样本
        K, C = X.shape[1], len(self.classes)
        W = rng.normal(0, 0.01, size=(K, C))
        Y = np.eye(C)[y[tr]]
        lr, epochs = 0.35, 220
        for _ in range(epochs):
            Z = X[tr] @ W
            Z -= Z.max(axis=1, keepdims=True)
            P = np.exp(Z) / np.exp(Z).sum(axis=1, keepdims=True)
            grad = X[tr].T @ (P - Y) / len(tr) + 1e-4 * W
            W -= lr * grad
        self.w = W
        tr_acc = float(((X[tr] @ W).argmax(axis=1) == y[tr]).mean())
        va_acc = float(((X[va] @ W).argmax(axis=1) == y[va]).mean())
        kw_va_acc = float((np.array([keyword_intent(texts[i]) for i in va]) == y[va]).mean())
        self.train_info = {
            "total_samples": len(rows), "train_samples": len(tr), "val_samples": len(va),
            "feature_dim": K, "train_accuracy": round(tr_acc, 4), "val_accuracy": round(va_acc, 4),
            "keyword_baseline_val_accuracy": round(kw_va_acc, 4),
        }

    def predict(self, text: str) -> tuple[str, float, dict]:
        X = self._vectorize([text], fit=False)
        Z = X @ self.w
        Z -= Z.max(axis=1, keepdims=True)
        P = (np.exp(Z) / np.exp(Z).sum(axis=1, keepdims=True))[0]
        probs = {self.classes[i]: round(float(P[i]), 4) for i in range(len(self.classes))}
        idx = int(P.argmax())
        return self.classes[idx], float(P[idx]), probs


def keyword_intent(text: str) -> int:
    """关键词优先级的传统规则分类基线（用于与机器学习分类器对比）。"""
    rules = [
        (3, ["异常", "反常", "突增", "暴跌", "波动"]),
        (2, ["分群", "聚类", "客户分层", "rfm"]),
        (1, ["预测", "预估", "未来", "接下来"]),
        (4, ["模拟", "调价", "涨价", "降价", "补货", "情景"]),
    ]
    for label_idx, words in rules:
        if any(w in text.lower() for w in words):
            return label_idx
    return 0


def kmeans(X: np.ndarray, k: int, seed: int = 42, max_iter: int = 60) -> tuple[np.ndarray, np.ndarray]:
    """K-means++ 初始化与 Lloyd 迭代。"""
    rng = np.random.default_rng(seed)
    centers = [X[rng.integers(len(X))]]
    for _ in range(1, k):
        d2 = np.min([np.sum((X - c) ** 2, axis=1) for c in centers], axis=0)
        probs = d2 / max(d2.sum(), 1e-12)
        centers.append(X[rng.choice(len(X), p=probs)])
    C = np.array(centers)
    labels = np.zeros(len(X), dtype=int)
    for _ in range(max_iter):
        dist = np.linalg.norm(X[:, None, :] - C[None, :, :], axis=2)
        new_labels = dist.argmin(axis=1)
        if np.all(new_labels == labels):
            break
        labels = new_labels
        for j in range(k):
            pts = X[labels == j]
            if len(pts):
                C[j] = pts.mean(axis=0)
    return labels, C


def silhouette_score(X: np.ndarray, labels: np.ndarray, seed: int = 42) -> float:
    """计算轮廓系数（样本数大于 500 时固定种子抽样加速）。"""
    rng = np.random.default_rng(seed)
    idx = np.arange(len(X))
    if len(X) > 500:
        idx = rng.choice(idx, 500, replace=False)
    Xs, ls = X[idx], labels[idx]
    D = np.linalg.norm(Xs[:, None, :] - Xs[None, :, :], axis=2)
    sil = []
    for i in range(len(Xs)):
        same = (ls == ls[i])
        same[i] = False
        a = D[i, same].mean() if same.any() else 0.0
        b = min((D[i, ls == j].mean() for j in set(ls) if j != ls[i] and (ls == j).any()), default=0.0)
        sil.append((b - a) / max(a, b, 1e-9))
    return float(np.mean(sil))


def adjusted_rand_index(labels_true: list, labels_pred: list) -> float:
    """调整兰德指数 ARI，用于衡量两种分群结果的一致性。"""
    n = len(labels_true)
    contingency = Counter(zip(labels_true, labels_pred))
    a = Counter(labels_true)
    b = Counter(labels_pred)
    comb2 = lambda x: x * (x - 1) / 2
    sum_c = sum(comb2(v) for v in contingency.values())
    sum_a = sum(comb2(v) for v in a.values())
    sum_b = sum(comb2(v) for v in b.values())
    total = comb2(n)
    expected = sum_a * sum_b / total
    max_idx = 0.5 * (sum_a + sum_b)
    return float((sum_c - expected) / (max_idx - expected + 1e-12))


def segment_customers(feature_rows: list[dict]) -> dict:
    """输入字段：customer_id, crm_tier, recency_days, frequency, monetary。"""
    raw = np.array([[r["recency_days"], math.log1p(r["frequency"]), math.log1p(r["monetary"])] for r in feature_rows], dtype=float)
    mean, std = raw.mean(axis=0), raw.std(axis=0) + 1e-9
    Z = (raw - mean) / std
    best = None
    trials = []
    for k in (3, 4, 5):
        labels, centers = kmeans(Z, k)
        sil = silhouette_score(Z, labels)
        trials.append({"k": k, "silhouette": round(sil, 4)})
        if best is None or sil > best["silhouette"]:
            best = {"k": k, "labels": labels, "centers": centers, "silhouette": sil}
    # 按簇内人均消费金额从高到低赋予业务名称
    k = best["k"]
    order = sorted(range(k), key=lambda j: -np.mean([r["monetary"] for i, r in enumerate(feature_rows) if best["labels"][i] == j]))
    names_pool = ["核心高价值群", "潜力成长群", "稳定消费群", "低频唤醒群", "高流失风险群"]
    cluster_names = {c: names_pool[i] for i, c in enumerate(order)}
    profiles = []
    for c in range(k):
        sub = [r for i, r in enumerate(feature_rows) if best["labels"][i] == c]
        profiles.append({
            "cluster": int(c), "segment_name": cluster_names[c], "count": len(sub),
            "avg_recency_days": round(float(np.mean([r["recency_days"] for r in sub])), 1),
            "avg_frequency": round(float(np.mean([r["frequency"] for r in sub])), 1),
            "avg_monetary": round(float(np.mean([r["monetary"] for r in sub])), 2),
        })
    profiles.sort(key=lambda p: -p["avg_monetary"])
    ari = adjusted_rand_index([r["crm_tier"] for r in feature_rows], [cluster_names[l] for l in best["labels"]])
    points = [
        {"customer_id": r["customer_id"], "x": round(r["monetary"], 1), "y": round(r["recency_days"], 1),
         "group": cluster_names[int(best["labels"][i])]}
        for i, r in enumerate(feature_rows[:200])
    ]
    return {
        "best_k": int(k), "trials": trials, "silhouette": round(best["silhouette"], 4),
        "ari_vs_crm_tier": round(ari, 4), "profiles": profiles, "scatter_points": points,
    }


def forecast_revenue(monthly: list[tuple[str, float]], horizon: int = 3) -> dict:
    """月度营收预测：带趋势与年季节项的多元线性回归 vs 3个月移动平均。"""
    y = np.array([v for _, v in monthly], dtype=float)
    n = len(y)
    t = np.arange(n, dtype=float)

    def design(ts):
        ts = np.asarray(ts, dtype=float)
        return np.column_stack([np.ones_like(ts), ts, np.sin(2 * np.pi * ts / 12), np.cos(2 * np.pi * ts / 12)])

    # 最后 6 个月做滚动回测
    holdout = min(6, max(3, n // 4))
    train_n = n - holdout
    preds_ma, preds_lr, actual = [], [], []
    for i in range(train_n, n):
        base = y[max(0, i - 3):i].mean()
        preds_ma.append(base)
        Xtr = design(np.arange(i))
        w = np.linalg.lstsq(Xtr, y[:i], rcond=None)[0]
        preds_lr.append(float(design([i])[0] @ w))
        actual.append(y[i])
    actual_arr = np.array(actual)

    def metrics(p):
        p_arr = np.array(p)
        mae = float(np.mean(np.abs(p_arr - actual_arr)))
        rmse = float(np.sqrt(np.mean((p_arr - actual_arr) ** 2)))
        mape = float(np.mean(np.abs((p_arr - actual_arr) / actual_arr)) * 100)
        return {"MAE": round(mae, 2), "RMSE": round(rmse, 2), "MAPE_pct": round(mape, 2)}

    Xall = design(t)
    w = np.linalg.lstsq(Xall, y, rcond=None)[0]
    future_t = np.arange(n, n + horizon)
    preds_future = [round(max(0.0, float(design([tt])[0] @ w)), 2) for tt in future_t]
    # 预测区间（残差标准差的 1.96 倍，约 95% 置信水平参考）
    resid_std = float(np.std(y - Xall @ w, ddof=5))
    future_labels = []
    last_y, last_m = int(monthly[-1][0][:4]), int(monthly[-1][0][5:])
    for _ in range(horizon):
        last_m += 1
        if last_m > 12:
            last_y, last_m = last_y + 1, 1
        future_labels.append(f"{last_y:04d}-{last_m:02d}")
    return {
        "history": [{"month": m, "value": round(v, 2)} for m, v in monthly],
        "future": [{"month": m, "value": v, "lower_95": round(max(0.0, v - 1.96 * resid_std), 2),
                    "upper_95": round(v + 1.96 * resid_std, 2)} for m, v in zip(future_labels, preds_future)],
        "backtest": {
            "months": [monthly[i][0] for i in range(train_n, n)],
            "actual": [round(v, 2) for v in actual],
            "linear_regression": [round(v, 2) for v in preds_lr],
            "moving_average_3": [round(v, 2) for v in preds_ma],
            "lr_metrics": metrics(preds_lr), "ma_metrics": metrics(preds_ma),
        },
        "model_formula": "y(t) = β0 + β1·t + β2·sin(2πt/12) + β3·cos(2πt/12)",
    }


def detect_anomalies(series: list[tuple[str, float]], threshold: float = 3.0) -> dict:
    """基于中位数绝对偏差（MAD）的稳健 Z 分数异常检测。"""
    vals = np.array([v for _, v in series], dtype=float)
    med = float(np.median(vals))
    mad = float(np.median(np.abs(vals - med))) + 1e-9
    items = []
    for m, v in series:
        robust_z = 0.6745 * (v - med) / mad
        if abs(robust_z) >= threshold:
            direction = "异常偏高" if v > med else "异常偏低"
            items.append({
                "period": m, "value": round(v, 2), "median": round(med, 2),
                "deviation_pct": round((v - med) / med * 100, 2), "robust_z": round(float(robust_z), 2),
                "direction": direction,
            })
    return {"median": round(med, 2), "mad": round(mad, 2), "threshold_z": threshold, "anomalies": items, "count": len(items)}
