# 发布流程

## 构建

在 Windows x64 安装 Python 3.12，进入项目目录运行

~~~powershell
powershell -ExecutionPolicy Bypass -File .\setup-windows.ps1
powershell -ExecutionPolicy Bypass -File .\tools\build-release.ps1
~~~

脚本运行测试、构建便携版和 ZIP、编译 NSIS 安装包，并在 dist/release 生成版本化文件及 SHA256SUMS.txt。NSIS 3.11 仅用于构建，下载后校验 SHA-256。

## 发布检查

1. 确认 pytest 通过。本地 TIFF 样本放在 LOCAL/dwg。
2. 使用 TIFViewer.exe --self-test <样本路径> <报告路径> 验证便携版。
3. 使用安装包 /S /TESTMODE /D=<隔离的空目录> 测试安装。测试模式只在隔离目录创建快捷方式，不写系统注册表。
4. 运行隔离安装目录中的自检，再执行 Uninstall.exe /S。检查安装文件已移除，额外文件仍然保留。
5. 手动验证管理员安装、默认应用设置、打印机预览与实际单面及双面输出。
6. 核对 THIRD_PARTY_NOTICES.md、随包许可文本和 Qt SPDX SBOM，检查 SHA-256。
7. 更新 [CHANGELOG.md](CHANGELOG.md)，提交版本标签并上传对应发布附件。

安装包和便携版未签名。实际打印和跨电脑安装需要在对应设备上验证。

## 许可

自有代码和第三方组件使用各自的许可。源码链接、版本及许可资料见 THIRD_PARTY_NOTICES.md 和 third_party/licenses。再分发时须按适用许可保留声明、提供对应源码及构建资料，并保留替换库的能力。
