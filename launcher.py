# -*- coding: utf-8 -*-
"""YOLO 检测平台一键启动器。

由 启动后端.bat 调用。所有环境自检、状态输出与失败提示都在这里完成，
bat 只负责调用与暂停窗口（避免批处理在 UTF-8 中文下的解析问题）。

行为：
  - 双击 启动后端.bat -> 本脚本自检环境、启动 MySQL(若未运行) + 后端；
  - 后端日志实时显示在窗口；
  - 后端就绪后自动打开浏览器；
  - 按 Ctrl+C 停止后端并退出。

路径说明：本文件与 backend/ 同级（项目根目录），基于脚本自身路径定位。
Python 解释器：默认用当前启动本脚本的解释器，可用环境变量 YOLO_PYTHON 指定；
MySQL 版本自动探测本机安装。
"""
import os
import sys
import time
import socket
import subprocess
import platform
import importlib.util
import webbrowser

# 共享样式模块与 launcher.py 同目录；显式加路径，避免从非脚本目录调用时找不到
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)
import console_ui as ui  # noqa: E402

# Windows 控制台切到 UTF-8，保证中文输出不乱码
os.system("chcp 65001 >nul")
try:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    sys.stderr.reconfigure(encoding="utf-8", line_buffering=True)
except Exception:
    pass

# 子进程独立进程组：Ctrl+C 只打断本启动器，由我们主动终止子进程，
# 避免子进程被直接杀掉导致误报。
CREATE_NEW_PROCESS_GROUP = 0x00000200
CORE_DEPS = ("flask", "pymysql", "ultralytics", "torch")


def _find_project_root():
    """launcher.py 与 backend/ 同级（即项目根）。基于脚本自身路径定位，
    不依赖调用方式或工作目录，也不写死任何历史路径。"""
    here = os.path.dirname(os.path.abspath(__file__))
    if os.path.exists(os.path.join(here, "backend", "app.py")):
        return here
    parent = os.path.dirname(here)
    if os.path.exists(os.path.join(parent, "backend", "app.py")):
        return parent
    return here


EXE_DIR = _find_project_root()
BACKEND = os.path.join(EXE_DIR, "backend")
PY = os.environ.get("YOLO_PYTHON") or sys.executable
PORT = int(os.environ.get("YOLO_PORT") or "5000")


def rule(char="="):
    print(char * 60)


def cleanup(procs):
    for p in procs:
        if p and p.poll() is None:
            try:
                p.terminate()
                p.wait(timeout=5)
            except Exception:
                try:
                    p.kill()
                except Exception:
                    pass


def fail(reason, procs=(), code=1, details=None):
    """统一失败出口：先收掉已启动的子进程，再打印官方格式，非零退出。

    details 可传额外的逐行说明（例如完整性检查列出的全部缺失项）。
    """
    cleanup(procs)
    lines = list(details) if details else []
    lines += ["当前目录：%s" % EXE_DIR, "日志目录：backend/logs"]
    ui.failure(reason, lines)
    sys.exit(code)


def python_info():
    """取实际跑后端的解释器路径与版本（YOLO_PYTHON 覆盖时仍显示正确的那个）。"""
    code = "import sys;print(sys.executable);print(sys.version.split()[0])"
    try:
        r = subprocess.run([PY, "-c", code], capture_output=True,
                           text=True, timeout=30)
        if r.returncode == 0:
            lines = (r.stdout or "").splitlines()
            if len(lines) >= 2 and lines[0].strip() and lines[1].strip():
                return lines[0].strip(), lines[1].strip()
    except Exception:
        pass
    return PY, platform.python_version()


