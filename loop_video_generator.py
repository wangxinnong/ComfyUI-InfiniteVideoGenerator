"""循环视频生成节点
原序列→逆序清洗→拼接→循环
"""

import logging
import torch

# setup module logger
logger = logging.getLogger(__name__)

class LoopVideoGenerator:
    # 节点输出类型：仅输出最终的循环帧ImageBatch
    RETURN_TYPES = ("IMAGE",)
    # 核心执行函数
    FUNCTION = "generate_loop_frames"
    # 节点分类（ComfyUI面板中显示的分类）
    CATEGORY = "InfiniteVideoGenerator"
    # 节点显示名称
    DISPLAY_NAME = "循环视频帧生成（正反向+去重）"

    @classmethod
    def INPUT_TYPES(cls):
        """定义输入参数"""
        return {
            "required": {
                # 原始帧序列（ImageBatch）
                "original_frames": ("IMAGE", {"description": "输入原始视频帧序列（ImageBatch）"}),
                # 循环次数（正反向为1次循环）
                "loop_times": ("INT", {
                    "default": 1, 
                    "min": 1, 
                    "max": 100, 
                    "description": "正反向循环次数（1次=正→反）"
                })
            },
        }

    def generate_loop_frames(self, original_frames, loop_times):
        """核心逻辑：逆序+去重+拼接+循环"""
        # 1. 获取原始帧数量
        batch_size = original_frames.shape[0]
        # 边界防护：帧数量<2时直接返回原序列（无法逆序）
        if batch_size < 2:
            final_frames = torch.cat([original_frames for _ in range(loop_times)], dim=0)
            return (final_frames,)
        
        # 2. 逆序原始帧
        reversed_frames = original_frames.flip(dims=[0])  # 沿batch维度逆序
        
        # 3. 清洗逆序帧：剔除首尾（避免重复）
        # start=1，length=原长度-2 → 剔除逆序第0帧（原最后一帧）和最后一帧（原第0帧）
        cleaned_reversed = reversed_frames[1 : batch_size-1]
        
        # 4. 拼接单次循环帧（原序列 + 清洗后的逆序序列）
        single_loop_frames = torch.cat([original_frames, cleaned_reversed], dim=0)
        
        # 5. 按指定次数循环拼接
        final_frames = torch.cat([single_loop_frames for _ in range(loop_times)], dim=0)
        
        # 清理临时张量，避免GPU内存泄漏
        del reversed_frames, cleaned_reversed, single_loop_frames
        if torch.cuda.is_available():
            torch.cuda.empty_cache()
            torch.cuda.synchronize()
        
        return (final_frames,)

# 节点映射（供__init__.py注册）
NODE_CLASS_MAPPINGS = {
    "LoopVideoGenerator": LoopVideoGenerator, 
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "LoopVideoGenerator": "循环视频帧生成（正反向+去重）", 
}