# Game Intelligence

**让游戏机制研究形成可运行、可追溯、可复核的工作流程。**

本地游戏研究工作台：导入资料，建立机制与竞争性假设，采集试玩证据，运行实验，再把结论交给产品与研发。中文网页与命令行共用同一套数据和验证逻辑。

核心只依赖 **Python 3.10+ 标准库**。不需要模型账号、数据库服务、Node 或云部署。可选模型与工具只在明确调用时运行。

![Game Intelligence 中文研究工作台](docs/assets/workbench.png)

## 直接启动

```sh
git clone https://github.com/siskosun/Game-Intelligence.git
cd Game-Intelligence
python -m game_intelligence serve --open
```

打开 **http://127.0.0.1:8765**。Windows 也可以双击 `start.cmd`；macOS/Linux 可执行 `sh start.sh`。先安装 Python，再启动；如果系统使用 `python3` 命令，将 `python` 替换为 `python3`。

首次进入点击 **打开原创示例**。自带原创可玩样例“回声之门”，以及状态机、概率和资源经济实验。示例不会把预写的规则或仿真结果伪装成已完成的真人试玩。

数据默认保存在用户目录的 `.game-intelligence`，与代码目录分开。可通过环境变量 `GI_DATA_DIR` 或全局参数指定：

```sh
python -m game_intelligence --data-dir ./my-research serve
```

可选安装命令入口：

```sh
python -m pip install .
gi serve --open
```

## 已实现的工作流程

| 工作 | 实际功能 |
|---|---|
| 研究管理 | 多项目、游戏版本、研究问题、项目切换、持久化与跨项目检索 |
| 资料与证据 | 文件导入、原件保存、SHA-256、位置与来源、不可覆盖的文本证据 |
| 静态拆解 | 文本/JSON/CSV、Python符号、代码参数与词法线索、ZIP清单、图片头信息 |
| 机制研究 | 明确区分观察、恢复、推断、未知；证据引用与可执行JSON规则 |
| 竞争性假设 | 替代解释、可证伪预测；根据预测分歧与声明成本排序下一步实验 |
| 行为归纳 | 从明确的 `before / event / after` 观察记录归纳状态图，保留冲突与未观察组合 |
| 数值验证 | 有界状态机重放、固定种子概率模拟、Wilson区间、固定策略经济仿真 |
| 观察验证 | 将预期结果绑定到不可变观察记录的JSON Pointer，拒绝伪填实际值 |
| 自动试玩 | 可选Playwright：点击、按键、文本断言、逐步截图、时间线与失败反证 |
| 录屏整理 | 可选FFmpeg：媒体信息、间隔抽帧、实际时间戳与原件哈希 |
| 资源清点 | 文件、ZIP条目、Unity对象的物理清单；CSV保留计数口径和证据引用 |
| 模型辅助 | 明确启用的兼容接口；模型只产出待审阅草案，拒绝虚构证据ID |
| 工具扩展 | 可选Airtest、UnityPy、REA，通过统一成功/失败/缺条件回执交接 |
| 报告与交接 | JSON、Markdown、HTML、素材CSV；机制与原型实验的研究输入包 |
| 数据恢复 | SQLite一致性备份、逐文件清单与哈希、严格验证后恢复到新目录 |

更多入口：[操作说明](docs/USER_GUIDE.md) · [工具接入](docs/INTEGRATIONS.md) · [接口](docs/API.md) · [架构](docs/ARCHITECTURE.md) · [验证范围](docs/VALIDATION.md)

## 证据如何影响结论

“代码中出现某个参数”“声明的模型通过测试”“实际游戏按预测运行”分别保存。

- `evidence_status` 描述依据来源：`observed / recovered / inferred / unknown`。
- `validation_status` 描述当前版本的观察验证：`untested / supported / contradicted / inconclusive`。
- 仿真通过，只表示输入的模型满足检查条件，不会把目标机制升级为已验证。
- 观察检查的 `actual` 必须等于所引证据的实际值。只有同项目的原始观察/时间线可以作为来源。
- 修改机制后旧实验不再验证新修订。反证不会因一次新成功运行而被覆盖。
- 竞争性假设只由自己的实验更新；直接机制实验独立更新机制。研究开始后，新的目标版本使用新项目。
- 证据哈希可以发现内容改变；它不能证明上传者的陈述真实，也不能替代真人体验研究。

## 一次完整研究

