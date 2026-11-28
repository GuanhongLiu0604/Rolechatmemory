"""固定演示样例的离线四组消融；仅用临时库，不调用模型，不是问答准确率评估。"""
from pathlib import Path
from tempfile import TemporaryDirectory
from collections import Counter
import json
import memory_store
from ablation_config import make_config

INPUTS = ['你好', '你叫什么名字？', '我叫林舟', '我今年25岁', '我住在深圳',
          '我现在住在广州', '我喜欢咖啡', '我喜欢咖啡']
NOISE = set(INPUTS[:2])


def main():
    rows = []
    original_dir = memory_store.DATA_DIR
    try:
        with TemporaryDirectory(prefix='cdt501-ablation-') as directory:
            memory_store.DATA_DIR = Path(directory)
            for gate, provenance in [(False,False), (True,False), (False,True), (True,True)]:
                config = make_config(True, gate, provenance)
                book = config.book_key('同一演示角色')
                routes = Counter()
                for turn, text in enumerate(INPUTS, 1):
                    decisions = memory_store.process_message(book, text, turn,
                        gate_enabled=gate, provenance_enabled=provenance)
                    routes.update(d.route for d in decisions)
                raw = memory_store._read_memories(book)
                recalled = memory_store.get_active_memories(book, limit=8, gate_enabled=gate)
                active = [m for m in raw if m.get('status') == 'active']
                quoted = sum(m.get('quote') in INPUTS and m.get('source') == 'user_stated' for m in active)
                rows.append({'config':config.as_dict(), 'inputs':len(INPUTS),
                    'stored_records':len(raw), 'active_records':len(active),
                    'known_noise_stored':sum(m['text'] in NOISE for m in active),
                    'known_noise_recalled':sum(m['text'] in NOISE for m in recalled),
                    'original_quote_available':quoted, 'quote_denominator':len(active),
                    'stored_bytes':memory_store._path(book).stat().st_size,
                    'routes':dict(routes)})
    finally:
        memory_store.DATA_DIR = original_dir
    result = {'scope':'8条已知人工演示输入；同输入、同角色、同排序与8条召回预算、各组空库启动。',
        'limits':'不是未见测试集，不调用模型，不测问答准确率，不证明来源标签能提高正确率；字节数含时间/随机ID/历史结构，不是性能基准。',
        'source_scope':'关闭来源证据记录与展示，不关闭门控内部authority策略。',
        'model_calls':0, 'live_data_written':False, 'inputs':INPUTS, 'groups':rows}
    destination = Path(__file__).resolve().parent/'tests/ablation_demo_result.json'
    destination.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf-8')
    for row in rows:
        print(f"{row['config']['label']}: records={row['stored_records']}, noise={row['known_noise_stored']}, quotes={row['original_quote_available']}/{row['quote_denominator']}")
    print(destination)


if __name__ == '__main__':
    main()
