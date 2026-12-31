# 完整功能说明

首页只放摘要，这里是完整版：档位细节、语音与音色、浏览器操作、
权限模型、断点续跑、多文件资料、REPL 命令、配置项与实测数据。

> 整理于 v0.42 之前，个别数字（如测试项数）可能已过时，以首页「当前版本」和实际代码为准。

本地优先的个人 agent：能聊天，也能真的动手——打开软件、点按钮、搜网页、写文章、做 PPT。

界面截图与交互说明见 [docs/UI.md](docs/UI.md)。

![空态](docs/images/ui/01-hero-orb.png)

## 设计

- **按意图自动切档**。每个档位 = 一段 system prompt + 一组工具 + 一个默认模型；
  说话里带「打开/截图/移动文件」这类就切桌面档，带「写/整理/代码」就切工作档，
  判不出来就保持当前档（`auto_mode = false` 可关掉，「切换到工作」仍能手动指定）。
- **模型是一等公民**。`[models.*]` 声明有什么，`[modes.*]` 只声明用哪个；换本地模型、换云端厂商都只是改配置。
- **本地模型的引擎在执行时按需拉起**，动态端口，退出即释放。
- 详细设计见 [docs/](docs/)：`design-mvp.md`（整体）、`design-ui.md`（界面）、`design-mascot.md`（形象）、`design-persona.md`（人格）。

| 档位 | 默认模型 | 工具数 | 步数上限 | 定位 |
| --- | --- | --- | --- | --- |
| 聊天（`chat`） | DeepSeek Flash（云端） | 0 | 12 | 闲聊、陪伴 |
| 桌面（`desktop`） | DeepSeek Flash（云端，能看图） | 20 | 60 | 开软件、看界面、点按输入、查东西 |
| 工作（`work`） | DeepSeek Flash（云端，能看图） | 33 | 100 | 写文章、做 PPT、查资料、改代码、操作网页和软件 |

> **三个档位都走云端**（DeepSeek Flash 本身就收图）。本地 GGUF 只在
> `[vision] backend = "local"` 时当离线后备，平时不占显存。

## 界面

深色、克制，尽量减少"要学"的东西：

- **首页是一颗会看你的球**。眼睛跟着鼠标转，悬停变亮，点一下会眯眼笑并扩散一圈涟漪；
  开口说话后它缩成 26px 飞进顶栏，把空间让给对话。
- **快捷卡片每天换**。两张动作卡（点一下直接发出去）+ 一张知识卡（点一下换下一条），
  按日期做随机种子，第二天自动换一组。
- **状态都有反馈**：输入框聚焦时整块 composer 描边亮起；空输入时发送键是灰的；
  悬停气泡会浮出「复制」；等待回复时三个点会呼吸；往回翻历史时右下角浮出「回到底部」。
- **文件可以直接拖进来**，路径会自动填进输入框（含空格的路径会加引号）。
- **多任务条**在顶栏下面，当前任务用主色标，琥珀色只留给「完全权限」这种警示状态。

更多截图：[docs/UI.md](docs/UI.md)。

## 多任务并行

顶栏的 **＋**（或 `Ctrl+T`）开一个新任务；任务超过一个时，顶栏下面会出现任务条：

```
○ 1. 做一套 AI 报告   ✓ 2. 查一下显卡价格   ○ 3. 新任务
```

- 每个任务有自己的 **Agent 线程、对话上下文、计划清单、花费账本**，互不干扰。
- 切任务只换视图，后台任务照跑；跑完的 chip 变 ✓，状态栏会提一句。
- 同时最多 3 个在跑（`MAX_RUNNING`），再多就是烧钱和抢上下文。
- 右键任务 chip 可以"停止它 / 关闭任务"。

## 跨任务共享

并行任务之间传结论用一块"共享黑板"：

| 工具 | 作用 |
| --- | --- |
| `share_write(title, content)` | 把一条结论写进去（≤2000 字，最多 20 条） |
| `share_read(title)` | 读一条或全部；不给标题就全读 |
| `share_forget(title)` | 删掉过时的 |

- 存在 `.data/shared.json`，**重启还在**（任务条是内存里的，黑板不是）。
- 每条记来源，读的时候知道是谁说的。
- 每个任务每步都会在 system prompt 里看到黑板摘要，但不污染各自的对话历史。

