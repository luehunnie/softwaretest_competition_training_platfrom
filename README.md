<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="assets/brand/platform-logo-dark.svg">
    <source media="(prefers-color-scheme: light)" srcset="assets/brand/platform-logo-light.svg">
    <img src="assets/brand/platform-logo-light.svg" alt="软件测试竞赛训练平台 Logo" width="96">
  </picture>
</p>

# 软件测试竞赛训练平台

面向北京市软件测试竞赛的本地训练平台，覆盖环境配置、双机 ERP 测试、4 小时倒计时实训、交卷判分和双栏复盘。环境就绪后，训练、自动判分和复盘均可在本机及训练网内离线完成。

## 核心特性

- 开考前从 `v01`–`v10` 随机抽取一卷，分发对应的 5 份 Word 考卷和共享提交模板。功能机与性能机使用独立 IP 和相同端口，两套实例可分别重置到本轮版本的初始状态。
- 本地 Web 界面支持浅色和深色主题。训练计时可暂停和继续，倒计时归零时自动交卷。
- 解析 Word（`.doc`、`.docx`）、Excel（`.xls`、`.xlsx`）、CSV、Markdown 和纯文本答卷，按抽中版本的评分表核对缺陷、脚本与报告。总分由满分 100 分的基础分与额外缺陷加分组成，对应 7 档成绩。
- 按轮次归档答卷和 ERP 版本。双栏可独立滚动，对照历史答卷与对应参考答案，查看文档或代码的扣分批注，并在本机重跑归档的 Python 脚本和 Java/JUnit 测试。

## 快速开始

平台自动判分使用 `olefile` 和 `xlrd`。 [依赖清单](requirements.txt)

### Windows

