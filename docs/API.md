# HTTP API与数据协议

服务默认 `http://127.0.0.1:8765`，只允许本机绑定。API没有远程认证层，不应通过代理公开到互联网。写请求必须使用 `Content-Type: application/json`。总请求上限12 MiB，文件原件上限8 MiB；文件采用Base64，所以请求体会更大。

成功返回JSON对象或下载文件。列表返回 `{"items": [...]}`。错误结构：

```json
{"error":{"code":"observation_mismatch","message":"actual 与所引证据的 actual_path 不一致","details":{"run_id":"运行ID（若已产生）"}}}
```

只有已经建立执行回执的错误才包含 `run_id`；入参检查失败不一定已有运行。HTTP错误码有400入参错误、403来源拒绝、404不存在、409状态冲突/缺条件、413过大和415类型不支持。严格拒绝未知字段；原始证据没有PATCH/DELETE接口。

## 端点

| 方法 | 路径 | 结果 |
|---|---|---|
| GET | `/api/health` | 核心服务、存储、模型配置状态 |
| GET | `/api/model` | 模型是否已配置；不测试外部连通性 |
| GET | `/api/adapters` | 可选工具及依赖检查 |
| GET / POST | `/api/projects` | 项目列表 / 新建项目 |
| GET / PATCH | `/api/projects/{id}` | 项目 / 修改允许字段 |
| GET | `/api/projects/{id}/workspace` | 一致读快照：项目、证据、机制、假设、实验、运行、汇总 |
| GET / POST | `/api/projects/{id}/evidence` | 文本证据列表 / 添加不可变证据 |
| POST | `/api/projects/{id}/import` | 保存原件、哈希与索引 |
| GET | `/api/evidence/{id}` | 单条证据 |
| GET | `/api/evidence/{id}/artifact` | 下载经哈希检查的原件 |
| GET | `/api/evidence/{id}/artifact?preview=1` | PNG/JPEG/WebP内联预览，其他格式415 |
| GET / POST | `/api/projects/{id}/mechanisms` | 机制列表 / 新建机制 |
| PATCH | `/api/mechanisms/{id}` | 修改机制，变化时递增修订并重置验证 |
| GET / POST | `/api/projects/{id}/hypotheses` | 假设列表 / 新建假设 |
| GET / POST | `/api/projects/{id}/experiments` | 实验列表 / 新建实验 |
| POST | `/api/experiments/{id}/run` | 执行已登记实验，body为 `{}` |
| GET | `/api/projects/{id}/runs` | 成功、失败和缺条件的运行记录 |
| POST | `/api/projects/{id}/analyze` | `{"provider":"local"}` 或显式 `model` |
| GET | `/api/projects/{id}/plan` | 待取证建议及竞争性预测排序 |
| POST | `/api/projects/{id}/adapters/{adapter}/run` | 工具任务，详见INTEGRATIONS |
| GET | `/api/projects/{id}/integrity` | 引用及内容/附件哈希检查 |
| GET | `/api/projects/{id}/export?format=html` | `json / markdown / html / handoff / assets_csv` |
| GET | `/api/knowledge?q=充能` | 本机跨项目机制检索，保留项目与版本 |
| POST | `/api/demo` | 创建原创示例，body为 `{}`，返回 `project_id` |

备份与恢复属于本机命令行功能，未开放HTTP任意目录操作。

## 写入对象

### 项目

```json
{"name":"开门机制研究","game":"回声之门","version":"fixture-v1","platform":"web","question":"等待是否清空充能？","notes":"研究边界"}
```

仅 `name` 必填。目标身份字段是 `game / version / platform`；一旦有研究实体，更换这些字段返回 `project_target_locked`，需新建项目。可编辑标题、问题和备注。

### 证据

```json
{"title":"等待后的门状态","kind":"observation","content":"{\"state\":\"dark\"}","locator":"第3步：充能→等待→激活","source_uri":"fixture://echo-gate/v1","metadata":{"recorder":"manual"}}
```

`title`和非空`content`必填，content是字符串；JSON日志须先序列化。`kind`默认note，可取 `note / source / observation / artifact / simulation / trace`。服务生成 `id / sha256 / created_at / project_id` 等字段。附件路径只能由导入或工具生成，不能在JSON里指定。

文件导入：

