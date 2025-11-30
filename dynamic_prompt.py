"""动态提示词节点

解析多行提示词输入（JSON 数组、'%%' 分隔或换行分隔），
从解析后的列表中随机选择一个元素作为结果返回。
"""

import json
import re
import random
import logging

# setup module logger
logger = logging.getLogger(__name__)

class DynamicPrompt:
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("selected_prompt",)
    FUNCTION = "get_prompt"
    CATEGORY = "InfiniteVideoGenerator"
    DISPLAY_NAME = "DynamicPrompt"
    OUTPUT_NODE = True
    
    # 正则表达式模式常量
    NUMBER_INDEX_PATTERN = r"^[\(\[\s]*\d+[\)\]\s]*"
    TRAILING_NUMBER_PATTERN = r"[\(\[\s]*\d+[\)\]\s]*$"
    
    # 实现IS_CHANGED方法，让节点每次执行都重新生成结果
    @classmethod
    def IS_CHANGED(cls, **kwargs):
        # 返回随机值，确保每次执行都重新生成结果
        return random.randint(0, 999999)
    
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "common_prompt": ("STRING", {"multiline": False, "default": "", "description": "与选中提示拼接的公共提示词"}),
                "prompts": ("STRING", {"multiline": True, "default": ""}),
            }
        }
    
    def _parse_json(self, raw: str) -> list:
        """解析JSON格式的提示列表"""
        try:
            parsed = json.loads(raw)
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except json.JSONDecodeError:
            pass
        return []
    
    def _clean_prompt(self, prompt: str) -> str:
        """清理提示字符串，去除注释和数字索引"""
        prompt = prompt.strip()
        if not prompt or prompt.startswith('# '):
            return ""
        
        # 去除前后的数字索引
        prompt = re.sub(self.NUMBER_INDEX_PATTERN, "", prompt).strip()
        prompt = re.sub(self.TRAILING_NUMBER_PATTERN, "", prompt).strip()
        return prompt
    
    def _parse_separated(self, raw: str, separator: str) -> list:
        """解析使用指定分隔符分隔的提示列表"""
        items = []
        for part in raw.split(separator):
            cleaned = self._clean_prompt(part)
            if cleaned:
                items.append(cleaned)
        return items
    
    def get_prompt(self, prompts: str, common_prompt: str = "") -> tuple:
        """从提示列表中随机获取一个提示字符串并返回"""
        raw = (prompts or "").strip()
        items = []
        
        # 1) 尝试 JSON 数组解析
        if raw:
            items = self._parse_json(raw)
        
        # 2) 如果不是 JSON 或解析后为空，则使用 %% 或换行分隔
        if not items:
            if '%%' in raw:
                items = self._parse_separated(raw, '%%')
            else:
                items = self._parse_separated(raw, '\n')
        
        # 如果解析后仍为空，直接使用原始prompts
        if not items:
            items = [raw]
        
        # 随机选择一个提示
        selected = random.choice(items)
        logger.info(f"当前随机选择的Prompt：{selected}")
        
        # 拼接 common_prompt（如果提供）和选中提示，确保间隔与去重空白
        cp = (common_prompt or "").strip()
        if cp and selected:
            final = f"{cp}\n{selected}"
        elif cp:
            final = cp
        else:
            final = selected
        
        return (final,)


# Export mappings so __init__.py can aggregate this node
NODE_CLASS_MAPPINGS = {
    "DynamicPrompt": DynamicPrompt,
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "DynamicPrompt": "动态提示选择",
}
##