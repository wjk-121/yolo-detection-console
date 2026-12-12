# -*- coding: utf-8 -*-
"""控制台统一输出样式（开发版 / 打包版共用同一份定义）。

本文件只负责"长什么样"，不含任何业务逻辑，也不 import 任何业务模块：
  - 开发版 launcher.py 与本项目根同目录，直接 import console_ui；
  - 打包版 launcher_portable.py 在包根，把 app/ 加入 sys.path 后 import 同一份。

改动方向（单一真源）：
  改这里的样式 → 开发版立即生效；
  重新执行构建的 stage 步骤 → 该文件由 SRC_EXTRA_INCLUDE 带进 app/，打包版同步生效。

【颜色方案（2026-12-12 定稿）】
整屏不再全是白色，但也不铺满彩色，按"冷色搭骨架、亮色标重点"的原则：
  - 青蓝：Logo、分隔线、大标题、字段名 → 搭结构，扫一眼知道哪块是哪块
  - 绿色：[OK]、服务就绪、访问网址、版本号数值 → 一眼看到成功信息和关键地址
  - 黄色：密码、Ctrl+C、需要留意的提示 → 提醒但不当错误吓人
  - 灰色：底部小字说明、后端原始日志前的引导 → 退到背景，不抢视线
  - 红色：只在真失败/错误时出现，平时不露面

【两个必须注意的技术点】
1. 颜色用 ANSI 转义码实现。Windows 控制台默认不一定开启虚拟终端支持，
   模块导入时会尝试自动打开；打不开（老系统、输出被重定向到文件）就自动
   退回纯文字，绝不因为颜色导致启动失败。
2. 打包版会把每行输出同时写进 data/launcher.log。颜色码必须在写文件前剥掉，
   否则日志文件里全是乱码。这里提供 strip_color() 给启动器调用。
"""
import re
import sys
import unicodedata

WIDTH = 70

# 输出接收器：默认直接打印；打包版可设为自己的 log()，让文字同时落盘。
_SINK = None

# 颜色开关：只有"确实是终端 + 成功打开虚拟终端"时才为 True。
_COLOR_ON = False

# ANSI 颜色码：用高亮色，黑底 cmd 上更清楚；末尾统一用 \033[0m 复位。
_RESET = "\033[0m"
_COLOR_CODES = {
    "cyan": "\033[36m",    # 青蓝：结构、字段名
    "green": "\033[92m",   # 亮绿：成功、就绪、网址、版本号
    "yellow": "\033[93m",  # 亮黄：提醒、结束方式、密码
    "red": "\033[91m",     # 亮红：失败、错误
    "gray": "\033[90m",    # 灰：次要说明
}

# 匹配 ANSI 颜色码的正则。写日志文件时用它把颜色码全部去掉。
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def strip_color(s):
    """把带颜色的文字还原成纯文本，供日志文件使用。"""
    return _ANSI_RE.sub("", str(s))


def _init_color():
    """尝试打开终端颜色支持。失败就静默退回纯文字，不影响任何功能。"""
    global _COLOR_ON
    # 输出被重定向（比如跑测试、写文件）时不开颜色，避免日志里混进转义码。
    if not getattr(sys.stdout, "isatty", lambda: False)():
        _COLOR_ON = False
        return
    if sys.platform == "win32":
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            # STD_OUTPUT_HANDLE = -11；ENABLE_VIRTUAL_TERMINAL_PROCESSING = 0x0004
            handle = kernel32.GetStdHandle(-11)
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                _COLOR_ON = bool(kernel32.SetConsoleMode(
                    handle, mode.value | 0x0004))
        except Exception:
            _COLOR_ON = False
    else:
        # Linux/macOS 终端原生支持，直接开。
        _COLOR_ON = True


def enable_color():
    """手动重新探测终端颜色（一般不用调，模块导入时已自动执行过）。"""
    _init_color()


def paint(s, color=None):
    """给一段文字上色。color 取 cyan/green/yellow/red/gray；不认识或没开颜色就原样返回。"""
    if not _COLOR_ON or not color:
        return str(s)
    code = _COLOR_CODES.get(color)
    return "%s%s%s" % (code, s, _RESET) if code else str(s)


def set_sink(fn):
    """设置输出接收器 fn(str)。传 None 恢复默认 print。"""
    global _SINK
    _SINK = fn


# YOLO 大字标（figlet 风格），每行显示宽度一致
LOGO = [
    "██╗   ██╗ ██████╗ ██╗      ██████╗ ",
    "╚██╗ ██╔╝██╔═══██╗██║     ██╔═══██╗",
    " ╚████╔╝ ██║   ██║██║     ██║   ██║",
    "  ╚██╔╝  ██║   ██║██║     ██║   ██║",
    "   ██║   ╚██████╔╝███████╗╚██████╔╝",
    "   ╚═╝    ╚═════╝ ╚══════╝ ╚═════╝ ",
]


def _dw(s):
    """按终端显示宽度计算（中文/全角算 2 列），保证中英混排对齐。"""
    # 注意：传进来的必须是"未上色"的纯文字。带 ANSI 码的文字会算错宽度，
    # 所以所有 pad() 调用都在 paint() 之前完成。
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in s)


