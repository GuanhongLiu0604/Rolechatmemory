"""有限、单向、只供送审召回的关联规则；不是通用语义理解。

仅完整匹配登记句式。命中不证明候选为真，绝不授权 active、merge
或 conflict。不做传递闭包，不访问网络，不把关键词共现当作主体解析。
"""
from __future__ import annotations

import re
from dataclasses import dataclass

RULE_VERSION = "4"


@dataclass(frozen=True)
class Support:
    rule_id: str
    relation: str
    source_span: str
    candidate_span: str
    unsupported: tuple[str, ...] = ()


_ACTOR = r"(?:我|用户)"
_TIME = r"(?:刚刚|刚|最近|上个月|上周|昨天|今年|已经|目前|现在)"
_MAYBE = r"(?:可能|也许|好像|大概)?"
# 地点/雇主限已登记词项。未知地点宁漏召回，不将“在劝朋友”当地点。
_LOCATION = r"(?:北京|上海|杭州|成都|广州|深圳|南京|武汉|西安)"
_EMPLOYER = r"(?:一家)?(?:游戏|互联网|软件|设计|广告)?公司"
_CONTEXT = rf"(?:在(?:{_LOCATION}|{_EMPLOYER}))?"
_JOB = rf"{_ACTOR}(?:{_TIME}){{0,2}}{_CONTEXT}(?:做|从事|担任)"
_INTEREST = r"(?:比较|很)?有兴趣"
_TECH_TARGET = r"(?:技术(?:类)?(?:的)?(?:工作)?|计算机|软件)"

# id / 用户证据完整句式 / 候选完整句式 / 关系 / 未经证实的增强。
# 两端都完整匹配：不能越过主体、否定或计划谓词去搜索一个子串。
_RULES = (
    (
        "career.change.paraphrase",
        rf"{_ACTOR}(?:{_TIME}){{0,3}}(?:换了(?:一份)?工作|换(?:一份)?工作了)",
        rf"{_ACTOR}{_MAYBE}(?:{_TIME}){{0,3}}(?:有|经历了?|发生了?)?(?:职业变动|更换工作)",
        "paraphrase", ("具体发生时间",),
    ),
    (
        "hobby.outdoor.category",
        rf"{_ACTOR}(?:喜欢|每周|每个月|经常)(?:都去|都|去)?(?:爬(?:一|两|几)?次?山|登山|徒步|露营)",
        rf"{_ACTOR}{_MAYBE}(?:喜欢|热爱|爱好)户外运动",
        "category_association", ("对整个户外运动类别的偏好",),
    ),
    (
        "career.tech.interest",
        rf"{_JOB}(?:前端开发|后端开发|软件开发|软件测试|系统运维)(?:工作)?",
        rf"{_ACTOR}{_MAYBE}对{_TECH_TARGET}{_INTEREST}",
        "weak_association", ("职业兴趣",),
    ),
    (
        "career.art.interest",
        rf"{_JOB}(?:美术|插画|原画)(?:工作)?",
        # 可以送审复合推断，但“具体工作要求”也显式列为未获证实。
        rf"{_ACTOR}(?:的工作需要长期画图，)?{_MAYBE}对(?:绘画|画图){_INTEREST}",
        "weak_association", ("绘画兴趣", "具体工作要求"),
    ),
    (
        "personality.social.weak",
        rf"{_ACTOR}(?:不太喜欢|不喜欢|不爱)(?:跟|和)陌生人(?:说话|交谈|聊天)",
        rf"{_ACTOR}{_MAYBE}(?:的)?(?:性格)?(?:偏|比较|有些)?内向(?:型)?",
        "weak_association", ("人格标签；行为不蕴含内向",),
    ),
    (
        "travel.desire.plan.weak",
        rf"{_ACTOR}(?:在攒钱，)?(?:想|想要|希望)去(?:日本|韩国|法国|英国|美国|欧洲)(?:玩|旅游|旅行)",
        rf"{_ACTOR}{_MAYBE}(?P<near>近期)?(?:有|打算)?(?P<abroad>出境)?(?:旅游|旅行)(?:的)?计划",
        "weak_association", ("已形成计划",),
    ),
)


def find_support(candidate: str, source: str) -> tuple[Support, ...]:
    """返回局部匹配证据；调用方另核验用户来源与active状态。

    不完整匹配意味着此规则不提供支持，不意味着内容已被证明为假。
    """
    evidence = []
    candidate = candidate.strip().rstrip("。！？!?；;")
    # 同时保留整段供已登记的有主语复句模板匹配，不自由继承主体。
    for clause in dict.fromkeys([source, *re.split(r"[，,。；;]", source)]):
        clause = clause.strip()
        for rule_id, source_pattern, candidate_pattern, relation, unsupported in _RULES:
            source_match = re.fullmatch(source_pattern, clause)
            candidate_match = re.fullmatch(candidate_pattern, candidate)
            if source_match and candidate_match:
                if rule_id == "travel.desire.plan.weak":
                    if candidate_match.group("near"):
                        unsupported += ("近期时间",)
                    if candidate_match.group("abroad"):
                        unsupported += ("出境；出发地未知",)
                if rule_id == "career.art.interest" and "的工作需要长期画图，" not in candidate:
                    unsupported = tuple(item for item in unsupported if item != "具体工作要求")
                evidence.append(Support(rule_id, relation, source_match.group(), candidate_match.group(), unsupported))
    return tuple(evidence)
