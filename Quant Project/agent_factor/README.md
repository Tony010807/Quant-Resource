# Agent Factor 因子研究平台

## 准备运行环境

在包含 `agent_factor_main.py` 的项目根目录执行以下命令。建议使用独立的 Python 3.10 环境。请参考[依赖清单](requirements.txt)核对版本，按平台安装。清单记录了 Windows 上的环境，含 Windows 专用包和特定构建的 RD-Agent。

请保留 `windows_runtime/tiktoken_cache/` 下的两份分词文件。程序启动时会校验文件内容。

## 配置模型与数据库

行情刷新、SQL 预检和因子取数统一读取项目根目录下 `config/config.ini` 的 `[WIND]` 段。程序按 Oracle SID 连接，忽略旧的 `DB_ORACLE_*` 环境变量。修改配置后请重启正在运行的取数进程。

模型网关、密钥和模型名统一读取 `config/config.ini` 的 `[LLM]` 段。切换模型只需修改 `ds_flash_model`。新建批次或续跑需要生成研报时，主进程读取一次配置，所有生成进程和代码审核共用。正在运行的批次沿用启动时的配置。独立提取也读取同一配置，纯复用续跑和更新已有因子值无需配置模型。

`initiate/.env` 继续控制重试、流式输出、温度和输出上限。原模型配置以注释保留，系统中的旧模型名、网关地址和密钥不会覆盖 `[LLM]`。请勿提交或分发含真实凭据的配置文件，包括注释里的旧密钥。

| 对应文件                           | 配置项                  | 需要提供的值                              |
| ------------------------------ | -------------------- | ----------------------------------- |
| `config/config.ini` 的 `[LLM]`  | `url`                | HTTPS 网关根地址或指定的内网 HTTP 网关，保留网关要求的路径（如 `/v1`），不含用户名、密码或查询参数 |
| `config/config.ini` 的 `[LLM]`  | `key`                | 有调用权限和可用额度的网关密钥 |
| `config/config.ini` 的 `[LLM]`  | `ds_flash_model`     | 支持结构化 JSON 的模型名。程序自动补齐 LiteLLM 的 `openai/` 前缀，已有前缀可保留 |
| `config/config.ini` 的 `[WIND]` | `host`、`port`        | Oracle 主机和端口，端口为 1 到 65535 的整数      |
| `config/config.ini` 的 `[WIND]` | `database`           | Oracle 数据库实例的 SID                   |
| `config/config.ini` 的 `[WIND]` | `user`、`password`    | 可查询 Wind 表的只读账号与密码                  |

默认仅允许 HTTPS。若需使用可信内网的 HTTP 网关，请在本地将 `initiate/model_service/llm_config.py` 中的 `INTERNAL_HTTP_GATEWAY` 设为网关完整地址（去掉末尾的 `/`），再将同一地址填入 `[LLM]` 的 `url`。HTTP 不加密密钥和研报内容。

还需要确认以下条件。

