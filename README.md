# TC Map Editor · 图灵完备关卡编辑器

**TC Map Editor** 是为《Turing Complete》（图灵完备）制作的非官方可视化关卡编辑器。你可以在游戏外绘制关卡地图，布置初始电路和底部界面，编写关卡说明、提示与对话，还可以用节点蓝图或 Simplex 编写测试用例生成程序，自动检查玩家的电路输出。

[下载 Windows 版](https://github.com/StarlyArtf/tc-map-editor/releases/latest) · [使用手册](docs/guide/README.md) · [Simplex 教程](docs/guide/simplex-tutorial.md) · [开发与构建](docs/development.md)

![蓝图与 Simplex 脚本编辑界面](docs/images/blueprint.png)

## 可以做什么

| 编辑内容 | 可视化操作 |
| --- | --- |
| 关卡地图 | 在 `main` 中摆放关卡节点，连接前置条件，设置全部满足或任一满足时解锁 |
| 电路布局 | 放置、旋转元件，连接导线，配置输入输出端口、元件预算和解锁奖励 |
| 关卡说明 | 编辑标题、目标、导师对话、提示和通关反馈 |
| 底部界面 | 拖放文本、图片和表格，用脚本更新测试过程中的显示内容 |
| 测试程序 | 在节点蓝图与 Simplex 源码之间切换，编写输入生成、结果判断和错误提示 |
| 工程管理 | 导入、保存和导出 campaign，管理共享脚本、指令集与关卡资源 |

## 第一次使用

1. 在 Windows 10 / 11（64 位）上解压完整的发行包，双击 `TCLevelEditor.exe`。无需安装 Python 或 Mod Loader。程序会直接进入编辑器，并显示“最近工程”开始页。
2. 程序自带按游戏 **2.1.344** 验证的原版关卡模板、123 张元件图像和原版编译组件。新建工程、预览元件、编辑电路和脚本编译检查都不需要安装游戏；要编辑已有地图，可选择“导入其他 campaign”，此时只需选择那一份 campaign 文件夹。
3. 点击“新建工程”打开创建向导，选择“从空白开始”保留基础教程、工坊和沙盒入口，或选择“从原版关卡创建”复制原版内容；已有工程可用“打开工程”或开始页的“最近工程”进入。
4. 新建关卡，设置脚本端口名称。在“蓝图/脚本”页编写测试程序，点击检查，编辑器会使用内置编译组件完成原版编译检查。也可通过“编译器”菜单选择其他游戏版本进行对照。窗口较窄时工程树与工具侧栏会自动收起，按 `F7` 可临时显示。
5. 保存工程，导出到单独的文件夹。要把导出的关卡实际运行起来，仍需在单独的《Turing Complete》游戏副本中验证电路、界面和通关条件。

**保存**只写入编辑器工程。**导出**生成供游戏读取的 `campaign` 目录。首次使用建议保留原始关卡和存档备份。

## 测试用例如何工作

在[八位取反示例](examples/invert-8.si)中，输入端口叫 `a`，输出端口叫 `result`。可以让 `get_input(cycle)` 依次给出 0 到 255，再由 `check_output` 检查输出。第一轮输入 0 应输出 255，最后一轮输入 255 应输出 0。检测到高阻态或错误结果时返回 `fail`，全部通过后返回 `win`。

[关卡与脚本如何关联](docs/guide/levels-and-scripts.md) · [节点蓝图](docs/guide/blueprint.md) · [底部 UI 与脚本](docs/guide/ui-and-script.md) · [编译与游戏内验收](docs/guide/compile-export-test.md)

## 从源码启动

~~~powershell
git clone https://github.com/StarlyArtf/tc-map-editor.git
cd tc-map-editor
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe run_editor.py
~~~

仓库包含 Python 编辑器、测试和构建工具。目录说明及测试命令见[开发指南](docs/development.md)。需要程序化编辑时可参考 [MCP 接口](docs/agent-guide.md)。

## 说明

本项目由玩家独立制作，与《Turing Complete》官方无隶属关系。游戏及相关素材归原权利人所有。编译检查可以发现语法和类型错误，实际运行效果仍需在游戏内验证。

[更新记录](CHANGELOG.md) · [第三方说明](THIRD_PARTY_NOTICES.md) · [反馈问题](https://github.com/StarlyArtf/tc-map-editor/issues)
