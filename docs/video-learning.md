# 视频背词

## 今日一幕

登录后，词汇训练页会从实际安装的公共动漫视频中推荐一幕。点「今日一幕」会打开对应作品与词条，将推荐的片段排在例句最前面。推荐优先使用明确署名的作品原声，只有旁白可用时会标出「旁白」。同一个镜头关联多个词也只占一个推荐位置。

全站按北京时间零点换日。当天的选择保存在数据库中，新增词库不打断当天的学习；片源被移除后会重新选择。查看推荐只请求少量元数据，点击播放后才加载视频，也不会自动给词条评分。

## 免登录试听

首页默认打开日语动画题，可在「试听作品」中选择作品。打开《学生会也有洞！》的分享链接时，会优先展示该作官方预告试听；点击播放后才连接发行方播放器。第一题选自现代日本动画《こうしす！》，听角色接起公司电话。答完后可切换到《太郎的火车》的过桥镜头，练习动作与旁白。还可以切到两道英语电影原声题。「Watch out!」练提醒对方，「Nothing to worry about.」练安慰对方。答题后显示英文原句、中文语义和用法，点击「换一道」切换。游客练习无需账户，也不写入个人复习记录。若本站已经安装这张公共词卡，答题后可以选择「登录后继续学」，登录或注册后直接打开该词。视频在用户点击播放时加载。

## 现代日本动画《こうしす！》

「铁路公司的职场日语」从《こうしす！》六个原版播放单元中截取 87 段角色原声，共 118 个词和表达。片段涵盖接外线、询问来意、协调部门与恢复行车等场景。可以在本机或服务器直接导入 `packs/anime-kosys.zip`。片段提供 MP4、原声音轨、封面、日文、假名和中文译文。片源版本、逐集署名及起止时间保存在例句元数据中。

