"""在 PerLTQA 的 32 条候选记忆上训练 cross-encoder 重排器。

===========================================================================
这个脚本到底在做什么？
===========================================================================

一句话：
    给“当前问题 + 一条候选记忆”打分，然后从 32 条候选里取分数最高的 8 条。

它不是生成模型，不负责聊天，也不负责决定“要不要写入记忆”。
它只做一件事：判断一条已经存在的记忆，和当前问题有多相关。

输入示例（一道题）：
    问题：张小红的性别是什么？
    候选 1：化学制药工程
    候选 2：28
    候选 3：阅读、旅行、烹饪
    候选 4：女          ← 正确答案
    ... 共 32 条

输出：
    32 个相关性分数，按分数排序，取前 8 条。

===========================================================================
数据文件长什么样？
===========================================================================

data/perltqa_rerank/all.jsonl 里每一行是一道题，结构如下：

    {
      "query_id": "张小红:0",
      "character": "张小红",
      "fold": 2,
      "question": "张小红的性别是什么？",
      "answer": "张小红的性别是女。",
      "positive_texts": ["女"],
      "positive_ids": ["c10"],
      "candidates": [
        {"cid": "c0", "text": "化学制药工程", "label": 0, "section": "profile"},
        ...
        {"cid": "c10", "text": "女", "label": 1, "section": "profile"},
        ... 共 32 条
      ]
    }

重点：
    - 一道题有 32 条候选；
    - 只有 1 条 label=1；
    - 其余 31 条 label=0；
    - positive_ids 告诉我们哪条是正确答案。

===========================================================================
5 折交叉验证是什么？
===========================================================================

数据已经按“角色”分成了 fold_0 ~ fold_4。

每一轮：
    - 用其中 1 折的角色做测试集；
    - 用另外 4 折的角色做训练集；
    - 训练一个模型，测试一次。

5 轮结束后：
    - 每个角色都刚好当过一次测试集；
    - 把 5 次的 Recall@8 / MRR 平均，得到更稳的结果。

注意：
    - 同一个角色不会同时出现在训练和测试；
    - 不是每个角色单独训练一个模型；
    - 一共训练 5 个模型，不是 32 个。

===========================================================================
运行方式
===========================================================================

正式跑 fold_0：
    cd /Users/leoliu/501/GensokyoAI
    .venv-ml/bin/python individual/train_perltqa_reranker.py --fold 0 --epochs 2

正式跑 5 折：
    cd /Users/leoliu/501/GensokyoAI
    for f in 0 1 2 3 4; do
      .venv-ml/bin/python individual/train_perltqa_reranker.py --fold $f --epochs 2
    done

只做连通性测试（结果不能当实验）：
    .venv-ml/bin/python individual/train_perltqa_reranker.py --fold 0 --limit 4 --epochs 1
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import time
from pathlib import Path

import torch
from torch.utils.data import DataLoader, TensorDataset
from transformers import AutoModelForSequenceClassification, AutoTokenizer

# ---------------------------------------------------------------------------
# 路径和常量
# ---------------------------------------------------------------------------
# ROOT 是 individual/ 目录，不是项目根目录。
# 这样无论你从哪个目录执行脚本，路径都能找到。
ROOT = Path(__file__).resolve().parent

# 已经建好的 32 候选数据
DATA = ROOT / "data/perltqa_rerank"

# 本地中文 RoBERTa，不联网加载
MODEL = ROOT / "models/hfl-chinese-roberta-wwm-ext"

# 指标、逐题预测、模型输出都放这里
OUT = ROOT / "results"

# 最终注入上下文的条数：Top-8
K = 8


def load_rows():
    """读取 all.jsonl，返回“题目列表”。

    每一行是一个 JSON 对象；这里用 json.loads 逐行解析。
    不能直接用 json.load，因为 all.jsonl 是 JSONL（一行一个对象），
    不是一个大 JSON 数组。
    """
    return [
        json.loads(line)
        for line in (DATA / "all.jsonl").read_text(encoding="utf-8").splitlines()
    ]


def encode(rows, tokenizer, max_length):
    """把“题目 × 32 条候选”展开成 BERT 能处理的 pair。

    这一步是理解整个训练的关键。

    假设有 1 道题、32 条候选，那么会生成 32 个训练 pair：

        [CLS] 问题 [SEP] 候选 1 [SEP]
        [CLS] 问题 [SEP] 候选 2 [SEP]
        ...
        [CLS] 问题 [SEP] 候选 32 [SEP]

    每个 pair 的标签：
        1 = 这条候选是正确答案
        0 = 不是

    所以：
        训练样本数 = 题目数 × 32
        例如 272 道训练题 → 8704 个 pair

    注意：
        不是“一道题一个样本”，而是“一道题 32 个样本”。
        模型学的是“问题 + 这条候选”是否匹配，而不是直接背题目。
    """
    questions = []
    candidates = []
    labels = []
    query_ids = []
    candidate_ids = []

    for row in rows:
        for cand in row["candidates"]:
            questions.append(row["question"])
            candidates.append(cand["text"])
            labels.append(float(cand["label"]))
            query_ids.append(row["query_id"])
            candidate_ids.append(cand["cid"])

    # tokenizer 会做这些事：
    #   1. 把中文切成 token；
    #   2. 在两句之间插入 [SEP]；
    #   3. 加 [CLS]；
    #   4. 生成 attention_mask（哪些位置是真 token，哪些是 padding）；
    #   5. 生成 token_type_ids（区分问题段和候选段）。
    #
    # truncation="only_second" 很重要：
    #   只截断“候选记忆”，不截断问题。
    #   有些候选（事件、对话）很长，如果两句一起截，
    #   问题可能被截掉，模型就不知道在问什么了。
    enc = tokenizer(
        questions,
        candidates,
        padding=True,
        truncation="only_second",
        max_length=max_length,
        return_tensors="pt",
    )

    return {
        "input_ids": enc["input_ids"],
        "attention_mask": enc["attention_mask"],
        "token_type_ids": enc.get("token_type_ids"),
        "labels": torch.tensor(labels, dtype=torch.float32),
        "query_ids": query_ids,
        "cids": candidate_ids,
    }


def evaluate(model, feats, rows, device, batch_size=32):
    """给测试集的所有候选打分，再算 Top-8 指标。

    这一步不训练，只做推理。

    指标含义（用大白话）：
      Recall@8：
          正确答案有没有进前 8。
          只有 1 条正确答案时，命中就是 1，没命中就是 0。
      Precision@8：
          前 8 条里有多少条是正确的。
          因为通常只有 1 条正确，所以这个值天然很低（约 1/8）。
      MRR：
          正确答案排第几。
          第 1 名 = 1，第 2 名 = 0.5，第 3 名 = 0.333 ...
          越靠前越高。
      nDCG@8：
          也是看排序位置，但对“排在很后面”的惩罚更平滑。
    """
    model.eval()  # 关闭 dropout，进入推理模式
    scores = []

    # 有些 tokenizer 不返回 token_type_ids；
    # 这时补全 0，保证 TensorDataset 的字段长度一致。
    token_types = (
        feats["token_type_ids"]
        if feats["token_type_ids"] is not None
        else torch.zeros_like(feats["input_ids"])
    )

    dataset = TensorDataset(feats["input_ids"], feats["attention_mask"], token_types)
    loader = DataLoader(dataset, batch_size=batch_size, shuffle=False)

    # no_grad：推理不需要梯度，省内存、速度快
    with torch.no_grad():
        for ids, mask, types in loader:
            ids = ids.to(device)
            mask = mask.to(device)
            types = types.to(device)

            # 模型输出 logit。
            # 排序只需要相对大小，不需要 sigmoid；
            # sigmoid 不会改变排序，只会把分数压到 0~1。
            logits = model(
                input_ids=ids,
                attention_mask=mask,
                token_type_ids=types,
            ).logits.squeeze(-1)
            scores.extend(logits.detach().cpu().tolist())

    # 把分数按 query_id 分组：
    # 同一道题的 32 条候选放在一个列表里，才能排序。
    score_by_query = {}
    for query_id, cid, score in zip(feats["query_ids"], feats["cids"], scores):
        score_by_query.setdefault(query_id, []).append((cid, score))

    rows_by_query = {row["query_id"]: row for row in rows}
    metrics = []
    per_query = []

    for query_id, items in score_by_query.items():
        positive_ids = set(rows_by_query[query_id]["positive_ids"])

        # 分数从高到低排序，取前 8
        ranked = [cid for cid, _ in sorted(items, key=lambda x: -x[1])]
        top = ranked[:K]
        hits = [cid for cid in top if cid in positive_ids]

        # MRR：第一个正确结果出现在第几名
        reciprocal_rank = 0.0
        for rank, cid in enumerate(top, 1):
            if cid in positive_ids:
                reciprocal_rank = 1.0 / rank
                break

        # nDCG@8
        dcg = sum(
            1.0 / math.log2(rank + 1)
            for rank, cid in enumerate(top, 1)
            if cid in positive_ids
        )
        ideal = sum(
            1.0 / math.log2(rank + 1)
            for rank in range(1, min(len(positive_ids), K) + 1)
        )

        m = {
            "recall@8": len(hits) / len(positive_ids),
            "precision@8": len(hits) / K,
            "mrr": reciprocal_rank,
            "ndcg@8": dcg / ideal if ideal else 0.0,
        }
        metrics.append(m)
        per_query.append({"query_id": query_id, **m})

    # 所有题目的平均分
    summary = {
        key: sum(m[key] for m in metrics) / len(metrics)
        for key in metrics[0]
    }
    return summary, per_query


def main():
    parser = argparse.ArgumentParser()

    # 当前哪一折做测试集：0~4
    parser.add_argument("--fold", type=int, default=0)

    # 训练几轮。
    # 正式实验固定 2 轮；不要看测试集分数去挑“最好的一轮”，那是泄漏。
    parser.add_argument("--epochs", type=int, default=2)

    # 每个 batch 多少条 pair（不是多少道题）
    parser.add_argument("--batch-size", type=int, default=16)

    # 学习率：BERT 微调常用 1e-5 ~ 3e-5
    parser.add_argument("--lr", type=float, default=2e-5)

    # 问题 + 候选拼起来后的最大 token 数
    parser.add_argument("--max-length", type=int, default=192)

    # 只用于调试：只取前 N 道训练题。正式实验不要用。
    parser.add_argument("--limit", type=int, default=0)

    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    # 固定随机种子，尽量让每次训练可复现
    random.seed(args.seed)
    torch.manual_seed(args.seed)

    # M5 用 MPS 加速；没有 MPS 就回退 CPU
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    print("device", device, "fold", args.fold, flush=True)

    rows = load_rows()

    # 按折切分：
    # 当前 fold 做测试，其余 fold 做训练。
    # 因为是按角色预分的，所以测试角色不会出现在训练里。
    train_rows = [r for r in rows if r["fold"] != args.fold]
    test_rows = [r for r in rows if r["fold"] == args.fold]

    if args.limit:
        # 调试用；会破坏正式实验的完整性
        train_rows = train_rows[: args.limit]

    print(
        "train queries", len(train_rows),
        "test queries", len(test_rows),
        flush=True,
    )

    # 从本地模型目录加载，不联网
    tokenizer = AutoTokenizer.from_pretrained(str(MODEL), local_files_only=True)

    # 加载“底座 + 一个新的分类头”。
    # 底座是预训练好的中文 RoBERTa；
    # 分类头是随机初始化的，会在训练中学会给相关性打分。
    model = AutoModelForSequenceClassification.from_pretrained(
        str(MODEL),
        num_labels=1,          # 只输出一个相关性分数
        local_files_only=True,
    )
    model.to(device)

    # 把训练/测试数据展开成 pair
    train_features = encode(train_rows, tokenizer, args.max_length)
    test_features = encode(test_rows, tokenizer, args.max_length)
    print(
        "train pairs", len(train_features["labels"]),
        "test pairs", len(test_features["labels"]),
        flush=True,
    )

    # 构造训练 DataLoader
    token_types = (
        train_features["token_type_ids"]
        if train_features["token_type_ids"] is not None
        else torch.zeros_like(train_features["input_ids"])
    )
    train_dataset = TensorDataset(
        train_features["input_ids"],
        train_features["attention_mask"],
        token_types,
        train_features["labels"],
    )
    train_loader = DataLoader(
        train_dataset,
        batch_size=args.batch_size,
        shuffle=True,          # 训练时打乱 pair
    )

    # AdamW 是 BERT 微调常用优化器
    optimizer = torch.optim.AdamW(model.parameters(), lr=args.lr)

    # 每道题 32 条候选里只有 1 条正样本，正负约 1:31。
    # 如果直接算 BCE，模型很容易学会“全部预测 0”。
    # pos_weight=5 是温和地提高正样本权重，避免这种塌缩。
    positive_weight = torch.tensor(5.0, device=device)
    loss_fn = torch.nn.BCEWithLogitsLoss(pos_weight=positive_weight)

    for epoch in range(1, args.epochs + 1):
        model.train()          # 打开 dropout，进入训练模式
        total_loss = 0.0
        batches = 0
        start = time.time()

        for ids, mask, types, labels in train_loader:
            ids = ids.to(device)
            mask = mask.to(device)
            types = types.to(device)
            labels = labels.to(device)

            # 清空上一步的梯度
            optimizer.zero_grad()

            # 前向：每条 pair 输出一个分数
            logits = model(
                input_ids=ids,
                attention_mask=mask,
                token_type_ids=types,
            ).logits.squeeze(-1)

            # 二分类损失：分数 vs 0/1 标签
            loss = loss_fn(logits, labels)

            # 反向传播 + 更新参数
            loss.backward()
            optimizer.step()

            total_loss += float(loss.item())
            batches += 1

        print(
            f"epoch {epoch} loss {total_loss / batches:.4f} "
            f"time {time.time() - start:.1f}s",
            flush=True,
        )

        # 每个 epoch 都打印测试指标，只用于观察训练是否正常。
        # 正式结果固定取最后一个 epoch，不能按测试集挑最好的 epoch。
        metrics, per_query = evaluate(model, test_features, test_rows, device)
        print(
            "test",
            {key: round(value, 4) for key, value in metrics.items()},
            flush=True,
        )

    # 保存逐题指标，方便检查哪些题失败
    OUT.mkdir(exist_ok=True)
    with (OUT / f"perltqa_fold{args.fold}_predictions.csv").open(
        "w", newline="", encoding="utf-8-sig"
    ) as f:
        writer = csv.DictWriter(f, fieldnames=list(per_query[0]))
        writer.writeheader()
        writer.writerows(per_query)

    # 保存本次实验的摘要
    with (OUT / f"perltqa_fold{args.fold}_metrics.json").open(
        "w", encoding="utf-8"
    ) as f:
        json.dump(
            {
                "fold": args.fold,
                "train_queries": len(train_rows),
                "test_queries": len(test_rows),
                "epochs": args.epochs,
                "metrics": metrics,
                "seed": args.seed,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )

    # 保存模型和 tokenizer，之后可以直接加载做演示
    save_dir = ROOT / f"models/perltqa_reranker_fold{args.fold}"
    save_dir.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(save_dir)
    tokenizer.save_pretrained(save_dir)
    print("saved", save_dir, flush=True)


if __name__ == "__main__":
    main()
