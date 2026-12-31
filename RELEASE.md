# TIFViewer 发布记录

## 构建

在 Windows x64 上安装 Python 3.12，运行 setup-windows.ps1，然后运行 tools/build-release.ps1。构建脚本执行测试、PyInstaller 打包、ZIP 压缩和 NSIS 安装包编译。

NSIS 3.11 由构建脚本从 Tauri 的 NSIS 镜像下载，并以 NSIS 原始发行包的 SHA-256 校验。NSIS 仅用于构建。应用以目录模式打包，Qt 和 libvips 动态库可独立替换。

## 发布检查

1. 运行 pytest，使用实际 TIFF 样本检查显示、缩放、排序、导出和合并。
2. 用 TIFViewer.exe --self-test <样本路径> <报告路径> 验证便携版。
3. 使用安装包 /S /TESTMODE /D=<隔离的空目录> 测试安装。测试模式不写注册表和快捷方式。
4. 在隔离目录运行自检，再以 Uninstall.exe /S 卸载。检查用户额外文件仍然保留。
5. 核对 THIRD_PARTY_NOTICES.md、随包许可文本和 Qt SPDX SBOM，计算 SHA-256。

## 1.0 本机验证

- 28 项自动测试通过。
- 三个 TIFF 样本的便携版显示、PDF、合并自检通过。
- 安装包在隔离目录安装、运行和卸载成功，额外文件得到保留。
- 合并校验改用流式计算，避免额外的整页像素缓冲。
- 精简 Qt 组件并限制 tiffcp 依赖，保留打印和 PDF 功能。

实体打印机输出和跨电脑安装仍需在对应硬件上验收。发布物未签名。

## 许可

自有代码和第三方组件使用各自的许可。源码链接、版本及许可资料见 THIRD_PARTY_NOTICES.md 和 third_party/licenses。再分发时须保留第三方权利，并按适用的 LGPL 等条款提供对应源码、构建资料及替换库的能力。

## 1.1 安装包优化

- 安装后自动创建桌面快捷方式，卸载时移除。
- 安装许可页说明 The Shop 为许可模板的原始署名，软件作者为 Zhao Guihang/KHLFYY。
- 更新 Windows 文件版本与安装包版本。

## 1.2

- Dual-scope installation with on-demand administrator elevation.
- Optional desktop shortcut and Windows default-app settings integration.
- Remember window size, position and maximized state.
