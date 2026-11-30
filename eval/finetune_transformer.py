"""Transformer baseline (R6-2 "fine-tuned multilingual transformer"):
distilbert-base-multilingual-cased fine-tuned end-to-end on exactly the same
TRAIN split as AHS-v3, model selection / threshold on VAL.

Hyper-parameters (standard, not tuned on test): max_len 128, batch 16,
AdamW lr 3e-5, weight decay 0.01, linear warm-up 10 %, 3 epochs, class-
weighted cross-entropy; the epoch with the best VAL F1 is kept. CPU only.
"""
from __future__ import annotations

import json
import time

import numpy as np
import torch
from torch.utils.data import DataLoader
from transformers import AutoTokenizer, AutoModelForSequenceClassification, get_linear_schedule_with_warmup

from eval.common import PROC, RESULTS, EVAL, read_jsonl
from eval.baselines import best_threshold
from eval.v3_detector import dump

MODEL = EVAL / "models" / "distilbert-base-multilingual-cased"
torch.manual_seed(0)
np.random.seed(0)
torch.set_num_threads(8)


def batches(tok, texts, labels=None, bs=16, shuffle=False):
    idx = np.arange(len(texts))
    if shuffle:
        np.random.shuffle(idx)
    for i in range(0, len(idx), bs):
        j = idx[i:i + bs]
        enc = tok([texts[k] for k in j], truncation=True, max_length=128, padding=True, return_tensors="pt")
        if labels is not None:
            enc["labels"] = torch.tensor([labels[k] for k in j])
        yield enc


@torch.no_grad()
def predict(model, tok, texts):
    model.eval()
    out = []
    for enc in batches(tok, texts, bs=64):
        out.append(torch.softmax(model(**enc).logits, -1)[:, 1].numpy())
    return np.concatenate(out)


def main():
    t0 = time.time()
    train = read_jsonl(PROC / "synthetic_fit.jsonl") + read_jsonl(PROC / "ext_train_fit.jsonl")
    val = read_jsonl(PROC / "synthetic_val.jsonl") + read_jsonl(PROC / "ext_train_val.jsonl")
    T, y = [r["text"] for r in train], [r["label"] for r in train]
    V, yv = [r["text"] for r in val], [r["label"] for r in val]
    tok = AutoTokenizer.from_pretrained(MODEL)
    model = AutoModelForSequenceClassification.from_pretrained(MODEL, num_labels=2)
    w = torch.tensor([len(y) / (2 * (len(y) - sum(y))), len(y) / (2 * sum(y))], dtype=torch.float)
    lossf = torch.nn.CrossEntropyLoss(weight=w)
    opt = torch.optim.AdamW(model.parameters(), lr=3e-5, weight_decay=0.01)
    epochs = 3
    steps = epochs * ((len(T) + 15) // 16)
    sch = get_linear_schedule_with_warmup(opt, int(0.1 * steps), steps)
    best = (-1, None, None)
    log = []
    for ep in range(epochs):
        model.train()
        for enc in batches(tok, T, y, shuffle=True):
            labels = enc.pop("labels")
            loss = lossf(model(**enc).logits, labels)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step(); sch.step(); opt.zero_grad()
        pv = predict(model, tok, V)
        tau = best_threshold(pv, yv)
        yh = pv >= tau
        tp = int((yh & (np.array(yv) == 1)).sum()); fp = int((yh & (np.array(yv) == 0)).sum())
        fn = int((~yh & (np.array(yv) == 1)).sum())
        f1 = 2 * tp / (2 * tp + fp + fn)
        log.append({"epoch": ep + 1, "val_f1": f1, "tau": tau, "elapsed_s": time.time() - t0})
        print(log[-1], flush=True)
        if f1 > best[0]:
            best = (f1, tau, {k: v.clone() for k, v in model.state_dict().items()})
    model.load_state_dict(best[2])
    tau = best[1]
    tests = {"SYN-TEST": "synthetic_test", "EXT-TEST": "ext_test", "EXT-TEST-SPAM": "ext_test_spam",
             "OBF": "obfuscation", "ATTACK": "dampening_attack", "MULTI": "multilingual"}
    timing = None
    for name, f in tests.items():
        p = PROC / f"{f}.jsonl"
        if not p.exists():
            continue
        rows = read_jsonl(p)
        t1 = time.perf_counter()
        sc = predict(model, tok, [r["text"] for r in rows])
        if name == "SYN-TEST":
            timing = (time.perf_counter() - t1) * 1000 / len(rows)
        dump(name, "B-mDistilBERT-ft", rows, sc, tau)
        print(name, "done", flush=True)
    (RESULTS / "transformer_baseline.json").write_text(json.dumps(
        {"model": "distilbert-base-multilingual-cased", "epochs_log": log, "best_val_f1": best[0], "tau": tau,
         "ms_per_message_cpu": timing, "train_minutes": (time.time() - t0) / 60}, indent=2))


if __name__ == "__main__":
    main()
