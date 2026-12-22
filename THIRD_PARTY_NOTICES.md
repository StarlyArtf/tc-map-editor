# 桌面编辑器依赖

- PySide6-Essentials 6.10.2 / Shiboken6 6.10.2：Qt for Python。安装包元数据列出 LGPL-3.0-only OR GPL-2.0-only OR GPL-3.0-only。项目与源码：https://code.qt.io/pyside/pyside-setup.git/ 。许可证说明：https://doc.qt.io/qtforpython-6/licenses.html 。
- Qt 动态库：随 PySide6-Essentials 分发，保留为独立动态库。
- PyInstaller：用于构建独立程序，许可及 bootloader 例外见 https://pyinstaller.org/en/stable/license.html 。

公开发行包为创建、预览和编译检查工程自带经 2.1.344 验证的原版关卡模板、元件图像及原版编译组件（`compile_real.dll` 与其运行所需的 `libgcc_s_seh-1.dll`、`libwinpthread-1.dll`）。安装包不包含游戏 EXE、引擎 DLL 或用于转发的 `compile.dll`。要把导出的 campaign 实际运行起来，用户仍需在自己的《Turing Complete》中验收。游戏、元件图像和原版编译组件的权利归原权利人所有。

# Native circuit format

`src/tclevel/codec.py` independently adapts the native format described by
Stuffe/save_monger, commit `2ef0e5b3b76915e1b0a23a88fcbd885371cdb68e`
(v2.1.326), including common.nim and version readers/writer. Upstream declares
the main source CC0: https://github.com/Stuffe/save_monger/tree/2ef0e5b3b76915e1b0a23a88fcbd885371cdb68e
The raw Snappy codec is an independent Python implementation; SuperSnappy is
not bundled or linked.
