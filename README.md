# 划词即译

看英文网页时，查一句话往往要复制、切标签页、粘贴，再切回来。划词即译让你留在原来的窗口里。鼠标拖过那句话，松手后，译文就在光标旁一段段出来。

**[下载 Windows x64 便携版](https://github.com/momohiiii/selection-translator/releases/latest)**

![在 Windows 中选中一句英文后，光标旁显示中文译文和复制按钮](docs/popup-preview.jpg)

## 一分钟上手

1. 从 Releases 下载 Windows ZIP，完整解压到一个固定文件夹。
2. 双击 `启动划词即译.cmd`，填入**你自己的 DeepSeek API Key**，然后保存。
3. 在网页或文档里拖选一句话，或者双击一个单词。需要带走译文时，点「复制译文」。

便携包自带 Python 和 Tk。面向 Windows 10 / 11 x64，已在 Windows 11 上用 Chrome 和记事本实测。

- **偶尔没弹出来？** 先选中文字，再按 `Alt + Shift + T`。快捷键可能临时借用剪贴板，并尽量恢复原内容。
- **平时想译成另一种语言？** 从托盘打开设置。默认中文译英文，其他语言译简体中文，也可以指定目标语言。
- **每天都要用？** 在托盘设置里开启「登录 Windows 后自动启动」。移动文件夹后，在新位置把这个开关关一次再打开，更新启动路径。

## 选区和密钥

触发翻译时，选中的文字会发送给 DeepSeek。你填写的 Key 由 Windows 用户级加密保护，保存在当前帐户的 `%LOCALAPPDATA%\DeepSeekSelectionTranslator`。也可以通过自己的 `DEEPSEEK_API_KEY` 环境变量提供 Key。

自动取词取决于前台应用能否提供文本选区。遇到扫描件或图片，需要先做文字识别，再翻译可选中的文字。

## 反馈与开发

哪个应用里划不出来，或者哪句明显译偏了，欢迎 [开一个 Issue](https://github.com/momohiiii/selection-translator/issues/new)。Windows 版本、应用名称和一段可以公开的测试文字，通常就够复现了。

使用已安装的 Windows Python 和 Tk，双击 `启动划词翻译.cmd`，或者运行 `python translator.pyw`。

```powershell
python -B -m unittest discover -s tests -v
python -B build_release.py
```

构建使用 `.python-version` 指定的 Windows x64 Python 和 Tk。构建脚本检查发行内容，并用解压出来的 Python 在空配置下实际加载应用。校验通过后，ZIP 写入 `dist`。

[MIT 许可证](LICENSE) · [第三方许可说明](THIRD-PARTY-NOTICES.md)
