# Docker 项目在 VPS 一键部署、浏览器访问方案

> 本文件是一份可独立复制的完整实施指南。所有部署脚本、容器配置、环境变量示例、排除规则和回归测试均在本文内提供完整内容，不需要读取原项目的其他部署文件。基于当前项目的实现整理，用于指导其他 Docker 项目迁移到阿里云轻量应用服务器。默认面向个人使用和轻量业务，采用“本地构建、SSH 交付、单机 Compose、浏览器通过公网 IP 访问”的方式。
>
> 本文中的 `120.26.22.130`、`chatdev`、`6400`、工作目录和数据目录是当前项目实例，迁移其他项目时必须替换。本文是实现与操作指南，不代表已经登录目标 VPS 完成验收。

## 阅读与独立使用方式

把这一个 Markdown 文件复制到目标项目根目录，即可让开发者或代码助手依据本文完成改造。正文解释设计和操作，后半部分附上全部参考文件完整内容。正文中的 `deploy/…` 是要在目标项目创建的文件名，不是要求继续访问原项目的链接。

推荐实施顺序：

1. 先阅读第 12、13 节，确认目标项目的运行方式和替换参数。
2. 按第 14 节目录创建文件，使用第 15 节各代码块作为参考实现。也可用第 16 节的可选提取命令生成文件。
3. 按项目实际情况修改 Dockerfile、业务变量白名单、入口和健康接口；完成本地构建与启动验证后再发布。
4. 依照第 9 节配置云防火墙，再运行唯一发布命令并按第 11 节验收。

**完整部署方案不等于完整业务程序。** 本文不会复制 ChatDev 的业务源码、前端页面或成千上万行依赖锁文件。目标项目必须提供自己的源码、依赖清单/锁文件及构建脚本；这些业务输入在第 14 节逐项说明。没有模型功能的项目不需要 ChatDev 的模型密钥。不能把参考 Dockerfile 原样用于任意语言的项目。

## 1. 最终目标和使用体验

第一次准备好服务器、Docker、SSH 和 `.env` 后，在项目根目录执行：

```bash
bash deploy/publish.sh
```

脚本完成：检查服务器 → 本地构建镜像 → 导出压缩包 → SSH 上传 → 加载镜像 → Compose 启动 → 健康检查 → 输出浏览器地址。

当前项目部署成功后的访问地址：

```text
http://120.26.22.130:8080
```

浏览器访问不需要 SSH 隧道。本地终端只负责发布，发布命令结束或关闭终端后，容器仍由 VPS 上的 Docker 运行。

“一键”指后续发布使用一个命令；Docker/Compose 安装、SSH 授权、模型凭据和阿里云防火墙是一次性前提。首次 SSH 连接仍需核对主机指纹；使用密码登录时，服务器检查与上传连接可能分别询问密码。配置 SSH 密钥或 agent 后可减少交互。

## 2. 整体结构

```text
开发电脑（Mac / Linux）
  ├─ 项目源码 + deploy/ + 本地 .env
  ├─ Docker 构建 linux/amd64 镜像
  └─ docker save | gzip → 经 SSH 加密上传
                            ↓
阿里云轻量应用服务器
  ├─ Docker Engine + Docker Compose v2
  ├─ 项目独立部署目录，如 /opt/chatdev
  └─ 一个应用容器
       ├─ Supervisor：管理 Nginx 与后端进程
       ├─ Nginx：静态前端 + API / WebSocket 代理，监听 8080
       ├─ Python 后端：容器内监听 127.0.0.1:6400
       └─ 命名卷：数据库、工作流、上传/生成文件、日志等
                            ↑
浏览器 → VPS 公网 IP:8080 → 云防火墙 → Docker 端口映射 → Nginx
```

当前项目不增加 Redis、独立数据库或镜像仓库。模型通过外部 API 调用，不在 2 GiB VPS 上运行本地大模型。

其他项目若只有一个 HTTP 进程，可以直接让该进程在容器内监听 `0.0.0.0:8080`，无需额外加入 Nginx 和 Supervisor。若业务确实依赖外部数据库，应按其实际依赖设计，不必强行塞进同一个容器。

## 3. 为什么这样实现

| 选择 | 原因 |
| --- | --- |
| 在开发机或 CI 构建 | 小规格 VPS 主要负责运行，避免依赖编译占满内存；服务器不用安装 Node/Python 开发环境 |
| 导出镜像，经 SSH 上传 | 不要求镜像仓库账号；VPS 不必拉取国外基础镜像，但构建机仍需能访问依赖源 |
| 一个最终镜像、一个应用容器 | 适合个人工具，部署、启动和排查路径较短 |
| Compose 管理 | 固定镜像版本、端口、卷、资源限制、健康检查、日志与重启策略 |
| Nginx 同源提供前端和 API | 浏览器使用同一地址，前端不需要硬编码开发机或服务器内部地址 |
| 公网 IPv4 + 8080 | 不依赖域名、证书或 SSH 转发即可访问当前 HTTP 入口 |
| 持久化命名卷 | 普通更新或重建容器时保留业务数据 |

当前 HTTP 入口不加密，项目没有公网账号登录保护。建议在阿里云防火墙只允许自己的公网 IP `/32`；访问者可以调用工作流并消耗模型额度。需要任意网络长期访问时，应另行增加 HTTPS 和访问认证。

### HTTP 方案的适用范围

迁移前先确认项目能否在公网普通 HTTP 下完成全部浏览器功能。摄像头、麦克风、Service Worker，以及部分剪贴板和 Web Crypto 接口（如 `crypto.randomUUID`）通常依赖安全上下文或另有浏览器权限条件。`http://localhost` 的本地开发例外不能推导为公网 IP 的 HTTP 也可用。

依赖这些能力的项目，应采用 HTTPS 入口并按目标浏览器验证，不应照搬本方案的普通 HTTP 地址。防火墙限制来源只能控制访问者，不能提供 HTTPS 所需的浏览器安全上下文。纯页面、常规 API、文件上传和 WebSocket 也应实际验收，不以“首页能打开”代替功能检查。

## 4. 需要准备的环境

### 开发电脑

- Docker 可运行 Linux 镜像，并有足够的构建与磁盘空间。
- Bash、Git、SSH、tar、gzip；脚本兼容 macOS 自带 Bash 3.2。
- ARM Mac 的 Docker 需要支持构建 `linux/amd64` 镜像。
- 能通过 SSH 连接 VPS，能访问构建所需的基础镜像和依赖源。

### 阿里云 VPS

- 当前实现目标为 `x86_64`，与 `linux/amd64` 镜像匹配；部署脚本会检查架构。
- 已安装并启动 Docker Engine，安装支持 `docker compose up --wait` 的 Compose v2。
- SSH 用户有 Docker 操作权限，并能写入部署目录；使用普通用户时不要盲目沿用只有 root 能写的 `/opt` 路径。
- 8080 未被其他业务占用；SSH 和应用端口按需放行。
- 磁盘能容纳镜像压缩包、解压镜像、历史版本与业务数据。当前示例镜像约 1 GiB、压缩包约 621 MiB，实际大小随依赖变化，建议至少预留 4 GiB 再按数据量增加。

当前 VPS 资料为杭州、2 vCPU / 2 GiB 内存 / 40 GiB 磁盘。此配置只作为轻量任务起点，不代表已经通过并发或容量测试。

## 5. 项目文件职责

| 文件 | 职责 | 迁移其他项目时的修改点 |
| --- | --- | --- |
| `deploy/Dockerfile` | 多阶段构建前端和后端，生成最终运行镜像 | 运行时、依赖安装、构建产物、启动方式、权限和健康检查 |
| `deploy/nginx.conf` | 静态页面、前端路由回退、API 和 WebSocket 代理 | 前端目录、后端端口、路由前缀、上传限制、超时 |
| `deploy/supervisord.conf` | 管理容器内多个常驻进程 | 命令、工作目录、退出信号与等待时间 |
| `deploy/compose.yaml` | 单容器运行配置 | 项目名、镜像名、端口、卷、资源和健康检查 |
| `deploy/build.sh` | 清理构建上下文、构建镜像、导出发布包 | 项目名、构建路径、目标架构和排除项 |
| `deploy/publish.sh` | 读取本地配置，串联检查、打包、上传和部署 | 项目变量、应用配置白名单、版本变量、访问地址 |
| `deploy/deploy.sh` | VPS 上加载镜像、启动容器并验证 | 镜像/版本变量、架构、就绪接口和代表性业务请求 |
| `.env.example` | 配置项说明，不存放真实账号或密钥 | SSH 参数及新项目真正需要的业务参数 |
| `.env` | 用户本地真实配置，不提交 Git | SSH 私钥路径、模型等业务凭据 |
| `deploy/tests/test_publish.py` | 模拟 Docker/SSH，检查发布编排与失败中止 | 根据新项目的配置和验收接口调整断言 |

