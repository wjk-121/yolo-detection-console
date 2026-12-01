# -*- coding: utf-8 -*-
"""控制台统一输出样式（开发版 / 打包版共用同一份定义）。

本文件只负责"长什么样"，不含任何业务逻辑，也不 import 任何业务模块：
  - 开发版 launcher.py 与本项目根同目录，直接 import console_ui；
  - 打包版 launcher_portable.py 在包根，把 app/ 加入 sys.path 后 import 同一份。

改动方向（单一真源）：
  改这里的样式 → 开发版立即生效；
  重新执行构建的 stage 步骤 → 该文件由 SRC_EXTRA_INCLUDE 带进 app/，打包版同步生效。
"""
import unicodedata

WIDTH = 70

# 输出接收器：默认直接打印；打包版可设为自己的 log()，让文字同时落盘。
_SINK = None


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
    return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in s)


def pad(s, width):
    """右侧补空格到指定显示宽度。"""
    return s + " " * max(0, width - _dw(s))


def out(s="", flush=False):
    if _SINK is not None:
        _SINK(s)
    else:
        print(s, flush=flush)


def blank():
    out()


def rule(char="=", width=WIDTH):
    out(char * width)


def welcome(subtitle, meta_lines):
    """专业启动欢迎界面：大字标 + 副标题 + 元信息。"""
    blank()
    rule("=")
    for line in LOGO:
        out("  " + line)
    blank()
    out("  " + subtitle)
    blank()
    rule("-")
    for line in meta_lines:
        out("  " + line)
    rule("=")
    blank()


def section(title):
    blank()
    rule("-")
    out("  " + title)
    rule("-")


def status(index, total, label, value, hint=None):
    """统一四步状态行：[1/4] 运行环境     : Python 3.12.12"""
    out("[%d/%d] %s : %s" % (index, total, pad(label, 12), value))
    if hint:
        out("%s%s" % (" " * 21, hint))


def kv(key, value, width=14):
    """对齐的键值对行：  内嵌 Python  : D:\\..."""
    out("  %s : %s" % (pad(key, width), value))


def info(msg):
    out("  · " + msg)


def ok(msg):
    out("  [OK]   " + msg)


def warn(msg):
    out("  [注意] " + msg)


def error(msg):
    out("  [错误] " + msg)


def addresses(local_url, lan_url, rows=None):
    """就绪后的地址块，两边格式完全一致。"""
    rule("-")
    out("  本机地址    : %s" % local_url)
    out("  局域网地址  : %s" % lan_url)
    if rows:
        for k, v in rows:
            out("  %s : %s" % (pad(k, 12), v))
    rule("-")


def connection_card(rows, note=None):
    """数据库连接信息卡片（打包版独有，开发版不调用）。"""
    blank()
    rule("=")
    out("  数据库连接信息  ·  Navicat Premium Lite / MySQL 客户端")
    rule("-")
    for k, v in rows:
        out("    %s : %s" % (pad(k, 8), v))
    if note:
        rule("-")
        for line in note:
            out("    " + line)
    rule("=")
    blank()


def failure(title, detail_lines=None, suggestions=None):
    """统一失败块。"""
    blank()
    rule("=")
    out("  [启动失败] " + title)
    if detail_lines:
        blank()
        for line in detail_lines:
            out("  " + line)
    if suggestions:
        blank()
        out("  排查建议：")
        for i, s in enumerate(suggestions, 1):
            out("    %d. %s" % (i, s))
    rule("=")


def goodbye():
    rule("=")
    out("  已停止。再见。")
    rule("=")
