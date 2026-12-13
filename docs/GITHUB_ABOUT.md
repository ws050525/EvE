# GitHub 仓库配置（复制粘贴用）

仓库页右上角 **About → ⚙ (Edit repository details)**，把下面三段分别贴进去。

## Description（简介）

```
Windows 上的本地优先 AI 助手：能聊天，也能真的动手——开软件、点按钮、翻网页、写文章、做 PPT。
界面记忆让做过的操作第二次更快；支持多任务并行、断点续跑、语音唤醒与播报。
```

> GitHub 的简介上限 350 字符，上面这段约 90 字，放得下。
> 想让搜索更容易命中，可以只用第一句，把后面换成 `Topics`。

## Website（可选）

留空，或者填你自己的说明页。

## Topics（标签，逐个添加）

```
ai-agent
computer-use
desktop-automation
gui-automation
ui-memory
ocr
tts
voice-assistant
python
pyside6
deepseek
llm
windows
local-first
```

## 当前版本

`v0.42.3`（见 `eve_core/version.py`）。标签与版本号一一对应，
`git tag --list 'v*' | Sort-Object` 可以核对。

> 首页只显示当前版本，完整历程在 `docs/history/versions.md`。