注意：当前生产部署使用 `deploy/Dockerfile` 和 `deploy/compose.yaml`，不是仓库根目录的开发用 Dockerfile/Compose。不要改错文件。

## 6. 镜像和容器的实现要点

### 6.1 多阶段构建

当前 Dockerfile 先用 Node 构建 Vue/Vite 静态前端，再用 Python 3.12 和锁文件安装后端依赖，最后只把运行所需内容复制到最终镜像。前端构建阶段不作为额外容器部署。

依赖安装优先使用 `npm ci`、`uv sync --frozen` 等锁定方式。项目的系统依赖也写入镜像，不要求在 VPS 手动安装 Cairo 等业务依赖。

构建上下文排除 `.git`、`.env*`、虚拟环境、node_modules、缓存和业务数据。本项目根 `.dockerignore` 排除了前端，构建脚本会生成包含前端的临时构建上下文；其他项目必须检查自己的排除规则，不能只复制脚本而不核对目录。

如有非 `.env` 命名的私钥、证书私钥、账号 JSON、备份或凭据文件，也必须加入相应排除规则。`.gitignore` 不等于 `.dockerignore`。

### 6.2 前后端同源与 WebSocket

当前请求关系：

| 浏览器路径 | 容器内处理 |
| --- | --- |
| `/` 及前端页面路由 | Nginx 返回静态页面；SPA 页面刷新回退到 `index.html` |
| `/api/…` | Nginx 转发到 `127.0.0.1:6400` |
| `/ws` | Nginx 转发 WebSocket，带 Upgrade/Connection 头 |
| `/health/ready` | Nginx 转发后端就绪检查 |

前端应使用相对 API 地址，并根据页面协议/地址生成 WebSocket URL。不要把浏览器 API 地址写成 `localhost:6400`：远程浏览器的 localhost 指用户电脑。

有流式响应的项目还需关闭适用路由的代理缓冲、设置合理超时，并实际验证流式与 WebSocket 行为。

### 6.3 进程管理和普通用户权限

Supervisor 在前台作为容器主进程运行，管理前台 Nginx 和后端，配置子进程重启、进程组退出及停止等待时间。Docker 的重启策略负责容器退出后的恢复。

配置文件与静态资源必须允许运行用户读取，业务数据目录归运行用户所有。Nginx 的 PID、代理和临时文件目录放到普通用户可写路径。本项目使用 `/tmp`；仅设置部分临时目录可能仍导致 Nginx 因权限不足启动失败。

`unhealthy` 只代表健康状态异常，并不会单凭该状态自动触发 Docker 重启；子进程异常恢复也不能代替业务健康验证。

### 6.4 公网端口映射

当前 Compose：

```yaml
services:
  app:
    ports:
      - '0.0.0.0:8080:8080'
```

含义为“宿主机所有 IPv4 地址的 8080 → 容器的 8080”。Nginx 在容器内监听 8080。

`127.0.0.1:8080:8080` 只允许通过服务器本机访问，不能实现公网直连。Dockerfile 中的 `EXPOSE 8080` 只是声明信息，不等于发布端口。后端 6400 无需额外映射到公网。

迁移其他项目时，若只修改宿主机端口，容器内部端口和代理不一定需要变；如果修改容器端口，则监听、Compose、健康检查、验收请求及文档都要同步调整。

## 7. 本地配置与凭据

复制示例后编辑本地 `.env`：

```bash
cp .env.example .env
```

当前项目主要配置示例：

```bash
BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
API_KEY='替换为自己的模型密钥'
MAC_ALLOW_UNSAFE_CODE_EXECUTION=0
DEPLOY_HOST=120.26.22.130
DEPLOY_USER=root
DEPLOY_PORT=22
DEPLOY_PATH=/opt/chatdev
DEPLOY_SSH_KEY=~/.ssh/id_ed25519
DEPLOY_VERSION=
```

- 使用密码或 SSH agent 时，`DEPLOY_SSH_KEY` 可以留空。该字段填私钥文件路径，不填私钥内容；SSH 密码不写入 `.env`。
- 当前脚本用 Bash 加载可信的本地 `.env`，配置需使用 Bash 兼容语法；含 `$`、`#` 或空格的值使用单引号。不要加载不可信来源的 `.env`。
- 当前应用配置序列化拒绝值内的单引号和换行；其他项目需要支持这些值时应先改进序列化，不要自行拼接不安全的远程命令。
- `DEPLOY_VERSION` 留空时，发布脚本生成时间戳加 Git 提交号；手动指定时应使用新的唯一标签，不依赖 `latest`。
- `.env.example` 只保留说明与占位值。真实 `.env` 必须被 Git 和镜像构建排除。

`publish.sh` 只把应用配置白名单中的变量写入待上传 `.env`，SSH 参数留在本地。配置通过 SSH 加密传输，远端 `.env` 权限为 `600`；每次发布以本地生成的应用配置**整体替换**远端 `.env`，不是按字段合并。远端手动添加且未进入本地白名单的变量将被删除。

替换前脚本把当时的远端 `.env` 复制为权限 `600` 的 `.env.before-publish`，它只保留最近一次发布前的配置，可能来自一次失败的尝试，不代表上一成功版本。日常修改应在本地 `.env` 完成；如需保留旧项目的远端自定义变量，应先补入本地配置和上传白名单。

这不是托管密钥库：有服务器或 Docker 管理权限的用户仍可读取容器配置。其他项目应自行列出所需业务变量，并同步修改白名单；仅在 `.env.example` 添加字段不会自动使其上传。

无模型依赖的项目应移除 `API_KEY` 的必填检查和相关变量；不要让无关凭据阻挡发布。

## 8. 一键发布流程及失败边界

1. 检查本地工具、必填配置和 Docker。
2. SSH 检查远端架构、Docker、Compose、目录可写性。
3. 本地构建固定架构、固定版本标签的最终镜像。
4. `docker save` 导出镜像并 gzip 压缩，形成 `images.tar.gz`，同时保存 `VERSION`、Compose 和部署脚本。
5. 显式检查构建退出状态、产物存在且非空、版本一致和 gzip 完整性，失败则停止，不能继续上传。
6. 经 SSH 把发布文件和应用 `.env` 上传到远端私有临时目录，传输期间每 5 秒报告镜像接收量。
7. 上传结束后检查文件，再替换部署目录中的配置及发布文件。传输未完成时不会先覆盖正在使用的部署配置。
8. `docker load -i images.tar.gz` 加载镜像，把候选版本写入 `pending-version.env`；此时不改成功版本记录。
9. 校验 Compose，执行 `docker compose --env-file pending-version.env up -d --force-recreate --remove-orphans --wait --wait-timeout 180`，强制应用新端口映射；随后用 Compose port 检查实际绑定必须为 `0.0.0.0:8080`，否则停止并保留旧成功记录。
10. 经 Nginx 请求代表性业务接口。全部通过后，将上一成功记录复制为 `previous-*` 快照，保存本次 `successful-*` 快照并更新 `version.env`，最后输出 `http://DEPLOY_HOST:8080`。

远端部署目录中的状态文件：

| 文件 | 含义 |
| --- | --- |
| `images.tar.gz`、`VERSION`、`compose.yaml`、`deploy.sh`、`.env` | 最近一次交付的文件，不保证对应成功部署 |
| `pending-version.env` | 最近一次已加载镜像后尝试启动的候选版本 |
| `version.env` | 新脚本最近一次通过验收的版本号 |
| `successful-version.env`、`successful-app.env`、`successful-compose.yaml` | 最近一次通过验收的版本、完整应用配置与 Compose 快照 |
| `previous-version.env`、`previous-app.env`、`previous-compose.yaml` | 再前一次成功部署的对应快照；失败尝试不会推进这些记录 |
| `.env.before-publish` | 最近一次替换前的远端 `.env`，只供辅助排查 |

上述配置快照含密钥，保持 `600` 权限，不进入源码或镜像，不贴到日志和聊天中。成功记录的“成功”指本项目自动健康检查和工作流列表请求通过，不代表真实模型请求已经完成。

