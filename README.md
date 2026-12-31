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
- 「文件 → 页面设置」可调整纸张、方向和页边距。「打印」调用 Windows 打印对话框，可选择 Adobe PDF 等已安装打印机。
- 默认根据 TIFF 的分辨率标签推算纸张尺寸。缺少有效物理分辨率时使用 A4 并适应纸张。打印机支持的尺寸以驱动为准。
- Windows 打印对话框可能提示应用不支持预览。可在页面设置中检查纸张和方向。输出为原始栅格图像，PDF 的最终效果取决于打印机驱动。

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
