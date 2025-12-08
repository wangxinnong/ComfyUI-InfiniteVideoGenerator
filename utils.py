import os
import subprocess
import shutil
import logging
from typing import Optional

# 设置日志记录
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# 定义编码参数，用于处理不同操作系统的编码问题
ENCODE_ARGS = ('utf-8', 'replace')

def ffmpeg_suitability(path: str) -> int:
    """
    检查ffmpeg可执行文件的适用性，返回评分
    评分标准：
    - 支持的编解码器（libvpx、264、265、svtav1、libopus）
    - 编译年份
    """
    try:
        version = subprocess.run([path, "-version"], check=True, 
                                 capture_output=True).stdout.decode(*ENCODE_ARGS)
    except Exception:
        return 0
    
    score = 0
    
    # 编解码器评分
    codec_scores = [
        ("libvpx", 20),
        ("264", 10),
        ("265", 3),
        ("svtav1", 5),
        ("libopus", 1)
    ]
    
    for codec, codec_score in codec_scores:
        if codec in version:
            score += codec_score
    
    # 编译年份评分
    copyright_index = version.find('2000-2')
    if copyright_index >= 0:
        copyright_year = version[copyright_index+6:copyright_index+9]
        if copyright_year.isnumeric():
            score += int(copyright_year)
    
    return score

def find_ffmpeg_executable() -> Optional[str]:
    """
    查找ffmpeg可执行文件，支持多种来源：
    1. 环境变量VHS_FORCE_FFMPEG_PATH
    2. imageio_ffmpeg库
    3. 系统PATH环境变量
    4. 当前工作目录
    5. ComfyUI根目录
    """
    ffmpeg_filename = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    
    # 1. 检查环境变量
    if "VHS_FORCE_FFMPEG_PATH" in os.environ:
        logger.info(f"使用环境变量指定的ffmpeg路径: {os.environ['VHS_FORCE_FFMPEG_PATH']}")
        return os.environ["VHS_FORCE_FFMPEG_PATH"]
    
    ffmpeg_paths = []
    
    # 2. 尝试使用imageio_ffmpeg库
    try:
        from imageio_ffmpeg import get_ffmpeg_exe
        imageio_ffmpeg_path = get_ffmpeg_exe()
        ffmpeg_paths.append(imageio_ffmpeg_path)
        logger.info(f"从imageio_ffmpeg获取ffmpeg路径: {imageio_ffmpeg_path}")
    except Exception:
        if "VHS_USE_IMAGEIO_FFMPEG" in os.environ:
            raise
        logger.warning("无法导入imageio_ffmpeg")
    
    if "VHS_USE_IMAGEIO_FFMPEG" in os.environ and ffmpeg_paths:
        return ffmpeg_paths[0]
    
    # 3. 检查系统PATH环境变量
    system_ffmpeg = shutil.which("ffmpeg")
    if system_ffmpeg is not None:
        ffmpeg_paths.append(system_ffmpeg)
        logger.info(f"从系统PATH获取ffmpeg路径: {system_ffmpeg}")
    
    # 4. 检查当前工作目录
    if os.path.isfile(ffmpeg_filename):
        current_dir_ffmpeg = os.path.abspath(ffmpeg_filename)
        ffmpeg_paths.append(current_dir_ffmpeg)
        logger.info(f"从当前目录获取ffmpeg路径: {current_dir_ffmpeg}")
    
    # 5. 检查ComfyUI根目录
    comfyui_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
    comfyui_ffmpeg = os.path.join(comfyui_dir, ffmpeg_filename)
    if os.path.isfile(comfyui_ffmpeg):
        ffmpeg_paths.append(comfyui_ffmpeg)
        logger.info(f"从ComfyUI根目录获取ffmpeg路径: {comfyui_ffmpeg}")
    
    # 6. 如果找不到ffmpeg
    if not ffmpeg_paths:
        logger.error("未找到ffmpeg可执行文件，请确保已安装ffmpeg并添加到环境变量")
        return None
    
    # 7. 如果只有一个候选，直接返回
    if len(ffmpeg_paths) == 1:
        logger.info(f"使用唯一的ffmpeg候选路径: {ffmpeg_paths[0]}")
        return ffmpeg_paths[0]
    
    # 8. 选择最适合的ffmpeg
    best_ffmpeg = max(ffmpeg_paths, key=ffmpeg_suitability)
    logger.info(f"从多个候选中选择最佳ffmpeg路径: {best_ffmpeg}")
    return best_ffmpeg

# 导出ffmpeg_path变量，方便其他模块使用
ffmpeg_path = find_ffmpeg_executable()