在 Windows 10 22H2 x64 或 Windows 11 x64 上，[下载 Windows x64 启动包](https://github.com/luehunnie/softwaretest_competition_training_platfrom/releases/latest/download/ERP-Training-Windows-x64.zip)并完整解压，用训练账号双击根目录的 `start.cmd`。首次启动按需从包内为当前用户安装 Python 3.13 和依赖，随后自动打开浏览器。无需管理员权限、联网、WinGet 或预先配置 PATH。

平台和两套 ERP 都在这台虚拟机内运行，启动包已带齐 ERP 组件，无需 Docker。要准备完整考场，在页面点击「配置环境」，安装训练工具并准备本轮 ERP 和试卷。PyCharm 选择已有解释器 `%LOCALAPPDATA%\ERP-Test-Training\.venv\Scripts\python.exe`，写题和复盘共用这个环境。联网及机房离线安装见 [Windows 环境使用说明](<赛后训练资料/02 Windows环境/使用说明.md>)。

直接使用源码时也可双击 `start.cmd`，首次缺少 Python 或依赖时从清华大学镜像站下载。源码版 ERP 部署见下文。

#### 单机双 ERP 虚拟机配置

以下配置参考 [PyCharm 安装要求](https://www.jetbrains.com/help/pycharm/installation-guide.html)和 [LoadRunner 2022 R1 系统要求](https://admhelp.microfocus.com/documents/lre/System_Requirements/2022-r1/LR_System_Requirements.pdf)估算。最低建议按 1 名选手分阶段使用工具计算，A8 依次使用 JMeter 和 LoadRunner。虚拟机内需为 LoadRunner 预留至少 50 GB 可用空间。

| 配置 | 处理器 | 内存 | 磁盘 |
| --- | --- | --- | --- |
| 最低建议 | 4 vCPU | 8 GB | 128 GB SSD |
| 推荐 | 6 vCPU | 12 GB | 160 GB SSD |

Windows 版减少了两套 ERP 的空闲数据库连接，换卷时复用通过健康检查的进程。训练页转入后台后，平台同步状态时跳过提交目录扫描。

在 macOS 主机的 Docker（Linux ARM64）中用随包 JAR 运行双 ERP，发出 A8 HTTP 请求后，10 个容器的内存占用合计约 1.29 GiB。这次采样不含 Windows、训练平台和桌面工具，也不代表峰值。

### macOS / Linux

使用 Python 3.10 或更新版本，在仓库根目录创建虚拟环境、安装判分依赖并启动平台。训练工具需要提前安装。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --index-url https://pypi.tuna.tsinghua.edu.cn/simple -r requirements.txt
./start.sh
```

### 地址与参数

启动后访问 <http://127.0.0.1:18080/>。两种启动脚本均可接收以下参数。

| 参数 | 用途 |
| --- | --- |
| `--host HOST` | 指定监听的本机回环 IP，默认为 `127.0.0.1` |
| `--port PORT` | 指定平台端口，默认为 `18080` |
| `--data-dir PATH` | 指定训练数据目录，默认为仓库根目录下的 `runtime/` |
| `--open-browser` | 启动后打开浏览器，`start.cmd` 已传入此参数 |
| `--no-open-path` | 禁止平台调用系统文件管理器打开训练目录 |

## 华夏 ERP 训练环境部署（源码版）

ERP 实例使用 Docker Engine、Docker Compose v2 和 BuildKit。启动实例前先运行 Docker，首次构建需要联网获取镜像和构建依赖。以下启动命令均在 ERP 部署目录运行。 [ERP 部署目录](<赛后训练资料/03 ERP部署/>)

### 单机双实例

Windows PowerShell 运行 `.\启动ERP.ps1 -Mode both`，Linux 和 macOS 运行 `./启动ERP.sh 双实例`。macOS 需在启动 ERP 前为 `lo0` 添加两个地址。

```bash
sudo ifconfig lo0 alias 127.0.10.1
sudo ifconfig lo0 alias 127.0.20.1
```

| 实例 | ERP 访问地址 | 管理员重置地址 |
| --- | --- | --- |
| 功能测试机 | `http://127.0.10.1:13000/` | `http://127.0.10.1:8080/` |
| 性能测试机 | `http://127.0.20.1:13000/` | `http://127.0.20.1:8080/` |

### 双机独立部署

在功能机上设置 `ERP_FUNCTION_BIND`，在性能机上设置 `ERP_PERFORMANCE_BIND`，值为各自的训练网 IP。两台主机分别运行对应的启动命令。

| 实例 | Linux / macOS | Windows PowerShell |
| --- | --- | --- |
| 功能测试机 | `./启动ERP.sh 功能` | `.\启动ERP.ps1 -Mode function` |
| 性能测试机 | `./启动ERP.sh 性能` | `.\启动ERP.ps1 -Mode performance` |

启动训练平台前，在运行平台的终端也设置这两个地址变量。使用平台自动重置时，通过 `ERP_FUNCTION_RESET_KEY` 和 `ERP_PERFORMANCE_RESET_KEY` 分别提供功能机和性能机的重置密钥。

### 训练账号

两套实例共用以下 11 个训练账号。初始密码、登录与重置步骤见 ERP 部署说明，训练工具安装与离线配置见 Windows 指南。 [ERP 部署说明](<赛后训练资料/03 ERP部署/部署说明.txt>) · [Windows 环境使用说明](<赛后训练资料/02 Windows环境/使用说明.md>)

| 角色 | 主管账号 | 专员账号 |
| --- | --- | --- |
| 采购 | `purchaselead` | `purchase01`、`purchase02` |
| 销售 | `saleslead` | `sales01`、`sales02` |
| 仓库 | `stocklead` | `stock01` |
| 财务 | `finlead` | `fin01` |

系统管理员账号为 `trainingadmin`。

## ERP 训练版本与评分

### 训练版本

| 编号 | 名称 | 业务日期 | Java 单元测试题 |
| --- | --- | --- | --- |
| `v01` | 综合商贸联调 | 2026-11-25 | `SettlementRule` |
| `v02` | 校园器材配送 | 2026-12-01 | `FreightRule` |
| `v03` | 暖通备件补货 | 2026-10-19 | `ReorderRule` |
| `v04` | 餐饮连锁周结 | 2026-09-23 | `InvoiceTaxRule` |
| `v05` | 户外用品退换 | 2026-08-12 | `RefundCalcRule` |
| `v06` | 印刷车间发料 | 2026-07-21 | `TierDiscountRule` |
| `v07` | 汽修配件调拨 | 2026-06-17 | `CreditCheckRule` |
| `v08` | 展会物资联运 | 2026-05-13 | `TransferQuotaRule` |
| `v09` | 美术器材日结 | 2026-04-22 | `LedgerBalanceRule` |
| `v10` | 工地工具结存 | 2026-03-31 | `MovingCostRule` |

十套考题各有业务数据、缺陷清单、评分表和参考答案，也各有 Selenium 页面查询样本、性能对照和慢查询样本，以及 Postman 请求参数与断言。每轮素材目录包含该卷的 A1 项目需求书、A6 自动化、A8 性能、A10 单元和 A12 接口考卷及 `提交模板/`。 [版本清单](erp_versions/catalog.json) · [共享提交模板](<赛后训练资料/01 选手材料/提交模板/>)

### 评分体系

基础分满分 100 分。参考答案之外的独立缺陷经核验后每个加 1 分，同一缺陷只计一次。评分依据与核验流程见产品需求文档。 [评分规范](PRD.md)

| 基础分交付项 | 满分 |
| --- | ---: |
| A2 测试计划 | 5 |
| A3 测试用例 | 15 |
| A4 Bug 清单 | 20 |
| A5 测试报告 | 5 |
| A7 自动化测试报告 | 15 |
| A9 性能测试报告 | 15 |
| A11 单元测试报告 | 10 |
| A13 接口测试报告 | 10 |
| 职业素养（答卷交付规范） | 5 |

| 总分（基础分 + 额外分） | 成绩档位 |
| --- | --- |
| 低于 20 分 | 刚进考场热身 |
| 20 分至不足 30 分 | 三等奖已锁单 |
| 30 分至不足 40 分 | 二等奖稳拿捏 |
| 40 分至不足 60 分 | 一等奖扛把子 |
| 60 分至不足 90 分 | 考场乱杀选手 |
| 90 分至 100 分（含） | 测试界扫地僧 |
| 超过 100 分 | 超满分大魔王 |

## 项目目录

| 目录或入口 | 用途 |
| --- | --- |
| [`assets/`](assets/) | 平台 Logo |
| [`erp_versions/`](erp_versions/) | 各版 `manifest.json`、`seed.sql`、`materials/`、`rubric.json` 与 `reference_answer/` |
| [`platform_app/`](platform_app/) | 本地服务、Web 界面、判分与复盘 |
| [`tests/`](tests/) | 自动化测试 |
| [`赛后训练资料/`](赛后训练资料/) | 选手材料、Windows 环境配置和 ERP 部署资料 |
| [`start.cmd`](start.cmd) | Windows 启动入口 |
| [`start.sh`](start.sh) | macOS / Linux 启动入口 |

## 自动化测试

在 macOS 或 Linux 上，使用快速开始中创建的 `.venv` 安装 pytest 并运行测试。

```bash
.venv/bin/python -m pip install pytest
.venv/bin/pytest tests/
```

全量测试包含十卷参考答卷自判，以及 Chrome CDP 端到端测试。可用 `CHROME_BIN` 指定浏览器。JUnit 重跑测试需要 JDK、JUnit 4.13.2 和 Hamcrest 1.3，可用 `JAVA_HOME` 和 `ERP_JUNIT_DIR` 指定位置。

## 许可证

Copyright (c) 2026 luehunnie

平台代码自本版本起采用 [GNU 通用公共许可证第 3 版](LICENSE)（`GPL-3.0-only`）。此前发布的版本仍适用各自发布时的许可证。

仓库内的华夏 ERP 源码保留原 [Apache-2.0 许可证](<赛后训练资料/03 ERP部署/源码/LICENSE>)。其他第三方组件遵循各自的许可证。

赛题材料的使用和分发以原权利人的授权为准。