## 视觉：主模型自己就能看图

DeepSeek Flash 是多模态的（`/v1/models` 里 `input_modalities: ["text","image"]`），
所以不需要再起一个本地视觉模型当"眼睛"——**截图直接发给它**，秒级、还看得更准。

| 工具 | 作用 |
| --- | --- |
| `screen_read(question)` | 截**活动窗口** → 直接问模型（"现在是什么界面""光标进输入框了吗"） |
| `ui_find(target)` | 三层定位：OCR → 色块 → 九宫格粗定位 |
| `screen_locate(target)` | 九宫格**粗定位**：给一块区域 + 几个候选坐标，精度约 1/3 屏 |
| `image_read(path, question)` | 对已有图片提问 |

**默认只截活动窗口**，不是整个桌面：既不会认错窗口，图也小一半。
要看多个窗口之间的关系就传 `full_screen=true`。

一张 1280×800 的截图约 **700 tokens**、2–4 秒。看图定位调用会带
`thinking: disabled` + `effort: low`，不然推理模型会把 token 全花在"思考"上。

### 界面记忆：找过一次就记住

第一次操作某个软件要四处找；找过一次之后，下次应该直接落在那个位置上。

- **记什么**：`(程序名 + 窗口类名, 要找的东西) → 相对窗口的坐标比例`。
  存相对坐标而不是绝对坐标：窗口最大化、移动、改尺寸之后，相对位置不变。
  键里**不放窗口标题**——标题会随文件名和"未保存 `*`"变化，第二天就全对不上。
- **用之前先验证**：按记忆位置裁出一小块（控件周围留 24px 余量）跑一次 OCR，
  确认那个文字还在那儿。对得上才点，而且这一步只认一小块，
  比全屏 OCR 便宜一个数量级。
- **会忘**：连续两次验证失败就删掉这条；条数上限 400（单程序 80），按最近使用淘汰。
- 存在 `.data/ui_memory.json`，重启还在；`[app] ui_memory = false` 可关掉。

实测（记事本，最大化）：第一次找「文件」570ms（走 OCR 并记住），
第二次 243ms（裁小块验证后直接给坐标，**没有跑全屏 OCR**）。

### 为什么定位只给"大概区域"

实测云端模型**说得出、指不准**：让它直接给像素坐标，会返回图外面的值
（1082,929 之于 800 高的图）。但把图切成 3×3 九宫格让它"选第几格"，
三题全中、1.2–1.9 秒、每次只花 3 个输出 token。

所以流程是：**粗定位 → 点一下 → 回报截图确认**。点不中换下一个候选点，
小图标就别点了，用键盘。

### 本地视觉（可选，当前未安装）

默认 `backend = "cloud"`：截图直接发给主模型，快、准、不占显存。
`models/` 里的视觉权重已经清理，**平时用不到**。

真要用离线视觉时：下一份 GGUF（Qwen3-VL 4B/8B 都行，需要配套 `mmproj`），
在 `[models.*]` 里加一条，再把 `[vision] backend` 改成 `"local"`。

## 浏览器真交互

读静态页面用 `http_get`（快、便宜）；需要登录、点按钮、翻页、填表时，agent 会调浏览器工具：

| 工具 | 干什么 |
| --- | --- |
| `browser_open(url, show=false)` | 打开页面；`show=true` 弹出真窗口，方便人工登录/过验证码 |
| `browser_read()` | 读当前页面文字 |
| `browser_click("下一页")` | 按可见文字或 CSS 选择器点击；点不到会回一份"页面上能点的东西"清单 |
| `browser_type("搜索", "关键词", submit=true)` | 填表并可回车提交 |
| `browser_wait(selector)` | 单页应用加载慢时等元素出现 |
| `browser_screenshot()` | 存 png，给用户看或当证据 |
| `browser_back()` / `browser_close()` | 后退 / 关掉浏览器 |

**不下载任何浏览器**：直接驱动本机已装的 Edge / Chrome（走 CDP）。
默认无头；`config.toml` 的 `[browser] headless = false` 可以改成有头。

## 能干什么（复杂任务）

