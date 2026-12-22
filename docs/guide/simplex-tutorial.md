# Simplex 实用教程

本文是关卡脚本作者需要的 Simplex 入门，不试图替代完整的原版语言规范。语法以本机 Turing Complete 2.1.334 的 `compile.dll` 检查结果为准。

编辑器的语法高亮和节点转换用于编辑，不会执行脚本。通过“检查脚本”只能证明代码通过原版编译器检查，不能证明电路在游戏中的运行结果正确。

## 文件与基本格式

关卡测试脚本通常命名为 `test.si`。脚本使用 UTF-8 文本，并遵循以下格式：

- 使用空格缩进，不接受 Tab。
- 语句通常一行一条，不使用分号结尾。
- 单行注释使用 `//`。
- 块注释使用 `/* ... */`，可以嵌套。
- `true` 和 `false` 是小写布尔值。
- 类型转换写成 `类型 值`，例如 `U32 cycle`、`S64 value`。
- 字符串使用双引号；带插值的模板字符串使用反引号。

```simplex
// 单行注释
let a = U32 10
let text = `value={a}`
```

## 常见类型

| 类型 | 用途 |
|---|---|
| `Int` | 测试周期、计数和普通整数 |
| `U1` 到 `U64` | 指定宽度的无符号整数 |
| `S1` 到 `S64` | 指定宽度的有符号整数 |
| `Bool` | 布尔条件 |
| `Str` | 文本 |
| `Input` | 当前关卡所有输入字段组成的结构体 |
| `Output` | 当前关卡所有输出字段组成的结构体 |
| `TestResult` | `pass`、`win` 或 `fail` |
| `None` | 无返回值函数的返回类型 |

位宽很重要。`U8` 和 `U32` 不会因为使用了同一个数值就自动具有相同宽度。需要明确改变类型时使用类型转换：

```simplex
let raw = U32 0xffffffff
let narrow = U16 raw
let signed = S64 raw
```

## 数字和文本

数字支持十进制、十六进制和二进制，并可用下划线分组：

```simplex
let decimal = 31337
let hexadecimal = 0x7fffffff
let binary = 0b1010_0101
let grouped = 1_000_000
```

不要使用浮点数。原版 Simplex 不接受 `1.5` 这类字面量。

普通字符串：

```simplex
let message = "Hello"
```

模板字符串会把 `{表达式}` 转成文本：

```simplex
let a = 12
let message = `A={a}`
set_error(message)
```

包含反引号的文本不能直接放进模板字符串。需要固定文本时优先使用双引号字符串。

## 变量与常量

### `let`

`let` 用于声明之后不再重新赋值的局部值：

```simplex
let a = U32 10
let doubled = a * U32 2
```

### `var`

`var` 声明的值可以重新赋值：

```simplex
var result = 0
result += 1
result = result * 2
```

函数内部声明是局部变量，只在当前函数调用中存在。顶层 `var` 是跨测试周期保存状态的全局变量：

```simplex
var call_count = 0

def check_output(cycle: Int, input: Input, output: Output) TestResult {
    call_count += 1
    return pass
}
```

### `const #名称`

编译期常量通常以 `#` 开头，适合保存固定测试向量：

```simplex
const #EDGE = [U32 0, 1, 0x7fffffff, 0xffffffff]

let first = #EDGE[0]
```

### 类型标注

原版脚本不接受下面这种变量类型标注：

```simplex
// 不要这样写
var value: U8 = 0
```

请在初始值上转换类型：

```simplex
var value = U8 0
```

## 运算符

常用运算包括：

```simplex
let arithmetic = (a + b) * c
let comparison = a < b
let bitwise = (a & 0xff) | (b << 8)
let logic = ready && !failed
let selected = condition ? yes_value : no_value
```

支持复合赋值：

```simplex
value += 1
value -= 2
value *= 3
value &= 0xff
value <<= 1
```

原版 Simplex 的优先级与常见语言不完全相同。特别是按位运算可能与加法处于同一优先级。为避免理解歧义，位运算和混合算术一律加括号：

```simplex
// 推荐
let low = value & U32 1
let shifted = (U32 1 << index) + carry
let mask = (a | b) & c
```

当前前端识别的二元优先级从低到高为：

| 优先级 | 运算符 |
|---|---|
| 1 | `||` |
| 2 | `&&` |
| 3 | `<`、`>`、`<=`、`>=`、`==`、`!=` |
| 4 | `+`、`-`、`|`、`^`、`&` |
| 5 | `*`、`/`、`%`、`<<`、`>>` |

同一优先级内按从左到右结合。不要依赖读者对这张表的记忆，复杂表达式应使用括号或拆成局部变量。

