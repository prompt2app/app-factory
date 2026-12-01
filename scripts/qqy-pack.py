#!/usr/bin/env python3
"""零代码 export: packs the rebuilt 敲敲云 database into the two downloads (qqy-export.yml).

Usage: qqy-pack.py <app dir> <dump dir> <template dir> <out dir> <slug> <version>
  <app dir>       the version's source (app.json, README.md)
  <dump dir>      qiaoqiaoyun.sql (mysqldump --databases) + qiaoqiaoyun.archive.gz (mongodump --gzip --archive)
  <template dir>  app-factory/qqy-export (docker-compose.yml, init-mongo.js, mongo-restore.sh)
Prints deploy=<zip name> and db=<zip name> (for $GITHUB_OUTPUT).
"""
import json
import os
import sys
import zipfile

app_dir, dump, tpl, out, slug, version = sys.argv[1:7]
os.makedirs(out, exist_ok=True)
try:
    app = json.load(open(os.path.join(app_dir, "app.json"), encoding="utf-8"))
except (OSError, ValueError):
    app = {}
name = str(app.get("name") or slug)
readme = ""
try:
    readme = open(os.path.join(app_dir, "README.md"), encoding="utf-8").read()
except OSError:
    pass

DEPLOY_README = f"""# {name}（敲敲云零代码应用）· 部署包

这是一套完整的敲敲云 2.4.0，数据库里已经包含「{name}」。在一台装了 Docker 的服务器上：

```bash
docker compose up -d
```

首次启动会自动导入 `init/` 里的数据，约 3~5 分钟后打开 `http://<服务器IP>`（手机端 H5：`http://<服务器IP>:8051`）。

| 项目 | 值 |
|---|---|
| 管理员账号 | `admin` |
| 默认密码 | `123456`（**登录后立刻修改**） |
| 系统位置 | 登录后在「应用」里打开「{name}」 |

- 服务器建议 4 核 8G 以上，放行 80 端口（和 8051，如果要手机端）。
- 改端口：`QQY_PORT=8080 docker compose up -d`；改数据库 root 密码：首次启动前设 `MYSQL_ROOT_PASSWORD`。
- 镜像都是敲敲云官方镜像（阿里云 jeecgdocker 仓库），敲敲云免费、可商用（见 https://github.com/jeecgboot/qiaoqiaoyun ）。
- 数据存在 Docker 卷 `mysql-data`、`mongo-data` 里；`docker compose down -v` 会删掉全部数据，谨慎使用。
- `init/` 只在数据卷为空的第一次启动时导入；之后再改 `init/` 不会生效。

## 包里有什么

- `docker-compose.yml`：MySQL、MongoDB、Redis、敲敲云后端（80）、手机端 H5（8051）
- `init/mysql/qiaoqiaoyun.sql`：MySQL 全库（敲敲云自身数据 + 本系统）
- `init/mongo/`：MongoDB 用户初始化和数据（表单视图、按钮等配置）
- `SYSTEM.md`：本系统的说明（工作表、流程、看板）

> 说明：这套数据是按本系统的规格在一套全新的敲敲云上重新搭建后导出的，所以不包含你在线上敲敲云里手动做的改动和录入的业务数据。
"""

DB_README = f"""# {name}（敲敲云零代码应用）· 数据库

给已经自己部署了敲敲云 2.4.0 的人用：用这里的数据库代替官方的 `qiaoqiaoyun.sql`，系统里就带上了「{name}」。

1. **MySQL 8**（会新建/覆盖 `qiaoqiaoyun` 库，请先备份已有数据）：
   ```bash
   mysql -uroot -p --default-character-set=utf8mb4 < qiaoqiaoyun.sql
   ```
   MySQL 需要 `lower_case_table_names=1`、字符集 utf8mb4（和敲敲云官方要求一致）。
2. **MongoDB**（敲敲云用它存表单视图、按钮等配置）：
   ```bash
   mongorestore --gzip --archive=qiaoqiaoyun.archive.gz --nsInclude='qiaoqiaoyun.*' --drop
   ```
   连接串和账号按你的 `application-prod.yml` 里 `spring.data.mongodb.uri` 来（官方默认 `admin/123456`，库 `qiaoqiaoyun`）。
3. 重启敲敲云，用 `admin` / `123456` 登录（**登录后立刻修改密码**），在「应用」里打开「{name}」。

本系统的说明见 `SYSTEM.md`。

> 说明：这套数据是按本系统的规格在一套全新的敲敲云上重新搭建后导出的，所以不包含你在线上敲敲云里手动做的改动和录入的业务数据。
"""


def add(z, arc, path=None, text=None):
    if text is not None:
        z.writestr(arc, text)
    else:
        z.write(path, arc)


deploy = f"{slug}-{version}-qqy-deploy.zip"
root = f"{slug}-qqy"
with zipfile.ZipFile(os.path.join(out, deploy), "w", zipfile.ZIP_DEFLATED) as z:
    add(z, f"{root}/README.md", text=DEPLOY_README)
    add(z, f"{root}/SYSTEM.md", text=readme or f"# {name}\n")
    add(z, f"{root}/docker-compose.yml", os.path.join(tpl, "docker-compose.yml"))
    add(z, f"{root}/init/mysql/qiaoqiaoyun.sql", os.path.join(dump, "qiaoqiaoyun.sql"))
    add(z, f"{root}/init/mongo/01-init-mongo.js", os.path.join(tpl, "init-mongo.js"))
    zi = zipfile.ZipInfo(f"{root}/init/mongo/02-restore.sh")
    zi.external_attr = 0o100755 << 16
    z.writestr(zi, open(os.path.join(tpl, "mongo-restore.sh"), encoding="utf-8").read())
    add(z, f"{root}/init/mongo/qiaoqiaoyun.archive.gz", os.path.join(dump, "qiaoqiaoyun.archive.gz"))

db = f"{slug}-{version}-qqy-db.zip"
root = f"{slug}-qqy-db"
with zipfile.ZipFile(os.path.join(out, db), "w", zipfile.ZIP_DEFLATED) as z:
    add(z, f"{root}/README.md", text=DB_README)
    add(z, f"{root}/SYSTEM.md", text=readme or f"# {name}\n")
    add(z, f"{root}/qiaoqiaoyun.sql", os.path.join(dump, "qiaoqiaoyun.sql"))
    add(z, f"{root}/qiaoqiaoyun.archive.gz", os.path.join(dump, "qiaoqiaoyun.archive.gz"))

print(f"deploy={deploy}")
print(f"db={db}")
