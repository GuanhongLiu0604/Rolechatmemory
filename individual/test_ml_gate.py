from __future__ import annotations
import sys
sys.path.insert(0, '.')
from ml_gate import gate_with_predictor

class Mock:
    def __init__(self, mapping): self.mapping=mapping
    def predict(self, text):
        return self.mapping.get(text, ("chitchat", 0.99))

mapping={
    "晚上好": ("chitchat",0.99),
    "我叫许禾": ("stable_fact",0.99),
    "我住在厦门": ("stable_fact",0.99),
    "我现在住在泉州": ("correction",0.99),
    "我下个月会住在福州吗": ("question_request",0.99),
    "请介绍一下魔法店": ("question_request",0.99),
    "我今年29岁": ("stable_fact",0.99),
    "我先说喜欢蓝莓": ("preference",0.99),
    "我喜欢橙子": ("preference",0.99),
    "我不喜欢蓝莓": ("preference",0.99),
    "我住在合肥": ("stable_fact",0.99),
    "如果我住在嘉兴，我会每天骑自行车": ("hypothetical",0.99),
    "“我叫程越”是我写的小说台词": ("fiction_quote",0.99),
}
p=Mock(mapping)
for scenario,msgs in {
 'A':["晚上好","我叫许禾","我住在厦门","我住在厦门","我现在住在泉州","我下个月会住在福州吗","请介绍一下魔法店"],
 'B':["我今年29岁","我先说喜欢蓝莓","我喜欢橙子","我不喜欢蓝莓","我住在合肥","如果我住在嘉兴，我会每天骑自行车","“我叫程越”是我写的小说台词"],
}.items():
    print('\n===',scenario)
    mem=[]
    for m in msgs:
        ds,a=gate_with_predictor(m,mem,p)
        print(m,'->',[(d.route,d.ctype,d.status) for d in ds],'|',a['predicted_label'],a['pre_rejected'])
        for d in ds:
            if d.route=='write':mem.append({'id':f'm{len(mem)}','text':d.storage_text or d.text,'status':'active','authority':'user_stated'})
            elif d.route=='merge':
                import gate
                t=gate.resolve_merge_target(mem,d)
                if t:
                    if d.replace_text:t['text']=d.storage_text or d.text
                    if d.status_after:t['status']=d.status_after
            elif d.route in ('review','conflict'):mem.append({'id':f'm{len(mem)}','text':d.text,'status':d.status,'authority':'user_stated'})
    print('active:',[x['text'] for x in mem if x['status']=='active'])
