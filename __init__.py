
"""聚合并导出本目录下各模块提供的节点映射。

使用安全导入并合并字典，避免单个模块导入失败或覆盖先前的映射。
"""

# 从各模块导入映射（安全方式：使用别名并在缺失时回退为空字典）
from typing import Dict

try:
	from .loop_video_generator import NODE_CLASS_MAPPINGS as _m1, NODE_DISPLAY_NAME_MAPPINGS as _d1
except Exception:
	_m1, _d1 = {}, {}

try:
	from .dynamic_prompt import NODE_CLASS_MAPPINGS as _m2, NODE_DISPLAY_NAME_MAPPINGS as _d2
except Exception:
	_m2, _d2 = {}, {}

try:
	from .video_concat_interpolation import NODE_CLASS_MAPPINGS as _m3, NODE_DISPLAY_NAME_MAPPINGS as _d3
except Exception:
	_m3, _d3 = {}, {}

# 合并所有映射，后导入的键会覆盖先前的同名键（这是预期行为）
NODE_CLASS_MAPPINGS: Dict[str, object] = {}
NODE_DISPLAY_NAME_MAPPINGS: Dict[str, str] = {}

for mapping in (_m1, _m2, _m3):
	NODE_CLASS_MAPPINGS.update(mapping or {})

for mapping in (_d1, _d2, _d3):
	NODE_DISPLAY_NAME_MAPPINGS.update(mapping or {})

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS"]

