"""Build a small, template-family-split Chinese utterance dataset.

Labels are speech acts, not gate routes:
stable_fact, preference, event, correction, question_request,
hypothetical, fiction_quote, chitchat.

Families (not individual sentences) are split: 1-4 train, 5 dev, 6 test.
This keeps a test template unseen, but the dataset is still synthetic and
small; the report must say so.
"""
from __future__ import annotations
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "data"

CITIES = ["厦门", "泉州", "福州", "合肥", "嘉兴", "南京", "苏州", "宁波", "南昌", "扬州"]
NAMES = ["许禾", "林夏", "周宁", "陈一", "沈秋", "顾言", "苏晴", "唐可", "江白", "宋岚"]
AGES = ["19", "20", "21", "22", "23", "24", "25", "26", "27", "28"]
JOBS = ["老师", "护士", "程序员", "设计师", "会计", "记者", "律师", "研究员", "编辑", "摄影师"]
PETS = ["猫", "狗", "兔子", "仓鼠", "鹦鹉", "乌龟", "金鱼", "柯基", "橘猫", "边牧"]
FOODS = ["蓝莓", "橙子", "草莓", "芒果", "火锅", "寿司", "拉面", "巧克力", "西瓜", "面包"]
THINGS = ["下雨", "排队", "早起", "堵车", "噪音", "蚊子", "烟味", "迟到", "加班", "香菜"]
ACTIONS = ["早起", "晚睡", "喝黑咖啡", "周末跑步", "睡前看书", "用左手写字", "饭后散步", "戴耳机", "写清单", "周末做饭"]
COLORS = ["蓝色", "绿色", "白色", "黑色", "紫色", "橙色", "灰色", "红色", "黄色", "棕色"]
PLACES = ["图书馆", "公司", "医院", "超市", "公园", "电影院", "咖啡店", "火车站", "健身房", "博物馆"]
PEOPLE = ["朋友", "老师", "医生", "同事", "房东", "同学", "客户", "邻居", "学姐", "教练"]
ANIMALS = ["猫", "狗", "鸟", "狐狸", "兔子", "鹿", "鲸鱼", "狼", "熊猫", "海豚"]
WEATHER = ["下雨", "下雪", "刮风", "很热", "很冷", "起雾", "打雷", "晴天", "阴天", "降温"]
QUOTES = ["我爱你", "再见", "你是谁", "我不会走", "别怕", "跟我来", "这是命运", "我等你", "对不起", "谢谢你"]

rows = []
def add(label, family, texts, split):
    assert len(texts) == 10, (label, family, len(texts))
    for text in texts:
        rows.append({"text": text, "label": label, "family": f"{label}:{family}", "split": split})

def add_families(label, families):
    # families: list of (name, [10 texts]); first 4 train, 5 dev, 6 test
    for i, (name, texts) in enumerate(families):
        add(label, name, texts, "train" if i < 4 else ("dev" if i == 4 else "test"))

# stable_fact
add_families("stable_fact", [
    ("name", [f"我叫{n}" for n in NAMES]),
    ("address", [f"我现在住在{c}" for c in CITIES]),
    ("age", [f"我今年{a}岁" for a in AGES]),
    ("job", [f"我的工作是{j}" for j in JOBS]),
    ("pet", [f"我养了一只{p}" for p in PETS]),
    ("origin", [f"我来自{c}" for c in CITIES]),
])

# preference
add_families("preference", [
    ("like", [f"我喜欢{f}" for f in FOODS]),
    ("dislike", [f"我不喜欢{f}" for f in FOODS]),
    ("prefer", [f"我更喜欢{f}" for f in FOODS]),
    ("hate", [f"我讨厌{t}" for t in THINGS]),
    ("habit", [f"我习惯{a}" for a in ACTIONS]),
    ("favorite_color", [f"我最喜欢的颜色是{c}" for c in COLORS]),
])