一次任务不是一问一答，而是"计划 → 查证 → 分块写 → 生成文件 → 自检"。`work` 档按这套流程跑：

| 环节 | 怎么做的 |
| --- | --- |
| 列计划 | `todo_write` 维护 3–8 步清单，每步更新状态，同时只允许一个进行中 |
| 查证 | 不确定的事实先 `web_search` 再 `http_get` 读正文，至少两个独立来源对得上才写进交付物 |
| 写文章 | `office_write(kind="docx")` 建文件，再 `append=true` 分块续写；一次几千字不会被输出上限截断 |
| 做 PPT | 一页一个论点，`bullets` 支持二级缩进，`notes` 写讲稿 |
| 自检 | 生成后用 `fs_list` 或 `shell_exec` 确认文件真的存在、大小合理 |
| 交付 | 说清楚文件路径 + 内容概要 + 还有什么要用户拍板 |

实测：让它做"8 页 AI 编程助手市场格局 PPT"，它会自己搜两个调查、交叉验证排名、
把口径不同的市场规模并列而不是硬凑一个数，最后把来源链接放进最后一页。

## 完全权限

顶栏那颗 `权限：询问 / 权限：完全` 胶囊，点一下切换：

- **询问**（默认）：中高风险操作（写文件、跑命令、生成文档）先弹确认。
- **完全**：全部放行，长任务不再被打断。胶囊会变成警示色，随时能看见自己在哪种状态。

选择存在 `.data/prefs.json`，下次启动仍然是这个状态；`config.toml` 里的 `auto_confirm`
只是默认值。命令行用 `--yes` 等价于完全权限。

任务跑到一半想叫停：发送按钮在忙的时候会变成 **停止**，或者按 `Esc`。

## 后台常驻、通知与快捷键

- **关窗不退出**：顶栏 `—` 或 `×` 只把主窗口藏起来，留下悬浮球和托盘图标；右键托盘可以「显示主窗口 / 开机自启动 / 退出伊芙」。真正退出只有托盘或悬浮球里的「退出」。
- **托盘通知**：后台任务完成、失败，或停下来等你许可时会发系统通知；后台完成时只更新悬浮球与托盘，**不会突然把主窗口弹出来**。后台有其他任务完结时也会通知。
- **全局快捷键**：默认 `Ctrl+Alt+E`，在别的程序里按也能把伊芙叫回前台。改 `[app]` 下的 `hotkey` 即可换键位，留空关闭。
- **单实例**：重复启动不会多开一份，第二次启动会唤出已有窗口后自己退出。
- **开机自启动**：托盘菜单里勾选即可；使用 `pythonw.exe` + `--background` 静默启动，只出悬浮球。系统睡眠时伊芙也会暂停。

## 断点续跑与断点列表

任务被停止、或者撞到步数上限时，进度会存成一份断点（`.data/tasks/<id>.json`）：
原始要求、计划清单、已经动过的文件、对话历史。输入框旁边会出现 **继续** 按钮（`Ctrl+R`），
点一下就从断点接着做，不用把需求重讲一遍。命令行：`eve_cli.py --resume`。

**多个任务的断点各存各的**，互不覆盖：右键那颗「继续」按钮会弹出断点列表，
显示每个断点的请求摘要、进度（几/几步）和保存时间，挑一个继续。
任务正常做完会自动清掉自己那份断点，所以列表里都是真有活没干完的。

续跑时模型拿到的是一段"上次进度"（做到第几步、还差哪些、上次说到哪），
它会先看一眼现状再动手，不会把已经写完的部分重写一遍。

## 多文件资料

"做一套资料：主报告 + 附录 + 摘要 PPT"这种任务，先 `project_init` 定清单
（生成 `manifest.json` 和 `index.md`），再按清单逐篇写，最后 `project_status` 自检：

- 哪些文件还没写；
- 哪些内容过少（< 50 字，基本等于占位）；
- markdown 里的相对链接是否指得通（`[附录](02-附录.md)` 指向的文件在不在）；
- 目录里有没有清单外的多余产物。

自检不过就不交付——这样不会出现"引用了不存在的附录"或者"三篇之间说法对不上"。

## 目录结构

