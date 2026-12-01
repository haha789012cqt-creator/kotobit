# Kotobit 系统架构文档

本文档全面介绍 Kotobit 的整体拓扑、后端核心模块、前端结构、配置方式及单容器部署设计。

---

## 1. 总体拓扑

Kotobit 坚持**「极简单体全栈 + 零外部中间件」**设计：不引入 Redis、MySQL、Elasticsearch 或独立 Nginx，由单个 FastAPI 进程统一提供 API、受权媒体文件与前端 SPA 页面，全部状态收敛在宿主机持久化目录 `/opt/kotobit/data` 中。

```mermaid
flowchart LR
    Browser["浏览器 / 手机端<br/>React 19 SPA"] -->|"HTTP :80 + HttpOnly Cookie"| App["Docker 单容器: kotobit<br/>FastAPI + Uvicorn (1 worker)"]
    App --> Static["/ → frontend/dist<br/>SPA 静态资源"]
    App --> Media["/media/* → /data/media<br/>TTS 缓存 / 私有缩略图 / 切片"]
    App --> API["/api/* → 10 个路由模块"]
    API --> DB[("SQLite 3 WAL + FTS5<br/>/data/kotobit.db")]
    API --> NLP["本地离线 NLP<br/>fugashi + unidic-lite"]
    API --> FSRS["FSRS-5 记忆调度器"]
    API -.->|"按需合成并永久缓存"| TTS["Edge TTS"]
    API -.->|"OpenAI 兼容协议"| LLM["LLM 网关 (文本/视觉)"]
```

### 为什么选择单容器 + SQLite？
- **极低资源占用**：在 2 vCPU / 1.6 GiB RAM 服务器上，承载 **60,740 词 + 94,592 词库关联 + FTS5 全文索引** 后，容器内存常驻仅 **50–60 MiB**，数据库文件 **~69 MB**。
- **备份与迁移零成本**：只需备份 `/opt/kotobit/data/` 目录（单 SQLite 文件 + 媒体缓存）即可完整迁服。
- **查询性能充裕**：WAL 模式支持读写并发，配合 `words_fts` / `examples_fts` 三元组索引与批量干扰项采样，6 万词规模下检索与出题响应均在 **30–60 ms** 内。

---

## 2. 后端架构（`backend/app/`）

后端基于 **Python 3.12 + FastAPI + Pydantic v2**，代码分层清晰：

### 2.1 配置与入口
- **`backend/app/config.py`**（`Settings` 类）：基于 `pydantic-settings` 读取环境变量及 `.env` 文件，统一管理：
  - 服务与存储：`APP_ENV`、`DATA_DIR`、`PORT`
  - 鉴权与管理员：`ADMIN_PHONE`、`ADMIN_PASSWORD`、`SESSION_TTL_DAYS`、`COOKIE_SECURE`
  - 大模型网关：`LLM_BASE_URL`、`LLM_API_KEY`、`LLM_TEXT_MODEL`、`LLM_VISION_MODEL`、`LLM_TIMEOUT_SECONDS`（默认 120s）
  - 默认音色：`TTS_VOICE_EN`、`TTS_VOICE_JA`
- **`backend/app/main.py`**：
  - `create_app()`：组装 FastAPI 实例、挂载 10 个 `/api` 路由、注册 `lifespan` 启动钩子（自动建表、无痛迁移、初始化管理员与默认种子词库）。
  - `MediaFiles`：继承 `StaticFiles`，对 `/media/history/*` 与 `/media/private-clips/*` 执行 Cookie 鉴权防止跨用户越权访问；对 `/media/tts/*` 下发一年不可变缓存头。
  - `FrontendFiles`：托管 Vite 构建产物，自动处理 SPA History 回退，绝不吞掉 `/api` 或 `/media` 404。

### 2.2 核心业务模块
| 模块文件 | 核心职责 |
| :--- | :--- |
| `db.py` | SQLite 连接池配置（`WAL`、`busy_timeout=5000`、`foreign_keys=ON`）、建表 Schema、幂等版本迁移逻辑 |
| `auth.py` | `User` 领域模型、PBKDF2 密码哈希、服务端随机 Token 会话、9 项 RBAC 权限校验依赖 `require_permission(...)`、每日 AI 额度原子占位与失败释放 |
| `schemas.py` | 全站 Pydantic v2 请求/响应契约（前后端数据结构真相源） |
| `catalog.py` | 公共/私有词库可见性 SQL 片段、词条与例句 Upsert、批量组装 `WordDetail`（含例句、词库列表、FSRS 状态与共享助记） |
| `fsrs.py` | 纯 Python 实现的 FSRS-5 间隔记忆算法，输出复习状态跃迁与下次复习间隔预览 |
| `nlp.py` | 英语正则分词与日语 `fugashi + unidic-lite` 离线分词、词元还原与平假名注音 |
| `tts.py` | Edge TTS 异步合成、`SHA-1` 内容寻址落盘、同句并发请求合并去重、临时文件原子重命名防半截损坏音频 |
| `llm.py` | OpenAI 兼容网关调用封装、Markdown 代码块与思考字段剥离、鲁棒 JSON 清洗、以及**两阶段长篇阅读理解生成引擎** |
| `packs.py` / `pack_archive.py` | `kotobit-pack-v1` JSON/ZIP 内容包路径安全校验、防路径穿越/符号链接、原子事务导入与导出 |
| `ai_history.py` | AI 工作台历史记录落库与 320px 私有缩略图文件管理 |
| `bulk_import.py` | 命令行批量高速导入公共词库包（`python -m app.bulk_import`） |
| `import_reading.py` | 命令行幂等导入静态精选阅读文章并自动关联词库词条（`python -m app.import_reading`） |