从旧版脚本升级时，不把历史 `version.env` 自动当成成功快照，因为它可能记录了失败版本。首次使用新脚本前，应在 VPS 备份并核对现有部署目录、镜像及数据；首次验收成功会建立基线，第二次成功后才有完整的 `previous-*` 快照。

当前实现不是原子事务发布，不提供自动回滚、并发发布锁、断点续传或蓝绿切换。配置替换后若加载/启动失败，需检查错误并手动恢复；更新会中断正在运行的请求。一次只运行一条发布命令，发布前等待任务完成。

`gzip -t` 能发现压缩包损坏，但不提供独立的数字签名认证。当前交付信任来自 SSH 主机身份核验与加密通道；不要关闭 SSH 主机校验来省去首次确认。

## 9. 阿里云轻量服务器防火墙设置

本节是一次性操作，不由发布脚本自动修改云控制台。

1. 登录阿里云控制台，进入“轻量应用服务器”。
2. 选择目标地域和实例。当前示例为华东 1（杭州）、`Docker-ngrm`，确认公网 IPv4 为 `120.26.22.130`。
3. 进入实例“防火墙”页面；某些界面入口可能在“安全”下。不是另一个 ECS 实例的安全组。
4. 点击“添加规则”，选择自定义，填写并保存：

   | 字段 | 设置 |
   | --- | --- |
   | 方向（若显示） | 入站 |
   | 协议 | TCP |
   | 端口 | `8080`；若要求起止格式则填 `8080/8080` |
   | 来源 IP / 授权对象 | 访问电脑的公网 IPv4 加 `/32` |
   | 动作（若显示） | 允许 |
   | 备注 | 项目名 + personal access |

5. 保留 SSH 22 或自己配置的 SSH 端口规则，不需要开放所有端口，不需要重启服务器。
6. 在自己的浏览器打开 `http://服务器公网IPv4:8080`，注意不是 HTTPS。

来源 IP 填电脑出口 IP，不填 VPS IP 或电脑的 `192.168.x.x` 内网地址。可以使用控制台“本机 IP”功能，或在本地通过公网 IP 查询工具确认。电脑更换网络/出口 IP 后需更新规则。

来源 `0.0.0.0/0` 意味着所有 IPv4 来源均可访问。当前应用没有登录保护，个人使用建议只放行自己的 IP。若宿主机也有防火墙或自定义 Docker 转发规则，还要检查其配置；Docker 发布端口可能绕过 UFW 的常规入站规则，不能仅靠 UFW 配置来保证来源限制。不要通过关闭整个防火墙或清空 iptables 来排障。

## 10. 数据、资源、日志和恢复

- 每个项目使用独立 Compose 项目名和部署目录，如 `mytool-personal`、`/opt/mytool`。复制项目但保留 `chatdev-personal` 可能操作到原项目，尤其 `--remove-orphans` 会移除同项目名下不在当前声明中的容器。
- 同机部署多个项目时还要分配不同宿主机端口，不能都占用 8080。
- 持久化目录按项目实际写入位置挂载。当前使用 data、workspace、logs、temp、workflows 五个命名卷；不应机械复制到其他项目。
- 当前工作流卷在首次创建时从镜像初始化，后续保留用户修改；新镜像里的内置示例不会自动覆盖已有卷内容。
- 不在生产环境绑定整个源码目录覆盖 `/app`，代码随镜像交付。普通重建不会删除命名卷，禁止为了更新执行 `down -v`。
- 当前内存限额为 1200 MiB、CPU 为 1.5 核，实际生效依赖宿主机 cgroups；其他项目需结合主机总资源调整，并预留系统资源。
- Docker 标准输出日志配置 10 MiB × 3 个文件轮转。应用自己写入日志卷的文件不受 Docker 日志轮转控制，需要单独清理。
- 更新前按需要备份数据库、上传文件和配置。简单项目可停服务后创建磁盘快照，重要文件另存到本机；数据库备份需考虑一致性。
- 恢复时必须同时选择同一组版本、应用配置和 Compose 快照，按下文执行。旧镜像仍需在本机；镜像回退不恢复数据库或业务文件。
- 定期检查磁盘、生成文件、日志及历史镜像；不要自动删除仍需用于回滚的版本。

### 发布失败后的恢复，以及成功版本回退

先停止再次发布，保留错误日志并按需要备份当前部署目录。以下命令在 VPS 的项目目录执行，不运行 `deploy.sh`，避免它按最近交付的 `VERSION` 再次启动失败版本。

如果新发布失败，要恢复最近一次成功部署，先确认下面三个文件和对应镜像均存在：

```bash
cd /opt/chatdev
# 手工核对版本号；不要输出含密钥的 successful-app.env。
cat successful-version.env
# 替换成上一步的实际版本号，确认镜像尚在。
docker image inspect chatdev:实际成功版本号 --format '{{.Id}}'
cp successful-app.env .env
cp successful-compose.yaml compose.yaml
cp successful-version.env version.env
chmod 600 .env version.env

docker compose --env-file version.env config --quiet
docker compose --env-file version.env up -d --remove-orphans --wait --wait-timeout 180
curl --fail --max-time 10 http://127.0.0.1:8080/health/ready
```

再打开浏览器完成代表性业务检查。若此前没有建立成功快照，不能直接执行这些复制命令，需使用自己保留的升级前备份。

如果当前版本已成功，但要主动回退到再前一个成功版本，先核对 `previous-*` 三个文件及旧镜像，将上述复制来源换成 `previous-app.env`、`previous-compose.yaml`、`previous-version.env`。恢复并验收通过后，执行下面命令，使后续发布的成功基线与当前实际版本一致：

```bash
cp .env successful-app.env
cp compose.yaml successful-compose.yaml
cp version.env successful-version.env
chmod 600 successful-app.env successful-compose.yaml successful-version.env
```

恢复期间不要并发发布。`VERSION` 和 `pending-version.env` 可能仍保留最近尝试的候选版本，这是交付/尝试记录，不要把它们当成恢复后的运行版本。以上恢复不改变业务卷；涉及数据库格式变化时，应先确认旧程序兼容性或使用匹配的数据备份。

## 11. 验收与故障定位

按“容器 → 宿主机 → 云防火墙 → 浏览器”的顺序检查，不要只看到容器进程存在就认为上线成功。

在 VPS 的实际部署目录执行：

```bash
cd /opt/chatdev
docker compose --env-file version.env ps
curl --fail --max-time 10 http://127.0.0.1:8080/health/ready
docker compose --env-file version.env logs --tail=100
```

预期为 `healthy`、端口 `0.0.0.0:8080->8080/tcp`，就绪接口返回 `{"status":"ready"}`。其他项目应替换成它真实的健康接口。

然后在自己电脑浏览器验证：首页、页面刷新、一个真实 API 请求、上传/下载，以及应用需要的 WebSocket 或流式响应。若有外部模型或数据库，最后执行一次最小业务请求。验证重建容器后数据仍在，以及容器/服务器重启后的恢复能力。

| 现象 | 优先检查 |
| --- | --- |
| 构建报 `build_options[@]: unbound variable` | Bash 3.2 下不要在 `set -u` 时展开空数组；当前脚本以平台参数初始化非空数组 |
| 构建失败仍进入上传 | 必须同时检查退出码、产物、版本号及压缩包；不能只依赖隐式 `set -e` |
| 第二次密码后没有动静 | 区分认证与上传；当前脚本会显示认证完成和定期接收量，大镜像受本机上行带宽影响 |
| `Permission denied` / Nginx 不启动 | 普通用户对配置、静态文件、PID 和所有临时目录的读写权限 |
| VPS 本机健康请求失败 | 容器启动日志、健康接口、监听端口、资源不足或端口冲突 |
| 本机健康正常，浏览器超时 | 是否仍绑定 127.0.0.1、云防火墙来源 IP、宿主机 Docker 转发规则、客户端网络限制 |
| 页面能开但 API/WS 失败 | 前端是否硬编码 localhost、代理路由、WebSocket Upgrade 头、后端状态 |
| 更新后数据丢失 | 持久化目录挂载是否正确、Compose 项目名是否变化、是否删除过卷 |

当前发布编排回归测试可执行：

```bash
python3 -m unittest discover -s deploy/tests -v
```