```
eve_core/     核心：配置、provider、运行时、模型扫描、DPAPI 密钥、计费、
              意图判档（intent）、语音（voice/tts*）、OCR、视觉
eve_agent/    agent 层：主循环、上下文裁剪、人格、灵魂文件、宏、断点、共享黑板
eve_ui/       界面层：theme（配色与字号阶梯）/ cards（快捷卡片）/ orb_face（球）
              / chat_view / bridge（Qt 桥）/ main_window / app
eve_cli.py    命令行入口
eve_gui.py    图形界面入口
eve_tts.py    播报试听工具
config.toml   模型与档位配置
prompts/      各档位的 system prompt
tests/        纯逻辑单元测试（不需要模型）
tools/        数据集整理、音色训练与试听、模型下载等脚本
docs/         设计文档、记忆报告、界面截图
models/       本地模型文件（不入版本库）
logs/         会话日志与引擎日志（不入版本库）
```

## 环境

- Python 3.11：`D:\python\python.exe`（不在 PATH 里，需显式调用）
- 核心只用标准库；界面与语音另需这些第三方包：

| 用途 | 包 |
| --- | --- |
| 界面 | `PySide6` |
| 语音采集与播放 | `sounddevice`、`soundfile`、`numpy` |
| 识别 / 唤醒 | `sherpa-onnx` |
| 在线播报 | `edge-tts`（首句要联网） |
| 桌面操作 | `winsdk`（窗口与输入注入走 Win32） |
| 视觉兜底 / OCR | `Pillow`、`opencv-python` |
| 音色微调（可选） | `torch`、`pyworld`、`nltk` 等（GPT-SoVITS 那一套，不装也能用 Edge 播报） |

## 快速开始

```powershell
# 图形界面（推荐）
& 'D:\python\python.exe' eve_gui.py

# 命令行
& 'D:\python\python.exe' eve_cli.py

# 指定档位 / 临时指定模型
& 'D:\python\python.exe' eve_cli.py --mode desktop
& 'D:\python\python.exe' eve_cli.py --model <你起的本地模型 id>

# 非交互跑一句
& 'D:\python\python.exe' eve_cli.py --once "你好，介绍一下你自己"
```

![对话](docs/images/ui/05-chat.png)

> v0.4.2 起入口拆成 `eve_cli.py` / `eve_gui.py`，原来的 `python -m eve` 已不再可用。

## REPL 命令

| 命令 | 说明 |
| --- | --- |
| `/models` | 列出已配置的模型，`*` 标出当前使用 |
| `/use <id>` | 给当前档位换模型（保留上下文，会重启本地引擎） |
| `/scan` | 扫描 `model_dirs` 下可用的 GGUF，含量化等级与 mmproj 配对 |
| `/mode <name>` | 切换档位（会重置上下文） |
| `/status` | 运行时状态：引擎、端口、pid、加载耗时、日志路径 |
| `/persona` | 人格状态：抗议等级、连续命令数、颜文字节流 |
| `/stop` | 停止本地引擎，释放显存 |
| `/cost` | 本次会话的 token 用量与估算花费（按模型拆账） |
| `/context [n\|auto]` | 查看或设置上下文预算 |
| `/steps [n]` | 查看或设置单条消息的步数上限 |
| `/key <id>` | 为云端模型保存 API Key（DPAPI 加密，不落明文） |
| `/reset` `/tools` `/where` `/help` `/exit` | 常规 |

## 配置要点

```toml
[app]
default_mode = "chat"
auto_mode = true             # 按意图自动切档；false 就只手动切
auto_confirm = false         # 最高权限（所有工具都不再询问）
ui_memory = true             # 界面长期记忆
hotkey = "ctrl+alt+e"        # 全局唤回主窗口；留空关闭
max_steps = 12               # 全局兜底，各档位可单独覆盖
work_root = "."              # 文件工具与 shell_exec 的根目录，越界一律拒绝

[models.deepseek-flash]
kind = "cloud_api"
base_url = "https://api.deepseek.com/v1"
model = "deepseek-flash"
api_key_ref = "deepseek"     # Key 存 KeyStore 的这个 id 下
ctx = 131072
price_in = 2.0               # 元 / 百万 tokens（未命中缓存）
price_out = 8.0
price_cached_in = 0.2

[modes.desktop]
model = "deepseek-flash"
max_steps = 60

[modes.work]
model = "deepseek-flash"
max_steps = 100
context_tokens = 24000       # 云端按 token 计费，给足但别放飞

[browser]
headless = true              # 需要人工登录时改 false
```