# 第 2 步完整性检查清单。
# REQUIRED_FILES：缺一个就无法正常启动或页面残缺的核心文件。
# REQUIRED_DIRS：必须存在且非空的目录（前端三件套 + 后端）。
# WARN_IF_EMPTY_DIRS：目录必须在，但空了只警告不阻断（开发时可手动清空做测试）。
# 故意不查 datasets/reports/runs/pretrained_models/uploads —— 它们本来就可能为空。
# 例如 uploads/avatars（用户头像）没人上传时就是空目录，但若整个应用跑不起来，
# 真正的元凶 app.py/js/css/index.html 都在上面的 REQUIRED 清单里，会被抓到。
REQUIRED_FILES = (
    "launcher.py",
    "console_ui.py",
    "index.html",
    "启动后端.bat",
    os.path.join("backend", "app.py"),
    os.path.join("backend", "config.py"),
    os.path.join("backend", "db.py"),
    os.path.join("backend", "detector.py"),
    os.path.join("backend", "trainer.py"),
    os.path.join("backend", "action_group.py"),
    os.path.join("backend", "arm_controller.py"),
    os.path.join("backend", "sorter.py"),
    os.path.join("backend", "db_export.py"),
    os.path.join("backend", "db_reset.py"),
)
REQUIRED_DIRS = ("js", "css", "assets", "backend")
WARN_IF_EMPTY_DIRS = ("models_lib",)


def check_project_files():
    """项目完整性检查：返回 (缺失项列表, 警告项列表)。"""
    problems, warnings = [], []
    for rel in REQUIRED_FILES:
        if not os.path.isfile(os.path.join(EXE_DIR, rel)):
            problems.append("文件缺失：%s" % rel.replace("\\", "/"))
    for rel in REQUIRED_DIRS:
        path = os.path.join(EXE_DIR, rel)
        if not os.path.isdir(path):
            problems.append("目录缺失：%s/" % rel)
        elif not os.listdir(path):
            problems.append("目录为空：%s/" % rel)
    for rel in WARN_IF_EMPTY_DIRS:
        path = os.path.join(EXE_DIR, rel)
        if not os.path.isdir(path):
            problems.append("目录缺失：%s/" % rel)
        elif not os.listdir(path):
            warnings.append("目录为空：%s/（检测功能可能不可用）" % rel)
    return problems, warnings


def check_environment():
    """启动前四项自检，任何一项失败立即退出。"""
    ui.welcome("通用智能检测平台  ·  开发版启动器", [
        "工作模式 : 开发调试",
        "数据库   : 系统 MySQL（3306）",
    ])

    py_path, py_ver = python_info()
    ui.status(1, 4, "运行环境", "Python %s" % py_ver, "路径：%s" % py_path)

    problems, warnings = check_project_files()
    if problems:
        ui.status(2, 4, "项目文件", "不完整（%d 项）" % len(problems))
        fail("项目文件不完整，已停止启动。", details=problems)
    ui.status(2, 4, "项目文件", "完整")
    for w in warnings:
        ui.warn(w)

    # 用实际启动后端的解释器检查依赖，避免"检查的"和"跑的"不是同一个环境。
    code = (
        "import importlib.util,sys;"
        "miss=[m for m in %r if importlib.util.find_spec(m) is None];"
        "print(','.join(miss));sys.exit(1 if miss else 0)" % (list(CORE_DEPS),)
    )
    try:
        r = subprocess.run([PY, "-c", code], capture_output=True,
                           text=True, timeout=120)
    except Exception as e:
        ui.status(3, 4, "核心依赖", "无法检查")
        fail("依赖检查失败：%s" % e)
    if r.returncode != 0:
        ui.status(3, 4, "核心依赖", "缺失")
        fail("缺少运行依赖（%s）。" % (r.stdout.strip() or "未知"))
    ui.status(3, 4, "核心依赖", "已就绪")

    if port_in_use(PORT):
        ui.status(4, 4, "服务端口", "已占用（复用现有服务）")
    else:
        ui.status(4, 4, "服务端口", "空闲")