这些测试模拟 SSH 和 Docker，覆盖成功编排、慢速上传提示、密钥序列化及构建/产物异常中止；不代替真实 VPS、防火墙、模型和浏览器验收。Python 仅用于这组开发测试，不是运行发布脚本的前提。

## 12. 迁移参数与涉及文件对照

当前脚本没有统一的 `APP_PORT` 或 `PROJECT_NAME` 配置变量；表中是移植时需要修改的位置，不是新增的 `.env` 参数。修改后应检查最终 Compose 渲染结果与浏览器地址是否一致。

| 参数 | 当前值 | 必须同步检查的文件/位置 |
| --- | --- | --- |
| SSH 地址、账号、端口、私钥路径 | `DEPLOY_HOST`、`DEPLOY_USER`、`DEPLOY_PORT=22`、`DEPLOY_SSH_KEY` | 本地 `.env` 和 `.env.example`；只影响发布连接，不是应用端口 |
| VPS 部署目录 | `DEPLOY_PATH=/opt/chatdev` | 本地 `.env`；操作/恢复命令中的目录；目录需可写且项目独立 |
| 镜像名 | `chatdev` | `build.sh` 的 build/save、`compose.yaml` 的 image、镜像排查/恢复命令 |
| Compose 项目名 | `chatdev-personal` | `compose.yaml` 顶层 name；保持同一项目历次发布一致，其他项目用不同名称 |
| 版本变量 | `CHATDEV_VERSION` | `compose.yaml`、`deploy.sh` 所写的版本文件；已存在快照也依赖该名称 |
| 宿主机应用端口 | `8080` | `compose.yaml` 映射左侧、`publish.sh` 访问提示、`deploy.sh` 公网绑定检查、阿里云防火墙及宿主机访问/恢复命令 |
| 容器统一入口端口 | `8080` | Nginx listen（或应用监听）、Compose 映射右侧、Dockerfile EXPOSE/HEALTHCHECK、Compose healthcheck、`deploy.sh` 内部验收请求 |
| 容器内部后端端口 | `6400` | `supervisord.conf` 后端启动参数、`nginx.conf` proxy_pass；无需发布公网 |
| 业务路径与启动方式 | `/app`、`server_main.py` | Dockerfile WORKDIR/COPY/权限、Supervisor command/directory、实际业务写入目录 |
| 静态目录、API/WS 前缀 | 静态产物、`/api/`、`/ws` | 前端构建产物、前端请求地址、Nginx 路由和代理配置 |
| 健康与验收接口 | `/health/ready`、`/api/workflows` | Dockerfile、Compose、`deploy.sh`、回归测试及手工验收命令 |
| 数据卷与运行用户 | data/workspace/logs/temp/workflows、appuser | Compose volumes、Dockerfile 用户/目录权限、备份恢复说明 |
| 业务环境变量 | `API_KEY` 等白名单 | `.env.example`、`publish.sh` 的必填检查/白名单/序列化、应用读取逻辑及测试 |
| 构建架构及排除规则 | `linux/amd64`、`x86_64` | `build.sh`、`publish.sh`/`deploy.sh` 架构检查、Dockerfile 依赖、构建上下文与 `.dockerignore` |

例如只把宿主机入口改为 8090，映射为 `0.0.0.0:8090:8080`：浏览器、防火墙、发布提示、`deploy.sh` 检查所期待的宿主机绑定及宿主机 curl 使用 8090；Nginx、容器内健康检查仍使用 8080；SSH 仍使用 22，内部后端仍使用 6400。四种端口各自独立，不要统一替换。

## 13. 迁移到其他 Docker 项目的实施顺序

1. **确认运行方式**：列出真实的启动命令、端口、构建产物、业务依赖和写入目录。先保证项目能在本地容器中正常运行。
2. **实现生产镜像**：多阶段构建，保留锁文件安装，排除秘密和本机缓存。项目有前后端时用一个入口代理；纯后端无需照搬所有组件。
3. **设置项目隔离**：更换镜像名、Compose 项目名、版本变量、部署目录及宿主机端口，调整数据卷和权限。
4. **移植发布脚本**：复制 `build.sh`、`publish.sh`、`deploy.sh` 后，逐个检查所有项目专用引用，不能只改一个文件。
5. **整理配置**：在 `.env.example` 列出新项目真实需要的变量；移除无关模型密钥必填项，修改远端配置白名单与序列化检查。私钥仅保存本地路径。
6. **调整健康与业务验收**：Dockerfile、Compose、远端脚本、测试中的接口与端口保持一致；选择能证明业务正常的请求。
7. **完成一次性服务器准备**：核对架构、Docker/Compose、目录权限、磁盘、端口和云防火墙来源。
8. **跑一键发布**：确认先构建成功再上传、凭据不回显、有传输进度、失败会停止，成功显示真实浏览器入口。
9. **做更新与恢复验证**：至少执行一次更新、容器重建和数据保留检查，记录如何备份、回退以及排查。
10. **交付操作说明**：明确唯一发布命令、配置位置、一次性前提、访问地址、维护命令与当前验收范围。

移植时建议搜索核对：`chatdev`、`CHATDEV_VERSION`、`120.26.22.130`、`8080`、`6400`、`/app`、`server_main.py`、`/api/workflows`、`/health/ready`、`API_KEY`、`BASE_URL`。这些值的替换应结合含义，不要对源码进行无差别全局替换。

将本方案迁移到新项目后，应以新项目实际文件、服务器和测试结果为准。下面给出全部参考文件的完整源码；无需回到原仓库查找脚本。

## 14. 独立落地所需的完整文件与业务输入

最终在目标项目形成下列目录。第 15 节已包含这里全部部署文件和可选测试的源码：

```text
目标项目根目录/
├── Docker项目在vps一键部署浏览器访问方案.md  # 本文件
├── .env.example                         # 从本文生成，再按项目修改
├── .env                                 # 用户在本地创建，绝不提交或打包
├── .dockerignore                        # 新建或合并，不能误排除构建所需文件
├── .gitignore                           # 新建或合并，不覆盖目标项目原规则
└── deploy/
    ├── Dockerfile
    ├── nginx.conf
    ├── supervisord.conf
    ├── compose.yaml
    ├── build.sh
    ├── publish.sh
    ├── deploy.sh
    └── tests/                           # 可选开发回归测试
        ├── test_publish.py
        └── test_deploy.py
```

### 14.1 参考 Dockerfile 要求的业务输入

| 参考实现的输入 | 来源及移植方式 |
| --- | --- |
| `frontend/package.json`、`frontend/package-lock.json` | 目标前端项目自己提供；`npm ci` 要求两者匹配。用其他包管理器时替换 COPY 和安装命令 |
| `frontend/` 源码、`npm run build`、输出 `dist` | 由目标项目自己的构建脚本提供；调整前端目录和最终静态文件 COPY 路径 |
| `pyproject.toml`、`uv.lock` | 当前 Python 后端使用的业务依赖清单和锁文件；目标项目自行维护，不从 ChatDev 复制整套依赖 |
| `server_main.py`、Python 模块目录 | 替换成目标后端程序及实际启动命令；同步 Supervisor 的工作目录和命令 |
| `/health/ready`、`/api/workflows` | 目标项目实现自己的就绪和最小业务接口，或把所有检查位置改为已有接口 |
| `/app/data` 等目录 | 来自目标项目真实的写入位置；调整挂载及运行用户权限，不创建无意义的业务卷 |

纯 Node、Go、Java 或静态网站项目，应替换对应构建/运行阶段；发布链路仍可使用同样的 build → save → SSH → load → Compose 过程。单进程服务可取消 Nginx/Supervisor并直接监听容器统一入口；同时修改 CMD、代理、健康检查和运行依赖。纯静态网站也应把后端接口验收改为静态资源验收，不能保留不存在的 `/api/workflows`。

### 14.2 自动生成的文件，不需要从其他仓库复制

`images.tar.gz`、`VERSION` 由构建脚本生成；远端 `pending-version.env`、`version.env`、`successful-*`、`previous-*`、`.env.before-publish` 由部署流程生成。私钥、真实 `.env` 和模型密钥由用户本地提供，不出现在本文。

当前参考镜像名、路径和端口是可替换的示例，**复制文件后必须按第 12 节逐项适配**。参考 `.dockerignore` 中的 `/frontend` 排除项由本参考 `build.sh` 在临时上下文中移除；若改为直接 `docker build .`，应调整该排除项，否则前端文件无法进入构建。

