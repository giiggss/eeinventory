# EE PC Inventory

Eurofins → UL 电脑资产交接内部系统，仅保留两块功能：

- 实验室经理确认页（三个站点专属链接）
- 确认信息汇总页（管理员登录查看、筛选、导出）

## 目录结构

```
app/                 Python 应用（标准库 HTTP Handler + SQLite）
seed/                首次启动数据（284 人名册、AD 导出）
source/              原始数据文件（仅存档，运行时不读取）
wsgi.py              WSGI 入口，支持 URL_PREFIX 子路径部署
ecosystem.config.js  PM2 配置
requirements.txt     waitress
```

## Python 版本

最低支持 **Python 3.10**。提交前建议先做兼容性自查：

```bash
python scripts/check_py310.py
```

脚本会按 Python 3.10 语法解析全部 `.py` 文件，并额外检查 Python 3.12 才允许的 f-string 表达式反斜杠写法；全部通过时退出码为 0。

## 本地运行

不配置 `URL_PREFIX` 时按根路径运行：

```bash
python -m app.server
# http://127.0.0.1:8000
```

使用 WSGI + 子路径：

```bash
pip install -r requirements.txt
URL_PREFIX=/eeinvenotry waitress-serve --listen=127.0.0.1:8000 wsgi:application
# http://127.0.0.1:8000/eeinvenotry
```

环境变量：

| 变量 | 默认值 | 说明 |
|---|---|---|
| `URL_PREFIX` | 空 | 子路径前缀，如 `/eeinvenotry`；请求头 `X-Forwarded-Prefix` 优先，两者都为空则根路径 |
| `DATA_DIR` | `<项目>/data` | SQLite 数据目录，首次启动自动建库并灌入名册 |
| `ACCESS_PASSWORD` | `change-me` | 管理员登录口令，生产环境必须修改 |
| `APP_SECRET` | `dev-secret-please-change` | 会话与链接签名密钥，生产环境必须修改 |
| `TZ_OFFSET` | `8` | 北京时间偏移 |
| `PORT` / `HOST` | `8000` / `0.0.0.0` | 仅 `python -m app.server` 使用 |

前缀优先级：`X-Forwarded-Prefix` > `URL_PREFIX` > 根路径。页面链接、表单 action、重定向、静态资源、CSV 下载链接和 cookie `Path` 都按当前请求前缀生成，因此可以挂到 `/eeinvenotry`、`/foo/bar` 等任意子目录，不需要改代码。

## 服务器部署（PM2 + waitress）

以下示例部署到 `/opt/eeinventory`。

```bash
cd /opt
git clone https://github.com/giiggss/eeinventory.git
cd eeinventory

python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt

mkdir -p data

# 只写敏感值；.env 已被 .gitignore 排除，不会入库
cat > .env <<'EOF'
ACCESS_PASSWORD=替换为共享口令
APP_SECRET=替换为随机长字符串
EOF
chmod 600 .env
# APP_SECRET 可用：openssl rand -hex 32

pm2 start ecosystem.config.js
pm2 save
pm2 startup   # 按提示执行输出的 sudo 命令，实现开机自启
```

说明：

