# 工具接入与实际覆盖

本系统优先执行简单、可复核的本地任务。工具在 `/api/adapters` 中显示的 `available` 只说明依赖可找到；每次执行的回执才证明特定目标是否成功。缺依赖、启动失败、格式不支持和断言失败都不会记录为成功。

## 接入矩阵

| 接口 | 已实现范围 | 运行前提 | 验证边界 |
|---|---|---|---|
| `static` | 文件哈希；UTF-8文本、JSON/CSV、Python语法树与代码词法线索；ZIP目录；图片头信息 | Python标准库 | 内置测试覆盖。不会运行上传代码；不声称从图片读懂机制 |
| `playwright` | 导航、点击、填写、按键、文本观察、精确文本断言、截图和操作时间线 | Playwright + Chromium | 真实 Chromium 在原创网页测试游戏上验证；不代表所有商业网页游戏可自动探索 |
| `video` | 录屏媒体信息、按间隔抽帧、原始帧时间戳、截图与输入哈希 | FFmpeg / ffprobe，需支持fd协议 | FFmpeg 7.1.5 在原创2秒MP4上实测；未调用视觉模型，未运行目标游戏 |
| `airtest` | 指定本地 Android 设备的触摸、滑动、文本、有限按键、截图 | Airtest + ADB + 已连接设备 | 实现了调用和失败回执；发布环境无 Android 设备，未声称真机通过 |
| `unitypy` | Unity 资源对象ID、类型和数量，原文件哈希 | UnityPy及受支持资源格式 | 实现只读接口；当前没有已验证 Unity 资源样本；对象数量不是美术BOM或工时 |
| `rea` | 官方 `analyze-javascript-application <path> --json` CLI | 预先安装并在PATH中的 `rea` | 实现固定命令桥接；当前环境未安装REA；没有宣称APK/原生逆向已接通 |

没有默认绑定 ReversePort、Craft Anything 或其他综合框架。它们不是本项目运行必需依赖，前期研究中的能力介绍也没有被当作本项目的实际验证记录。

## 文件导入与静态检查

网页上传的文件限制为 8 MiB。原始字节保留在工作目录，完整SHA-256与索引文本哈希分开。索引文本最多120000字符，截断会标明；原文件仍完整保存。

ZIP只读取中央目录，不解压、不递归执行。最多1024条目、声明解压总量64 MiB；拒绝穿越路径、绝对路径、符号链接、加密条目和异常压缩比例。图片仅读取有限文件头信息，没有暗中调用视觉模型。未知二进制会保留并显示“未解码”。

本地分析器依据文本和配置提取候选线索，所有建议标为 `inferred` 并引用原始证据ID。命中 `random` 不能证明随机分布，命中 `fetch` 不能证明后端算法。建议不会自动提升为真实机制或实验结果。

## 浏览器观察

安装可选依赖并准备浏览器：

```sh
python -m pip install '.[browser]'
python -m playwright install chromium
```

系统也会检测PATH中的 `chromium` / `chromium-browser`。需要指定已有浏览器时，在启动服务的环境里设置 `GI_CHROMIUM_PATH`，不能从网页请求传入可执行路径。

调用 `POST /api/projects/{project_id}/adapters/playwright/run`：

```json
{
  "url": "http://127.0.0.1:8765/fixture/index.html",
  "actions": [
    {"type": "click", "selector": "#charge"},
    {"type": "observe", "selector": "#state-label"},
    {"type": "expect_text", "selector": "#state-label", "expected": "已充能"},
    {"type": "screenshot"}
  ]
}
```

动作类型：`goto`、`click`、`fill`、`press`、`wait`、`observe`、`expect_text`、`screenshot`。不接受JS `evaluate`、脚本或shell命令。默认最多24步、单次等待最多3秒、总动作预算90秒；动作失败仍保留已取得的截图和时间线。`expect_text`做精确文本比较，不使用模型评判。

默认只访问本机地址。公网目标必须显式提供 `allow_external: true`；局域网、凭据URL和保留地址拒绝。子请求仅放行本次目标的同源请求；确实需要的CDN等来源可显式加入 `allowed_origins`（最多8项）。不会使用用户已有浏览器登录态、不会下载文件。网页本身的代码会在隔离的新浏览器上下文中运行。

回执 `trace.json` 含 `actions`、`observations`、`checks`、浏览器版本、时间与截图哈希。可把 `checks/0/actual` 等JSON路径作为观察实验的证据位置。每张截图单独入库，不能用截图相似度替代机制一致性。