## 语音

三种触发方式，随时打断：

- **说「伊芙」**——常听唤醒（KWS）。听到就进录音，说完停一下自动识别。
- **按空格**——输入框空着时按空格等同「开始说」（输入框里有字就照常打空格）。
- **点「语音」按钮 / Ctrl+Space**——同上。

识别结果直接当作用户输入发出去；开头是唤醒词就剥掉。
说「切换到工作」这类话会**直接切档**，不绕模型。

- **识别**：sherpa-onnx 离线模型，默认 **SenseVoice**（中英日韩粤，自带标点），
  没下载时自动回退 paraformer-small。CPU 上约 0.19 秒 / 5.6 秒音频。
- **唤醒**：sherpa-onnx KWS，拼音建模（「伊芙」= `y ī f ú`），**必须按 100ms 分块喂**，
  整段一次性喂进去检测不到（踩过）。
- **断句**：双门限（开口高门限 / 续说低门限）+ 静音计时，可单测。
- **播报**：回复会念出来，按句切分（每句 ≤34 字）、句间留 70ms 换气，
  播报期间暂停唤醒，防止把自己的声音当成唤醒词。

### 播报后端

`tts_backend` 一行切换，失败会按顺序回退：

| 后端 | 音色来源 | 联网 | 说明 |
| --- | --- | --- | --- |
| `edge`（默认） | 微软神经语音 | **要联网** | 中英文都自然；晓晓/晓伊等中文女声，英文可选爱尔兰 Emily |
| `gptsovits` | 我们自己微调的游戏原声 | 不联网 | 音色最贴角色，但英文和混排偏弱；约 3 秒/句 |
| `cosyvoice` | 零样本复刻 | 不联网 | 给 3–10 秒参考音频就能复刻，吐字比上面差 |
| `vits` | sherpa-onnx 本地小模型 | 不联网 | 兜底，稳但不像"她" |
| `sapi` | Windows 自带 | 不联网 | 最后一档，机械感明显 |

**隐私要说清楚**：`edge` 会把每句回复的文本发到微软服务器；
介意就把 `tts_backend` 换成 `gptsovits` 或 `vits`，那几档全程本机。

试听与选音色：

```powershell
# 用配置里的参数念一句
& 'D:\python\python.exe' eve_tts.py

# 指定后端试听
& 'D:\python\python.exe' eve_tts.py --backend edge

# 存成 wav 反复对比
& 'D:\python\python.exe' eve_tts.py "你好" --save sample.wav --no-play

# 五个后端各自能不能用、为什么不能用
& 'D:\python\python.exe' eve_tts.py --list
```

### 音色与语速

| 参数 | 作用 |
| --- | --- |
| `tts_backend` | 选后端（见上表） |
| `edge_voice` | Edge 音色：`xiaoxiao`（默认）/ `xiaoyi` / `xiaobei`（东北）/ `en-emily-ie` |
| `gpt_vits_path` / `gpt_t2s_path` | GPT-SoVITS 微调权重；`gpt_ref_wav` / `gpt_ref_text` 是参考音频与它的原话 |
| `tts_speed` | 语速（当前 1.35） |
| `tts_fx_*` | 音色后处理：轻压缩 / 提亮 / 柔化 / 短混响 |

训练自己的音色走 `tools/`：`build_dataset.py`（整理录音）→ `prepare_ref.py`（切参考音频）
→ `train_voice.py`（预处理 + 训练）→ `export_sovits.py`（导出推理权重）
→ `eval_voice.py`（四语种试听对比）。

念之前的文本清洗在 `eve_core/tts.py: clean_for_speech()`：
去 markdown / 代码块 / 颜文字 / 文件名，网址按「三w点baidu点com」念，
数字按上下文语种转读法（`eve_core/numbers.py`）。

## 工作模式

三件事：查资料、动文件、出成品。