## 15. 全部参考文件完整源码

以下各代码块均为完整文件内容，不省略中间实现。迁移前保留目标项目已有文件；对于 `.gitignore`、`.dockerignore`、`.env.example`，应结合目标项目合并规则和配置，不能盲目覆盖。

快照依据：本文件随同提交的部署实现（含公网端口强制重建与实际绑定检查）。后续修改目标项目时，优先保持脚本、配置与说明相互一致；本文不会自动跟随外部仓库变更。

### 15.1 `deploy/Dockerfile`

前后端参考镜像；首先替换业务依赖、路径和运行方式。

<!-- BEGIN FILE: deploy/Dockerfile -->
```dockerfile
# syntax=docker/dockerfile:1
FROM node:24-alpine AS frontend
WORKDIR /web
COPY frontend/package*.json ./
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export NODE_EXTRA_CA_CERTS=/run/secrets/build_ca; fi; \
    npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

FROM python:3.12-slim AS python-builder
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends pkg-config build-essential libcairo2-dev \
    && rm -rf /var/lib/apt/lists/*
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export PIP_CERT=/run/secrets/build_ca; fi; \
    pip install --no-cache-dir uv
ENV UV_PROJECT_ENVIRONMENT=/opt/venv
COPY pyproject.toml uv.lock ./
RUN --mount=type=secret,id=build_ca \
    if [ -f /run/secrets/build_ca ]; then export SSL_CERT_FILE=/run/secrets/build_ca; fi; \
    uv sync --no-cache --frozen

FROM python:3.12-slim
WORKDIR /app
RUN apt-get update && apt-get install -y --no-install-recommends libcairo2 nginx supervisor \
    && rm -rf /var/lib/apt/lists/* \
    && useradd -m appuser
COPY --from=python-builder /opt/venv /opt/venv
COPY . .
COPY --from=frontend /web/dist /usr/share/nginx/html
COPY deploy/nginx.conf /etc/nginx/nginx.conf
COPY deploy/supervisord.conf /etc/supervisor/chatdev.conf
RUN mkdir -p /app/data /app/WareHouse /app/logs /app/temp \
    && chown -R appuser:appuser /app \
    && chmod 644 /etc/nginx/nginx.conf /etc/supervisor/chatdev.conf \
    && chmod -R a+rX /usr/share/nginx/html
ENV PATH="/opt/venv/bin:${PATH}" PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
USER appuser
EXPOSE 8080
HEALTHCHECK --interval=15s --timeout=6s --start-period=30s --retries=8 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health/ready', timeout=5)"
CMD ["/usr/bin/supervisord", "-c", "/etc/supervisor/chatdev.conf"]
```
<!-- END FILE -->

### 15.2 `deploy/nginx.conf`

统一入口与代理；无需代理的单进程项目可以不用此文件。

<!-- BEGIN FILE: deploy/nginx.conf -->
```nginx
worker_processes 1;
pid /tmp/nginx.pid;
error_log /dev/stderr warn;
events { worker_connections 512; }
http {
    include /etc/nginx/mime.types;
    default_type application/octet-stream;
    access_log /dev/stdout;
    client_body_temp_path /tmp/client_body;
    proxy_temp_path /tmp/proxy;
    fastcgi_temp_path /tmp/fastcgi;
    uwsgi_temp_path /tmp/uwsgi;
    scgi_temp_path /tmp/scgi;
    map $http_upgrade $connection_upgrade {
        default upgrade;
        '' close;
    }
    server {
        listen 8080;
        server_name _;
        client_max_body_size 100m;
        root /usr/share/nginx/html;
        location / { try_files $uri $uri/ /index.html; }
        location ~ ^/(api/|ws(?:/|$)|health(?:/|$)) {
            proxy_pass http://127.0.0.1:6400;
            proxy_http_version 1.1;
            proxy_set_header Host $host;
            proxy_set_header Upgrade $http_upgrade;
            proxy_set_header Connection $connection_upgrade;
            proxy_buffering off;
            proxy_read_timeout 3600s;
        }
    }
}
```
<!-- END FILE -->

### 15.3 `deploy/supervisord.conf`

多进程管理；必须与 Dockerfile 的 CMD 及后端路径匹配。

<!-- BEGIN FILE: deploy/supervisord.conf -->
```ini
[supervisord]
nodaemon=true
pidfile=/tmp/supervisord.pid
logfile=/dev/null
logfile_maxbytes=0

[program:backend]
command=/opt/venv/bin/python server_main.py --host 127.0.0.1 --port 6400
directory=/app
autorestart=true
startsecs=3
stopasgroup=true
killasgroup=true
stopwaitsecs=25
stdout_logfile=/dev/stdout
stdout_logfile_maxbytes=0
stderr_logfile=/dev/stderr
stderr_logfile_maxbytes=0

[program:nginx]
command=/usr/sbin/nginx -g "daemon off;"
autorestart=true
startsecs=3
stopasgroup=true
killasgroup=true
stopsignal=QUIT
stopwaitsecs=10
stdout_logfile=/dev/stdout
stdout_logfile_maxbytes=0
stderr_logfile=/dev/stderr
stderr_logfile_maxbytes=0
```
<!-- END FILE -->

### 15.4 `deploy/compose.yaml`

Compose 项目隔离、端口、卷与资源配置。

<!-- BEGIN FILE: deploy/compose.yaml -->
```yaml
name: chatdev-personal
services:
  app:
    image: chatdev:${CHATDEV_VERSION:?Run deploy.sh first}
    env_file: .env
    restart: unless-stopped
    ports: ['0.0.0.0:8080:8080']
    stop_grace_period: 40s
    mem_limit: 1200m
    cpus: 1.5
    volumes:
      - data:/app/data
      - workspace:/app/WareHouse
      - logs:/app/logs
      - temp:/app/temp
      - workflows:/app/yaml_instance
    healthcheck:
      test: [CMD, python, -c, "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health/ready', timeout=5)"]
      interval: 15s
      timeout: 6s
      retries: 8
      start_period: 30s
    logging:
      driver: json-file
      options: {max-size: 10m, max-file: '3'}
volumes:
  data:
  workspace:
  logs:
  temp:
  workflows:
```
<!-- END FILE -->

### 15.5 `deploy/build.sh`

本地构建并导出完整发布包；保持与 Dockerfile、排除规则一致。

<!-- BEGIN FILE: deploy/build.sh -->
```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
version="${1:-$(git rev-parse --short=12 HEAD)}"
[[ "$version" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]] || { echo 'Invalid version'; exit 1; }
out="${2:-/tmp/chatdev-release-$version}"
mkdir -p "$out"
# Use a clean context; the root development ignore file excludes frontend.
context=$(mktemp -d)
trap 'rm -rf "$context"' EXIT
tar --exclude=.git --exclude=.venv --exclude=node_modules --exclude=dist --exclude='.env*' --exclude=.uv-cache --exclude=data --exclude=WareHouse --exclude=temp --exclude=logs --exclude=__pycache__ --exclude=.pytest_cache -cf - . | tar -C "$context" -xf -
sed '\|^/frontend$|d' .dockerignore > "$context/.dockerignore"
# Bash 3.2 (macOS) treats an empty array as unset under set -u.
build_options=(--platform linux/amd64)
if [[ -n "${BUILD_CA_BUNDLE:-}" ]]; then
  build_options+=(--secret "id=build_ca,src=$BUILD_CA_BUNDLE")
fi
docker build "${build_options[@]}" -f "$context/deploy/Dockerfile" -t "chatdev:$version" "$context"
docker save "chatdev:$version" | gzip > "$out/images.tar.gz"
cp deploy/compose.yaml deploy/deploy.sh "$out/"
printf '%s\n' "$version" > "$out/VERSION"
echo "Release prepared: $out"
```
<!-- END FILE -->

### 15.6 `deploy/publish.sh`

唯一发布入口；应用配置白名单、项目参数和提示地址都在这里。

