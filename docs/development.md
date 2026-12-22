# 开发与构建

## 目录

| 路径 | 内容 |
| --- | --- |
| `src/tclevel/` | 工程读写、原版电路编解码、布线、元数据和导出 |
| `src/tclevel/ui/` | PySide6 工作台、画布、属性面板和脚本编辑器 |
| `src/tclevel/blueprint/` | 节点蓝图、脚本生成和导出检查 |
| `src/tclevel/agent/` | MCP 服务与运行中的编辑器连接 |
| `src/tclevel/data/` | 编辑器图标、元件定义、原版关卡文件清单 |
| `examples/` | 可在编辑器中使用的 Simplex 示例 |
| `tests/` | 核心逻辑、界面和本机游戏集成测试 |
| `tools/` | Windows 构建、打包与验收脚本 |
| `docs/guide/` | 关卡作者手册 |

## 运行与测试

在 Windows 上安装 Python 3.12，按 [README](../README.md) 创建虚拟环境。编辑器会搜索 Steam 安装目录。非默认安装位置可通过环境变量 TC_GAME_DIR 指定。完整测试需要本机游戏 2.1.344 及原版编译器，部分 Windows 权限测试会按系统能力跳过。

~~~powershell
$env:TC_GAME_DIR = 'C:\Games\Turing Complete'
$env:QT_QPA_PLATFORM = 'offscreen'
.\tools\python.ps1 -m unittest discover -s tests -v
~~~

上面的安装路径仅作示例。运行界面前移除当前终端的 QT_QPA_PLATFORM 设置。项目的 Python 启动脚本仅为子进程配置临时目录和模块路径。

## 构建 Windows 版

~~~powershell
.\tools\python.ps1 -m pip install pyinstaller
.\tools\build.ps1
~~~

标准包和 SHA-256 校验文件生成在 dist 目录。标准包包含图形编辑器、编译检查子进程、MCP 服务、经 2.1.344 验证的关卡模板、元件图片，以及 `compiler` 目录中的原版编译组件。构建时可用 `-Game` 指定用于提取这些资源的本机游戏目录，未指定时会自动查找。公开发布前检查 ZIP 内容，确认没有混入游戏 EXE、引擎 DLL、转发用 `compile.dll`、个人工程、会话凭据或日志。仅限本机使用的离线副本不可作为公开附件。

测试版工程和导出目录应与游戏安装目录分开。游戏更新后，请先用 tools/verify_campaign.py 验证电路和关卡配置能否无损往返，再更新清单与适配测试。