| 能力 | 工具 |
| --- | --- |
| 联网查资料 | `web_search`（短关键词）→ `http_get` 读正文 |
| 读写整理本地文件 | `fs_read` / `fs_write` / `fs_list`（限制在 `work_root`） |
| **直接生成文档** | `office_write`：pptx / docx / xlsx，给标题 + 小节就出文件 |
| 跑命令 | `shell_exec`（底线黑名单拦截关机、格式化、删盘） |
| 把资料写进软件 | `app_launch(file=)` → `window_focus` → `key_type(save=true)` |

`office_write` 是专门加的：以前让它"做一份 PPT"，它会把 python-pptx 的代码贴给你，
你还得自己跑。现在它直接产出 5 页的 `.pptx`，内容是具体的（不是"待补充"）。

实测（deepseek-flash，work 档）：

```
-> office_write(kind=pptx, path=.tmp/ppt-test/周报.pptx, title=本周工作汇报, ...)
   OK 已生成 PPT：周报.pptx（5 页），路径：.tmp\ppt-test\周报.pptx（33 KB）
-> fs_list(path=.tmp/ppt-test)  OK 1 个文件
2 步，10813 tokens，¥0.017
```

## 测试

纯逻辑与集成测试，不需要模型、不联网：

```powershell
# 23 个文件 / 313 项
Get-ChildItem tests -Filter *.py | ForEach-Object { & 'D:\python\python.exe' $_.FullName }
```

| 文件 | 覆盖 |
| --- | --- |
| `test_agent_loop` | 真配置 + 桩模型的主循环、工具调用与步数上限 |
| `test_context` | 上下文裁剪与摘要 |
| `test_workspace` | `fs_*` / `shell_exec` 的边界 |
| `test_cost` / `test_numbers` | 计费账本；数字转中文/英文读法 |
| `test_persona` / `test_soul` / `test_macros` | 人格状态机、灵魂文件、语义动作回放 |
| `test_voice` | 唤醒词、断句、各 TTS 后端接口齐备 |
| `test_desktop` | 激活窗口不能改变窗口状态（最大化不能被取消） |
| `test_ocr` | OCR 候选打分、同义行去重、"能否直接定案"的判断 |
| `test_uimemory` | 界面记忆：相对坐标、淘汰、跨程序隔离、**关闭开关后不读不写不注入** |
| `test_intent` | 意图判档的边界（问句 vs 祈使、打平怎么办） |
| `test_browser` / `test_vision` / `test_ocr` | 浏览器工具、视觉定位、OCR |
| `test_checkpoint` / `test_project` / `test_shared` / `test_planning` | 断点、多文件资料、共享黑板、计划 |
| `test_office` / `test_apps` / `test_links` / `test_dataset` | 文档生成、开始菜单、链接识别、数据集整理 |

## 状态