1. 新建研究，写清游戏、版本与问题。
2. 导入源码、参数表、录屏或明确的观察日志，保留出处。
3. 使用本地分析提出线索；或者显式调用已配置模型。审阅后采纳为机制。
4. 写出两个竞争性假设及它们在相同输入下的预测。
5. 查看“下一步实验”，优先采集能区分预测的场景。
6. 用浏览器或设备采集真实记录；将断言绑定到证据值。
7. 分开运行规则仿真与目标观察验证，检查冲突和未知项。
8. 导出报告与原型研究输入，继续检验设计迁移效果。

## 可选能力

### 浏览器试玩

```sh
python -m pip install '.[browser]'
python -m playwright install chromium
python -m game_intelligence serve --open
```

“工具接入”中选择浏览器观察，目标填 `http://127.0.0.1:8765/fixture/index.html`。动作示例见 [examples/browser-observation.json](examples/browser-observation.json)。默认仅访问本机；公网需要显式开启，并限定允许的请求来源。

### 模型辅助

设置 `GI_MODEL_BASE_URL`、`GI_MODEL_NAME`，远程服务另设 `GI_MODEL_API_KEY`，再启动工作台。在“机制研究”中主动选择模型分析。端点须提供 `/chat/completions`；本机服务可使用HTTP，远程服务使用HTTPS。

模型调用发送项目基本信息及有界文本证据；不会默认发送图片、视频或全盘文件。未配置时核心流程照常使用。API key不存入数据库，也不出现在报告中。[配置示例](docs/USER_GUIDE.md#模型配置)

### 移动端、Unity和技术逆向

```sh
python -m pip install '.[android]'
python -m pip install '.[unity]'
```

Airtest需要实际Android设备；UnityPy需要兼容资源样本；REA需要另行安装官方CLI。本项目不会把“适配器存在”当成“已在任意游戏验证”。各模块真实测试范围见 [INTEGRATIONS.md](docs/INTEGRATIONS.md)。

## 命令行示例

```sh
gi doctor
gi demo
gi list
gi show PROJECT_ID
gi import PROJECT_ID ./config.json --source-uri "repo://game/config.json"
gi import PROJECT_ID ./observations.json --kind observation
gi analyze PROJECT_ID
gi add PROJECT_ID mechanism --json mechanism.json
gi add PROJECT_ID hypothesis --json hypothesis.json
gi add PROJECT_ID experiment --json experiment.json
gi plan PROJECT_ID
gi run EXPERIMENT_ID
gi validate PROJECT_ID
gi knowledge 充能
gi export PROJECT_ID --format html --out report.html
gi export PROJECT_ID --format handoff --out research-input.json
gi export PROJECT_ID --format assets_csv --out assets.csv
gi backup --out research-backup.zip
gi --data-dir ./restored-research restore research-backup.zip
```

`PROJECT_ID` 等为命令返回的真实ID，不是固定示例值。导出默认拒绝覆盖，明确需要时使用 `--force`。恢复只写入新的数据目录。

## 开发与验证

```sh
python -m unittest discover -s tests -v
python -m game_intelligence benchmark
```

包含真实浏览器的测试：

```sh
GI_RUN_BROWSER_TESTS=1 python -m unittest discover -s tests -v
GI_RUN_BROWSER_TESTS=1 python scripts/verify_ui.py
```

PowerShell：先执行 `$env:GI_RUN_BROWSER_TESTS='1'`。如果使用现有浏览器，设置 `GI_CHROMIUM_PATH` 为实际可执行文件。浏览器未准备好时，普通测试明确跳过可选集成测试；不会将跳过写成通过。

内置基准是原创工程验收，检查边界行为、数值结果、证据和失效规则。没有据此宣称模型分析准确率或同类第一。

验证构建后的安装包：

```sh
python scripts/verify_install.py --wheel-dir dist
```

此命令在临时副本构建wheel，并在全新venv、仓库之外检查入口、示例、导出和实际HTTP页面。构建环境需要setuptools；运行核心无需第三方包。真实浏览器完整研究示例见[使用说明](docs/USER_GUIDE.md#从原创样例开始)。

## 与前期工具研究的关系

本仓库实现了统一证据、机制、实验和报告协议，并通过公开接口复用成熟工具。核心流程可以独立运行，各种工具通过可替换适配器接入。

`handoff` 导出是供 game-exp 等后续系统使用的**研究输入**，不是正式实验Manifest或受保护Ledger写入。绑定、Review和选择由后续系统自己的授权流程完成。

这是本地单用户工具。没有团队账号、互联网多租户服务、商业游戏全自动理解或完整源码恢复承诺。外部模型效果、复杂游戏探索与真人体验均需要目标样本验证。

## 许可

[MIT](LICENSE)。外部工具由各自许可证约束；游戏素材及输入文件的权利不因本工具改变。
