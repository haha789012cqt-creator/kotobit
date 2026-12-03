# 生产发布

发布入口 `scripts/deploy.sh` 接受 Git 提交、分支或标签，默认发布 `HEAD`。本机需要 Git、Bash、Python 3.8+、Node 20+、npm 和 OpenSSH。Linux 主机需要 Bash、Python 3.8+（含 sqlite3）、tar、sha256sum、flock、Docker 和 Compose v2。发布账号须能读线上数据库、使用 Docker 并写入服务目录。

## 连接与发布

沿用当前安装的 `REMOTE_HOST` 和 `REMOTE_DIR`。推荐在本机 SSH 配置中给主机起别名，使用 SSH 密钥或已经配置的认证方式。以下示例使用支持 SOCKS5 的 OpenBSD netcat；将主机和本地代理端口替换为实际值。

```sshconfig
Host kotobit-prod
    HostName your-server.example
    User deploy
    ProxyCommand nc -X 5 -x 127.0.0.1:1080 %h %p
```

```bash
# 使用本机默认 SSH 配置
REMOTE_HOST=kotobit-prod REMOTE_DIR=/opt/kotobit ./scripts/deploy.sh HEAD

# 单独的 SSH 配置文件；HEAD 也可替换为完整提交号或标签
REMOTE_HOST=kotobit-prod ./scripts/deploy.sh -F ~/.ssh/kotobit.conf HEAD
```

`SSH_CONFIG` 也可指定配置文件。首次部署需在主机创建服务目录和生产 `.env`；运行包排除环境文件。已有安装使用当前 Compose 项目、配置、端口和存储挂载，首次部署才会安装提交里的 `docker-compose.yml`。服务和容器名为 `kotobit`，应用标签为 `kotobit:latest`。

## 发布过程

1. 本机对指定提交执行 `git archive`，在临时目录根据该提交的锁文件执行 `npm ci` 和生产构建。本机工作区的未提交代码不会进入发布包。
2. 单次 SSH 连接发送压缩包和 SHA-256 摘要。主机取得发布锁，校验通过后解包。镜像构建上下文包含 `backend/app/`、`backend/seed/`、`backend/requirements.txt`、`frontend/dist/`、`Dockerfile.prebuilt`，以及用于给已安装听力课补齐逐句时间的 `packs/kosys_scene_lessons.json`。Compose 配置在上下文之外，线上媒体和 SQLite 继续使用现有挂载。随前端编译的游客试听素材包含在 `frontend/dist/` 中。
3. 主机为新镜像打上 `kotobit:<完整提交号>` 标签。对于已有数据库，使用 SQLite 在线备份 API 读取包含 WAL 已提交事务的快照，经 `PRAGMA quick_check` 后保存在 `$REMOTE_DIR/backups/pre-*.db`。临时健康检查使用另一份数据库副本。脚本会检查这两份副本的空间，并为对应文件系统留出 128 MiB 余量。
4. 候选容器限制为 512 MiB，只挂载临时数据副本，并在隔离网络内启动。先在该容器内检查真实的 `/api/health`，通过后再切换正式容器。正式服务使用原数据挂载，脚本再次确认容器镜像 ID 和健康响应。切换期间原来的单容器服务会有短暂重启。

## 失败与恢复

传输、构建、备份或候选健康检查失败时，当前在线容器继续工作。切换阶段失败或收到正常终止信号时，脚本用启动前记录的镜像 ID 恢复上一版并检查健康。发生版本变化时，旧镜像还会保留为 `kotobit:previous`。首次发布失败时会清理本次启动的容器。

备份保留在主机上。回退镜像时继续使用当前数据库，保留切换后产生的学习记录。涉及不兼容的数据库迁移时，请结合日志和在线备份另行决定恢复方案。发布前可查看 `df -h`、`docker system df` 和备份目录大小，规划数据库与镜像留存。服务健康检查使用容器内 8000 端口；外部域名、代理和防火墙的行为由既有配置决定。

## 在本机演练

```bash
python -m pytest -q scripts/tests/test_deploy.py
```

演练使用临时 Git 仓库、仍保持打开的 WAL 数据库、模拟的 SSH 和 Docker。覆盖校验损坏的传输、隔离候选失败、正式切换失败或中断后的回退、成功部署、首次部署和误选其他 Compose 目录。

如果读者在发版前已经打开网站，随后第一次进入某个懒加载页面时，旧资源地址可能失效。页面会显示重试入口，顶部导航仍可用。点击「重试」会按当前网址重新加载最新构建。
