# 运维工作台

一个自己用的运维小工具：把「登录服务器、打开终端、看看谁做了什么」收进一个网页里。电脑和手机浏览器都能用。

这是第一阶段，目前包含：

- 登录、修改密码（第一次必须先改掉初始密码）
- 主机管理：分组、增删改查、测试连接，支持密码和私钥两种登录方式
- 网页 SSH 终端：在浏览器里直接操作服务器
- 操作记录：谁在什么时候登录、加了哪台主机、开过哪个终端
- 响应式布局：电脑上是左侧导航，手机上变成底部导航条

监控、网络探测、定时任务、日志管理、备份还没有做，放在后面几个阶段。

## 技术栈

| 部分 | 用的什么 |
|---|---|
| 前端 | Vue 3 + Element Plus + xterm.js，用 Vite 打包，语言是 JavaScript |
| 后端 | Python + FastAPI，用 asyncssh 连接 SSH |
| 数据库 | SQLite（单个文件，不用单独安装） |

## 怎么运行

需要 Python 3.11 以上和 Node.js 22 以上。这台电脑上都已经装好了，依赖也装过了，直接看下面三步。
换了一台电脑的话，先按文末「在新电脑上安装」做一次。

### 方式一：双击启动

双击项目根目录的 `start.bat`。它会打开两个窗口（模拟 SSH 服务、后端），然后自动打开浏览器。

### 方式二：手动启动

打开一个终端，进入 `backend` 目录，启动模拟 SSH 服务（窗口保持开着）：

```bat
cd backend
.venv\Scripts\python mock_ssh_server.py
```

再开一个终端，启动后端（窗口保持开着）：

```bat
cd backend
.venv\Scripts\python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

然后打开 <http://127.0.0.1:8000>。

停止服务：在对应的窗口里按 `Ctrl+C`。

## 第一次登录

- 账号 `admin`，密码 `admin123`
- 登录后会被要求先改一个自己的密码（至少 8 位），改完才能使用其他功能
- 忘了密码：停掉后端，删除 `backend\data\ops.db`，重新启动就会回到初始状态（已添加的主机也会清空）

## 先用模拟主机试一试

`mock_ssh_server.py` 在本机模拟了一台 SSH 服务器，不需要真实的 Linux 就能把终端跑通。
连上去以后进入的是这台电脑自己的 PowerShell。

在「主机管理 → 新增主机」里这样填：

| 项目 | 填什么 |
|---|---|
| 地址 | `127.0.0.1` |
| 端口 | `2222` |
| 登录用户名 | `tester` |
| 登录密码 | `secret` |

保存后点「测试」应该显示连接成功，点「连接」就能打开终端。

## 接入你自己的服务器或虚拟机

目标机器上要满足这三件事：

1. 开着 SSH 服务。Ubuntu/Debian 上一般是 `sudo apt install openssh-server`，然后 `sudo systemctl enable --now ssh`
2. 知道它的地址。虚拟机里用 `ip addr`（Windows 的虚拟机用 `ipconfig`）查看
3. 虚拟机的网络模式选「桥接」，这样它和本机在同一个网段，本机可以直接连上去。选「NAT」的话连不上，除非另外配置端口转发

然后在「新增主机」里填地址、端口（通常是 22）、用户名和密码，或者私钥。

如果之后提示「这台主机的密钥和第一次连接时记录的不一样」，通常是那台机器重装了系统。确认它没问题后，在终端页点「清除已记录的密钥」再连一次。

## 改前端的时候

改了前端代码想马上看效果，用开发模式（改完会自动刷新，不用每次都打包）：

```bat
cd frontend
npm run dev
```

然后打开 <http://localhost:5173>。后端也要同时开着（8000 端口），开发服务器会把接口请求转给它。

平时使用的是打包好的版本。改完前端要重新打包一次，后端才会用上新页面：

```bat
cd frontend
npm run build
```

后端的接口说明在 <http://127.0.0.1:8000/api/docs>，可以在页面上直接试每个接口。

## 把改动推到 Gitee

代码放在 Gitee 上：<https://gitee.com/User-GJH/ops-workbench>（私有仓库）。改了代码想存上去，在项目根目录执行：

```bat
git add -A
git commit -m "写清楚这次改了什么"
git push
```

`.gitignore` 已经排除了 `backend\data\`、依赖目录和打包结果，所以数据库、密钥不会被推上去。

## 运行测试

```bat
cd backend
.venv\Scripts\python -m pytest
```

测试用的是临时数据目录和随机端口，不会动你正式使用的数据。

## 目录结构

```
运维小工具/
  start.bat              双击启动
  backend/               后端
    app/
      main.py            入口
      config.py          配置
      database.py        数据库连接
      models.py          表结构
      security.py        密码哈希、凭据加密、登录限流
      ssh.py             SSH 连接、终端、主机密钥核对
      audit.py           操作记录
      routers/           各组接口：登录、主机、终端、日志、概览
    mock_ssh_server.py   模拟 SSH 服务
    tests/               自动测试
    data/                数据库和密钥，不进仓库
    requirements.txt
  frontend/              前端
    src/
      views/             页面：登录、工作台、主机、终端、操作记录、改密码
      components/        新增主机抽屉、分组管理
      layouts/           带导航的整体布局
      api/               和后端接口的对应关系
      router/            页面地址和登录检查
    dist/                打包结果，不进仓库
