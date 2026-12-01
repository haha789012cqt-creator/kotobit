# 整集看动画学词

在「词汇训练」选择《こうしす！》，「整集学习」按剧情顺序提供六个可直接播放的官方原版剧集或分段。打开某一集才加载视频，收起或切集时会释放播放器并取消未完成的媒体下载。可连续看完整一集，也可从「跳到精选对白」选一句，听到该句时会出现日文、中译和相应词条。开启「循环本句」可反复跟读。播放位置保存在当前设备，按账号和片源区分。

| 版本 | 时长 | 学习片段 | 字幕 |
| --- | --- | ---: | --- |
| 第 1 话 RC3 | 13:48 | 12 | 精选日中、已核日文及中文 |
| 第 2 话修订版 | 26:24 | 20 | 精选日中、全篇日文及中文 |
| 第 3 话 Part 1 | 08:33 | 12 | 精选日中、全篇日文及中文 |
| 第 3 话 Part 2 | 14:18 | 21 | 精选日中、已核日文及中文 23 句 |
| 第 3 话 Part 3 | 16:07 | 12 | 精选日中、已核日文及中文 |
| 第 3 话 Part 4 | 20:05 | 10 | 精选日中、已核日文及中文 13 句 |

第 2 话与第 3 话 Part 1 的完整中文字幕与发行方日文字幕的 383、75 个时间窗逐条对应。可在播放器字幕菜单切换，原字幕中的静默间隙保留。[字幕来源、署名与校验](../packs/series/anime-kosys/translations.json)

Part 2、Part 4 的部分流传字幕与当前发行版时轴不符。播放器将额外核实的单语字幕标为「已核对白」，只覆盖逐句听辨过的时间窗。[逐集核验记录](../packs/series/anime-kosys/verified-captions.json)

六个文件保留原版日语声轨和片尾署名，共约 99 分 15 秒。第 1 话使用权利方明确允许 CC BY 4.0 再发布的 RC3 修订版。画面及声音按原版 CC BY 4.0 发布。© OPAP-JP contributors，Kotobit 转码并配精选教学字幕。第 2 话的单集贡献者及 Music is VFR 署名保存在该集的「本集来源与署名」中。[原版授权](https://kosys.opap.jp/introduction/) · [第 2 话制作名单](https://opap.jp/contributors/kosys_ep02.html) · [第 3 话制作名单](https://opap.jp/contributors/kosys_ep03.html)

## 安装与恢复

1. 先导入 `packs/anime-kosys.zip`。词库及短片可以独立使用。
2. 将 `packs/series/anime-kosys/` 下的封面、字幕及 `episodes.json` 放到服务的 `DATA_DIR/media/series/anime-kosys/`。六个完整 MP4 共约 403 MB，单独保存在服务器同一目录。
3. 重建 MP4 时，在 `sources.json` 找对应剧集的原版下载链接、输入文件字节数、SHA-256、成品名和 FFmpeg 版本。先验证原片 SHA-256，再按下面参数转码。上线时先传视频、封面和字幕，最后原子替换 `episodes.json`。目录接口只列出文件齐全的剧集。

```sh
ffmpeg -nostdin -threads 3 -i original.webm -map 0:v:0 -map 0:a:0 -map_metadata -1 \
  -vf 'scale=-2:720:flags=lanczos,setsar=1' -c:v libx264 -preset veryfast -crf 24 \
  -threads 3 -pix_fmt yuv420p -color_primaries bt709 -color_trc bt709 -colorspace bt709 \
  -fps_mode passthrough -c:a aac -b:a 128k -ar 48000 -ac 2 \
  -metadata:s:a:0 language=jpn -movflags +faststart output.mp4
```

`GET /api/decks/{deck_id}/episodes` 需要词库阅读权限，返回已安装的公共剧集及学习时间点。视频支持 HTTP Range 拖动进度。字幕使用可重新验证的缓存；发布新字幕清单后，播放器使用新版本地址，读者刷新即可看到修订。历史评分、私人词本和个人翻译记录不参与整集素材发布。