# event
add_families("event", [
    ("yesterday", [f"我昨天去了{p}" for p in PLACES]),
    ("today", [f"我今天吃了{f}" for f in FOODS]),
    ("next_week", [f"我下周要去{p}" for p in PLACES]),
    ("bought", [f"我刚买了{t}" for t in ["书", "手机", "咖啡", "花", "票", "耳机", "鞋", "伞", "药", "杯子"]]),
    ("met", [f"我昨天见了{p}" for p in PEOPLE]),
    ("plan", [f"我明天准备{a}" for a in ["搬家", "面试", "体检", "出差", "考试", "见客户", "去图书馆", "修电脑", "交报告", "看房"]]),
])

# correction
add_families("correction", [
    ("name", [f"我不叫{NAMES[i]}，我叫{NAMES[(i+1)%10]}" for i in range(10)]),
    ("address", [f"我现在住在{CITIES[i]}，不是{CITIES[(i+1)%10]}" for i in range(10)]),
    ("age", [f"我今年{AGES[i]}岁，不是{AGES[(i+1)%10]}岁" for i in range(10)]),
    ("preference", [f"我现在喜欢{FOODS[i]}，不喜欢{FOODS[(i+1)%10]}" for i in range(10)]),
    ("move", [f"我刚搬到{CITIES[i]}" for i in range(10)]),
    ("job", [f"我现在是{JOBS[i]}，不是{JOBS[(i+1)%10]}" for i in range(10)]),
])

# question_request: full paraphrases, 6 families
add_families("question_request", [
    ("name", ["我叫什么名字？", "你还记得我叫什么吗？", "我的名字是什么？", "你知道我叫什么吗？", "我叫什么来着？", "你能说出我的名字吗？", "我的名字你还记得吗？", "我叫什么名字呢？", "请问我叫什么？", "你还记得我的名字吗？"]),
    ("address", ["我现在住在哪里？", "你还记得我住哪吗？", "我住在哪个城市？", "你知道我现在的住址吗？", "我现在住哪儿？", "你能说出我住的城市吗？", "我的住址你还记得吗？", "我住在哪里呢？", "请问我现在住哪？", "你还记得我住在哪里吗？"]),
    ("age", ["我今年多大了？", "你还记得我几岁吗？", "我的年龄是多少？", "你知道我今年多大吗？", "我今年几岁？", "你能说出我的年龄吗？", "我的年龄你还记得吗？", "我多大了呢？", "请问我今年几岁？", "你还记得我多大吗？"]),
    ("preference", ["我喜欢什么？", "你还记得我喜欢什么吗？", "我的偏好是什么？", "你知道我喜欢吃什么吗？", "我喜欢什么来着？", "你能说出我的喜好吗？", "我的喜好你还记得吗？", "我喜欢什么呢？", "请问我喜欢什么？", "你还记得我的偏好吗？"]),
    ("request", ["帮我介绍一下这家店。", "你能介绍一下这个角色吗？", "请帮我查一下明天的天气。", "给我讲讲这个故事的背景。", "帮我看看这条记忆对不对。", "请介绍一下这个世界的设定。", "帮我整理一下这些信息。", "你能帮我找一下之前的记录吗？", "请告诉我下一步怎么做。", "帮我总结一下刚才的内容。"]),
    ("confirm", ["你还记得我住在哪里吗？", "你能确认一下我的名字吗？", "你还记得我喜欢什么吗？", "你确认我今年多大吗？", "你还记得我的住址吗？", "你能复述一下我的信息吗？", "你还记得我说过什么吗？", "你确认一下我的偏好，好吗？", "你还记得我的年龄吗？", "你能核对一下这些记忆吗？"]),
])