def pad(s, width):
    """右侧补空格到指定显示宽度。"""
    return s + " " * max(0, width - _dw(s))


def out(s="", color=None, flush=False):
    """统一输出口。color 给整行上色；s 本身也可以已经 paint() 过。"""
    text = paint(s, color) if color else s
    if _SINK is not None:
        _SINK(text)
    else:
        print(text, flush=flush)


def blank():
    out()


def rule(char="=", width=WIDTH, color=None):
    """分隔线。默认青蓝，由调用方决定要不要换色。"""
    out(char * width, color)


def meta(label, value, note=None, width=12):
    """欢迎区的一行"字段名 : 值"，字段青蓝、值绿色，可带灰色补充说明。

    注意：返回的是"未加行首缩进"的字符串，welcome() 会统一加两个空格。
    """
    line = paint(pad(label, width), "cyan") + " : " + paint(value, "green")
    if note:
        line += "   " + paint(note, "gray")
    return line


def pair(label, value, width=12, value_color="green", note=None):
    """通用键值对行（供地址块等复用），字段青蓝、值按场景上色。"""
    out("  " + meta(label, value, note, width))


def welcome(subtitle, meta_lines):
    """专业启动欢迎界面：大字标 + 副标题 + 元信息。

    meta_lines 里可以是：
      - 普通字符串 → 原样输出（开发版启动器仍在用，保持兼容）；
      - meta() 返回的已上色字符串 → 直接输出。
    """
    blank()
    rule("=", color="cyan")
    for line in LOGO:
        out("  " + paint(line, "cyan"))
    blank()
    out("  " + paint(subtitle, "cyan"))
    blank()
    rule("-", color="cyan")
    for line in meta_lines:
        out("  " + line)
    rule("=", color="cyan")
    blank()


def section(title):
    blank()
    rule("-", color="cyan")
    out("  " + paint(title, "cyan"))
    rule("-", color="cyan")


def status(index, total, label, value, hint=None):
    """统一四步状态行：[1/4] 运行环境     : Python 3.12.12

    值里出现失败类词（失败/缺失/不完整/错误/超时/已占用）时用红色，
    其余一律绿色。这是固定规则，不靠运行时猜。
    """
    bad = any(w in str(value) for w in ("失败", "缺失", "不完整", "错误", "超时", "已占用"))
    out("[%d/%d] %s : %s"
        % (index, total, paint(pad(label, 12), "cyan"),
           paint(value, "red" if bad else "green")))
    if hint:
        out("%s%s" % (" " * 21, paint(hint, "gray")))


def kv(key, value, width=14):
    """对齐的键值对行：  内嵌 Python  : D:\\...  字段青蓝、值保持白色。"""
    out("  %s : %s" % (paint(pad(key, width), "cyan"), value))


def info(msg):
    """普通提示：正文白色，只把引导点染青蓝，避免整屏都是彩色。"""
    out(paint("  · ", "cyan") + str(msg))


def ok(msg):
    out(paint("  [OK]   " + msg, "green"))


def warn(msg):
    out(paint("  [注意] " + msg, "yellow"))


def error(msg):
    out(paint("  [错误] " + msg, "red"))


def addresses(local_url, lan_url, rows=None):
    """就绪后的地址块，两边格式完全一致。网址绿色；结束方式黄色。"""
    rule("-", color="cyan")
    pair("本机地址", local_url)
    pair("局域网地址", lan_url)
    if rows:
        for k, v in rows:
            pair(k, v, value_color=("yellow" if k == "结束方式" else "green"))
    rule("-", color="cyan")


def connection_card(rows, note=None):
    """数据库连接信息卡片（打包版独有，开发版不调用）。

    密码单独染黄色，其余值保持白色；底部说明灰色，避免抢视线。
    """
    blank()
    rule("=", color="cyan")
    out("  " + paint("数据库连接信息  ·  Navicat Premium Lite / MySQL 客户端", "cyan"))
    rule("-", color="cyan")
    for k, v in rows:
        if k == "密码":
            value = paint(v, "yellow")
        elif k in ("主机", "端口", "用户名", "数据库"):
            value = paint(v, "green")
        else:
            value = v
        out("    %s : %s" % (paint(pad(k, 8), "cyan"), value))
    if note:
        rule("-", color="cyan")
        for line in note:
            out("    " + paint(line, "gray"))
    rule("=", color="cyan")
    blank()


def failure(title, detail_lines=None, suggestions=None):
    """统一失败块。标题红，结构线青蓝，正文白。"""
    blank()
    rule("=", color="red")
    out("  " + paint("[启动失败] " + title, "red"))
    if detail_lines:
        blank()
        for line in detail_lines:
            out("  " + line)
    if suggestions:
        blank()
        out("  " + paint("排查建议：", "yellow"))
        for i, s in enumerate(suggestions, 1):
            out("    %d. %s" % (i, s))
    rule("=", color="red")


def goodbye():
    rule("=", color="cyan")
    out("  已停止。再见。")
    rule("=", color="cyan")


# 模块导入时就把终端颜色探好；只需要探测一次。
_init_color()
