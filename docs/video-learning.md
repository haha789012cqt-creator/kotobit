# 视频背词

## 英语电影原声

「英语电影原声 · 看对白学表达」收录 64 个词或短语。55 段独立镜头关联到 73 条词条例句。每段有英文对白、中文翻译、原声音轨与一张封面，多词命中同一镜头时共用文件。完整词库可从仓库的 `packs/en-scene-clips.zip` 导入。

| 作品 | 授权与署名 | 加工 |
| --- | --- | --- |
| *Tears of Steel* | (CC) Blender Foundation ∣ mango.blender.org，CC BY 3.0。[项目授权](https://mango.blender.org/sharing/) | 从含原声的影片中截取 27 段，参考官方英语字幕校正切点，配教学中译 |
| *Elephants Dream* | (c) copyright 2006, Blender Foundation / Netherlands Media Art Institute / www.elephantsdream.org，CC BY 2.5。[项目授权](https://orange.blender.org/blog/creative-commons-license-2/) | 从含原声的影片中截取 28 段，对照语音整理台词并配教学中译 |

素材源自 [Tears of Steel 720p](https://download.blender.org/demo/movies/ToS/tears_of_steel_720p.mov)、[官方英语字幕](https://download.blender.org/demo/movies/ToS/subtitles/TOS-en.srt) 和 [Elephants Dream 720p](https://download.blender.org/ED/elephantsdream-720-h264-st-aac.mov)。详细许可证见 [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) 和 [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/)。

## 制作与导入

给现有切片命令加上 `--include-video`，每个字幕窗口会同时输出 H.264/AAC MP4、WebP 截图和 MP3。MP4 最多 854 × 480 像素，保持原始比例，文件头位于前端，手机可以边缓冲边播放。每个 ZIP 继续遵守解压后 60 MiB、2,000 项和网页上传 50 MiB 的限制。超过限制时按作品或章节分包。

每部影片可在 `--episodes-manifest` 的条目中指定 `attribution`、`source_url`、`license_url`。生成器把署名和来源保存在每条例句的 `source_meta`，原片内的起止毫秒也保存在此。视频卡可以查看这些信息。

```sh
PYTHONPATH=backend python3.12 -m app.bulk_import --keep-existing-words packs/en-scene-clips.zip
```

导入目标是服务实际使用的 `DATA_DIR`。此选项将视频例句关联到已有公共词，保留其释义、读音与笔记。私有词本和复习记录独立保存。服务器只需要成品，完整影片的下载、切片和转码可在本机完成。