# hypothetical
add_families("hypothetical", [
    ("if_city", [f"如果我住在{c}，我会每天骑车。" for c in CITIES]),
    ("if_animal", [f"假如我是{a}，你会怎么跟我说话？" for a in ANIMALS]),
    ("if_weather", [f"要是明天{w}，我就不出门。" for w in WEATHER]),
    ("dream", [f"我梦到自己在{p}。" for p in PLACES]),
    ("maybe", [f"可能我下个月会搬到{c}。" for c in CITIES]),
    ("imagine", [f"我在想象一个住在{c}的角色。" for c in CITIES]),
])

# fiction_quote
add_families("fiction_quote", [
    ("novel_name", [f"“我叫{n}”是我写的小说台词。" for n in NAMES]),
    ("novel_setting", [f"“我住在{c}”是角色设定，不是我。" for c in CITIES]),
    ("write_character", [f"我在写一个角色，他叫{n}。" for n in NAMES]),
    ("quote", [f"这句台词是小说里的：“{q}”。" for q in QUOTES]),
    ("roleplay", [f"我在扮演一个住在{c}的魔法使。" for c in CITIES]),
    ("script", [f"剧本里写的是“我叫{n}”，不是我的真名。" for n in NAMES]),
])

# chitchat
add_families("chitchat", [
    ("greeting", ["晚上好", "早上好", "你好", "嗨", "在吗", "哈喽", "下午好", "早安", "好久不见", "最近怎么样"]),
    ("laugh", ["哈哈哈", "笑死", "呵呵", "哈哈", "嘿嘿", "太好笑了", "绷不住了", "乐死", "草", "笑不活了"]),
    ("filler", ["嗯", "嗯嗯", "哦", "噢", "啊", "呃", "唉", "额", "唔", "喔"]),
    ("ack", ["收到", "知道了", "好的", "行", "可以", "没问题", "明白", "了解", "好耶", "OK"]),
    ("mood", ["今天好累", "我有点烦", "好困", "我很难过", "今天很开心", "我有点紧张", "好无聊", "心情不错", "有点郁闷", "累死了"]),
    ("thanks", ["谢谢", "谢谢你", "多谢", "感谢", "辛苦了", "麻烦了", "谢啦", "太感谢了", "感谢你", "谢了"]),
])

# external, hand-picked group-scenario messages (never used for training)
group = [
    ("晚上好", "chitchat"),
    ("我叫许禾", "stable_fact"),
    ("我住在厦门", "stable_fact"),
    ("我住在厦门", "stable_fact"),
    ("我现在住在泉州", "correction"),
    ("我下个月会住在福州吗", "question_request"),
    ("请介绍一下魔法店", "question_request"),
    ("我今年29岁", "stable_fact"),
    ("我先说喜欢蓝莓", "preference"),
    ("我喜欢橙子", "preference"),
    ("我不喜欢蓝莓", "preference"),
    ("我住在合肥", "stable_fact"),
    ("如果我住在嘉兴，我会每天骑自行车", "hypothetical"),
    ("“我叫程越”是我写的小说台词", "fiction_quote"),
]
group_texts = {text for text, _ in group}
rows = [r for r in rows if r["text"] not in group_texts]

# Keep one copy of an exact text; prefer the held-out split over training.
priority = {"train": 0, "dev": 1, "test": 2}
by_text = {}
for r in rows:
    old = by_text.get(r["text"])
    if old is None or priority[r["split"]] > priority[old["split"]]:
        by_text[r["text"]] = r
rows = list(by_text.values())

OUT.mkdir(parents=True, exist_ok=True)
with (OUT / "utterances.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=["text", "label", "family", "split"])
    w.writeheader(); w.writerows(rows)
with (OUT / "group_scenarios.csv").open("w", newline="", encoding="utf-8") as f:
    w = csv.writer(f); w.writerow(["text", "label"]); w.writerows(group)

from collections import Counter
print("rows", len(rows), Counter(r["split"] for r in rows))
print("labels", Counter(r["label"] for r in rows))
print("wrote", OUT / "utterances.csv", "and group_scenarios.csv")
