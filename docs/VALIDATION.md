# 验证范围与复跑方法

验证日期：2026-11-27。环境：Linux x86_64、Python 3.12.14、Chromium 158.0.8127.0、FFmpeg/ffprobe 7.1.5。本文件记录实际工程检查范围；完整的最后一次汇总见 [validation-results.json](validation-results.json)。

本轮冻结回归：**90项测试全部通过，0失败、0错误、0跳过**；原创工程基准9/9通过。网页验收无JavaScript页面错误、390px无水平溢出；隔离venv安装与8条实际HTTP路由检查均通过。以下边界仍按“未实测”保留。

## 验证分层

| 层级 | 实际检查 | 对应文件 |
|---|---|---|
| 规则与数值 | 状态边界、同一状态/输入歧义、固定种子概率、解析期望、资源守恒、数值及运算上限 | `tests/test_experiments.py` |
| 数据和判断 | 不可变证据、跨项目引用、实际值与原始证据绑定、仿真不提升观察支持、派生结果不能循环作证、版本失效、保留反证、失败回执 | `tests/test_core.py` |
| 审查回归 | 竞争假设与机制分开、目标身份锁定、依据分类、失败重跑、巨大数值、归纳规模上限、模型URL与凭据错误处理 | `tests/test_review.py` |
| 文件与工具 | 静态文件、压缩包安全边界、词法位置、JSON路径、素材去重、工具缺条件、固定REA调用协议 | `tests/test_adapters.py` |
| 实际浏览器 | 原创测试页成功动作、错误断言、时间线和真实截图哈希 | `tests/test_adapters.py`，显式开关 |
| 实际录屏 | FFmpeg生成原创2秒MP4，实际抽取0/0.5/1秒三帧，核对时间戳、PNG及哈希 | `tests/test_adapters.py`，检测依赖 |
| HTTP接口 | 创建与运行、错误码、Host/Origin、请求类型、导入和本地路径限制 | `tests/test_server.py` |
| 导出 | HTML转义、快照哈希、交接未执行标记、CSV文本保护与未知字段 | `tests/test_reports_models_cli.py`、`tests/test_asset_export.py` |
| 备份恢复 | 原始字节和引用恢复、拒绝覆盖、拒绝穿越/链接、篡改与schema版本检查 | `tests/test_backup.py` |
| 状态归纳 | 重复前缀去重、冲突保留、来源类别、规模预算 | `tests/test_inference.py`、`tests/test_review.py` |
| 完整研究 | 真正浏览器运行原创门游戏→原始观察→竞争假设支持/反证→直接机制验证→备份恢复一致 | `tests/test_workflow.py`，显式开关 |
| 网页操作 | 七页面、所有主要表单、导入下载、截图预览、实验、实际浏览器工具、五种导出、项目切换、390px布局、焦点和Esc | `scripts/verify_ui.py` |
| 干净安装 | 临时源码构建wheel、隔离venv仅装wheel、仓库外入口运行、核心无可选依赖、实际HTTP服务与打包资源哈希 | `scripts/verify_install.py` |

## 模型协议测试的含义

模型测试会启动真实本机HTTP服务，发送实际HTTP请求，核对结构化响应、证据ID白名单、拒绝重定向及失败回执。服务响应由测试程序生成，验证的是传输与边界，**没有验证任何外部模型的机制理解准确率**。密钥格式异常时错误回执不得包含密钥原文。

## 原创工程基准

`python -m game_intelligence benchmark`包含9项可核对检查：状态边界重放、解析期望2.2、固定种子重复性、资源余额40、区分预测排序、仿真不算目标验证、资料完整性、HTML转义、跨项目引用拒绝。

该基准是工程回归，不是产品排名、模型排行榜或商业游戏理解评测。它没有自动试玩大量未知游戏，也不衡量玩法设计质量。

## 复跑

仅标准库核心及已具备依赖的检查：

```sh
python -m unittest discover -s tests -v
python -m game_intelligence benchmark
```

浏览器集成与网页操作：

```sh
python -m pip install '.[browser]'
python -m playwright install chromium
GI_RUN_BROWSER_TESTS=1 python -m unittest discover -s tests -v
GI_RUN_BROWSER_TESTS=1 python scripts/verify_ui.py
```

已有浏览器可设置`GI_CHROMIUM_PATH`。PowerShell先设置`$env:GI_RUN_BROWSER_TESTS='1'`。未启用开关时，浏览器用例显示skip，不能计作成功。FFmpeg不在PATH时，视频真实执行用例也明确跳过。

安装包验证：

```sh
python scripts/verify_install.py --wheel-dir dist
```

此脚本构建时使用本地setuptools，不从网络拉取运行依赖。生成的wheel在不含Playwright、Airtest、UnityPy的干净venv安装。会运行三个命令入口、doctor、demo、benchmark、完整性、五种导出，并逐个核对六个网页/样例文件及八个HTTP路径。已有同名输出不会覆盖。

## 当前仍未实测

- 外部模型端点的可用性、成本、准确率和长上下文表现。
- Airtest实际Android设备，真实Unity资源及不同Unity版本，上游REA实际安装运行。
- 真实商业游戏、多小时探索、大型研究库、并行多进程写同一工作目录。
- Windows/macOS完整安装矩阵、Python 3.10/3.11、Firefox/Safari与真实辅助技术用户验收。核心声明Python 3.10+，本轮执行环境是Python 3.12。

FFmpeg抽帧依赖`fd`协议；不支持该协议的系统会如实失败。发布环境的系统Chromium脚本没有二进制，Playwright下载域返回403，因此本轮临时从Sparticuz/chromium官方npm包获取浏览器，通过环境变量运行。此测试依赖未加入产品运行要求。

对上述未实测目标，项目保留明确的运行条件、错误与回执，不以接口代码存在代替验证。作为本地单用户工作台交付；远程公开部署需要另行设计认证、隔离与运维。