```json
{"name":"observations.json","content_base64":"替换为文件Base64","kind":"observation","locator":"场次A，第1至3步","source_uri":"fixture://echo-gate/v1"}
```

返回 `{"evidence": {...}, "inspection": {...}}`。省略kind则按文件检查结果归为source或artifact，不自动认定为观察。

### 机制

```json
{"name":"等待清空充能","category":"玩法","description":"观察到充能后等待回到未充能","evidence_status":"inferred","evidence_ids":["真实证据ID"],"rules":{"states":["dark","charged","open"]}}
```

`rules`为JSON对象。非unknown的依据类型必须引用同项目证据；observed至少引用原始observation/trace，recovered至少引用source/artifact。创建时 `validation_status`只能省略或为`untested`，不能手动设为supported。机制记录包含`revision`，修改有效字段后递增；旧实验不能用于新修订。

### 假设

```json
{"mechanism_id":"真实机制ID","statement":"等待清空充能","alternatives":["只改变画面，能量实际保留"],"predictions":[{"probe":"充能→等待→激活","expected":"dark","cost":1}],"evidence_ids":["真实证据ID"]}
```

至少需要`mechanism_id`和`statement`，初始status为open。预测是对象数组，推荐同一机制的竞争假设使用相同probe/输入。cost是相对采集成本，不是系统估计的金额；排序按声明预测分歧与成本生成。

### 实验

```json
{"name":"等待后状态检查","kind":"observation","mechanism_id":"真实机制ID","hypothesis_id":"真实假设ID（直接机制验证时省略）","spec":{"checks":[{"name":"等待后未充能","expected":"dark","actual":"dark","evidence_id":"真实观察ID","actual_path":"/state"}]}}
```

`hypothesis_id`若设置，必须与mechanism_id匹配；该实验只更新对应假设。直接机制验证省略hypothesis_id。纯数值仿真可以省略两者。

四种spec：

- `transition`：`initial_state`、`transitions:[{from,event,to}]`、`events`；可选 `expected_states`（含初始状态）和 `missing_transition:stay|error`。
- `probability`：`outcomes:[{name,weight,value?}]`、`trials`、`seed`；可选 `event`、`expected_probability`、`tolerance`。明确期望概率检查的是模型的解析值，频率另行报告。
- `economy`：`starting_balance`、`income_per_step`、`spend_per_step`、`steps`、`runs`、`seed`；可选 `income_probability`、`floor_at_zero`、`expected_final_balance`、`tolerance`。每步先收入后支出。
- `observation`：非空`checks`，每项的 `actual` 与所引原始观察/时间线的JSON路径严格核对；可加数值 `tolerance`。布尔值不等于数值1。

完整模型输入例子见 [probability.json](../examples/probability.json) 和 [economy.json](../examples/economy.json)。引擎实施步数、样本量、数值范围和运算预算上限，超限明确报错。

## 调用示例

```sh
curl -s http://127.0.0.1:8765/api/health
curl -s -X POST http://127.0.0.1:8765/api/demo -H 'Content-Type: application/json' -d '{}'
curl -s 'http://127.0.0.1:8765/api/projects/PROJECT_ID/workspace'
curl -s 'http://127.0.0.1:8765/api/projects/PROJECT_ID/export?format=html' -o research.html
```

替换PROJECT_ID为创建响应中的真实ID。脚本接入也可以直接使用 `Service(Path(...))`，完整示例见 [research_workflow.py](../examples/research_workflow.py)。网页、CLI和Python调用均经过同一Service，不能绕过引用及修订验证。

## 导出协议

研究JSON的`schema_version`为 `game-intelligence.research/1`。`snapshot_sha256`对固定选取的project、summary、evidence、mechanisms、hypotheses、experiments、runs对象按UTF-8、`sort_keys=True`、`separators=(",", ":")`序列化后取SHA-256；不包括exported_at或limitations。它校验内容传输完整性，不认证作者身份。

交接包为`game-intelligence.handoff/1`，kind为research-input。`game_exp.dispatched=false`、`authoritative_state=null`、`human_review_recorded=false`。调用方应将其作为研究材料，按自己的授权流程创建正式实验，不能据此写入受保护Ledger。

CSV带UTF-8 BOM，保留物理计数口径与证据定位。可能触发电子表格公式的文本前加单引号，按文本导出。
