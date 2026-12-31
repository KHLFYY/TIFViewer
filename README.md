# TIFViewer

Windows 工程 TIFF 查看器，使用 Python、PySide6 和 libvips。

## 启动

双击「启动 TIFViewer.cmd」。也可以将 TIFF 文件拖到该启动脚本上。

在 PowerShell 中运行

```powershell
cd C:\Users\KH\Desktop\TIFVIEWER
.\.venv\Scripts\python.exe src\tifviewer\main.py
```

## 使用

- 打开 TIF 后点击左侧缩略图翻页。
- 滚轮缩放，按住中键拖动图纸。
- 使用工具栏「适应窗口」或「100%」调整显示。
- 「合并 TIF」选择多个文件并指定输出路径。
- 缩小时根据当前显示比例实时重采样可见区域，以保留细线的覆盖率。
- 「打印」打开实体打印窗口，可选择打印机、纸张、方向、缩放和页面范围，并实时预览。
- 默认根据 TIFF 的分辨率标签推算纸张尺寸。缺少有效物理分辨率时使用 A4 并适应纸张。打印机支持的尺寸以驱动为准。
- 「转PDF」直接保存全部页面，默认使用当前 TIFF 的文件名。原始尺寸模式下，超出纸张的部分会被裁切。输出为栅格图像。

## 跨窗口插入

同时打开两个 TIFViewer 实例，将两个窗口并排放置。从一个窗口的缩略图拖到另一个窗口的缩略图区域。蓝线显示插入位置，松开后目标窗口插入页面，源窗口保持不变。也可以用 Ctrl 或 Shift 选中多页后一起拖入。

目标窗口支持撤销和另存。页面在另存前引用原始 TIFF 文件，请保持来源文件可访问。跨窗口功能仅适用于本机运行的新版 TIFViewer。

## Windows 环境

本机已配置 Python 3.12 虚拟环境。新电脑需要安装 64 位 Python 3.12，然后在项目目录执行

```powershell
powershell -ExecutionPolicy Bypass -File .\setup-windows.ps1
```

脚本安装 requirements.txt 中的依赖，并通过 conda-forge 将 LibTIFF 工具安装在 .tools 下。运行时优先使用项目内的 tiffcp。虚拟环境、工具和本地测试图纸均不纳入 Git。

## 测试

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests
```

如需执行实际图纸集成测试，将样本放在 dwg 目录，命名为 dwg1.tif、dwg2.tif、dwg3.tif。测试覆盖打开、缩略图、翻页、显示比例、合并像素和 PDF 页面尺寸检查。实际打印机输出与鼠标操作仍需在 Windows 桌面上观察。

## 界面与快捷键

工具栏使用图标和文字。Ctrl+0 适应窗口，Ctrl+Shift+P 转 PDF，Ctrl+P 打印。

工具栏图标来自 [Lucide](https://lucide.dev/icons/)，许可文件位于 `src/tifviewer/assets/icons/LICENSE.txt`。

## 许可证

本项目采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE)。该许可允许一般使用、修改和分发，并将 Anthropic 及条款定义的关联方排除在授权范围之外。许可原文来自 [The Shop 的 MITNC-1.0](https://github.com/the-shop/mitnc/blob/c60939f0d38bcd3368c16680de33d2cf96adb87a/LICENSE)。第三方图标的许可见 `src/tifviewer/assets/icons/LICENSE.txt`，其他依赖遵循各自的许可。

## 0.2 性能优化

主视图使用 libvips 按可见区域异步渲染，缩小时按当前比例重采样。缩略图任务限制并发，并优先处理当前页和可见区域附近的页面。快速翻页会跳过过期任务。

Windows 本机使用 `tools/benchmark_viewer.py` 对独立进程进行测量。以下为一次测试的峰值工作集，单位 MiB。结果受文件压缩方式、缓存和系统状态影响。

| 样本 | 0.1 | 0.2 |
| --- | ---: | ---: |
| dwg1 | 666.5 | 247.6 |
| dwg2 | 523.5 | 226.2 |
| dwg3 | 322.2 | 220.8 |

运行示例

```powershell
.\.venv\Scripts\python.exe tools/benchmark_viewer.py dwg/dwg1.tif
```

打印和 PDF 导出仍按原始页面分辨率处理，峰值内存可能高于查看时。部分压缩 TIFF 的区域读取也可能需要解码较大范围。

## Windows 便携版

先运行 `setup-windows.ps1` 安装运行环境和 LibTIFF，再执行

```powershell
powershell -ExecutionPolicy Bypass -File .\tools\build-windows.ps1
```

生成的 `dist\TIFViewer\TIFViewer.exe` 可在 Windows 64 位环境运行。移动时请复制整个 `dist\TIFViewer` 文件夹。打包产物不纳入 Git。当前 EXE 未进行代码签名。

可使用打包后的程序执行自检，报告写入指定路径

```powershell
Start-Process .\dist\TIFViewer\TIFViewer.exe -ArgumentList '--self-test "C:\图纸\sample.tif" "C:\Temp\report.json"' -Wait
```

自检覆盖显示、图标、PDF 和 TIFF 合并。发布便携版前应检查所捆绑的 Qt、PySide6、libvips、LibTIFF 等第三方组件的许可及再分发要求。项目自身的许可见 LICENSE。

### 精简便携版与 ZIP

运行 `powershell -ExecutionPolicy Bypass -File .\tools\build-windows.ps1 -Zip` 可同时生成 `dist\TIFViewer-portable.zip`。解压后运行文件夹内的 EXE。

打包仅保留当前界面使用的 Qt 插件和 tiffcp 所需的 DLL。开发版环境不受裁剪影响。本机测得解压后约 101 MB，ZIP 约 44 MB，具体大小随依赖版本变化。

## 1.1 发布与安装

- 便携版解压后运行 `TIFViewer.exe`，保留同目录的 `_internal` 文件夹。
- 安装版支持当前 Windows 用户安装，自动创建开始菜单和桌面快捷方式。卸载仅删除安装清单中的文件。
- 程序适用于 Windows x64。安装包和便携版未进行代码签名，Windows 可能显示未知发布者提示。
- 自有代码许可见 [LICENSE](LICENSE)，第三方许可和源码地址见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。

从源码重新构建测试、ZIP 和安装包

```powershell
powershell -ExecutionPolicy Bypass -File .\setup-windows.ps1
powershell -ExecutionPolicy Bypass -File .\tools\build-release.ps1
```

结果位于 `dist`。详细发布检查见 [RELEASE.md](RELEASE.md)。

### 安装范围与窗口状态

- 安装时可选择仅为当前用户安装，或为所有用户安装。前者默认安装至 `%LOCALAPPDATA%\Programs\TIFViewer`，后者默认安装至 `C:\Program Files (x86)\TIFViewer` 并请求管理员权限。
- 选择路径后可勾选桌面快捷方式和默认打开方式。默认打开方式选项会在安装结束后打开 Windows 设置，由用户确认 .tif 和 .tiff 的关联。
- 首次启动默认最大化。正常退出后，程序会记住窗口的位置、大小和最大化状态。

上述安装范围与窗口记忆功能自 1.2 起提供。