画面与声音按原版的 CC BY 4.0 使用。© OPAP-JP contributors，Kotobit 节选、转码并配学习译文。第 2 话使用的 Music is VFR 及其他贡献者名单保存在对应例句署名中。[原版授权](https://kosys.opap.jp/introduction/) · [制作团队](https://opap.jp/contributors) · [第 2 话署名](https://opap.jp/contributors/kosys_ep02.html) · [第 3 话署名](https://opap.jp/contributors/kosys_ep03.html)

## 《Sol Levante》的奇幻画面

《Sol Levante》是 Akira Saitoh 执导、Production I.G 与 Netflix 制作的日本动画短片。专属词库 `packs/anime-sol-levante.zip` 取 17 段本作镜头，关联 50 个词和搭配。比如第 69 秒的飞鸟对应「翼を広げる」，第 132 秒的光束对应「一筋の光が差し込む」。每段配原创日语场景旁白、假名和中文，卡片标注为学习旁白。整部 4 分 23 秒的日语场景旁白版保留原有配乐与片尾；学习旁白进入时降低配乐音量，播放器可按 17 个片段跳转，字幕随片播放。

影片使用 Netflix Open Content 的 CC BY 4.0 授权；片源为 Wikimedia Commons 列出的 Alexis Lours 编码版。Kotobit 截取画面并将音轨替换为教学旁白，语音使用名古屋工业大学 / MMDAgent Project Team 的 Mei 音色（CC BY 3.0）。[Netflix 官方素材库](https://opencontent.netflix.com/) · [原片及编码署名](https://commons.wikimedia.org/wiki/File:Sol_Levante.webm) · [影片许可原文](https://s3.amazonaws.com/download.opencontent.netflix.com/SolLevante/creative-commons-attribution-4-intl-public-license.txt) · [Mei 音色声明](https://github.com/r9y9/pyopenjtalk/blob/master/pyopenjtalk/htsvoice/LICENSE_mei_normal.htsvoice)

## 日本动画《太郎的火车》

村田安司 1929 年的《太郎さんの汽車》由真人序幕与动画构成。专属词库 `packs/anime-taro-train.zip` 精选 15 段作品中的动画，42 个词和搭配覆盖汽車、鉄橋、車輪、洗面台等。点「杖をつく」可以看山羊拄着手杖站在座位旁，再跟读旁白里的「杖をついたヤギ」。所有镜头均为本站自托管。原片无声，站内日语旁白为原创场景描述，附假名和中文。卡片提供画面与音色署名、原片时间和作品链接。Wikimedia Commons 的原始文件页将影片标为公有领域。[作品与授权](https://commons.wikimedia.org/wiki/File:Tar%C3%B4-san_no_kisha_(1929).webm) · [Mei 音色声明](https://github.com/r9y9/pyopenjtalk/blob/master/pyopenjtalk/htsvoice/LICENSE_mei_normal.htsvoice)

## 英语电影原声

「英语电影原声 · 看对白学表达」收录 64 个词或短语。55 段独立镜头关联到 73 条词条例句。每段有英文对白、中文翻译、原声音轨与一张封面，多词命中同一镜头时共用文件。完整词库可从仓库的 `packs/en-scene-clips.zip` 导入。

| 作品 | 授权与署名 | 加工 |
| --- | --- | --- |
| *Tears of Steel* | (CC) Blender Foundation ∣ mango.blender.org，CC BY 3.0。[项目授权](https://mango.blender.org/sharing/) | 从含原声的影片中截取 27 段，参考官方英语字幕校正切点，配教学中译 |
| *Elephants Dream* | (c) copyright 2006, Blender Foundation / Netherlands Media Art Institute / www.elephantsdream.org，CC BY 2.5。[项目授权](https://orange.blender.org/blog/creative-commons-license-2/) | 从含原声的影片中截取 28 段，对照语音整理台词并配教学中译 |

素材源自 [Tears of Steel 720p](https://download.blender.org/demo/movies/ToS/tears_of_steel_720p.mov)、[官方英语字幕](https://download.blender.org/demo/movies/ToS/subtitles/TOS-en.srt) 和 [Elephants Dream 720p](https://download.blender.org/ED/elephantsdream-720-h264-st-aac.mov)。详细许可证见 [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) 和 [CC BY 2.5](https://creativecommons.org/licenses/by/2.5/)。

## 在复习中听原声

在「刷题复习」选「听音选义」或「拼写听写」。先听单词发音，如果词条有对应对白，还可以点「听动画原声例句」或「听电影原声例句」。例如练习 *worry about* 时可以听到角色说完整的 “Nothing to worry about.”，答题后能对照台词、中文和作品出处。

「磨耳朵连播」也会在读词之后播放选中的例句。指定作品时优先使用本作录音。可用的原声来自《こうしす！》的 87 段动画对白和两部 Blender 电影的 55 段英语对白，直接复用片段已有的 MP3。

## 日本生活实拍

「日本生活实拍 · 看场景记日语」收录 9 段实拍、29 个词和搭配。地铁进站的一幕可以练「入ってくる」，辨认动作朝说话人一侧移动的方向。涩谷过街、地铁进站、公园划船等画面配原创日语场景描述、假名及中译，便于将「一斉に渡る」「ボートをこぐ」这样的搭配和动作对应起来。每条例句均标明合成旁白。

画面来自 Wikimedia Commons。每段的文件页、作者、具体许可与加工说明可在视频卡的「素材来源」或包内的 `pack.json` 查看。配音由 Open JTalk 使用 Mei 音色合成。音色署名为 © 2009–2013 Nagoya Institute of Technology, Department of Computer Science / MMDAgent Project Team。[音色许可声明](https://github.com/r9y9/pyopenjtalk/blob/master/pyopenjtalk/htsvoice/LICENSE_mei_normal.htsvoice) · [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/)

## 制作与导入

给现有切片命令加上 `--include-video`，每个字幕窗口会同时输出 H.264/AAC MP4、WebP 截图和 MP3。MP4 最多 854 × 480 像素，保持原始比例，文件头位于前端，手机可以边缓冲边播放。每个 ZIP 继续遵守解压后 60 MiB、2,000 项和网页上传 50 MiB 的限制。超过限制时按作品或章节分包。

每部影片可在 `--episodes-manifest` 的条目中指定 `attribution`、`source_url`、`license_url`。生成器把署名和来源保存在每条例句的 `source_meta`，原片内的起止毫秒也保存在此。视频卡可以查看这些信息。

```sh
PYTHONPATH=backend python3.12 -m app.bulk_import --keep-existing-words packs/en-scene-clips.zip packs/ja-scene-clips.zip
```

导入目标是服务实际使用的 `DATA_DIR`。此选项将视频例句关联到已有公共词，保留其释义、读音与笔记。私有词本和复习记录独立保存。服务器只需要成品，完整影片的下载、切片和转码可在本机完成。

更新已有 ZIP 中的同一条例句时，只修改本次 manifest 明确给出的媒体字段。旧包只包含音频时，已存的视频、封面、时长和音频 MIME 都会保留。需要解除某项媒体关联时可将相应路径显式设为 `""`。

学习自己电脑或手机上的视频，可使用[本地视频学词](local-video.md)。

## 离线验收公共影音内容

在仓库根目录执行下列命令。Python 使用后端的测试环境，Node.js 使用支持 TypeScript 类型擦除的版本。FFmpeg 的 `ffprobe` 用于读取仓库内短片及其独立音轨的编码和时长。

```sh
python -m pytest -q -rs backend/tests/test_bundled_media.py
node --test frontend/tests/bundled-official-media.test.mjs frontend/tests/bundled-episode-captions.test.mjs
```

验收会比对已发布 ZIP 的 SHA-256、包内文件的 CRC 和每条媒体引用，并将词条、官方预告词位、角色资料词、整集精选区间及网页可解析的字幕对应起来。短片实际时长允许 120 毫秒的帧舍入和编码填充。替换已审核的 ZIP 时，可在 `packs/` 下用 `shasum -a 256 文件名.zip` 计算新版摘要，核对后更新相应一行。[公开媒体包校验清单](../packs/media-archives.sha256)

整集 MP4 单独分发。若本机已有完整片库，可让测试额外读取本地文件，与各剧集 `sources.json` 中的成品大小、SHA-256 和时长比对。路径应指向包含各词库子目录的 `media/series`。默认测试会列出缺少 ffprobe 或外置整片而跳过的项目。

```sh
KOTOBIT_SERIES_MEDIA=/path/to/media/series python -m pytest -q -rs backend/tests/test_bundled_media.py
```

## 按画面浏览

选中带本站视频的词库后，点「浏览视频片段」。索引按实际视频文件合并，一个镜头涉及多个词时只出现一次。可以用日文、英文、中文释义、读音或台词搜本作；每页先加载封面，展开后使用原片播放器、显示模式和查词。点「本段词条」会回到那张词卡并优先展示刚才的片段。

公共作品的索引可用 `#vocab?deck=anime-kosys&view=scenes` 一类网址分享。私有词库使用登录者自己的可见范围和媒体路径。