<!-- BEGIN FILE: deploy/publish.sh -->
```bash
#!/usr/bin/env bash
# The local .env is trusted, Bash-compatible configuration; never enable xtrace.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ -f .env ]] || { echo 'Copy .env.example to .env and fill in deployment settings.' >&2; exit 1; }
set -a
source .env
set +a
: "${DEPLOY_HOST:?Set DEPLOY_HOST in .env}"
: "${DEPLOY_USER:?Set DEPLOY_USER in .env}"
: "${API_KEY:?Set API_KEY in .env}"
DEPLOY_PORT=${DEPLOY_PORT:-22}
DEPLOY_PATH=${DEPLOY_PATH:-/opt/chatdev}
[[ "$DEPLOY_HOST" =~ ^[a-zA-Z0-9][a-zA-Z0-9.-]*$ && "$DEPLOY_USER" =~ ^[a-zA-Z_][a-zA-Z0-9_-]*$ ]] || { echo 'Invalid SSH host/user'; exit 1; }
[[ "$DEPLOY_PORT" =~ ^[0-9]+$ ]] && (( DEPLOY_PORT > 0 && DEPLOY_PORT < 65536 )) || { echo 'Invalid SSH port'; exit 1; }
[[ "$DEPLOY_PATH" =~ ^/[a-zA-Z0-9_./-]+$ && "$DEPLOY_PATH" != / && "$DEPLOY_PATH" != *..* ]] || { echo 'DEPLOY_PATH must be an absolute path without spaces or ..'; exit 1; }
[[ "$API_KEY" != sk-your-openai-api-key-here ]] || { echo 'Replace the example API_KEY'; exit 1; }
for tool in docker ssh tar gzip git; do command -v "$tool" >/dev/null || { echo "Missing tool: $tool"; exit 1; }; done
docker info >/dev/null
ssh_options=(-p "$DEPLOY_PORT" -o ConnectTimeout=15 -o ServerAliveInterval=15 -o ServerAliveCountMax=4)
if [[ -n "${DEPLOY_SSH_KEY:-}" ]]; then
  identity=${DEPLOY_SSH_KEY/#\~/$HOME}
  [[ -f "$identity" ]] || { echo 'DEPLOY_SSH_KEY does not exist'; exit 1; }
  ssh_options+=(-i "$identity" -o IdentitiesOnly=yes)
fi
target="$DEPLOY_USER@$DEPLOY_HOST"
echo '1/3 Checking VPS access and Docker...'
ssh "${ssh_options[@]}" "$target" "set -eu; test \"\$(uname -m)\" = x86_64; docker info >/dev/null; docker compose version; mkdir -p '$DEPLOY_PATH'; test -w '$DEPLOY_PATH'"
version=${DEPLOY_VERSION:-$(date -u +%Y%m%dT%H%M%SZ)-$(git rev-parse --short=8 HEAD)}
release=$(mktemp -d)
trap 'rm -rf "$release"' EXIT
umask 077
# Forward only application settings. SSH configuration stays on the local machine.
: > "$release/.env"
BASE_URL=${BASE_URL:-https://dashscope.aliyuncs.com/compatible-mode/v1}
MAC_ALLOW_UNSAFE_CODE_EXECUTION=${MAC_ALLOW_UNSAFE_CODE_EXECUTION:-0}
for name in BASE_URL API_KEY MAC_ALLOW_UNSAFE_CODE_EXECUTION SERPER_DEV_API_KEY JINA_API_KEY GEMINI_API_KEY MEM0_API_KEY; do
  value=${!name:-}
  [[ -n "$value" ]] || continue
  [[ "$value" != *"'"* && "$value" != *$'\n'* && "$value" != *$'\r'* ]] || { echo "Unsupported quote/newline in $name"; exit 1; }
  printf "%s='%s'\n" "$name" "$value" >> "$release/.env"
done
echo '2/3 Building and packaging image locally...'
if bash deploy/build.sh "$version" "$release"; then
  :
else
  status=$?
  echo 'Build failed; upload and deployment cancelled.' >&2
  exit "$status"
fi
# Check artifacts as well as exit status: an incomplete package must never
# open another SSH connection or overwrite the deployed files.
for artifact in images.tar.gz VERSION compose.yaml deploy.sh; do
  [[ -s "$release/$artifact" ]] || { echo "Build output missing: $artifact; deployment cancelled." >&2; exit 1; }
done
[[ "$(cat "$release/VERSION")" == "$version" ]] || { echo 'Build version mismatch; deployment cancelled.' >&2; exit 1; }
gzip -t "$release/images.tar.gz" || { echo 'Invalid image archive; deployment cancelled.' >&2; exit 1; }
image_bytes=$(wc -c < "$release/images.tar.gz")
echo "3/3 Uploading over SSH and deploying (image: $((image_bytes / 1048576)) MiB)..."
echo 'After SSH authentication, transfer progress will appear every 5 seconds.'
# Extract in a private staging directory; incomplete transfers do not overwrite config.
tar -C "$release" -cf - images.tar.gz VERSION compose.yaml deploy.sh .env |
  ssh "${ssh_options[@]}" "$target" "set -eu; umask 077; cd '$DEPLOY_PATH'; stage=\$(mktemp -d .upload.XXXXXX); watcher=; trap 'if [ -n \"\$watcher\" ]; then kill \"\$watcher\" 2>/dev/null || :; fi; rm -rf \"\$stage\"' EXIT; echo 'SSH authenticated. Receiving image archive...'; (while sleep 5; do if [ -f \"\$stage/images.tar.gz\" ]; then received=\$(wc -c < \"\$stage/images.tar.gz\"); echo \"Received \$((received / 1048576)) / $((image_bytes / 1048576)) MiB\"; else echo 'Receiving archive headers...'; fi; done) & watcher=\$!; tar -xf - -C \"\$stage\"; kill \"\$watcher\" 2>/dev/null || :; wait \"\$watcher\" 2>/dev/null || :; watcher=; echo 'Upload complete. Starting remote deployment...'; for f in images.tar.gz VERSION compose.yaml deploy.sh .env; do test -f \"\$stage/\$f\"; done; if [ -f .env ]; then cp .env .env.before-publish; chmod 600 .env.before-publish; fi; cp \"\$stage/.env\" .env.next; chmod 600 .env.next; mv .env.next .env; mv \"\$stage/images.tar.gz\" \"\$stage/VERSION\" \"\$stage/compose.yaml\" \"\$stage/deploy.sh\" .; bash deploy.sh"
printf '\nDeployment complete. Open http://%s:8080 in your browser.\n' "$DEPLOY_HOST"
echo 'Allow TCP 8080 in the Alibaba Cloud firewall for your client IP (see deploy/README-zh.md).'
echo 'This HTTP endpoint has no login protection; restrict firewall sources to trusted IPs.'
```
<!-- END FILE -->

### 15.7 `deploy/deploy.sh`

远端部署与成功快照管理；不能只复制镜像启动命令而省略失败检查。

<!-- BEGIN FILE: deploy/deploy.sh -->
```bash
#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
docker info >/dev/null
docker compose version >/dev/null
[[ "$(uname -m)" == x86_64 ]] || { echo 'This bundle requires an x86_64 VPS'; exit 1; }
if [[ ! -f .env ]]; then
  umask 077
  read -r -p 'Model API base URL [https://dashscope.aliyuncs.com/compatible-mode/v1]: ' base
  read -r -s -p 'Model API key: ' key; echo
  [[ -n "$key" ]] || { echo 'API key required'; exit 1; }
  # Single-quoted dotenv values are literal; reject quote/newline input.
  [[ "$key$base" != *"'"* && "$key$base" != *$'\n'* && "$key$base" != *$'\r'* ]] || exit 1
  printf "BASE_URL='%s'\nAPI_KEY='%s'\nMAC_ALLOW_UNSAFE_CODE_EXECUTION=0\n" "${base:-https://dashscope.aliyuncs.com/compatible-mode/v1}" "$key" > .env
  unset key
fi
version=$(cat VERSION)
[[ "$version" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]] || exit 1
echo 'Loading image into Docker (this may take several minutes)...'
docker load -i images.tar.gz
# Test the candidate without overwriting the last successful version record.
umask 077
printf 'CHATDEV_VERSION=%s\n' "$version" > pending-version.env
docker compose --env-file pending-version.env config --quiet
echo 'Starting container and waiting for health checks...'
docker compose --env-file pending-version.env up -d --force-recreate --remove-orphans --wait --wait-timeout 180
published=$(docker compose --env-file pending-version.env port app 8080)
if [[ "$published" != '0.0.0.0:8080' ]]; then
  echo "Public port check failed: expected 0.0.0.0:8080, got $published" >&2
  exit 1
fi
echo "Public HTTP port verified: $published (no SSH tunnel required)"
docker compose --env-file pending-version.env exec -T app python -c "import urllib.request,json; r=json.load(urllib.request.urlopen('http://127.0.0.1:8080/api/workflows')); assert isinstance(r['workflows'],list); print('Workflow API proxy OK')"
# Only a fully validated deployment can advance successful/previous snapshots.
# Keep application config and Compose together with the image version.
if [[ -f successful-version.env ]]; then
  cp successful-version.env previous-version.env
  cp successful-app.env previous-app.env
  cp successful-compose.yaml previous-compose.yaml
  chmod 600 previous-version.env previous-app.env previous-compose.yaml
fi
cp .env successful-app.env
cp compose.yaml successful-compose.yaml
cp pending-version.env successful-version.env
cp pending-version.env version.env
chmod 600 successful-*.env successful-compose.yaml
echo 'Deployment health checks passed.'
```
<!-- END FILE -->

