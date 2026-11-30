# 自托管编译机（generate 任务）

只有 `build-app.yml` 里的 `generate` 任务（AI 写代码 + 编译检查）跑在这里；Windows / Mac / 安卓安装包仍在 GitHub 上编。

- 主机：GCP `metal-coil-508211-m0` 项目，`asia-east2-a`（香港）的 `p2a-runner`，e2-standard-4，Ubuntu 24.04 服务器版
- 两个编译机 `p2a-hk-1`、`p2a-hk-2`（标签 `p2a-gen`），每个任务一个全新容器，跑完即销毁
- 环境（Node 22、pnpm 10、Rust + clippy、Tauri 依赖、Claude Code、gh、pandoc…）都在镜像 `p2a-runner:latest` 里
- 编译缓存放在主机 `/srv/p2a/cache`：npm / pnpm / cargo registry 共用，cargo target 两个编译机共用一份（`/srv/p2a/cache/target`；同时编译时 cargo 会短暂排队）

## 对话不断（AI 记得前几轮）

每轮结束时把 Claude Code 的会话（`~/.claude/projects`）存到主机 `/srv/p2a/state/<任务号>.tgz`；下一轮修改开工前取回上一轮的，
用 `claude --continue` 接着同一段对话聊，AI 不用重新读一遍代码，也知道之前为什么这么改。

- 存取服务：`session-store.py`（主机 `/srv/p2a/session-store.py`，systemd `p2a-session-store`），只监听 Docker 网桥 `172.17.0.1:8790`
- 认人不认请求：按来源 IP 找到容器，再问 GitHub 这台编译机此刻在跑哪个任务；每个任务只能取一次、存一次，取发生在 AI 开工前
- 30 天没用的会话自动删除（`/etc/cron.d/p2a-session-clean`）
- 跑在 GitHub 机器上的任务没有这一步，照旧从头读代码

## 开关

仓库变量 `GEN_RUNNER=self` 时用这台主机；删掉这个变量就回到 GitHub 的 ubuntu-24.04：

    gh variable set GEN_RUNNER -R prompt2app/app-factory -b self
    gh variable delete GEN_RUNNER -R prompt2app/app-factory

## 文件

- `Dockerfile`：镜像；`entrypoint.sh`：容器里只跑一个任务就退出
- `run-one.sh`（主机 `/srv/p2a/run-one.sh`）+ `p2a-runner@.service`：systemd 不断起新容器
- 注册信息在主机 `/srv/p2a/runners/<n>/`（只读挂进容器）

## 维护

- 登录：`gcloud compute ssh p2a-runner --zone asia-east2-a --project metal-coil-508211-m0 --tunnel-through-iap`
- 更新镜像（新版 runner / Claude Code，至少每月一次，GitHub 会拒绝太旧的 runner）：
  在主机 `/srv/p2a/build` 里 `docker build --build-arg RUNNER_VERSION=<版本> -t p2a-runner:latest .`，然后 `systemctl restart p2a-runner@1 p2a-runner@2`
- 缓存太大时：`systemctl stop p2a-runner@1 p2a-runner@2 && rm -rf /srv/p2a/cache/target/* && systemctl start ...`
