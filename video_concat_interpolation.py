import os
import json
import threading
import logging
import subprocess
import tempfile
import random

import cv2
import folder_paths

# 设置日志
logger = logging.getLogger(__name__)

def ffmpeg_suitability(path):
    """
    Evaluate the suitability of an ffmpeg executable based on its path.
    """
    if not os.path.isfile(path):
        return -1
    # 优先选择 ComfyUI 内置的 ffmpeg
    if "ComfyUI" in path or "comfyui" in path:
        return 2
    # 其次选择系统 ffmpeg
    elif os.path.isabs(path):
        return 1
    # 最后选择当前目录的 ffmpeg
    return 0


def find_ffmpeg_executable():
    """
    查找系统中的 ffmpeg 可执行文件
    """
    # 1. 检查环境变量 PATH 中的 ffmpeg
    ffmpeg_paths = []
    for path in os.environ.get("PATH", "").split(os.pathsep):
        if os.path.isdir(path):
            ffmpeg_candidate = os.path.join(path, "ffmpeg")
            if os.path.isfile(ffmpeg_candidate):
                ffmpeg_paths.append(ffmpeg_candidate)
    
    # 2. 检查 ComfyUI 内置的 ffmpeg（通常在 ComfyUI/venv/bin 或 ComfyUI/venv/Scripts 目录）
    comfyui_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    venv_dir = os.path.join(comfyui_dir, "venv")
    if os.name == "nt":
        venv_ffmpeg = os.path.join(venv_dir, "Scripts", "ffmpeg.exe")
    else:
        venv_ffmpeg = os.path.join(venv_dir, "bin", "ffmpeg")
    if os.path.isfile(venv_ffmpeg):
        ffmpeg_paths.append(venv_ffmpeg)
    
    # 3. 检查 ComfyUI 根目录的 ffmpeg
    root_ffmpeg = os.path.join(comfyui_dir, "ffmpeg")
    if os.path.isfile(root_ffmpeg):
        ffmpeg_paths.append(root_ffmpeg)
    
    if not ffmpeg_paths:
        logger.error("未找到 ffmpeg 可执行文件，请确保已安装 ffmpeg 并添加到环境变量")
        return None
    
    # 选择最佳候选
    best = max(ffmpeg_paths, key=ffmpeg_suitability)
    return best

