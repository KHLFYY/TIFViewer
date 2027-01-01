# TIFViewer

轻量 Windows TIF/TIFF 图纸查看器，使用 PySide6 和 libvips。支持多页查看、实时缩放、页面整理、合并、打印和转 PDF。

## 使用

- [简明使用说明](USAGE.md)
- [GitHub 发布版本](https://github.com/KHLFYY/TIFViewer/releases)

便携版解压后运行 TIFViewer.exe，保留同目录的 _internal 文件夹。安装版可选择仅为当前用户或为所有用户安装。设置 TIF 默认打开方式需在 Windows 设置中确认。发布包未签名。

## 开发环境

安装 64 位 Python 3.12 后，在项目目录运行

~~~powershell
powershell -ExecutionPolicy Bypass -File .\setup-windows.ps1
~~~

随后双击「启动 TIFViewer.cmd」，或运行

~~~powershell
.\.venv\Scripts\python.exe src\tifviewer\main.py
~~~

脚本安装 Python 依赖和 LibTIFF 工具。虚拟环境与本地工具不纳入 Git。

## 测试与打包

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q tests
powershell -ExecutionPolicy Bypass -File .\tools\build-release.ps1
~~~

测试图纸放在 LOCAL/dwg，命名为 dwg1.tif、dwg2.tif、dwg3.tif。缺少本地样本时，相关测试会跳过。Logo 源文件可放在 LOCAL/LOGO。LOCAL 和 TO DELETE 均不纳入 Git。

发布产物位于 dist/release。仅构建便携版时运行 tools/build-windows.ps1，添加 -Zip 可生成 ZIP。发布流程见 [RELEASE.md](RELEASE.md)，版本变更见 [CHANGELOG.md](CHANGELOG.md)。

## 实现与许可

主视图使用 libvips 异步渲染可见区域，缩小时实时重采样。打印及 PDF 导出可能需要解码完整页面，内存占用随图纸变化。

项目自有代码采用 [MIT + NO CLAUDE（MITNC-1.0）](LICENSE)。工具栏图标来自 Lucide，许可见 [图标许可](src/tifviewer/assets/icons/LICENSE.txt)。依赖的许可与源码信息见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
