# 第三方许可与源码

TIFViewer 自有代码使用 MIT + NO CLAUDE（MITNC-1.0）。该许可仅适用于本项目自有代码。下列第三方组件保留各自的许可、版权和授权权利。对 LGPL 组件的修改、替换及为调试修改而进行的逆向工程不受本项目许可限制。

## 随发行版使用的组件

| 组件 | 本次构建版本 | 许可与资料 |
| --- | --- | --- |
| Python | 3.12.10 | PSF License，见 licenses/third_party/python；[源码](https://github.com/python/cpython/tree/v3.12.10) |
| Qt / PySide6 / Shiboken6 | 6.12.1 | 采用 LGPLv3 许可选项，另有 Qt 第三方组件许可；[Qt 源码](https://github.com/qt/qtbase/tree/v6.12.1)、[Qt SVG](https://github.com/qt/qtsvg/tree/v6.12.1)、[Qt for Python 源码](https://github.com/pyside/pyside-setup/tree/v6.12.1) |
| libvips / pyvips-binary | 8.18.8 | LGPL，包含多种第三方库。见 libvips-binary/THIRD-PARTY-NOTICES.md 和 versions.json；[构建脚本和依赖版本](https://github.com/kleisauke/libvips-packaging/tree/v8.18.8)、[libvips 源码](https://github.com/libvips/libvips/tree/v8.18.8)、[二进制构建](https://github.com/kleisauke/pyvips-binary/tree/v8.18.8) |
| pyvips | 3.2.0 | MIT，见 pyvips/LICENSE.txt；[源码](https://github.com/libvips/pyvips/tree/v3.2.0) |
| CFFI | 2.1.1 | MIT-0，见 cffi/LICENSE；[源码](https://github.com/python-cffi/cffi) |
| LibTIFF / tiffcp | 4.7.2 | HPND，见 conda/libtiff；[源码](https://gitlab.com/libtiff/libtiff/-/tree/v4.7.2) |
| libdeflate、libjpeg-turbo、Lerc、XZ、zlib、zstd | 见下表 | 各自版权和许可见 conda 子目录及上游源码 |
| Lucide 图标 | 项目内置 | ISC，见 icons/LICENSE.txt |
| PyInstaller | 6.22.3 | GPL 加引导程序例外，见 pyinstaller/COPYING.txt；[源码](https://github.com/pyinstaller/pyinstaller/tree/v6.22.3) |
| Microsoft VC 运行库 | 随 Python、Qt 和 tiffcp 捆绑 | 见 conda/vc14_runtime 等许可；[Microsoft 许可说明](https://learn.microsoft.com/cpp/windows/redistributing-visual-cpp-files) |

TIFF 工具构建依赖版本为 libdeflate 1.27、libjpeg-turbo 3.2.2、Lerc 4.3.0、XZ 5.8.5、zlib 1.3.2、zstd 1.6.0。其源码分别见 [libdeflate](https://github.com/ebiggers/libdeflate)、[libjpeg-turbo](https://github.com/libjpeg-turbo/libjpeg-turbo)、[Lerc](https://github.com/Esri/lerc)、[XZ](https://github.com/tukaani-project/xz)、[zlib](https://github.com/madler/zlib)、[zstd](https://github.com/facebook/zstd)。构建配方来自 conda-forge，许可文本随发行版提供。

Qt Essentials 的 SPDX SBOM 随发行版放在 licenses/qt 中，包含上游完整 Essentials 清单，范围大于本应用实际使用的模块。Qt 的[第三方许可说明](https://doc.qt.io/qt-6/licenses-used-in-qt.html)提供各组件的许可详情。

## 替换库与获取源码

便携目录中的 _internal 保留独立的 Qt、PySide6 和 libvips 动态库。用户可以备份后替换为 ABI 兼容的修改版本。源码和上游构建方法见上表。项目未修改这些上游库。libvips 二进制内的依赖版本见 libvips-binary/versions.json。

重新分发时请保留许可及版权声明，提供对应版本的库源码和构建资料。若修改了 LGPL 库，需同时提供修改后的对应源码。安装包和 ZIP 均附带本清单及许可文本。正式对外分发前，应按实际捆绑组件及发行方式核验全部许可义务。