class VideoConcatWithInterpolation:
    RETURN_TYPES = ("STRING",)
    RETURN_NAMES = ("video_path",)
    FUNCTION = "concat_videos"
    CATEGORY = "InfiniteVideoGenerator"
    INTERRUPT = True
    OUTPUT_NODE = True
    @classmethod
    def INPUT_TYPES(cls):
        return {
            "required": {
                "video_dir": ("STRING", {"default": "", "multiline": False, "description": "需要拼接的视频文件夹路径"}),
                "output_filename": ("STRING", {"default": "Combined", "multiline": False, "description": "输出文件名"}),
                "frame_rate": ("INT", {"default": 24, "min": 1, "max": 300}),
                "interpolation_frames": ("INT", {"default": 1, "min": 0, "max": 3}),
                "crf": ("INT", {"default": 20, "min": 1, "max": 51}),
            },
            "hidden": {
                "extra_pnginfo": "EXTRA_PNGINFO"
            }
        }
    
    def __init__(self):
        self.p = None
        self.interrupt_flag = threading.Event()
        self.ffmpeg_executable = find_ffmpeg_executable()
    
    def resize_to_even(self, img):
        """确保图像尺寸为偶数"""
        h, w = img.shape[:2]
        if h % 2 != 0:
            h -= 1
        if w % 2 != 0:
            w -= 1
        return cv2.resize(img, (w, h))
    
    def load_video_frames(self, video_path):
        """加载视频帧"""
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            logger.error(f"无法打开视频文件: {video_path}")
            return None
        
        frames = []
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            # 转换颜色空间（BGR → RGB）
            frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
            # 调整尺寸为偶数
            frame_rgb = self.resize_to_even(frame_rgb)
            frames.append(frame_rgb)
        
        cap.release()
        return frames
    
    def generate_interpolation_frames(self, frame1, frame2, num_frames):
        """生成插值帧"""
        interpolated_frames = []
        
        for i in range(1, num_frames + 1):
            alpha = i / (num_frames + 1)
            # 简单的线性插值
            interpolated = cv2.addWeighted(frame1, 1 - alpha, frame2, alpha, 0)
            interpolated_frames.append(interpolated)
        
        return interpolated_frames
    
    def concat_videos(self, video_dir, output_filename, frame_rate, interpolation_frames, crf, extra_pnginfo=None):
        """拼接视频"""
        logger.info("开始拼接视频")
        logger.debug(f"视频目录: {video_dir}")
        logger.debug(f"输出文件名: {output_filename}")
        logger.debug(f"帧率: {frame_rate}")
        logger.debug(f"插值帧数: {interpolation_frames}")
        
        # 检查视频目录是否存在
        if not os.path.exists(video_dir):
            logger.error(f"视频目录不存在: {video_dir}")
            return ("",)
        
        # 遍历视频目录，获取所有mp4文件
        video_list = []
        for file in os.listdir(video_dir):
            if file.lower().endswith('.mp4'):
                video_list.append(file)
        
        if not video_list:
            logger.error(f"视频目录中未找到mp4文件: {video_dir}")
            return ("",)
        
        # 随机打乱视频顺序
        random.shuffle(video_list)
        logger.info(f"随机打乱后的视频列表: {video_list}")
        
        # 确保视频目录存在
        if not os.path.exists(video_dir):
            os.makedirs(video_dir, exist_ok=True)
            logger.info(f"创建视频目录: {video_dir}")
        
        # 获取所有视频帧
        all_frames = []
        for video_path in video_list:
            full_video_path = os.path.join(video_dir, video_path)
            logger.info(f"加载视频: {full_video_path}")
            
            if not os.path.exists(full_video_path):
                logger.error(f"视频文件不存在: {full_video_path}")
                continue
            
            frames = self.load_video_frames(full_video_path)
            if frames is None:
                continue
            
            # 添加当前视频的所有帧
            all_frames.extend(frames)
            logger.info(f"加载成功，共 {len(frames)} 帧")
            
            # 添加插值帧（除了最后一个视频）
            if video_path != video_list[-1] and interpolation_frames > 0:
                # 使用当前视频的最后一帧和下一视频的第一帧进行插值
                next_video_path = os.path.join(video_dir, video_list[video_list.index(video_path) + 1])
                next_frames = self.load_video_frames(next_video_path)
                if next_frames:
                    logger.info(f"为视频 {video_path} 和 {video_list[video_list.index(video_path) + 1]} 生成 {interpolation_frames} 帧插值")
                    interpolated = self.generate_interpolation_frames(frames[-1], next_frames[0], interpolation_frames)
                    all_frames.extend(interpolated)
                    logger.info(f"插值帧生成成功")
        
        if not all_frames:
            logger.error("没有加载到任何视频帧")
            return ("",)
        
        logger.info(f"总帧数以加载: {len(all_frames)}")
        
        # 生成输出文件名，如果没有后缀则添加.mp4
        if not os.path.splitext(output_filename)[1]:
            output_filename = f"{output_filename}.mp4"
        
        # 使用ComfyUI的output目录作为根目录
        output_dir = folder_paths.get_output_directory()
        output_path = os.path.join(output_dir, output_filename)
        
        # 确保输出目录存在
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        
        # 获取视频尺寸
        height, width = all_frames[0].shape[:2]
        logger.info(f"视频尺寸: {width}x{height}")
        
        # 创建临时目录用于存储中间帧
        temp_dir = tempfile.mkdtemp()
        logger.debug(f"创建临时目录: {temp_dir}")
        
        # 构建 ffmpeg 命令
        ffmpeg_cmd = [
            self.ffmpeg_executable,
            "-y",  # 覆盖输出文件
            "-f", "rawvideo",  # 输入格式为原始视频
            "-vcodec", "rawvideo",
            "-s", f"{width}x{height}",  # 视频尺寸
            "-pix_fmt", "rgb24",  # 像素格式
            "-r", str(frame_rate),  # 帧率
            "-i", "-",  # 从标准输入读取
        ]
        
        # 添加视频元数据（Workflow信息）
        if extra_pnginfo is not None:
            # 将 extra_pnginfo 转换为 JSON 字符串
            workflow_json = json.dumps(extra_pnginfo)
            # 限制元数据长度，避免超过ffmpeg限制
            if len(workflow_json) > 1000000:  # 1MB限制
                workflow_json = workflow_json[:1000000] + "..."  # 截断并添加省略号
            ffmpeg_cmd.extend([
                "-metadata", f"comfyui_workflow={workflow_json}"
            ])
        
        # 添加编码参数和输出路径
        ffmpeg_cmd.extend([
            "-c:v", "libx265",  # 使用 H.265 编码器
            "-preset", "medium",  # 编码速度和质量平衡
            "-crf", str(crf),  # 质量设置（1-51，越低质量越好）
            output_path
        ])
        
        logger.debug(f"执行 ffmpeg 命令: {' '.join(ffmpeg_cmd)}")
        
        # 启动 ffmpeg 进程
        self.p = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        
        # 写入视频帧
        for i, frame in enumerate(all_frames):
            if self.interrupt_flag.is_set():
                logger.info("拼接过程被中断")
                self.p.stdin.close()
                self.p.wait()
                self.interrupt_flag.clear()
                return ("",)
            
            # 将帧写入 ffmpeg 标准输入
            self.p.stdin.write(frame.tobytes())
            
            # 更新进度
            if i % 100 == 0:
                logger.info(f"处理进度: {i}/{len(all_frames)} ({(i/len(all_frames))*100:.1f}%)")
        
        # 关闭标准输入
        self.p.stdin.close()
        
        # 等待 ffmpeg 进程完成
        stderr = self.p.stderr.read().decode("utf-8")
        self.p.wait()
        
        if self.p.returncode != 0:
            logger.error(f"ffmpeg 执行失败: {stderr}")
            return ("",)
        
        logger.info(f"视频拼接完成，输出路径: {output_path}")
        return (output_path,) 
    
    def cleanup(self):
        """清理资源"""
        if self.p:
            try:
                self.p.terminate()
                self.p.wait(timeout=5)
            except:
                self.p.kill()
        self.interrupt_flag.clear()
    
    def interrupt(self):
        """中断处理"""
        self.interrupt_flag.set()
        self.cleanup()


# 节点映射（供__init__.py注册）
NODE_CLASS_MAPPINGS = {
    "VideoConcatWithInterpolation": VideoConcatWithInterpolation
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "VideoConcatWithInterpolation": "视频拼接"
}
