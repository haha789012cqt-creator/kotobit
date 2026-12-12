# Kotobit（言葉 + Bit）

> 看一段日语动画或英语电影，听懂对白、查词，再用间隔复习记住。首页可以免登录试看，登录后可保存词条与学习进度。

---

## 核心特性

- **[PDF 翻译](http://8.133.164.205/#workbench?tab=pdf)**。在原页替换中、英、日文，支持指定页码、术语提示、扫描页框选、逐段校对和原译对照导出。[使用说明](docs/pdf-translation.md)

- **[记忆灯塔](http://8.133.164.205/#today?view=beacon)**。看中文写出之前练过的词，点亮星星。首次独立答对和补练分开统计。首页复习日历会显示未来七天的安排。
- **[错题本](http://8.133.164.205/#review?tab=mistakes)与[私人笔记](http://8.133.164.205/#review?tab=notes)**。跨页挑错词练习、遮住释义自测、查看单词评分记录，写下自己的联想。[操作说明](docs/practice-resume.md#错题本与私人笔记)

- **[今日学习](http://8.133.164.205/#today)与旅行邮局**。登录后从上次停下的题目继续，或先练五个到期词和新词。每天给五个不同的词评分，收一张比特猫寄来的明信片，可以下载或用卡上的词玩回信挑战。[学习规则和使用方法](docs/today.md)
- **[原声电台](http://8.133.164.205/#arcade?mode=radio)**。用日语动画和英语电影对白练习盲听、单句循环和跟读。可以只听收藏或游戏错词，随时回看片段。

- **游戏厅与单词远征**。在六座岛屿听影视原声、选词义、收集宝物，或用配对、拼句和限时快答练习。经验按账号保存，错词可以单独重练。[进入游戏厅](http://8.133.164.205/#arcade) · [玩法与存档](docs/arcade.md)
- **从作品学词**。选择《学生会也有洞！》《葬送的芙莉莲》《药屋少女的呢喃》或《画完这个再去死》，可直接跳到官方预告中核实过的词。能听到的对白和只在画面出现的文字分别标注。[动漫词库与片源](docs/anime-video.md)
- **本站播放的日本动画**。《こうしす！》保留角色日语原声，《太郎的火车》为原版无声动画配了日语场景旁白。例句能循环跟读，整集学习支持续看及按对白跳转。[视频背词](docs/video-learning.md) · [整集学习](docs/episode-library.md)
- **英日分级词库、例句与检索**。按语言、主题和词库筛选，也可搜索词条、读音或反查例句。公共词库按安装的内容包提供，当前数量可从训练页或 `/api/health` 查看。既有大词表的来源、规模与导入方式见[内容包指南](docs/content-packs.md)。
- **点词即读、假名可控、全离线日语 NLP**
  - 集成 `fugashi + unidic-lite` 实现离线日语分词、假名振假名（可全局一键开关）与词元还原；
  - 集成 **Edge TTS** 与 `SHA-1` 内容寻址磁盘缓存，支持男女多声线与倍速朗读，音频合成一次永久复用。
- **看片选义与 FSRS-5 间隔复习**
  - 支持 **看片选义 / 混合闯关 / 听音选义 / 语境填空 / 拼写听写 / 极简闪卡 / 磨耳朵连播**，答错自动本轮回炉并写入按用户隔离的 **FSRS-5** 记忆曲线；
  - 支持 **每日学习计划**、**一键斩词标熟**、**顽固错题本（Leech 急救箱）**、**90 天学习热力图与词库进度面板**、**同汉字/同词族关联联想**，以及 **AI 共享记忆助记卡片**。
- **独立「阅读与听力理解实验室」**
  - **精选文库（真题·原著）与 AI 生成分离维护**：内置高考 / 六级 / 雅思 / JLPT N2–N1 精读范文，以及《老友记》《药屋少女的呢喃》《葬送的芙莉莲》经典剧本对话；
  - **4 档篇幅按需现场生成**：短篇速练 / 中篇精读 / 长篇深度 / **超长考试级**（两阶段精编引擎，支持英语 650–850 词与日语 1,200–1,500 字稳定输出）；
  - **自定义外部文本导入（Paste & Read）**：直接粘贴外刊、轻小说或字幕即可离线标假名、整文连播、点词弹窗查 6 万本地词库并一键收生词，还可按需让 AI 出题；
  - **3 种听读模式**：精读对照 / 看着跟读（0.75x 慢速）/ **纯听力盲听**，支持多角色男女分声线整文连续朗读、答题判分、原文依据段高亮定位与一键同步 FSRS。
- **AI 语言工作台（带独立历史与截图粘贴）**
  - 支持文本语境精译、**右键/Ctrl+V 直接粘贴截图识图翻译**、表达地道纠错、词汇提取一键入库，以及按用户隔离的私有历史与缩略图缓存。
- **轻量多用户隔离与 RBAC 后台**
  - 手机号 + 密码登录注册（scrypt 哈希 + HttpOnly 服务端 Session），支持管理员后台动态创建角色、勾选 9 项细粒度权限、分配每人每日 AI 额度，所有用户的生词本、FSRS 复习进度、AI 历史与阅读记录完全隔离。

---

## 技术栈一览

| 层级 | 选型 | 说明 |
| :--- | :--- | :--- |
| **前端** | React 19 + TypeScript + Vite 6 | 轻量 SPA，按视图懒加载，原生 Context + Hash 路由，零重型框架 |
| **后端** | Python 3.12 + FastAPI + Pydantic v2 | 单进程异步服务，同时托管 `/api/*`、`/media/*` 与前端构建产物 |
| **数据库** | SQLite 3 (WAL + FTS5 Trigram) | 单文件免运维，6 万词 + 全文索引仅占 **~69 MB** |
| **语音与分词** | `edge-tts` + `fugashi` (`unidic-lite`) | 离线日语注音 + 按需合成并永久缓存的 MP3 语音 |
| **AI 接入** | OpenAI 兼容协议（支持 NewAPI / DeepSeek 等） | 文本与视觉模型可独立配置，内置额度占位与失败自动回滚 |
| **部署** | Docker 单容器（`Dockerfile` / `Dockerfile.prebuilt`） | 2 vCPU / 1.6 GiB RAM 云服务器流畅运行，内存常驻 ~50–60 MiB |

---

## 快速开始

### 1. 环境配置
复制环境变量模板并填入管理员初始账号及大模型 API 配置：

```bash
cp .env.example .env
```

核心配置项说明（详见 [backend/app/config.py](backend/app/config.py)）：
- `ADMIN_PHONE` / `ADMIN_PASSWORD`：首次启动自动预置的管理员账号
- `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_TEXT_MODEL` / `LLM_VISION_MODEL`：OpenAI 兼容大模型网关配置
- `DATA_DIR`：SQLite 数据库与媒体缓存持久化目录（Docker 中固定映射到 `/data`）

### 2. 本地开发运行

```bash
# 后端（Python 3.12+）
pip install -r backend/requirements.txt
uvicorn app.main:app --app-dir backend --reload --port 8000

# 前端（Node 20+）
cd frontend && npm install && npm run dev
```

### 3. 生产单容器部署

先在目标主机准备配置和数据目录，在本机通过 SSH 别名发布已提交的版本。

```bash
REMOTE_HOST=kotobit-prod REMOTE_DIR=/opt/kotobit ./scripts/deploy.sh HEAD
```

代理配置、备份位置、健康检查和回退流程见 [生产发布说明](docs/deployment.md)。

### 4. 运行自动化测试

```bash
# 后端单元测试与集成测试
pytest backend/tests -v

# 前端类型检查、构建与契约测试
cd frontend && npm run build && node --test tests/contracts.test.mjs
```

---

## 项目文档导航（`docs/`）

更详细的架构剖析、数据库设计、词库制作与迭代规划已整理至 `docs/` 目录：

- **[学习直达链接](docs/study-links.md)**、**[看片选义](docs/video-quiz.md)**、**[翻译工作台](docs/translation-workbench.md)**
- **[docs/architecture.md](docs/architecture.md)** — 整体系统架构、前后端目录结构、核心类与鉴权/语音/AI 流水线详解
- **[docs/database.md](docs/database.md)** — SQLite 表结构全览、字段说明、用户数据隔离机制与 FTS5/FSRS 索引设计
- **[docs/content-packs.md](docs/content-packs.md)** — `kotobit-pack-v1` 词库包规范、6 万词库来源清单、命令行高速导入词库与静态精选阅读文章指南
- **[docs/roadmap.md](docs/roadmap.md)** — 版本演进记录、对标主流背词软件的产品升级清单与后续规划