- [x] v0.1 骨架：配置、provider 抽象、多轮对话、切档、日志
- [x] v0.2 desktop 档：窗口枚举/激活、键鼠注入、中文输入、动作日志
- [x] v0.3 本地档打磨：重复启动复用窗口、窗口关闭、工具级自测
- [x] v0.4 模型抽象：ModelCatalog + RuntimeManager，本地/云端统一切换，引擎懒启动
- [x] v0.4.1 修复：窗口标题异步变化导致的定位失败
- [x] v0.4.2 结构重构：按功能拆成 `eve_core` / `eve_agent` / `eve_ui`
- [x] v0.4.3 事件通道 + 人格状态机：事件总线、抗议分级、颜文字节流、单元测试
- [x] v0.5.0 主窗口：PySide6 无边框窗口、参数化形象、事件驱动状态、agent 跑在子线程
- [x] v0.5.1 流式输出：provider 支持 SSE，逐段渲染；空态加建议入口、加大留白限制行长
- [x] v0.5.2 聊天结构：头像 + 左右气泡 + 时间戳 + 进入动效 + 顶栏状态点
- [x] v0.5.3 空态到对话的过渡：形象飞入顶栏 + 交叉淡入
- [x] v0.5.4 agent 接线：档位切换菜单、工具确认弹窗、工具调用可视化
- [x] v0.5.5 悬浮球：玻璃球 + 光点眼 + 气泡汇报；agent 模式自动收起主窗
- [x] v0.5.6 联网工具：web_search（Bing RSS）与 http_get（正文抽取）
- [x] v0.5.7 云端接入：DeepSeek Flash/Pro + 官方 Search/Fetch 作为联网后端
- [x] v0.5.8 开始菜单：`app_launch` 走 `Get-StartApps`（本机 335 条），支持中文名；新增 `app_list`
- [x] v0.5.9 许可气泡：工具确认改为界面内卡片 / 悬浮球气泡；`app_launch(file=)` 直接开文件；`key_type(save=)`；修复长参数被 `max_tokens` 截断
- [x] v0.5.10 模型面板：顶栏点模型名切模型（带单价）、`ctx` 胶囊调预算与步数、界面内配置 API Key；`work` 档默认改 DeepSeek Flash
- [x] v0.6.0 语音输入：麦克风采集 + 静音断句 + sherpa-onnx 离线识别 + 文本级唤醒词「伊芙」
- [x] v0.6.1 常听唤醒 + 语音切档：说「伊芙」直接进录音；空格键也能说话；三个档位显示为聊天 / 桌面 / 工作
- [x] v0.6.2 语音播报：离线 VITS 女声（22.05 kHz），念之前洗文本；播报时暂停唤醒防自激
- [x] v0.6.3 播报可调：音量 / 语气起伏 / 停顿随机性进配置；`eve_tts.py` 命令行试听
- [x] v0.6.4 音色可选：界面里「选择音色」试听切换，选择记到 `.data/voice.json`
- [x] v0.6.5 更自然的女声 + AI 音色处理：新增 melo（44.1 kHz）并设为默认；轻压缩 / 提亮 / 短混响
- [x] v0.6.6 播报提速：改成逐句流式（首声 3.6s → 1.5s），默认语速 1.12
- [x] v0.6.7 工作模式能出成品：新增 `office_write`；播报按分句切 + 首尾淡入淡出；最高权限开关
- [x] v0.6.8 稳定性：工作档也收悬浮球，语音阈值进配置
- [x] v0.6.9 播报改一路音频流；识别换 SenseVoice + 双门限 VAD
- [x] v0.6.10 声音不再发硬：后处理改成「柔和优先」
- [x] v0.7.0 能接复杂任务：`todo_write` 列计划、联网查证、长文分块写、`office_write` 出 PPT/表格、随时停止
- [x] v0.7.1 断点续跑 + 多文件资料（`checkpoint.py`、`project_init` / `project_status`）
- [x] v0.8.0 浏览器真交互（驱动本机 Edge，零下载）+ 多任务并行（最多 3 个）+ 断点列表
- [x] v0.9.0 跨任务共享笔记 + 浏览器多标签页 + 本地视觉模型当「眼睛」
- [x] v0.9.1 视觉默认只截活动窗口 + 限制 image tokens，单次 15s → 6–9s
- [x] v0.10.0 聊天也走云端，本地只留视觉；视觉模型可换 Qwen3-VL-8B
- [x] v0.10.1 视觉支持 GUI 专用模型（UI-TARS / Holo）的动作格式与归一化坐标
- [x] v0.10.2 接 UI-TARS-1.5-7B，模型完整性检查（半截文件不会被误用）
- [x] v0.10.3 模型下载走魔搭源，加 `tools/model_progress.py` 看进度
- [x] v0.11.0 UI-TARS 真正跑通（`--image-max-tokens` 是关键）；修截图缩放导致坐标偏小的老 bug
- [x] v0.12.0 视觉改走云端 + 九宫格粗定位 + 步数提到 60/100 + 鬼打墙熔断
- [x] v0.12.1 截图锁定「正在操作的窗口」，修掉窗口漂移
- [x] v0.13.0 `ui_find` 三层定位（OCR → 色块 → 九宫格），截图前临时置顶避开遮挡
- [x] v0.14.0 语义动作记忆：做过的操作存成宏，下次直接回放（`macro_save`）
- [x] v0.15.0 灵魂文件：长期偏好 + 简写约定，人格提示词重写
- [x] v0.16–v0.18 音色后端：CosyVoice 零样本复刻跑通、流式喂音频、音色特征只算一次（RTF 1.58 → 0.76）
- [x] v0.19.0 播报细节：修掉句首杂音、数字与网址转读法、缺麦克风自动重试
- [x] v0.20.0 聊天里的网址变成可点击链接，播报时点也念出来
- [x] v0.22.0 换回 VITS，数字按语种念
- [x] v0.23.0 `build_dataset`：把零散录音整理成训练数据集
- [x] v0.24–v0.26 GPT-SoVITS v2 部署 + 微调：CN/JP 两版参考、281 条混合训练、四语种试听，语速定到 1.35
- [x] v0.27.0 新增 Edge 神经语音后端（免费、需联网、中英文都自然）
- [x] v0.28.0 默认音色切到 Edge（晓晓）；IndexTTS-2 实测 RTF 7–9，弃用并删除
- [x] v0.29–v0.35 界面重构：冷调配色、字号阶梯、渐变纵深、合成式输入区、快捷卡片、
      消息悬停复制、等待跳动点、回到底部、拖文件进窗口、悬浮球重做
