"""Conservative, execution-free opposition for a small registered assertion grammar.

This is not an NLI classifier. A False result means "not proved here", not
"compatible". No similarity, shared-keyword, global-negation, address or
education fallback is used. Callers own authority, chronology and routing.
"""
from __future__ import annotations

import re


__all__ = ["explicit_opposition"]


def _text(value: str) -> str:
    # Keep clause boundaries: deleting punctuation could change scope.
    return re.sub(r"\s+", "", value).strip("。.!！").replace(",", "，")


def _pet(text: str) -> tuple[str, bool] | None:
    match = re.fullmatch(
        r"我(?:家里)?(?P<neg>没有|没|不)?养(?:了)?(?:一只)?(?P<object>猫|狗)", text
    )
    if not match:
        return None
    # '没养了' is not a registered tense form.
    if match['neg'] and '养了' in text:
        return None
    return match['object'], not bool(match['neg'])


def _preference(text: str) -> tuple[str, bool] | None:
    # Exact objects, not fuzzy overlaps; the optional action belongs to the
    # object grammar (吃香菜 == 香菜), not an arbitrary substring deletion.
    match = re.fullmatch(
        r"我(?:现在|最近)?(?:特别|挺|很|有点)?"
        r"(?P<attitude>不喜欢|讨厌|喜欢)(?:吃)?(?P<object>香菜|跑步)(?:了|的)?", text
    )
    if match:
        # Eating running is not a proposition in this grammar.
        if '吃跑步' in text:
            return None
        return match['object'], match['attitude'] == '喜欢'
    # Registered object-before-attitude frames; require the whole frame.
    if re.fullmatch(r"我(?:现在)?闻见香菜就想吐，(?:我)?特别讨厌(?:香菜)?", text):
        return '香菜', False
    # A deliberately finite conversational first-person ellipsis. It does
    # NOT license subject inheritance for arbitrary subjectless sentences.
    if re.fullmatch(
        r"(?:我)?最近开始跑步了，居然有点上瘾，(?:我)?现在挺喜欢(?:跑步|的)", text
    ):
        return '跑步', True
    return None


def _exam_plan(text: str) -> bool | None:
    if re.fullmatch(r"我(?:打算|计划|准备)考研", text):
        return True
    if re.fullmatch(r"我(?:想清楚了，)?不考研了(?:，直接找工作)?", text):
        return False
    return None


def _girlfriend(text: str) -> tuple[str, bool] | None:
    # Relation ownership is explicitly '我'; the other entity must be the
    # exact same name. No general inference from a friend's identity to home.
    name = r"[^我你他她它，。；：！？?\"'“”‘’]{2,4}?"
    match = re.fullmatch(rf"我(?:的)?女朋友叫(?P<name>{name})", text)
    if match:
        return match['name'], True
    match = re.fullmatch(
        rf"(?P<name>{name})(?:其实)?不是我(?:的)?女朋友，是我(?:的)?表妹", text
    )
    if match:
        return match['name'], False
    return None


def explicit_opposition(new: str, old: str) -> bool:
    """Prove finite explicit opposition; pure, conservative and symmetric.

    Registered domains: current cat/dog ownership (了 normalized only there),
    cilantro/running preference, explicit postgraduate-exam plan withdrawal,
    and a same-name girlfriend-to-cousin correction. Full-string grammars
    reject questions, quoted reports, hypothetical and meta-confirmation
    language and unrelated extra clauses rather than guessing their scope.
    """
    a, b = _text(new), _text(old)
    for parse in (_pet, _preference, _girlfriend):
        left, right = parse(a), parse(b)
        if left is not None and right is not None:
            return left[0] == right[0] and left[1] != right[1]
    left, right = _exam_plan(a), _exam_plan(b)
    return left is not None and right is not None and left != right