### 15.8 `.env.example`

配置说明和占位值；用户复制为本地 .env 后填写真实值。

<!-- BEGIN FILE: .env.example -->
```bash
# ============================================================================
# LLM Provider Configuration
# ============================================================================
# BASE_URL and API_KEY are the standard configurations for model call authentication.
# These variables support OpenAI, Gemini, LM Studio, Ollama, and other providers.

BASE_URL=https://api.openai.com/v1
API_KEY=sk-your-openai-api-key-here

# Disabled by default. Enable only for trusted workflows; this is not a sandbox.
# Covers Python nodes, code_save_and_run, execute_code, uv tools, Manim, and local MCP.
# Set in the server environment; workflow vars and tool env overrides cannot enable it.
MAC_ALLOW_UNSAFE_CODE_EXECUTION=0

# Example BASE_URL values:
# - OpenAI:    https://api.openai.com/v1
# - Gemini:    https://generativelanguage.googleapis.com
# - LM Studio: http://localhost:1234/v1
# - Ollama:    http://localhost:11434/v1

# ============================================================================
# Optional: Web Search and Reading Tools
# ============================================================================

# SERPER_DEV_API_KEY=your-serper-api-key-here
# Get from: https://serper.dev

# JINA_API_KEY=your-jina-api-key-here
# Get from: https://jina.ai

# ============================================================================
# One-command VPS deployment: bash deploy/publish.sh
# ============================================================================
# Copy this file to the repository root as .env. It is loaded by Bash:
# quote values containing spaces, $ or # with single quotes. Never commit .env.
# Set API_KEY and BASE_URL above to your real model provider configuration.
# Publishing REPLACES the remote app .env with the local allowlisted settings.
# Keep app configuration here; remote-only additions are not merged.
# Bailian example: BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
# App URL after deployment: http://DEPLOY_HOST:8080 (no SSH tunnel).
# Allow inbound TCP 8080 from your trusted client IP in the VPS firewall.
# HTTP is unencrypted and the app has no public login screen.
DEPLOY_HOST=120.26.22.130
DEPLOY_USER=root
DEPLOY_PORT=22
# Absolute remote directory, writable by DEPLOY_USER; no spaces.
DEPLOY_PATH=/opt/chatdev
# Optional local SSH private key PATH, NOT its contents. Empty uses SSH agent/config.
# Supports ~/.ssh/... . Password authentication can prompt via SSH;
# do not put your SSH password or private key contents in this file.
DEPLOY_SSH_KEY=
# Optional unique image tag; empty generates timestamp + Git commit automatically.
DEPLOY_VERSION=
# Optional trusted certificate bundle for builds behind a corporate proxy.
# BUILD_CA_BUNDLE=/path/to/trusted-ca-bundle.crt
# Prerequisites: local Docker (linux/amd64 builds), Bash, Git, SSH, tar, gzip;
# VPS: x86_64, Docker + Compose v2 with `up --wait`, SSH user has Docker permission.
# Docker/Compose installation and SSH credentials are a one-time prerequisite.
```
<!-- END FILE -->

### 15.9 `.dockerignore`

当前完整构建排除规则；移植时必须核对新项目所需构建文件。

<!-- BEGIN FILE: .dockerignore -->
```text
.git
.gitignore
.gitattributes

*.pyc
.DS_Store
Thumbs.db
.idea/
.vscode/
__pycache__/
.venv/
env/
venv/
.uv-cache
.env
.env.*

node_modules/
WareHouse/
data/
temp/
logs

/frontend
README*
compose.yml
Dockerfile
```
<!-- END FILE -->

### 15.10 `.gitignore`

当前 Git 排除规则；与目标项目原规则合并，至少排除真实 .env。

<!-- BEGIN FILE: .gitignore -->
```text
# Python
__pycache__/
*.pyc

# Virtual environments
.venv/
venv/
env/

# uv
.uv-cache/

# IDEs
.idea/
.vscode/
frontend/.vscode/

# OS
.DS_Store

# Environment
.env

# Project Specific
logs/
node_modules/
data/
temp/
WareHouse/
```
<!-- END FILE -->

### 15.11 `deploy/tests/test_publish.py`

可选开发测试：模拟 SSH/Docker，检查发布编排和传输失败边界。

<!-- BEGIN FILE: deploy/tests/test_publish.py -->
```python
"""Exercise publishing without real SSH, credentials, or image builds.

Run: python3 -m unittest discover -s deploy/tests -v
Set CHATDEV_TEST_BASH to an alternate Bash executable/wrapper to test older Bash.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class PublishTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="chatdev-publish-")
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        source = Path(__file__).resolve().parents[1]
        shutil.copytree(source, self.repo / "deploy")
        shutil.copy(source.parent / ".dockerignore", self.repo / ".dockerignore")
        self.bin = self.root / "bin"
        self.bin.mkdir()
        self.remote = self.root / "remote"
        self.log = self.root / "calls"
        self.executable("docker", '''echo "$1" >> "$CALLS"
if [[ "$1" == build && "${FAIL_BUILD:-}" == 1 ]]; then exit 42; fi
if [[ "$1" == save ]]; then printf 'test-image'; fi
if [[ "$1" == compose && "$*" == *" port app 8080" ]]; then echo 0.0.0.0:8080; fi
''')
        self.executable("ssh", '''echo ssh >> "$CALLS"
bash -c "${!#}"
''')
        self.executable("git", "printf 'test-commit\\n'\n")
        (self.repo / ".env").write_text(
            f"DEPLOY_HOST=example.test\nDEPLOY_USER=tester\nDEPLOY_PATH={self.remote}\n"
            "DEPLOY_VERSION=test-release\nBASE_URL=https://example.test/v1\n"
            "API_KEY='test-$literal#key'\n"
        )
        self.env = dict(os.environ, PATH=str(self.bin) + ":" + os.environ["PATH"],
                        CALLS=str(self.log))

    def executable(self, name, script):
        path = self.bin / name
        path.write_text("#!/usr/bin/env bash\nset -eu\n" + script)
        path.chmod(0o755)

    def publish(self, **env):
        return subprocess.run(
            [os.environ.get("CHATDEV_TEST_BASH", "bash"), "deploy/publish.sh"],
            cwd=self.repo, env=dict(self.env, **env), capture_output=True, text=True,
        )

    def test_success_preserves_literal_secret_and_filters_settings(self):
        self.remote.mkdir()
        (self.remote / ".env").write_text("API_KEY=old-test-key\nREMOTE_ONLY=old-value\n")
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual((self.remote / ".env").read_text(),
                         "BASE_URL='https://example.test/v1'\n"
                         "API_KEY='test-$literal#key'\nMAC_ALLOW_UNSAFE_CODE_EXECUTION='0'\n")
        self.assertEqual((self.remote / ".env").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.remote / ".env.before-publish").read_text(),
                         "API_KEY=old-test-key\nREMOTE_ONLY=old-value\n")
        self.assertEqual((self.remote / ".env.before-publish").stat().st_mode & 0o777, 0o600)
        self.assertEqual((self.remote / "VERSION").read_text().strip(), "test-release")
        self.assertFalse(list(self.remote.glob(".upload.*")))
        self.assertNotIn("test-$literal#key", result.stdout + result.stderr)
        self.assertIn("SSH authenticated. Receiving image archive", result.stdout)
        self.assertIn("Upload complete. Starting remote deployment", result.stdout)
        self.assertIn("Open http://example.test:8080 in your browser", result.stdout)
        self.assertNotIn("ssh -N", result.stdout)

    def test_slow_upload_reports_progress(self):
        # Simulate a slow receiver without credentials or network access.
        self.executable("tar", '''if [[ "$1" == -xf ]]; then
  : > "$4/images.tar.gz"
  sleep 6
fi
PATH="${PATH#*:}"
exec tar "$@"
''')
        result = self.publish()
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("Received 0 / 0 MiB", result.stdout)
        self.assertFalse(list(self.remote.glob(".upload.*")))

    def assert_no_upload(self, result):
        self.assertNotEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(self.log.read_text().splitlines().count("ssh"), 1)
        self.assertFalse((self.remote / "VERSION").exists())

    def test_failed_build_never_uploads(self):
        result = self.publish(FAIL_BUILD="1")
        self.assertEqual(result.returncode, 42, result.stdout + result.stderr)
        self.assert_no_upload(result)

    def test_successful_exit_without_artifacts_never_uploads(self):
        (self.repo / "deploy/build.sh").write_text("#!/usr/bin/env bash\nexit 0\n")
        result = self.publish()
        self.assert_no_upload(result)
        self.assertIn("Build output missing", result.stderr)

    def test_corrupt_archive_never_uploads(self):
        (self.repo / "deploy/build.sh").write_text('''#!/usr/bin/env bash
printf '%s\\n' "$1" > "$2/VERSION"
for name in compose.yaml deploy.sh images.tar.gz; do printf broken > "$2/$name"; done
''')
        result = self.publish()
        self.assert_no_upload(result)
        self.assertIn("Invalid image archive", result.stderr)


if __name__ == "__main__":
    unittest.main()
```
<!-- END FILE -->

