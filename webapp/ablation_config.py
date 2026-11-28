"""消融配置：正式模式全开；四组实验使用独立的存储键，不迁移正式记忆。"""
from dataclasses import dataclass


@dataclass(frozen=True)
class AblationConfig:
    experiment: bool = False
    gate_enabled: bool = True
    provenance_enabled: bool = True

    def __post_init__(self):
        if not all(type(value) is bool for value in (self.experiment, self.gate_enabled, self.provenance_enabled)):
            raise TypeError('实验选项必须为布尔值')
        if not self.experiment and not (self.gate_enabled and self.provenance_enabled):
            raise ValueError('正式模式必须保持两个模块启用')

    @property
    def code(self) -> str:
        return f'g{int(self.gate_enabled)}p{int(self.provenance_enabled)}'

    @property
    def label(self) -> str:
        if not self.experiment:
            return '正式模式（两模块开启）'
        return {'g0p0':'基线（全关）', 'g1p0':'仅门控', 'g0p1':'仅来源', 'g1p1':'完整系统'}[self.code]

    def book_key(self, character: str) -> str:
        return f'__ablation_{self.code}__{character}' if self.experiment else character

    def as_dict(self) -> dict:
        return {'experiment':self.experiment, 'group':self.code, 'label':self.label,
                'gate_enabled':self.gate_enabled, 'provenance_enabled':self.provenance_enabled,
                'source_ablation_scope':'来源证据记录与展示；门控内部authority规则不移除'}


def make_config(experiment: bool = False, gate_enabled: bool = True,
                provenance_enabled: bool = True) -> AblationConfig:
    if not experiment:
        return AblationConfig()
    return AblationConfig(True, gate_enabled, provenance_enabled)
