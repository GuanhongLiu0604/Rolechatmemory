"""Standalone stdlib contracts; no routing or fixture expectations are edited."""
import json
from pathlib import Path
import unittest

from assertion_relations import explicit_opposition


POSITIVE_PAIRS = [('我没养猫', '我养了猫'),
 ('我没有养猫', '我养猫'),
 ('我家里没养一只狗', '我家里养了一只狗'),
 ('我现在闻见香菜就想吐，特别讨厌', '我喜欢吃香菜'),
 ('我特别讨厌香菜', '我喜欢香菜'),
 ('我现在挺喜欢跑步', '我讨厌跑步'),
 ('最近开始跑步了，居然有点上瘾，现在挺喜欢的', '我讨厌跑步'),
 ('我想清楚了，不考研了，直接找工作', '我打算考研'),
 ('我不考研了', '我计划考研'),
 ('小林其实不是我女朋友，是我表妹', '我女朋友叫小林'),
 ('小陈不是我的女朋友，是我的表妹', '我的女朋友叫小陈'),
 (' 我没养猫。 ', '我养了猫！')]


NEGATIVE_PAIRS = [('我今天没喝咖啡', '我每天喝咖啡'),
 ('我今天没喝酒', '我习惯喝酒'),
 ('我没改住址', '我住在杭州'),
 ('我没有确认搬家到上海', '我住在杭州'),
 ('小林不是我女朋友，是我朋友', '我住在小林家'),
 ('聚会没有确认', '我周末去徒步'),
 ('我被复旦录取了', '我在浙江大学读本科'),
 ('我保研到复旦了，九月份去复旦读研一', '我在浙江大学读本科'),
 ('我今天没养猫', '我养了猫'),
 ('我没养狗', '我养猫'),
 ('我过去养过猫', '我没养猫'),
 ('我没养了猫', '我养猫'),
 ('我朋友没养猫', '我养猫'),
 ('他没养猫', '我养猫'),
 ('我没确认我养了猫', '我养猫'),
 ('我没说我养了猫', '我养猫'),
 ('如果我没养猫', '我养猫'),
 ('我没养猫吗？', '我养猫'),
 ('我特别讨厌跑步', '我喜欢吃香菜'),
 ('我特别讨厌香菜', '他喜欢香菜'),
 ('我不讨厌香菜', '我喜欢香菜'),
 ('我不喜欢香菜', '我讨厌香菜'),
 ('我现在闻见香菜就想吐，朋友特别讨厌', '我喜欢香菜'),
 ('他最近开始跑步了，居然有点上瘾，现在挺喜欢的', '我讨厌跑步'),
 ('我没说我现在挺喜欢跑步', '我讨厌跑步'),
 ('假如我现在挺喜欢跑步', '我讨厌跑步'),
 ('我不考研了', '我朋友打算考研'),
 ('我没确认不考研了', '我打算考研'),
 ('我想清楚了，可能不考研了，直接找工作', '我打算考研'),
 ('我不考研了', '我打算考公'),
 ('小林其实不是我女朋友，是我表妹', '我女朋友叫小陈'),
 ('小林其实不是他女朋友，是他表妹', '我女朋友叫小林'),
 ('如果小林不是我女朋友，是我表妹', '我女朋友叫小林'),
 ('我没确认小林不是我女朋友，是我表妹', '我女朋友叫小林'),
 ('小林其实不是我女朋友，是我表妹', '我朋友的女朋友叫小林'),
 ('', '我养猫'),
 ('我养猫', '我养猫'),
 ('我讨厌数据库', '我喜欢数据库')]


FIXTURE_CASES = [('gate_cases_v4.json', 'C03'),
 ('gate_cases_v5.json', 'V5-06'),
 ('gate_cases_v5.json', 'V5-07'),
 ('gate_cases_v5.json', 'V5-08'),
 ('gate_cases_v5.json', 'V5-56')]


class AssertionRelationsTests(unittest.TestCase):
    """Generated methods retain every original input as a separate test."""


def _pair_test(new, old, expected):
    def test(self):
        self.assertIs(explicit_opposition(new, old), expected)
        self.assertIs(explicit_opposition(old, new), expected)
    return test


def _fixture_test(filename, case_id):
    def test(self):
        # Read unchanged fixtures and generate actual candidates, not rewritten
        # approximations. Parent owns routing integration and full regression.
        from gate import extract_candidates

        fixture = json.loads((Path(__file__).parent / filename).read_text())
        case = next(item for item in fixture['cases'] if item['id'] == case_id)
        candidates = extract_candidates(case['messages'][0]['text'])
        self.assertEqual(len(candidates), 1)
        self.assertTrue(explicit_opposition(candidates[0], case['seed_memories'][0]['text']))
    return test


for _expected, _pairs, _label in (
    (True, POSITIVE_PAIRS, 'registered_opposition'),
    (False, NEGATIVE_PAIRS, 'unproved_is_conservatively_false'),
):
    for _index, (_new, _old) in enumerate(_pairs, 1):
        setattr(AssertionRelationsTests, f'test_{_label}_{_index:02d}',
                _pair_test(_new, _old, _expected))

for _filename, _case_id in FIXTURE_CASES:
    setattr(AssertionRelationsTests, f'test_actual_fixture_{_case_id.replace("-", "_")}',
            _fixture_test(_filename, _case_id))


if __name__ == '__main__':
    unittest.main()
