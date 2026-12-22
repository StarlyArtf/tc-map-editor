# 1.0.5 接口覆盖清单

这次问题确实暴露了编辑器的遗漏：共享脚本能被原版读取，却没有编辑入口；
检查器还无条件调用可选的 get_input。1.0.5 已提供共享资源编辑器并修复有效脚本解析。

## 对照范围

以本地 Turing Complete 2.1.334 的生成仿真源码和原版 campaign 为依据：
97 份关卡元数据、91 份 Simplex 脚本。此清单覆盖关卡作者接口，不代表整个引擎。
编译检查只检查类型与语法，不模拟宿主函数的运行效果。

| 范围 | 核实总数 | 1.0.5 提供情况 |
|---|---:|---|
| 公开宿主函数名称 | 30（31 个签名） | 编译上下文和蓝图函数选择均覆盖；get_component_count 有 0/1 参数重载 |
| 原版出现的配置字段 | 34 | 23 个有专用控件，11 个通过 meta.txt 源码编辑 |
| 原生 ComponentType 枚举 | 105 | 编译上下文包含全部 105 个；另有 19 个目录兼容符号未在该原版枚举核实 |
| 标准回调 | 6 | 可选声明、签名检查；未声明时不强行调用 |
| 共享数据目录 | 1 个原版目录，12 处引用 | 可编辑共享文本，无需 meta.txt；本关 test.si 优先 |

原版 12 处 shared_data_folder 引用中，7 个关卡实际通过缺失本地脚本使用共享 test.si，
其余存在本地脚本。7 个共享消费者都通过实际 compile.dll 检查。

## 尚无专用控件的 11 个配置字段

以下字段可在“关卡属性 → meta.txt 源码”编辑，保存和导出保留；尚无专用表单或选择器。

| 字段 |
|---|
| arch_input_word_size |
| complete_on_load |
| copy_solution_to_architecture |
| default_architecture |
| delete_immutables_by_label |
| forced_wire_speed |
| hint_kind |
| test_assembly_component |
| test_instruction_count |
| unlocks_pages |
| unlocks_special |

## 30 个公开宿主函数

| 用途 | 名称 |
|---|---|
| 周期、测试与评分 | get_cycle, get_test, get_gate_score, get_delay_score, get_component_count, get_last_time |
| UI | ui_set_position, ui_set_width, ui_set_hidden, ui_set_size, ui_set_column_header_size, ui_set_row_header_size, ui_set_color, ui_set_address_color, ui_set_instruction_color, ui_set_description_color, ui_set_column_header_color, ui_set_row_header_color, ui_set_text, ui_set_image_name, ui_set_instruction |
| 错误信息与键盘 | set_error, add_keyboard_value |
| 内存、端口与屏幕 | get_memory, get_load_port_input, get_screen_connection, get_screen_settings, get_output, get_ram_value, set_ram_value |

蓝图现在显示全部名称与参数；并不等于每个函数都有专用可视化向导。
ui_set_instruction 的首参是数字索引，不再显示 UI 控件选择器。
get_screen_connection 返回 Str；get_ram_value 返回所指定的类型。

## 保留的边界

- 19 个额外兼容符号：com_cc_input_buffer、com_pipelined_load_port 和 17 个 com_deleted_*。
  不能将其标记为已验证的原版公开枚举。
- get_command、get_setting、set_setting、set_text 及调度器等属于生成源码内部实现，
  没有当作关卡作者公开 API 计入 30 个名称。
- 跨文件 import 没有已验证的原版编译接口，编辑器会明确报告不支持；
  shared_data_folder 的原版文件回退不属于 import。
- 新建任意可视化关卡类型、游戏内仿真和通关验收不在上述覆盖率分母中。

## 本次补齐

共享资源入口、有效脚本与未保存缓冲解析、共享文件导出、依赖关卡检查、
可选回调、切换式输入 enabled 字段、公开函数菜单和参数/返回类型。
共享路径支持 Windows 大小写及分隔符，禁止跳出 campaign，保留外部修改冲突检查。