def find_mysql_server():
    """探测本机安装的 MySQL Server（支持 9.0 / 8.4 / 8.0 等多个大版本）。

    遍历 C:/Program Files/MySQL 下的 'MySQL Server X.Y' 目录，返回
    (mysqld.exe 路径, 对应的 my.ini 路径)；优先版本号最高者；
    找不到则返回 (None, None)。
    """
    pf = r"C:/Program Files/MySQL"
    pd = r"C:/ProgramData/MySQL"
    if not os.path.isdir(pf):
        return None, None
    found = []
    for name in sorted(os.listdir(pf)):
        if not name.startswith("MySQL Server "):
            continue
        ver = name[len("MySQL Server "):]
        try:
            vt = tuple(int(x) for x in ver.split("."))
        except ValueError:
            vt = (0,)
        binp = os.path.join(pf, name, "bin", "mysqld.exe")
        inip = os.path.join(pd, name, "my.ini")
        if os.path.exists(binp):
            found.append((vt, binp, inip))
    if not found:
        return None, None
    found.sort(key=lambda t: t[0], reverse=True)
    return found[0][1], found[0][2]


def get_lan_ip():
    """取本机局域网 IP：UDP connect 只选出口网卡、不实际发包。"""
    ip = None
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass
    return ip if ip and not ip.startswith("127.") else None


def port_in_use(port):
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) == 0


def start_mysql():
    if port_in_use(3306):
        ui.info("MySQL(3306) 已在运行，跳过。")
        return None
    binp, inip = find_mysql_server()
    if not binp or not os.path.exists(binp):
        ui.warn("未找到本机 MySQL，后端可能连不上数据库。")
        return None
    if not os.path.exists(inip):
        ui.warn("未找到 my.ini，尝试无配置文件启动（可能失败）。")
        args = [binp, "--console"]
    else:
        args = [binp, "--defaults-file=%s" % inip, "--console"]
    ver_tag = os.path.basename(os.path.dirname(os.path.dirname(binp)))
    ui.info("正在启动 MySQL（%s）..." % ver_tag)
    try:
        p = subprocess.Popen(args, creationflags=CREATE_NEW_PROCESS_GROUP)
    except Exception as e:
        ui.error("启动 MySQL 失败：%s" % e)
        return None
    time.sleep(8)
    return p


def start_backend():
    if port_in_use(PORT):
        ui.info("端口 %d 已被占用，复用现有服务。" % PORT)
        return None
    app_py = os.path.join(BACKEND, "app.py")
    if not os.path.exists(app_py):
        fail("未找到 backend/app.py。")
    ui.info("正在启动后端（Python: %s）..." % PY)
    try:
        return subprocess.Popen(
            [PY, "app.py"], cwd=BACKEND, creationflags=CREATE_NEW_PROCESS_GROUP
        )
    except Exception as e:
        fail("启动后端失败：%s" % e)


def wait_ready(timeout=30):
    for _ in range(timeout):
        if port_in_use(PORT):
            return True
        time.sleep(1)
    return False


def main():
    check_environment()

    lan_ip = get_lan_ip()
    ui.addresses(
        "http://127.0.0.1:%d" % PORT,
        "http://%s:%d" % (lan_ip, PORT) if lan_ip else "未检测到局域网 IP",
        [("结束方式", "Ctrl+C"), ("日志输出", "实时显示")],
    )
    ui.info("正在初始化运行环境 ...")

    mysql_p = start_mysql()
    backend_p = start_backend()

    if backend_p is None and not port_in_use(PORT):
        fail("后端进程未能启动。", (mysql_p,))
    if not wait_ready():
        fail("后端在预期时间内未就绪。", (backend_p, mysql_p))

    ui.ok("后端已就绪，正在打开浏览器 ...")
    if os.environ.get("YOLO_NO_BROWSER") != "1":
        try:
            webbrowser.open("http://127.0.0.1:%d/" % PORT)
        except Exception:
            pass

    ui.info("服务运行中，按 Ctrl+C 停止后端并退出。")

    try:
        while True:
            if backend_p and backend_p.poll() is not None:
                ui.warn("后端进程已退出，启动器将关闭。")
                break
            time.sleep(1)
    except KeyboardInterrupt:
        ui.info("正在停止后端 ...")
    finally:
        cleanup([backend_p, mysql_p])
        ui.goodbye()


if __name__ == "__main__":
    main()