- [x] v0.37.0 主页改粒子星网核心 + 卡片每日轮换 + **按意图自动切档**（`eve_core/intent.py`）
- [x] v0.38.0 首页换成会看人的伊芙球：眼神跟随鼠标、悬停变亮、点击眯眼笑 + 涟漪
- [x] v0.38.1 界面截图入库（`docs/images/ui` + `docs/UI.md`），README 对齐现状
- [x] v0.39.0 README 重写对齐 v0.38；`eve_tts.py` 支持 `--backend` 与真实的后端体检
- [x] v0.39.1 修掉「激活窗口会把最大化取消」：`SW_RESTORE` 只在最小化时调用
- [x] v0.40.0 `ui_find` 候选打分与去重：普通 OCR 够确定就不跑增强那遍（0.89s → 0.53s），
      明显更优的候选直接定案，省掉一次「让模型选编号」的往返
- [x] v0.40.1 OCR 结果按图片内容缓存：同屏重复查找 206ms → 0.3ms；打分本身只占 0.3ms
- [x] v0.41.0 界面长期记忆：找过一次的控件存相对坐标，下次裁小块验证后直接点（570ms → 243ms）
- [x] v0.42.0 界面记忆补完：`mouse_click` 带 `target` 标签即可学习；`screen_read` 末尾注入【已知位置】，看到就直接点，不必再截图；`ui_memory=false` 时三条路径全部不存在
- [ ] 下一步：把每次操作的步数压下来（记「语义动作」而不是坐标，回放时用 `ui_find` 重定位）
- [ ] 打包：PyInstaller spec + 首次运行向导

## 实测数据

### desktop 档

| 场景 | 结果 |
| --- | --- |
| 「打开记事本」 | `app_launch` → 返回真实窗口标题与 hwnd，一步到位 |
| 「打开记事本并输入 hello from eve」 | 3 步（启动 → 激活 → 输入），约 2 秒 |
| 「输入：你好，我是 EVE」 | 中文走剪贴板 + Ctrl+V，正常 |
| 重复「打开记事本」 | 检测到进程已在运行，直接激活原窗口，不再开新实例 |
| 「关闭记事本」 | `window_close` 发送 WM_CLOSE，窗口消失；有未保存内容会提示 |

### 模型与运行时

| 场景 | 结果 |
| --- | --- |
| 本地模型生成 | 约 66 tok/s（Qwen3-VL-4B Q4_K_M，RTX 4060 Laptop 8G） |
| 引擎加载 | 3.4–3.8 秒 |
| `/use` 热切换 | 换端口、换 pid、各 3.4 秒，退出无残留 |
| `/scan` | 0.2 秒（不加载模型） |
| 云端 flash 单轮 | 约 1.3 秒 |
| 上下文压缩（本地 4B） | 10194 → 471 tokens，摘要 46 字，关键事实保住 |

### agent 端到端

| 场景 | 结果 |
| --- | --- |
| 「写贪吃蛇并保存」（本地 4B，desktop 档） | 4 步，自己选了记事本，最终 74 行 pygame 代码 |
| 「写贪吃蛇并保存」（DeepSeek Flash） | 8 步，**自己选了 VS Code**，118 行 tkinter 代码，41312 tokens / ¥0.045 |
