import os
import json
import threading
import logging
import subprocess
import tempfile
import random
import wave

import cv2
import numpy as np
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
                "output_path": ("STRING", {"default": "", "multiline": False, "description": "输出路径"}),
                "frame_rate": ("INT", {"default": 32, "min": 1, "max": 300}),
                "interpolation_frames": ("INT", {"default": 1, "min": 0, "max": 3}),
                "crf": ("INT", {"default": 20, "min": 1, "max": 51}),
                "suffix": ("STRING", {"default": "-audio.mp4", "multiline": False, "description": "视频文件后缀"}),
                "random_order": ("BOOLEAN", {"default": True, "description": "是否随机顺序，否则按文件名排序"}),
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
        """加载视频帧和音频数据"""
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            logger.error(f"无法打开视频文件: {video_path}")
            return None, None
        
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
        
        # 提取音频数据
        audio_data = self._extract_audio(video_path)
        
        return frames, audio_data
    
    def _extract_audio(self, video_path):
        """提取视频中的音频数据"""
        try:
            # 使用 ffmpeg 提取音频为 WAV 格式
            import tempfile
            temp_audio = tempfile.NamedTemporaryFile(suffix='.wav', delete=False)
            temp_audio_path = temp_audio.name
            temp_audio.close()
            
            ffmpeg_cmd = [
                str(self.ffmpeg_executable),
                "-i", video_path,
                "-vn",  # 不处理视频
                "-acodec", "pcm_s16le",  # 使用 PCM 16位编码
                "-ar", "44100",  # 采样率 44.1kHz
                "-ac", "2",  # 双声道
                "-y",  # 覆盖输出文件
                temp_audio_path
            ]
            
            result = subprocess.run(ffmpeg_cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
            
            if result.returncode != 0:
                logger.warning(f"提取音频失败，返回码: {result.returncode}")
                return None
            
            # 读取音频文件
            with wave.open(temp_audio_path, 'rb') as wav_file:
                n_channels = wav_file.getnchannels()
                sampwidth = wav_file.getsampwidth()
                framerate = wav_file.getframerate()
                n_frames = wav_file.getnframes()
                
                audio_bytes = wav_file.readframes(n_frames)
                audio_array = np.frombuffer(audio_bytes, dtype=np.int16)
                
                if n_channels > 1:
                    audio_array = audio_array.reshape(-1, n_channels)
            
            # 删除临时文件
            try:
                os.unlink(temp_audio_path)
            except:
                pass
            
            return {
                'data': audio_array,
                'sample_rate': framerate,
                'channels': n_channels
            }
        except Exception as e:
            logger.warning(f"提取音频时出错: {e}")
            return None
    
    def generate_interpolation_frames(self, frame1, frame2, num_frames):
        """生成插值帧"""
        interpolated_frames = []
        
        for i in range(1, num_frames + 1):
            alpha = i / (num_frames + 1)
            # 简单的线性插值
            interpolated = cv2.addWeighted(frame1, 1 - alpha, frame2, alpha, 0)
            interpolated_frames.append(interpolated)
        
        return interpolated_frames
    
    def _process_single_dir(self, video_dir, output_path, frame_rate, interpolation_frames, crf, suffix, random_order, extra_pnginfo=None):
        """处理单个目录的视频拼接"""
        logger.info(f"开始处理目录: {video_dir}")
        
        # 遍历视频目录，获取所有mp4文件
        video_list = []
        for file in os.listdir(video_dir):
            if file.lower().endswith(suffix):
                video_list.append(file)
        
        if not video_list:
            logger.warning(f"目录中未找到mp4文件: {video_dir}")
            return None
        
        # 根据参数决定视频顺序
        if random_order:
            random.shuffle(video_list)
            logger.info(f"随机打乱后的视频列表: {video_list}")
        else:
            video_list.sort()
            logger.info(f"按文件名排序后的视频列表: {video_list}")
        
        total_files = len(video_list)
        
        # 构建输出路径
        dir_name = os.path.basename(os.path.normpath(video_dir))
        output_dir = folder_paths.get_output_directory()
        final_output_path = os.path.join(output_dir, output_path, f"{dir_name}.mp4")
        
        # 确保输出文件所在的目录存在
        os.makedirs(os.path.dirname(final_output_path), exist_ok=True)
        
        logger.info(f"输出路径: {final_output_path}")
        
        # 获取第一个视频的尺寸和音频信息，用于设置ffmpeg参数
        first_video_path = os.path.join(video_dir, video_list[0])
        first_frames, first_audio = self.load_video_frames(first_video_path)
        if not first_frames:
            logger.error("无法加载第一个视频的帧")
            return None
        
        height, width = first_frames[0].shape[:2]
        logger.info(f"视频尺寸: {width}x{height}")
        
        # 检查是否有任何一个视频包含音频
        has_any_audio = False
        audio_sample_rate = 44100
        audio_channels = 2
        
        for video_path in video_list:
            full_video_path = os.path.join(video_dir, video_path)
            if not os.path.exists(full_video_path):
                continue
            
            _, audio_data = self.load_video_frames(full_video_path)
            if audio_data is not None:
                has_any_audio = True
                audio_sample_rate = audio_data['sample_rate']
                audio_channels = audio_data['channels']
                break
        
        logger.info(f"音频信息: 存在={has_any_audio}, 采样率={audio_sample_rate}, 声道数={audio_channels}")
        
        # 再次检查ffmpeg_executable，确保它不是None
        if self.ffmpeg_executable is None:
            logger.error("未找到ffmpeg可执行文件，请确保已安装ffmpeg并添加到环境变量")
            return None
        
        # 创建临时音频文件
        temp_audio_file = None
        temp_audio_path = None
        audio_file_handle = None
        if has_any_audio:
            import tempfile
            temp_audio_file = tempfile.NamedTemporaryFile(suffix='.pcm', delete=False)
            temp_audio_path = temp_audio_file.name
            temp_audio_file.close()
            self._temp_audio_path = temp_audio_path
            
            # 打开音频文件准备写入（使用二进制模式，不使用 wave 格式）
            audio_file_handle = open(temp_audio_path, 'wb')
            
            # 预先写入所有音频数据
            logger.info("开始写入所有音频数据...")
            for file_idx, video_path in enumerate(video_list):
                full_video_path = os.path.join(video_dir, video_path)
                if not os.path.exists(full_video_path):
                    continue
                
                frames, audio_data = self.load_video_frames(full_video_path)
                if frames is None:
                    continue
                
                # 写入音频数据
                if audio_data is None:
                    # 生成静音音频
                    samples_per_frame = audio_sample_rate // frame_rate
                    silence_samples = len(frames) * samples_per_frame
                    if audio_channels == 1:
                        silence = np.zeros(silence_samples, dtype=np.int16)
                    else:
                        silence = np.zeros((silence_samples, audio_channels), dtype=np.int16)
                    audio_file_handle.write(silence.tobytes())
                    logger.debug(f"已写入静音音频，样本数: {silence_samples}")
                else:
                    # 写入实际音频
                    audio_file_handle.write(audio_data['data'].tobytes())
                    logger.info(f"已写入音频，样本数: {len(audio_data['data'])}")
                
                # 为插值帧生成静音音频
                if file_idx < len(video_list) - 1 and interpolation_frames > 0:
                    samples_per_frame = audio_sample_rate // frame_rate
                    silence_samples = interpolation_frames * samples_per_frame
                    if audio_channels == 1:
                        silence = np.zeros(silence_samples, dtype=np.int16)
                    else:
                        silence = np.zeros((silence_samples, audio_channels), dtype=np.int16)
                    audio_file_handle.write(silence.tobytes())
                    logger.debug(f"已写入插值静音音频，样本数: {silence_samples}")
            
            audio_file_handle.close()
            audio_file_handle = None
            logger.info(f"所有音频数据写入完成: {temp_audio_path}")
            
            logger.info(f"已创建临时音频文件: {temp_audio_path}")
        
        # 构建 ffmpeg 命令，确保所有元素都是字符串
        ffmpeg_cmd = [
            str(self.ffmpeg_executable),
            "-y",  # 覆盖输出文件
            "-f", "rawvideo",  # 输入格式为原始视频
            "-vcodec", "rawvideo",
            "-s", f"{width}x{height}",  # 视频尺寸
            "-pix_fmt", "rgb24",  # 像素格式
            "-r", str(frame_rate),  # 帧率
            "-i", "-",  # 从标准输入读取视频
        ]
        
        # 如果有音频，添加音频输入
        if has_any_audio:
            ffmpeg_cmd.extend([
                "-f", "s16le",  # 音频格式：PCM 16位小端
                "-ar", str(audio_sample_rate),  # 采样率
                "-ac", str(audio_channels),  # 声道数
                "-i", temp_audio_path  # 从临时文件读取音频
            ])
        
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
        ])
        
        # 添加音频编码参数
        if has_any_audio:
            ffmpeg_cmd.extend([
                "-c:a", "aac",  # 使用 AAC 编码
                "-b:a", "192k",  # 音频比特率
                "-ar", str(audio_sample_rate),  # 采样率
                "-ac", str(audio_channels),  # 声道数
            ])
        
        ffmpeg_cmd.append(final_output_path)
        
        logger.debug(f"执行 ffmpeg 命令: {' '.join(ffmpeg_cmd)}")
        
        # 启动 ffmpeg 进程（使用二进制模式，忽略 stderr）
        self.p = subprocess.Popen(ffmpeg_cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
        
        # 初始化进度条，基于文件总数，并关联到当前节点
        import comfy.utils
        pbar = comfy.utils.ProgressBar(total_files)
        
        # 初始化进度为0
        logger.info(f"文件处理进度: 0/{total_files} (0.0%)")
        # pbar.update_absolute(0, total_files)
        
        # 第二阶段：流式处理视频文件并写入帧
        logger.info("开始流式处理视频文件并写入帧...")
        written_frames = 0
        
        # 缓存下一个视频的数据，避免重复加载
        next_frames_cache = None
        next_video_path_cache = None
        
        for file_idx, video_path in enumerate(video_list):
            full_video_path = os.path.join(video_dir, video_path)
            logger.info(f"处理视频: {full_video_path}")
            
            if not os.path.exists(full_video_path):
                logger.error(f"视频文件不存在: {full_video_path}")
                continue
            
            # 加载视频帧（如果缓存中有下一个视频，且路径匹配，则复用）
            if next_video_path_cache == full_video_path and next_frames_cache is not None:
                frames = next_frames_cache
                logger.debug(f"复用缓存的视频: {full_video_path}")
                # 清空缓存
                next_frames_cache = None
                next_video_path_cache = None
            else:
                frames, _ = self.load_video_frames(full_video_path)
                logger.debug(f"加载视频: {full_video_path}")
            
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
                    return None
                
                # 将帧写入 ffmpeg 标准输入
                try:
                    self.p.stdin.write(frame.tobytes())
                    # 减少刷新频率，提高性能
                    if (i + 1) % flush_interval == 0:
                        self.p.stdin.flush()
                except Exception as e:
                    logger.error(f"写入帧失败: {e}")
                    self.cleanup()
                    return None
                
                written_frames += 1
            # 最后一次刷新，确保所有帧都被处理
            self.p.stdin.flush()
            
            logger.debug(f"视频 {video_path} 帧写入完成")
            
            # 添加插值帧（除了最后一个视频）
            if file_idx < total_files - 1 and interpolation_frames > 0:
                # 加载下一个视频用于插值（如果缓存中没有，则加载并缓存）
                next_video_path = video_list[file_idx + 1]
                next_full_path = os.path.join(video_dir, next_video_path)
                
                if next_frames_cache is None or next_video_path_cache != next_full_path:
                    next_frames_cache, _ = self.load_video_frames(next_full_path)
                    next_video_path_cache = next_full_path
                    logger.debug(f"加载并缓存下一个视频用于插值: {next_full_path}")
                
                next_frames = next_frames_cache
                
                if next_frames:
                    logger.debug(f"为视频 {video_path} 和 {next_video_path} 生成 {interpolation_frames} 帧插值")
                    interpolated = self.generate_interpolation_frames(frames[-1], next_frames[0], interpolation_frames)
                    
                    # 写入插值帧
                    for i, frame in enumerate(interpolated):
                        # 检查中断
                        if self.is_interrupted or self.interrupt_flag.is_set():
                            logger.info("拼接过程被中断")
                            self.cleanup()
                            return None
                        
                        try:
                            self.p.stdin.write(frame.tobytes())
                            # 减少刷新频率，提高性能
                            if (i + 1) % flush_interval == 0:
                                self.p.stdin.flush()
                        except Exception as e:
                            logger.error(f"写入插值帧失败: {e}")
                            self.cleanup()
                            return None
                        
                        written_frames += 1
                    # 最后一次刷新，确保所有帧都被处理
                    self.p.stdin.flush()
                
                logger.debug(f"插值帧写入完成")
            
            # 每个文件处理完成后更新进度
            logger.debug(f"文件处理进度: {file_idx + 1}/{total_files} ({((file_idx + 1)/total_files)*100:.1f}%)")
            pbar.update_absolute(file_idx + 1, total_files)
        
        # 关闭音频文件
        if audio_file_handle:
            audio_file_handle.close()
            logger.info("音频文件写入完成")
        
        # 所有视频帧已写入，正在等待FFmpeg编码完成
        logger.info("所有视频帧写入完成，正在等待FFmpeg编码完成...")
        
        # 关闭标准输入
        self.p.stdin.close()
        
        # 更新进度条为100%，因为我们已经完成了所有的视频帧处理
        pbar.update_absolute(total_files, total_files)
        logger.info("FFmpeg编码中...")
        
        # 等待 ffmpeg 进程完成
        self.p.wait()
        
        if self.p.returncode != 0:
            logger.error(f"ffmpeg 执行失败，返回码: {self.p.returncode}")
            self.cleanup()
            return None
        
        logger.info(f"视频拼接完成，输出路径: {final_output_path}")
        self.cleanup()
        return final_output_path
    
    def concat_videos(self, video_dir, output_path, frame_rate, interpolation_frames, crf, suffix, random_order=True, extra_pnginfo=None):
        """拼接视频"""
        logger.info("开始拼接视频")
        logger.debug(f"视频目录: {video_dir}")
        logger.debug(f"输出路径: {output_path}")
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
        
        # 检查当前目录是否有mp4文件
        has_mp4_in_root = False
        for file in os.listdir(video_dir):
            if file.lower().endswith('.mp4'):
                has_mp4_in_root = True
                break
        
        if has_mp4_in_root:
            # 当前目录有mp4文件，直接拼接
            result = self._process_single_dir(video_dir, output_path, frame_rate, interpolation_frames, crf, suffix, random_order, extra_pnginfo)
            return (result,) if result else ("",)
        else:
            # 当前目录没有mp4文件，处理所有子目录
            logger.info(f"视频目录中未找到mp4文件，开始处理子目录: {video_dir}")
            subdirs = []
            for item in os.listdir(video_dir):
                item_path = os.path.join(video_dir, item)
                if os.path.isdir(item_path):
                    subdirs.append(item_path)
            
            if not subdirs:
                logger.error(f"视频目录中未找到子目录: {video_dir}")
                return ("",)
            
            # 处理每个子目录
            results = []
            for subdir in subdirs:
                result = self._process_single_dir(subdir, output_path, frame_rate, interpolation_frames, crf, suffix, random_order, extra_pnginfo)
                if result:
                    results.append(result)
            
            if not results:
                logger.error(f"所有子目录均未成功生成视频")
                return ("",)
            
            # 返回第一个成功的视频路径
            return (results[0],) 
    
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
        
        # 清理临时音频文件
        try:
            if hasattr(self, '_temp_audio_path') and self._temp_audio_path and os.path.exists(self._temp_audio_path):
                os.unlink(self._temp_audio_path)
                logger.debug(f"已删除临时音频文件: {self._temp_audio_path}")
        except Exception as e:
            logger.warning(f"删除临时音频文件失败: {e}")
    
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
