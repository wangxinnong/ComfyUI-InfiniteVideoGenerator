"""动态提示词节点

解析多行提示词输入，%%之前的内容作为公共提示词，%%之后的内容作为可选提示词列表
公共提示词+从解析后的列表中随机选择一个元素作为结果返回。
"""

import json
import re
import random
import logging
import os
from pathlib import Path
import folder_paths

from typing import Optional, List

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
    def INPUT_TYPES(s):
        # 获取所有txt文件列表（包括子目录）
        input_dir = folder_paths.get_input_directory()
        txt_files = []
        try:
            # 确保input目录存在
            os.makedirs(input_dir, exist_ok=True)
            
            # 使用Path对象处理路径，支持子目录
            input_path = Path(input_dir)
            for file_path in input_path.rglob("*.txt"):
                # 获取相对路径并标准化格式
                relative_path = file_path.relative_to(input_path)
                normalized_path = str(relative_path).replace("\\", "/")
                txt_files.append(normalized_path)
            
            # 对文件列表进行排序，方便查找
            txt_files.sort()
            # logger.info(f"✓ 找到 {len(txt_files)} 个txt文件")
        except Exception as e:
            logger.error(f"✗ 获取txt文件列表失败: {str(e)}")
        
        # 添加空选项
        txt_files_with_none = [""] + txt_files
        
        return {
            "required": {
                # 下拉选择已有TXT文件（缩进正确）
                "txt_file": (
                    txt_files_with_none,
                    {
                        "default": "",
                        "description": "从input目录选择txt文件作为提示词源",
                        "refresh_button": True  # 显示刷新按钮
                    }
                ), 
                # 提示词输入框（保留你的原有配置）
                "prompts": ("STRING", {
                    "multiline": True,
                    "default": "common prompt\n%%\noptional prompt 1\noptional prompt 2\noptional prompt 3",
                    "description": "提示词，%%之前的内容作为公共提示词，%%之后的内容作为可选提示词列表"
                })
            },
            "optional": {
                "seed": ("INT", {
                    "default": 0,
                    "min": 0,
                    "max": 0xffffffffffffffff
                }),
            },
        }
     
    
    def _clean_prompt(self, prompt: str) -> str:
        """清理提示字符串，去除注释和数字索引"""
        prompt = prompt.strip()
        if not prompt or prompt.startswith('# '):
            return ""
        
        # 只去除作为索引的数字（被括号或空格包围的数字），保留提示词本身的数字
        # 例如：(1) 提示词 -> 提示词，提示词 [2] -> 提示词，但 提示词1 -> 提示词1
        prompt = re.sub(r'^([\(\[\s]*\d+[\)\]\s]+)', "", prompt).strip()
        prompt = re.sub(r'([\s]+[\(\[\s]*\d+[\)\]\s]*)$', "", prompt).strip()
        return prompt
    
    def _parse_separated(self, raw: str, separator: str) -> list:
        """解析使用指定分隔符分隔的提示列表"""
        items = []
        for part in raw.split(separator):
            cleaned = self._clean_prompt(part)
            if cleaned:
                items.append(cleaned)
        return items
    
    def get_prompt(self, prompts: str, txt_file: str = "", seed: int = 0) -> tuple:
        """从提示列表或txt文件中获取提示字符串并返回
        seed参数用作直接选择索引，从0开始，自动循环确保在范围内
        """
        # 首先检查是否选择了txt文件
        if txt_file and isinstance(txt_file, str) and txt_file.strip():
            # 构建完整的文件路径，使用folder_paths.get_annotated_filepath确保正确处理带注释的文件名
            file_path = folder_paths.get_annotated_filepath(txt_file)
            
            # 读取txt文件内容
            try:
                with open(file_path, "r", encoding="utf-8") as f:
                    raw = f.read().strip()
                logger.info(f"从文件 {txt_file} 读取的内容：{raw[:100]}...")
            except Exception as e:
                logger.error(f"读取文件 {txt_file} 失败：{e}")
                raw = (prompts or "").strip()
        else:
            # 使用原来的处理逻辑
            raw = (prompts or "").strip()
        
        # 如果不存在%%，直接返回raw
        if '%%' not in raw:
            logger.info(f"当前直接返回的Prompt：{raw}")
            return (raw,)
        
        # 分割：%%之前的作为common_prompt，之后的作为可选提示词列表
        common_part, options_part = raw.split('%%', 1)
        common_prompt = common_part.strip()
        
        # 解析可选提示词列表
        items = self._parse_separated(options_part, '%%') 
        
        # 如果解析后仍为空，直接返回common_prompt
        if not items:
            logger.info(f"当前返回的Prompt（无可选提示）：{common_prompt}")
            return (common_prompt,)
        
        # 使用seed作为索引，直接映射，确保在有效范围内
        # 索引从0开始，超出范围时自动循环
        index = seed % len(items)
        selected = items[index]
        logger.info(f"当前按索引选择的Prompt：{selected}（索引：{index}/{len(items)-1}）")
        
        # 拼接 common_prompt 和选中提示，确保间隔与去重空白
        if common_prompt and selected:
            final = f"{common_prompt}\n{selected}"
        elif common_prompt:
            final = common_prompt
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