### 15.12 `deploy/tests/test_deploy.py`

可选开发测试：检查连续发布失败后成功版本与配置快照仍保留。

<!-- BEGIN FILE: deploy/tests/test_deploy.py -->
```python
"""Verify successful release records survive failed deployment attempts."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


class DeployTests(unittest.TestCase):
    def test_failures_preserve_last_successful_image_and_configuration(self):
        with tempfile.TemporaryDirectory(prefix='chatdev-deploy-') as directory:
            root = Path(directory)
            shutil.copy(Path(__file__).resolve().parents[1] / 'deploy.sh', root)
            binary = root / 'bin'
            binary.mkdir()
            docker = binary / 'docker'
            docker.write_text('''#!/usr/bin/env bash
set -eu
if [[ "$1" == load && "${FAIL_STAGE:-}" == load ]]; then exit 41; fi
if [[ "$1" == compose && "$*" == *" up "* && "${FAIL_STAGE:-}" == startup ]]; then exit 42; fi
if [[ "$1" == compose && "$*" == *" port app 8080" ]]; then
  if [[ "${FAIL_STAGE:-}" == binding ]]; then echo 127.0.0.1:8080; else echo 0.0.0.0:8080; fi
fi
if [[ "$1" == compose && "$*" == *" exec "* && "${FAIL_STAGE:-}" == health ]]; then exit 43; fi
''')
            docker.chmod(0o755)
            env = dict(os.environ, PATH=str(binary) + ':' + os.environ['PATH'])

            def deploy(version, fail=''):
                (root / 'VERSION').write_text(version + '\n')
                (root / '.env').write_text('API_KEY=test-' + version + '\n')
                (root / 'compose.yaml').write_text('# compose-' + version + '\n')
                return subprocess.run(
                    [os.environ.get('CHATDEV_TEST_BASH', 'bash'), 'deploy.sh'],
                    cwd=root, env=dict(env, FAIL_STAGE=fail), capture_output=True, text=True,
                )

            # A legacy version file alone is not a verified success snapshot.
            (root / 'version.env').write_text('CHATDEV_VERSION=legacy-attempt\n')
            result = deploy('A')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertFalse((root / 'previous-version.env').exists())
            for stage in ('load', 'startup', 'binding', 'health'):
                with self.subTest(stage=stage):
                    result = deploy('B-' + stage, stage)
                    self.assertNotEqual(result.returncode, 0)
                    for name in ('version.env', 'successful-version.env'):
                        self.assertEqual((root / name).read_text(), 'CHATDEV_VERSION=A\n')
                    self.assertEqual((root / 'successful-app.env').read_text(), 'API_KEY=test-A\n')
                    self.assertEqual((root / 'successful-compose.yaml').read_text(), '# compose-A\n')
                    self.assertFalse((root / 'previous-version.env').exists())

            result = deploy('C')
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((root / 'version.env').read_text(), 'CHATDEV_VERSION=C\n')
            self.assertEqual((root / 'successful-app.env').read_text(), 'API_KEY=test-C\n')
            self.assertEqual((root / 'previous-version.env').read_text(), 'CHATDEV_VERSION=A\n')
            self.assertEqual((root / 'previous-app.env').read_text(), 'API_KEY=test-A\n')
            self.assertEqual((root / 'previous-compose.yaml').read_text(), '# compose-A\n')
            for name in ('successful-app.env', 'previous-app.env'):
                self.assertEqual((root / name).stat().st_mode & 0o777, 0o600)


if __name__ == '__main__':
    unittest.main()
```
<!-- END FILE -->

## 16. 可选：从这一个 Markdown 提取参考文件

也可以手工复制第 15 节的代码块。如果目标电脑有 Python 3，把本文放到目标项目根目录，在该目录执行下面的命令，即可从本文本身提取全部 12 个参考文件。该工具只负责生成文件，不安装依赖、不连接服务器、不部署项目。

为了保留已有项目，命令会先检查全部目标路径；发现任意同名文件或同名符号链接时停止，不覆盖已有文件。已有部署文件的项目请在空的临时目录提取后，逐文件合并；不要先删除业务配置。

```bash
python3 - <<'PY'
from pathlib import Path
import re

document = Path('Docker项目在vps一键部署浏览器访问方案.md')
text = document.read_text(encoding='utf-8')
pattern = r'^<!-- BEGIN FILE: ([^\n]+) -->\n```[^\n]*\n(.*?)^```\n<!-- END FILE -->'
blocks = re.findall(pattern, text, flags=re.MULTILINE | re.DOTALL)
if len(blocks) != 12:
    raise SystemExit('完整文件块数量不符，停止提取，请检查文档是否完整。')
root = Path.cwd().resolve()
prepared = []
seen = set()
for name, content in blocks:
    relative = Path(name)
    if relative.is_absolute() or '..' in relative.parts or name in seen:
        raise SystemExit('文件路径无效或重复：' + name)
    seen.add(name)
    path = root / relative
    if not path.resolve().is_relative_to(root):
        raise SystemExit('路径超出项目目录：' + name)
    if path.exists() or path.is_symlink():
        raise SystemExit('目标已存在，请手工合并：' + name)
    prepared.append((path, content))
for path, content in prepared:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding='utf-8')
    print('已创建：' + str(path.relative_to(root)))
print('文件提取完成。请按正文适配项目参数，再创建本地 .env。')
PY
```

上述提取工具使用 Python 3.9+ 的路径检查接口；发布脚本本身不依赖 Python。生成文件后 `bash deploy/publish.sh` 仍然是唯一发布命令，不要把提取步骤作为每次发布的前置步骤。

## 17. 独立使用时的最后核对

- 本文件第 15 节的 12 个文件已完整落地，原仓库的 `deploy/README-zh.md` 不是必需输入。
- 业务代码、依赖清单/锁文件由目标项目提供，Dockerfile已适配；没有硬编码引用原项目的源码或不存在的接口。
- 镜像名、Compose 项目名、部署目录已隔离；前端、宿主机入口、内部后端和 SSH 四种地址/端口已分别核对。
- `.env.example` 已改成该项目所需字段，`publish.sh` 的检查及白名单同步修改；真实 .env、私钥和配置备份不进入镜像或 Git。
- 阿里云 Docker/Compose、架构、磁盘、SSH和云防火墙已准备好；公网 HTTP 的适用范围已确认。
- 第 11 节的容器、宿主机和浏览器验收已完成；配置与版本恢复步骤不依赖原仓库中的其他文档。
- 第 15 节的回归测试仅模拟 Docker/SSH，不证明真实服务器可达。测试参考环境是 x86_64 Linux + Python 3.9+；测试中的远端命令在本机模拟执行，ARM Mac 不应把本机 `uname -m` 当成远端架构验收。发布流程本身支持 ARM Mac 构建 x86_64 镜像。

本指南的交付边界是：只保留这一份 Markdown，仍可重建全部部署工具、了解配置和操作方式，并为目标项目完成适配；不需要打开原项目的任何被引用脚本。