- **Oracle 客户端**　安装 `cx_Oracle` 驱动及与解释器位数匹配的 [Oracle Client 或 Instant Client](https://cx-oracle.readthedocs.io/en/8.3.0/user_guide/installation.html)。在 Windows 将含 `oci.dll` 的目录加入 `PATH`，重新打开终端。下方第一条命令应输出客户端版本号，它只检查本机库能否加载。
- **网络与数据权限**　连接能访问模型网关和 Oracle 的网络。行情刷新至少需要读取 `AShareEODPrices`、`AShareEODDerivativeIndicator`、`ASWSIndexCloseWeight` 和 `AIndexEODPrices`。另需对因子 SQL 引用的 Wind 表有查询权限。
- **生成工具**　自建环境需要与项目兼容的 RD-Agent、LiteLLM、`cx_Oracle` 和 Ruff。Ruff 应放在解释器同目录或 `PATH` 中。

```bash
python -B -c "import cx_Oracle; print(cx_Oracle.clientversion())"
python -X utf8 -B report_to_factor/main.py --help
```

[六层流程图](说明/因子六层流程图-详版.png) · [研报处理与并发调度](说明/研报因子处理流程与并发调度.txt)

## 启动看板

从项目根目录运行对应系统的命令，打开[本地看板](http://127.0.0.1:8501)。左侧导航有“研报因子挖掘”和“因子回测”两项。运行期间请保持服务开启。

**Windows PowerShell** 使用项目自带的 Python。

```powershell
.\windows_runtime\python\python.exe -X utf8 -B -m streamlit run .\agent_factor_main.py --server.address 127.0.0.1 --server.port 8501
```

**macOS 终端** 使用本机的 `aiagent_env` 环境。

```bash
/opt/anaconda3/envs/aiagent_env/bin/python -B -m streamlit run agent_factor_main.py --server.address 127.0.0.1 --server.port 8501
```

已激活项目 Python 环境时，也可以运行以下命令。

```bash
python -B -m streamlit run agent_factor_main.py --server.address 127.0.0.1 --server.port 8501
```

## 在看板完成第一次回测

把 Markdown 研报放入 `pdf_markdown/`，打开“研报因子挖掘”。

1. **更新行情**　在“行情更新”选“自动更新（推荐）”，点击“开始更新行情”。完成后核对顶部的全局行情截止日。
2. **计算因子**　在“新建批次”选择全部或指定研报，点击“开始挖掘并计算”。这一步会调用模型。
3. **运行回测**　计算完成后，在“运行记录”选中批次，点击“进入回测”。在“自定义回测”核对日期和调仓间隔，点击“重新回测”。因子留空表示全选。

在“因子总览”查看结果，用“实验对比”比较不同参数。汇总表保存在 `Final Result/backtest_experiments/<实验时间>/因子汇总.csv`。

## Market Data 与历史批次

**所有批次共用一份行情。** 顶部的“全局行情截止日”取个股和沪深 300 各自最新交易日中较早的一天。行情已覆盖所需日期时可跳过更新。

### 自动更新与强制全量更新

两种方式都需手动启动。更新行情不会重算因子或启动回测。

- **自动更新（推荐）**　首次从 2020-01-01 起全量拉取，之后只拉取新增或有变化的交易日明细。
- **强制全量更新**　需要重新核对全部历史行情时使用。

### 查看和更新批次

| 目的        | 看板操作                                                 |
| --------- | ---------------------------------------------------- |
| 查看进度或报错   | 在“运行记录”按时间戳查看行情或逐篇研报日志。切换页面不影响后台任务。                  |
| 继续中断的挖掘   | 选“断点续跑”，沿用原研报范围和初始截止日。                               |
| 更新一个或多个批次 | 在“更新已有因子值”勾选批次，点击“更新选中批次”。按提交时的全局行情截止日重算未达标因子，不调用模型。 |

更新后核对“因子值截止日”和“已达标 / 总数”。即使截止日与全局行情一致，`8 / 10` 仍表示有 2 个因子未达标。

## 项目目录

| 路径                                             | 用途                      |
| ---------------------------------------------- | ----------------------- |
| `agent_factor_main.py`                         | 看板统一入口                  |
| `market_data/`、`report_to_factor/`、`backtest/` | 行情更新、研报因子挖掘、因子回测        |
| `Final Result/market_data/`                    | 全局行情与增量同步记录             |
| `Final Result/wind_cache/`                     | 计算因子时按需从 Wind 读取的原始数据缓存 |
| `Final Result/factor_result/<批次时间戳>/`          | 因子代码、因子值和逐篇日志           |

升级时请保留整个 `Final Result/`。

### 命令行与详细说明

运行 `report_to_factor/main.py` 时，用 `--md` 指定研报、`--resume` 续跑、`--recalc` 更新已有因子值。完整参数见 `--help`。

[因子生成与取数](说明/生成层与计算层.md) · [回测参数与结果解读](说明/回测说明.md)