```

## 安全方面要知道的

- **`backend\data\` 要备份，但不能给别人。** 里面是数据库和加密主机密码用的主密钥 `secret.key`。丢了主密钥，已保存的主机密码就解不开，只能重新填。这个目录已经在 `.gitignore` 里，不会被提交。
- **主机密码和私钥是加密后存进数据库的**，接口不会把它们返回给浏览器。
- **第一次连接某台主机时会记下它的密钥**，之后每次连接都核对，连到假冒的机器会被拒绝。
- **现在的版本只适合在本机或可信的局域网里用。** 想放到公网、用手机在外面访问，还要做这几件事：用 HTTPS、把 `OPS_COOKIE_SECURE` 设为 `1`、让后端只监听 `127.0.0.1` 并通过 Nginx 或 Caddy 转发、用强密码。这一步以后再做。

## 在新电脑上安装

需要 Python 3.11 以上、Node.js 22 以上（Node 装长期支持版即可）。还要装 Git。

先把仓库克隆下来（私有仓库，会要求登录 Gitee）：

```bat
git clone https://gitee.com/User-GJH/ops-workbench.git
cd ops-workbench
```

再安装依赖、打包前端：

```bat
cd backend
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

cd ..\frontend
npm install
npm run build
```

然后按「怎么运行」启动。

克隆下来的仓库里没有 `backend\data\`。想沿用原来添加的主机和账号，就把旧电脑的 `backend\data` 整个文件夹拷过来；不拷的话就是全新的状态，用 admin / admin123 重新开始。

## 常见问题

**启动后端时提示端口被占用**
换个端口：`--port 8001`，浏览器打开 <http://127.0.0.1:8001>。开发模式下还要把 `frontend\vite.config.js` 里代理的地址改成同一个端口。

**「测试」显示连接被拒绝**
地址或端口不对，或者那台机器上的 SSH 服务没开。

**「测试」显示连接超时**
网络不通，或者中间有防火墙。虚拟机先检查网络模式是不是「桥接」。

**私钥保存不了，提示无法解析**
检查私钥内容是不是完整的（从 `-----BEGIN` 那一行开始），私钥设了口令的话口令要填对。

## 鸣谢

设计时参考了这些开源项目：JumpServer（凭据加密方式）、Termix（三端同构的思路）、mayfly-go（前端选型）、HertzBeat、1Panel、Jpom。
