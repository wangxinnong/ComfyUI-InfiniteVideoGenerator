import os
import json
import threading
import logging
import subprocess
import tempfile
import random

import cv2
import folder_paths

from .utils import ffmpeg_path, ENCODE_ARGS

# 设置日志
logger = logging.getLogger(__name__)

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
                "frame_rate": ("INT", {"default": 32, "min": 1, "max": 300}),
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
        self.ffmpeg_executable = ffmpeg_path
        self.is_interrupted = False
    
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
        
        # 检查ffmpeg是否找到
        if self.ffmpeg_executable is None:
            logger.error("未找到ffmpeg可执行文件，请确保已安装ffmpeg并添加到环境变量")
            return ("",)
        logger.info(f"ffmpeg_executable: {self.ffmpeg_executable}")
        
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
        
        total_files = len(video_list)
        
        # 构建输出路径
        output_dir = folder_paths.get_output_directory()
        output_path = os.path.join(output_dir, f"{output_filename}.mp4")
        
        # 确保输出文件所在的目录存在
        os.makedirs(os.path.dirname(output_path), exist_ok=True)
        
        logger.info(f"输出路径: {output_path}")
        
        # 获取第一个视频的尺寸，用于设置ffmpeg参数
        first_video_path = os.path.join(video_dir, video_list[0])
        first_frames = self.load_video_frames(first_video_path)
        if not first_frames:
            logger.error("无法加载第一个视频的帧")
            return ("",)
        
        height, width = first_frames[0].shape[:2]
        logger.info(f"视频尺寸: {width}x{height}")
        
        # 再次检查ffmpeg_executable，确保它不是None
        if self.ffmpeg_executable is None:
            logger.error("未找到ffmpeg可执行文件，请确保已安装ffmpeg并添加到环境变量")
            return ("",)
        
        # 构建 ffmpeg 命令，确保所有元素都是字符串
        ffmpeg_cmd = [
            str(self.ffmpeg_executable),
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
            "-vtag", "hvc1",  # QuickTime 兼容标记
            "-pix_fmt", "yuv420p",  # 标准像素格式，兼容大多数播放器
            "-crf", str(crf),  # 质量设置（1-51，越低质量越好）
            "-preset", "medium",  # 编码预设
            "-x265-params", "log-level=quiet",
            "-vf", "scale=out_color_matrix=bt709",
            "-color_range", "tv", 
            "-colorspace", "bt709",
            "-color_primaries", "bt709", 
            "-color_trc", "bt709",
            "-an",  # 禁用音频流（简化处理，避免音频格式问题）
            output_path
        ])
        
        logger.debug(f"执行 ffmpeg 命令: {' '.join(ffmpeg_cmd)}")
        
        # 启动 ffmpeg 进程
        self.p = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
        
        # 初始化进度条，基于文件总数，并关联到当前节点
        import comfy.utils
        pbar = comfy.utils.ProgressBar(total_files)
        
        # 初始化进度为0
        logger.info(f"文件处理进度: 0/{total_files} (0.0%)")
        # pbar.update_absolute(0, total_files)
        
        # 第二阶段：流式处理视频文件并写入帧
        logger.info("开始流式处理视频文件并写入帧...")
        written_frames = 0
        
        for file_idx, video_path in enumerate(video_list):
            full_video_path = os.path.join(video_dir, video_path)
            logger.info(f"处理视频: {full_video_path}")
            
            if not os.path.exists(full_video_path):
                logger.error(f"视频文件不存在: {full_video_path}")
                continue
            
            frames = self.load_video_frames(full_video_path)
            if frames is None:
                continue
            
            # 写入当前视频的所有帧
            logger.debug(f"写入视频帧: {len(frames)} 帧")
            flush_interval = 10  # 每10帧刷新一次缓冲区
            for i, frame in enumerate(frames):
                # 检查中断
                if self.is_interrupted or self.interrupt_flag.is_set():
                    logger.info("拼接过程被中断")
                    self.cleanup()
                    return ("",)
                
                # 将帧写入 ffmpeg 标准输入
                try:
                    self.p.stdin.write(frame.tobytes())
                    # 减少刷新频率，提高性能
                    if (i + 1) % flush_interval == 0:
                        self.p.stdin.flush()
                except Exception as e:
                    logger.error(f"写入帧失败: {e}")
                    self.cleanup()
                    return ("",)
                
                written_frames += 1
            # 最后一次刷新，确保所有帧都被处理
            self.p.stdin.flush()
            
            logger.debug(f"视频 {video_path} 帧写入完成")
            
            # 添加插值帧（除了最后一个视频）
            if file_idx < total_files - 1 and interpolation_frames > 0:
                # 使用当前视频的最后一帧和下一视频的第一帧进行插值
                next_video_path = os.path.join(video_dir, video_list[file_idx + 1])
                next_frames = self.load_video_frames(next_video_path)
                if next_frames:
                    logger.debug(f"为视频 {video_path} 和 {video_list[file_idx + 1]} 生成 {interpolation_frames} 帧插值")
                    interpolated = self.generate_interpolation_frames(frames[-1], next_frames[0], interpolation_frames)
                    
                    # 写入插值帧
                    for i, frame in enumerate(interpolated):
                        # 检查中断
                        if self.is_interrupted or self.interrupt_flag.is_set():
                            logger.info("拼接过程被中断")
                            self.cleanup()
                            return ("",)
                        
                        try:
                            self.p.stdin.write(frame.tobytes())
                            # 减少刷新频率，提高性能
                            if (i + 1) % flush_interval == 0:
                                self.p.stdin.flush()
                        except Exception as e:
                            logger.error(f"写入插值帧失败: {e}")
                            self.cleanup()
                            return ("",)
                        
                        written_frames += 1
                    # 最后一次刷新，确保所有帧都被处理
                    self.p.stdin.flush()
                
                    logger.debug(f"插值帧写入完成")
            
            # 每个文件处理完成后更新进度
            logger.debug(f"文件处理进度: {file_idx + 1}/{total_files} ({((file_idx + 1)/total_files)*100:.1f}%)")
            pbar.update_absolute(file_idx + 1, total_files)
        
        # 所有视频帧已写入，正在等待FFmpeg编码完成
        logger.info("所有视频帧写入完成，正在等待FFmpeg编码完成...")
        
        # 关闭标准输入
        self.p.stdin.close()
        
        # 更新进度条为100%，因为我们已经完成了所有的视频帧处理
        pbar.update_absolute(total_files, total_files)
        logger.info("FFmpeg编码中...")
        
        # 等待 ffmpeg 进程完成
        stderr = self.p.stderr.read().decode("utf-8")
        self.p.wait()
        
        if self.p.returncode != 0:
            logger.error(f"ffmpeg 执行失败: {stderr}")
            self.cleanup()
            return ("")
        
        logger.info(f"视频拼接完成，输出路径: {output_path}")
        self.cleanup()
        return (output_path,) 
    
    def cleanup(self):
        """清理资源"""
        if self.p:
            try:
                self.p.terminate()
                self.p.wait(timeout=3)
            except Exception as e:
                logger.error(f"终止ffmpeg进程失败: {e}")
                try:
                    self.p.kill()
                    self.p.wait(timeout=2)
                except Exception as e2:
                    logger.error(f"强制杀死ffmpeg进程失败: {e2}")
        self.interrupt_flag.clear()
        self.is_interrupted = False
    
    def interrupt(self):
        """中断处理"""
        logger.info("收到中断请求")
        self.is_interrupted = True
        self.interrupt_flag.set()
        self.cleanup()


# 节点映射（供__init__.py注册）
NODE_CLASS_MAPPINGS = {
    "VideoConcatWithInterpolation": VideoConcatWithInterpolation
}

NODE_DISPLAY_NAME_MAPPINGS = {
    "VideoConcatWithInterpolation": "视频拼接"
}
