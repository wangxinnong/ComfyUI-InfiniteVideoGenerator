# InfiniteVideoGenerator

Nodes related to video workflows

## 功能说明

InfiniteVideoGenerator 为 ComfyUI 提供了一组用于“无限时长”视频生成的自定义节点。

1. **LoopVideoGenerator：循环视频生成**
   - 把生成的视频按照原序列 → 逆序的方式进行拼接的方式，形成一个可以无限循环播的视频。
2. **RandomVideoGenerator：随机视频生成**
   - 同一张图片，根据提示词列表随机选择提示词，生成多个内容不同的循环视频视频文件。
3. **VideoConcat：视频拼接**
   - 把多个视频文件拼接在一起，视频之间自动添加过渡帧，保证视频的连贯性。

## 快速开始

1. 将本仓库克隆至 `ComfyUI/custom_nodes/`
   ```bash
   git clone https://github.com/yourname/ComfyUI-InfiniteVideoGenerator.git
   ```
2. 重启 ComfyUI，在节点面板中即可看到 `InfiniteVideo/**` 分类。
3. 打开 `example_workflows/InfiniteVideoGenerator.json`，加载示例流程，按需替换模型与提示词，点击 Queue 即可开始生成。

## 更新日志

- v1.0.0 首个可用版本。

## 许可证

GNU General Public License，可自由修改、商用，请注明原作者链接。