### 2.3 API 路由模块（`backend/app/routers/`）
- `auth.py`：手机号注册、登录、登出、当前用户信息与额度查询
- `admin.py`：管理员用户管理、自定义角色增删改、权限矩阵与额度覆写
- `decks.py`：词库列表、创建私有词库、删除词库
- `words.py`：词条分页/筛选/FTS 检索、本地快速查词典（`lookup`）、阅读掌握度批量查询（`mastery-batch`）、一键收藏生词本、同汉字/词族关联词推荐、例句全文检索
- `review.py`：FSRS 队列、批量干扰项闯关出题、评分提交、每日学习计划、一键斩词标熟、顽固错题本、90 天打卡热力图与词库进度分析
- `reading.py`：四档篇幅 AI 阅读生成、自定义外部文本导入精读、按需 AI 出题、精选/AI 来源筛选文库、答题判分与持久化
- `ai.py`：文本精译、截图识图翻译、地道纠错、词汇微短文、共享记忆助记卡片、个人 AI 历史管理
- `tts.py` / `nlp.py` / `packs.py`：语音合成与音色列表、离线分词注音、内容包导入导出

---

## 3. 前端架构（`frontend/src/`）

前端采用 **React 19 + TypeScript + Vite 6**，注重编辑部工作室风（Editorial Studio）视觉层次与极低包体积，各功能页采用 `React.lazy` 按需拆包：

- **应用壳层**：
  - `App.tsx`：顶栏与移动端底部导航、基于 `hasPerm()` 的功能入口裁剪、登录守卫、全局语音与假名偏好抽屉。
  - `index.css`：统一色彩变量、排版体系、桌面与移动端响应式断点。
- **核心工具层（`frontend/src/lib/`）**：
  - `api.ts`：强类型 API 客户端、统一中文错误映射、上传前 Canvas 双分辨率图片压缩（1280px 主图 + 320px 缩略图）。
  - `audio.ts`：全局单实例音频控制器（防止多段音频重叠，Edge TTS 异常时自动降级浏览器 SpeechSynthesis）。
  - `settings.ts`：`AppContext` 管理登录态、词库目录、语速/音色/假名开关偏好。
  - `ui.ts`：语言/主题分类/场景标签字典与两级/三级联动筛选工具函数。
- **7 大页面视图（`frontend/src/views/`）**：
  - `VocabView.tsx`：词库训练与浏览、三层联动筛选、词条详情、同源关联词与记忆卡。
  - `ReviewView.tsx`：今日学习计划、90 天热力图与进度、顽固错题本、6 种练习模式与全键盘刷词流。
  - `ReadingView.tsx`：4 档篇幅现场生成、自定义外部文本导入精读、精选/AI 文库分区、三模式整文多角色听读、点词查词典与掌握率统计。
  - `WorkbenchView.tsx`：文本翻译、支持右键粘贴的截图翻译、表达纠错与侧边历史面板。
  - `PacksView.tsx`：内容包导入导出管理。
  - `AdminView.tsx`：用户、角色、权限与每日 AI 额度后台。
  - `AuthView.tsx`：手机号登录与注册页。
- **复用组件（`frontend/src/components/`）**：
  `InteractiveSentence.tsx`（点词发声 + 日语振假名 + 弹窗查词典与掌握度染色）、`SpeakButton.tsx`、`MnemonicCard.tsx`、`ExampleCard.tsx`、`VocabSaveCard.tsx`、`StoryPanel.tsx`、`Ui.tsx`。

---

## 4. 部署与构建约定

由于目标云服务器物理内存为 1.6 GiB（另配 2 GiB Swap），遵循**「本地编译前端、服务器快速打镜像」**流程：
1. 发布脚本从指定 Git 提交提取运行时代码并在本机编译前端。
2. SSH 上传 SHA-256 校验过的运行包，Docker 的构建目录只包含运行时文件。
3. 服务器在线备份 SQLite，在数据库副本上验证候选镜像；正式切换后再次检查服务和镜像 ID。操作命令及失败恢复见 [生产发布说明](deployment.md)。

## 会话与网络中断

账号刷新请求遇到断网或服务暂不可用时，当前页保留已经显示的学习内容并提供重试。退出操作由服务器确认后再返回登录页。若退出请求未获确认，页面保留账号标记，方便在共享设备上判断是否已经退出。

## 移动网络的传输

Vite 构建时为大于等于 1 KiB 的 JavaScript 和 CSS 生成 gzip 版本。客户端接受 gzip 时，静态服务返回对应压缩文件，带内容哈希的静态资源可长期缓存。HTML 入口重新验证，保证发布后能发现新版本。

词库、例句、复习和阅读等 GET 接口对 1 KiB 至 2 MiB 的完整 JSON 响应按客户端支持协商 gzip。压缩在线程池执行，用户数据响应仅允许私有缓存并须重新验证。视频、音频和 HTTP Range 请求保持各自的媒体编码和字节位置。