开发验证环境的系统Chromium启动脚本缺失实际二进制，且Playwright官方下载域返回403，因此本轮用 `@sparticuz/chromium` 官方npm包提供的Chromium执行真实浏览器测试（仅临时测试依赖，通过 `GI_CHROMIUM_PATH` 指定）。它没有加入项目的运行依赖。测试实际覆盖了成功操作、错误断言与截图哈希保存。

## Android

可选安装 `python -m pip install '.[android]'`，确保ADB可以找到明确授权设备。请求必须包含设备序列号，不会自动选择第一个设备：

```json
{
  "device_uri": "Android:///YOUR_DEVICE_SERIAL",
  "actions": [
    {"type": "touch", "point": [200, 300]},
    {"type": "swipe", "from": [200, 600], "to": [200, 200]},
    {"type": "screenshot"}
  ]
}
```

此接口不提供远程ADB服务器、任意shell、安装应用、清除数据、读凭据或绕过游戏保护。Airtest自身使用进程全局设备状态，因此同时只执行一个任务。

## 录屏拆分

录屏通过 `video` 适配器处理。网页先上传文件，再调用：

```json
{
  "evidence_id": "已导入录屏的证据ID",
  "interval_seconds": 2,
  "max_frames": 8
}
```

支持有可识别容器头的 MP4/MOV、WebM/MKV、AVI。最多20帧，间隔0.1–60秒，抽帧60秒预算；网页遵守8 MiB上传限制，命令行显式本地路径可处理至512 MiB片段。仅接受本地文件，不接受URL、播放列表或伪装的视频文件。

输入通过已打开的文件句柄交给工具；输入协议白名单只有 `fd`，不允许网络和其他外部文件引用。`fd`允许在此文件上寻址，因而支持普通MP4中位于结尾的媒体索引。FFmpeg不支持该协议时返回失败，不会自动放宽协议。

选取第一帧及之后时间戳距上帧至少达到间隔的帧。回执保存解码得到的呈现时间戳（`copyts`），不是人为填充的等距时间，也不是墙钟时间。抽帧只整理可观察材料，不推断视频里没有直接呈现的操作、玩家意图或服务端机制。

## 资源计数

`analysis.asset_rows(workspace)`从已导入ZIP清单、Unity对象清单和独立资源文件形成物理清单，按同一输入哈希及定位去除重复检查。每行都含 `source_evidence_id`、`input_sha256`、`locator` 和 `count_basis`。`physical_count`可计数；`semantic_count`、`family`、`variant`、`production_hours`保持未知，直到补充语义依据。录屏截图不会自动算作需要制作的游戏美术。

## Unity / REA

UnityPy可选依赖：`python -m pip install '.[unity]'`。网页端先导入资源文件，再以 `{"evidence_id":"..."}` 调用 `unitypy`；服务只从已导入证据解析本地路径，不能通过请求读取任意主机文件。

REA需要用户自行安装官方CLI。本项目不修改全局MCP配置、不运行安装器、不自动选择原生反编译引擎。网页侧只能把已导入的JavaScript文件交给它；命令行接口允许显式指定已授权源码目录。桥接使用参数数组和 `shell=False`，固定操作并设置超时，保存输入哈希与JSON回执。实际行为以上游安装版本为准，失败时查看原始退出码与日志。

## 官方接口依据

以下源在实现时直接核对，日期为2026-11-27；引用它们只说明接口来源，不代表本项目已在所有目标上通过。

- [Playwright Python](https://github.com/microsoft/playwright-python/blob/main/README.md)：`sync_playwright`、launch、new_page、goto、screenshot。
- [Playwright Python API](https://playwright.dev/python/docs/api/class-page)：动作、文本与截图API。
- [Airtest Core API](https://github.com/AirtestProject/Airtest/blob/master/airtest/core/api.py)：`connect_device`、touch、swipe、text、keyevent、snapshot。
- [UnityPy](https://github.com/K0lb3/UnityPy/blob/master/README.md)：`UnityPy.load` 与 `env.objects`；避免解析完整图像网格。
- [REA 官方仓库](https://github.com/morluto/rea/blob/main/README.md)：`analyze-javascript-application` 的官方CLI命令。
- [FFmpeg 协议](https://ffmpeg.org/ffmpeg-protocols.html)与[ffprobe 文档](https://ffmpeg.org/ffprobe.html)：`fd`文件句柄、协议白名单与媒体JSON信息。

这些工具由各自许可证约束。本项目通过公开接口调用，没有复制上游实现代码或游戏资产。

UnityPy与Airtest在独立子进程中运行，统一90秒超时，POSIX平台额外使用CPU和输出体积限制，Linux设地址空间预算。这是故障隔离，不等同于安全沙箱；仍需使用来源明确的工具与授权输入。输出目录必须新建或为空，不能覆盖已有证据快照。