## 条件分支

使用 `if`、`elif` 和 `else`：

```simplex
if value > 10 {
    set_error("too large")
} elif value == 10 {
    return pass
} else {
    return fail
}
```

`else` 应与前一个右花括号写在同一行：`} else {`。不要把 `else` 单独放到下一行。

## `while` 循环

原版不支持 `for i in 0..4` 形式。需要循环时使用 `while`，并确保条件最终会结束：

```simplex
var index = 0
while index < 8 {
    if ((value >> index) & 1) == 0 {
        set_error("bit is zero")
        return fail
    }
    index += 1
}
```

循环中可以使用 `break` 提前结束，或使用 `continue` 进入下一次判断。不要在 `check_output` 中编写无法确定终止的无界循环。

## `switch`

```simplex
switch cycle % 3
    case 0 {
        set_error("zero is not accepted")
        return fail
    }
    case 1 { return pass }
    default { return win }
```

每个分支使用花括号。`default` 用于没有匹配项的情况。

## 函数

函数格式：

```simplex
def add(a: U32, b: U32) U32 {
    return a + b
}
```

无返回值函数使用 `None`：

```simplex
def show(value: U32) None {
    ui_set_text("value", str(value))
}
```

参数名后使用冒号和类型。参数前加 `$` 表示引用参数：

```simplex
def add_in_place($value: U32, amount: U32) None {
    value += amount
}
```

目前不要在函数调用中写 `f<Type>(...)` 形式。需要类型时使用类型值或让编译器推断。

## 结构体和数组

关卡的输入输出是结构体：

```simplex
def get_input(cycle: Int) Input {
    return Input {
        a: U32 cycle,
        b: U32 0,
    }
}
```

读取字段：

```simplex
let a = input.a
let b = input.b
```

数组字面量：

```simplex
let values = [U32 0, 1, 2, 3]
let second = values[1]
```

数组参数类型可写为 `Arr[U8]` 或嵌套的 `Arr[Arr[U8]]`。

### 自定义结构体和枚举

```simplex
type Pair Struct {
    left: U32,
    right: U32,
}

type State Enum[idle, running, finished]

let pair = Pair {
    left: U32 10,
    right: U32 20,
}

let state = running
```

结构体字段通过点号读取：

```simplex
let sum = pair.left + pair.right
```

自定义类型必须先在脚本顶层声明，再在函数和变量中使用。

## 测试函数骨架

一个普通关卡的脚本至少需要以下两个入口：

```simplex
def get_input(cycle: Int) Input {
    return Input {
        a: U32 0,
        b: U32 0,
    }
}

def check_output(cycle: Int, input: Input, output: Output) TestResult {
    if output.result_is_z {
        set_error("输出未连接或处于高阻态。")
        return fail
    }

    return pass
}
```

`get_input` 负责生成当前测试向量和返回 `Input`；`check_output` 负责读取电路输出、更新 UI、设置错误并返回测试结果。

更完整的关系见 [关卡与脚本如何关联](levels-and-scripts.md)。

## 有符号数边界示例

处理 32 位补码时，先转换成更宽的有符号类型，再参与可能溢出的运算：

```simplex
def signed32(value: U32) S64 {
    var result = S64 value
    if result >= 2147483648 {
        result -= 4294967296
    }
    return result
}

def saturating_add(a: U32, b: U32) S64 {
    var result = signed32(a) + signed32(b)
    if result > 2147483647 { result = 2147483647 }
    if result < -2147483648 { result = -2147483648 }
    return result
}
```

不要依赖窄类型自身完成边界运算，否则判题脚本可能先发生溢出。

## 常见错误

| 现象 | 常见原因 |
|---|---|
| 提示不接受 Tab | 使用了 Tab 缩进，改为空格 |
| `变量类型注解`错误 | 写成 `var x: U8`，改为 `var x = U8 0` |
| 浮点字面量错误 | 使用了 `1.5`，改用整数或定点换算 |
| 无法识别标识符 | 端口名、函数名或 UI id 拼写不一致 |
| UI 修改无效 | UI id 不存在、表格行列越界，或把 UI 修改放在不允许的位置 |
| 编译通过但关卡失败 | 编译检查不执行代码，仍需在游戏中验证电路和测试逻辑 |
| 多行表达式报错 | 优先把复杂表达式拆成局部变量，并检查运算符两侧空格 |
| `import` 报不支持 | 当前原版检查流程不验证跨 `.si` import；把相关代码放在当前文件，或分别检查各文件 |

运算符两侧保留空格，缩进统一使用四个空格，可以避免大多数难以定位的语法问题。