- PM2 以 `venv/bin/waitress-serve --listen=127.0.0.1:8000 --threads=8 wsgi:application` 启动。
- 选择 **waitress** 而不是 gunicorn：纯 Python、无编译依赖，单进程多线程避免多进程同时写 SQLite 导致的锁冲突；内部系统并发低，8 个工作线程足够。若未来并发明显上升，再改用 gunicorn（多 worker 时需注意 SQLite 写锁）。
- `URL_PREFIX=/eeinvenotry`、`DATA_DIR=<项目>/data`、`TZ_OFFSET=8`、`TZ=Asia/Shanghai` 已直接固化在 `ecosystem.config.js` 的 `env` 中，不依赖 shell export，服务器重启 `pm2 resurrect` 也不会退回根路径或错误数据目录。
- 敏感值 `ACCESS_PASSWORD`、`APP_SECRET` 不写死在仓库：优先读取运行时环境变量，其次读取项目根目录的 `.env`。修改 `.env` 后执行 `pm2 startOrRestart ecosystem.config.js --update-env && pm2 save`；只执行 `pm2 restart` 不会重新读取 `.env`。
- 首次启动会自动创建 `DATA_DIR/app.db`，并从 `seed/seed.json` 灌入 284 人名册、从 `seed/ad_export.json` 灌入设备数据。
- 当前生产服务器：代码路径 `/root/eeinventory`，PM2 进程名 `ee-inventory`。若 PM2 需要直接对外监听，把启动参数改为 `--listen=0.0.0.0:8000`；若由本机 nginx 反向代理，保持 `127.0.0.1:8000` 即可。

### 从现有 Docker 卷迁移数据库

先停止旧容器，避免复制到写入中的数据库：

```bash
sudo docker stop ee-pc-inventory

sudo cp /var/lib/docker/volumes/ee-pc-inventory-data/_data/app.db \
        /opt/eeinventory/data/app.db

# 如卷内存在 WAL 文件，一并复制
sudo cp /var/lib/docker/volumes/ee-pc-inventory-data/_data/app.db-wal \
        /opt/eeinventory/data/ 2>/dev/null || true
sudo cp /var/lib/docker/volumes/ee-pc-inventory-data/_data/app.db-shm \
        /opt/eeinventory/data/ 2>/dev/null || true

sudo chown -R "$USER":"$USER" /opt/eeinventory/data
```

新版本启动时会自动执行数据库迁移（补列），不会清空已有数据。

## Nginx 反向代理

```nginx
# 带前缀访问时补一个末尾斜杠，避免相对资源路径问题
location = /eeinvenotry {
    return 301 /eeinvenotry/;
}

# 静态资源可直接由 nginx 提供（alias 末尾必须有斜杠）
location /eeinvenotry/static/ {
    alias /opt/eeinventory/app/static/;
    expires 7d;
    access_log off;
}

location /eeinvenotry/ {
    proxy_pass http://127.0.0.1:8000/;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_set_header X-Forwarded-Prefix /eeinvenotry;
}
```

末尾斜杠注意：

- `proxy_pass http://127.0.0.1:8000/;` 末尾有 `/`，nginx 会把 `/eeinvenotry/` 前缀剥掉再转发；应用优先使用 `X-Forwarded-Prefix` 生成页面链接，其次才用 `URL_PREFIX`。
- 如果写成 `proxy_pass http://127.0.0.1:8000;`（无末尾 `/`），则会把完整路径 `/eeinvenotry/...` 转给应用，应用同样能识别并剥掉前缀；两种方式二选一，不要混用。
- 换挂载目录时只需同步修改 nginx 的 `location`、`alias`、`X-Forwarded-Prefix`，应用无需改代码或重新打包。
- `location /eeinvenotry/static/` 与 `alias` 都必须以 `/` 结尾，否则样式会 404。

健康检查：

```bash
curl -i http://127.0.0.1:8000/eeinvenotry/healthz
```

## 页面

- 管理员汇总：`https://files.cpt.eurofinscn.com/eeinvenotry/summary`
- 管理员链接页：`https://files.cpt.eurofinscn.com/eeinvenotry/lab`
- 实验室经理：三个站点各自 `/eeinvenotry/lab/<token>`，token 由管理员链接页查看

实验室操作人姓名保存在 cookie `lab_operator`，有效期 30 天，Path 跟随前缀（`<前缀>/lab`）；页面右上角「切换操作人」可换人。

## 运维

```bash
pm2 status
pm2 logs ee-inventory
pm2 restart ee-inventory --update-env
pm2 save
```

升级：

```bash
cd /opt/eeinventory
git pull
source venv/bin/activate
pip install -r requirements.txt
pm2 restart ee-inventory --update-env
```
