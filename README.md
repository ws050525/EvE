# EVE

**Windows 上的本地优先 AI 助手：能聊天，也能真的动手。**

打开软件、点按钮、翻网页、写文章、做 PPT —— 不是把代码贴给你，而是把活干完再把结果交给你。

![空态](docs/images/ui/01-hero-orb.png)

---

## 它和"只会聊天"的助手有什么不同

| | |
| --- | --- |
| **真的动手** | 驱动真实窗口：启动程序、点按钮、填表单、按快捷键。不是模拟，是真的在你桌面上操作 |
| **做完会自己看一眼** | 点击、输入、按快捷键后自动比较目标窗口的前后画面（像素差异 + OCR），没看到变化就明确告诉模型“别认定成功”，省掉一轮 `screen_read` |
| **记得住** | 第一次摸索一个软件要花时间，第二次直接落在那个按钮上。界面记忆按"程序 + 控件"存相对坐标，用之前裁一小块图验证，对不上就当没记住 |
| **会自己切档** | 说"打开记事本"就进桌面档，说"写份周报"就进工作档；判不出来就保持当前档，不打断你 |
| **多任务并行** | 最多 3 个任务同时跑，各有自己的上下文和花费账本；切任务只换视图，后台继续 |
| **随时能停能续** | 忙的时候发送键变"停止"；停了会存档，点「继续」接着做，不用把需求重讲一遍 |
| **看得懂界面** | 截图直接交给多模态模型（DeepSeek Flash），配合 OCR / 色块 / 九宫格三层定位，说得出也指得准 |
| **能说话** | 喊「伊芙」唤醒，说完自动断句识别；回复用神经语音念出来（默认微软晓晓） |
| **24 小时待命** | 关窗/最小化只是躲到后台（悬浮球 + 托盘），完成、出错、需要许可都会弹托盘通知；`Ctrl+Alt+E` 随时唤回主窗口；托盘里可一键开启开机自启动 |
| **到点自己做事** | 说「每天早上九点提醒我喝水」就记成定时提醒；说「每周五整理周报」则记成定时任务，到点让伊芙实际执行。支持一次 / 每天 / 每周 / 工作日 |

## 快速开始

**环境**：Windows 10/11 + Python 3.11。核心只用标准库，界面与语音另需几个包。

```powershell
git clone https://github.com/ws050525/EvE.git
cd EvE

# 界面与语音依赖
pip install PySide6 sounddevice soundfile numpy sherpa-onnx edge-tts winsdk pillow opencv-python
```

配置在 `config.toml`，最少改一处（也可以在界面里点「配置 API Key」）：

```toml
[models.deepseek-flash]
kind = "cloud_api"
base_url = "https://api.deepseek.com/v1"
model = "deepseek-flash"
api_key_ref = "deepseek"     # Key 加密存在 .data/keys.json
```

跑起来：

```powershell
python eve_gui.py            # 图形界面（推荐）
python eve_cli.py            # 命令行
python eve_cli.py --once "打开记事本并输入 hello"
```

## 能干什么

```
"帮我把下载文件夹里的文件按类型分好"
"做一份 8 页的 AI 编程助手市场格局 PPT，要有来源"
"搜一下这周显卡价格，整理成表格"
"在网易云搜《晴天》播放，然后把歌名发到微信文件传输助手"
```

工作档跑的是「列计划 → 查证 → 分块写 → 生成文件 → 自检」：

- 不确定的事实先搜再读正文，至少两个独立来源对得上才写进交付物
- 长文分块续写，不会被输出上限截断
- 生成后用 `fs_list` / `shell_exec` 确认文件真的存在、大小合理
- 自检不过就不交付

## 界面

深色、克制，尽量少让人学新东西。开口说话后，首页那颗球会缩成 26px 飞进顶栏，把空间让给对话。

| 空态 | 对话 |
| --- | --- |
| ![空态](docs/images/ui/01-hero-orb.png) | ![对话](docs/images/ui/05-chat.png) |

更多截图与交互说明见 [docs/UI.md](docs/UI.md)。

## 它是怎么工作的

```
eve_core/     配置、provider、运行时、计费、意图判档、语音、OCR、视觉、界面记忆
eve_agent/    主循环、上下文裁剪、人格、灵魂文件、宏、断点、共享黑板、工具
eve_ui/       PySide6 界面：主题、卡片、球体、聊天视图、Qt 桥
prompts/      三个档位的 system prompt
tests/        纯逻辑测试（不需要模型、不联网）
```

- **模型是一等公民**：`[models.*]` 声明有什么，`[modes.*]` 只声明用哪个；换本地 GGUF、换云端厂商都只改配置
- **本地引擎按需拉起**：动态端口，退出即释放
- **权限分明**：中高风险操作（写文件、跑命令）默认要确认；「完全权限」是一键切换，胶囊会变色提醒

## 关于隐私与网络

- **云端模型**：对话内容会发给你配置的 API 供应商（默认 DeepSeek）
- **播报**：默认 Edge 神经语音，**要联网**，文本会发到微软；要全程本机就设 `tts_backend = "gptsovits"` 或 `"vits"`
- **本地文件**：文件工具的读写限制在 `work_root` 内，越界一律拒绝
- **API Key**：用 Windows DPAPI 加密存到 `.data/keys.json`，不落明文

## 当前版本

**v0.52.0** — GUI 操作自动校验：点完 / 输完 / 按完快捷键先自己看目标窗口有没有变，没变会明确提醒模型。

完整版本历程（从 v0.1 起）见 [docs/history/versions.md](docs/history/versions.md)，
全部标签见 [Tags](https://github.com/ws050525/EvE/tags)。

## 开发

```powershell
# 29 个文件 / 362 项，纯逻辑，不需要模型也不联网
Get-ChildItem tests -Filter *.py | ForEach-Object { python $_.FullName }
```

**详细文档**：

- [docs/features.md](docs/features.md) — 完整功能说明（语音与音色、浏览器操作、权限、断点续跑、配置项、实测数据）
- [docs/UI.md](docs/UI.md) — 界面截图与交互
- [docs/history/versions.md](docs/history/versions.md) — 版本历程
- [docs/experiment-ui-memory.md](docs/experiment-ui-memory.md) — 界面记忆对照实验
- [docs/ROADMAP.md](docs/ROADMAP.md) — 后续计划（含暂缓的安全模式）
- 设计文档：`design-mvp.md`（整体）、`design-ui.md`（界面）、`design-mascot.md`（形象）、`design-persona.md`（人格）

## 说明

- 只支持 **Windows**（大量依赖 Win32 API 与 Windows 自带 OCR）
- 个人项目，接口与配置可能随迭代变化
- 尚未指定开源许可证

## 致谢

界面用 PySide6；识别与唤醒用 sherpa-onnx；语音合成可用微软 Edge TTS，或本地 GPT-SoVITS / VITS；
浏览器操作直接驱动本机已装的 Edge（走 CDP），不下载额外浏览器。
