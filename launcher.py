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
import json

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


# =============================================================================
# 区块：控制台展示用的信息读取（都是"真读文件/真问配置"，绝不写死假数据）
# 下面三个函数分别回答三个问题：
#   系统版本是多少、上一版安装包发了多少、后端数据库到底连的哪台库哪个账号。
# 读取失败统一返回 None，由调用处显示"未知/未找到"，不让启动流程崩掉。
# =============================================================================

def read_system_version():
    """读系统版本号。

    真源是源码根目录下的 VERSION 文件（打包脚本 bump_version.py 也读它），
    所以这里读出来的号和发布包里显示的系统版本永远是同一个，不会出现两套号。
    """
    try:
        with open(os.path.join(EXE_DIR, "VERSION"), "r", encoding="utf-8-sig") as f:
            value = f.read().strip()
        return value or None
    except OSError:
        return None


def read_installer_version():
    """读"上次发包版本号"。

    每次出全量安装包时，打包脚本会把版本号写进 build/installer.iss 的
    AppVersion 行。开发版读这一行，就能告诉开发者"上一次发的是 1.0.14，
    下一版该往 bigger 写"，不用去翻构建脚本或安装包文件名。

    build 目录和源码目录是同级关系（都在项目根下面），所以用 EXE_DIR 的
    上一级去找。两种常见编码都试一遍，读到空就当"未找到"。
    """
    iss = os.path.join(os.path.dirname(EXE_DIR), "build", "installer.iss")
    for enc in ("utf-8-sig", "gbk"):
        try:
            with open(iss, "r", encoding=enc) as f:
                for line in f:
                    line = line.strip()
                    if line.upper().startswith("APPVERSION="):
                        return line.split("=", 1)[1].strip() or None
        except (OSError, UnicodeDecodeError):
            continue
    return None


def read_backend_config():
    """读后端真正使用的数据库配置（启动时展示给开发者看，不写死）。

    为什么要"问"后端而不是在启动器里手写 root/root：
    后端配置在 backend/config.py 里，而且允许用 YOLO_DB_HOST / YOLO_DB_PORT /
    YOLO_DB_USER / YOLO_DB_PASSWORD / YOLO_DB_NAME 等环境变量覆盖。如果启动器
    写死一份，环境变量一改就对不上了。这里用"实际跑后端的同一个 Python 解释器"
    去 import config 并把真实值打印成 JSON，读到的就是后端启动时真正用的那套。

    一个细节：import config 会顺手创建或读取 .secret_key 文件。为了这次只读探测
    不产生任何文件，给子进程临时塞一个 YOLO_SECRET 环境变量，让它直接走环境变量
    分支，不落盘。这只影响密钥来源，和我们读的数据库字段无关。
    """
    # 只探测「数据库连接信息」真正要用的 5 个字段。
    # 注意：这里不再读 config.ADMIN_PHONE——新体系出厂不预置管理员手机号，
    # 超管是首次打开网页自己在初始化页填的。以前探测它并在欢迎区显示，
    # config.ADMIN_PHONE 改成空串后就变成一行空白，看着像没加载出来，已删掉。
    code = (
        "import sys,json;"
        "sys.path.insert(0, sys.argv[1]);"
        "import config;"
        "print(json.dumps({"
        "'host':config.DB_CONFIG['host'],"
        "'port':config.DB_CONFIG['port'],"
        "'user':config.DB_CONFIG['user'],"
        "'password':config.DB_CONFIG['password'],"
        "'db':config.DB_NAME"
        "},ensure_ascii=False))"
    )
    env = os.environ.copy()
    env.setdefault("YOLO_SECRET", "console-probe-only")
    try:
        r = subprocess.run([PY, "-c", code, BACKEND], capture_output=True,
                           text=True, timeout=30, env=env)
        if r.returncode == 0 and r.stdout.strip():
            return json.loads(r.stdout.strip())
    except Exception:
        pass
    return None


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
        # 两套号分开注解：系统版本是内核/前端自检号，安装包版本才是客户升级看的号。
        # 不加注解时普通开发者容易把 20261213a1 当成发版号，排查问题时对不上。
        ui.meta("系统内核号", read_system_version() or "未知",
                "（前端自检用，不是发版号）"),
        ui.meta("安装包版本", "开发调试版（未打包）",
                "（这里没出包，看下面上次发包号）"),
        ui.meta("上次发包版本", read_installer_version() or "未找到发包记录",
                "（客户机上装的就是这个号）"),
        ui.meta("程序目录", EXE_DIR),
        ui.meta("工作模式", "开发调试"),
        ui.meta("数据库", "系统 MySQL（3306）"),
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
        ui.status(4, 4, "服务端口", "%d（已占用，复用现有服务）" % PORT)
    else:
        ui.status(4, 4, "服务端口", "%d（空闲）" % PORT)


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


# =============================================================================
# 区块：启动前自动同步版本号（B 方案的触发点之一）
# 核心：把 VERSION 真源里的号，无脑铺到前后端那 5 处，省得开发者手动敲命令。
# =============================================================================
def auto_sync_version():
    """启动后端前，无条件跑一次版本同步：把 VERSION 真源的值铺到 5 处。

    【为什么无脑跑，不判断"前端改没改"】
    bump_version.py --apply 是幂等的：5 处已经是真源值就跳过不写，不是才改。
    所以每次启动跑一遍，既不会漏同步，也不会乱改文件——跑 1 次和 100 次效果一样。
    判断"改没改"反而容易误判（文件时间戳会被打包/同步本身污染），纯属自找麻烦。

    【同步脚本在哪、源码根是什么】
    脚本在 build/bump_version.py（build 和本项目目录同级，都在项目根下）；
    源码根就是本项目目录 EXE_DIR（VERSION 真源、backend、js、index.html 都在里面）。

    【失败只警告、不中断】
    这只是方便开发的动作，同步脚本找不到或报错都不该挡住后端启动。
    真出了不一致的号，出包时还有 check_version_consistency 那道校验兜底拦着。
    """
    # 同步脚本路径：从本项目目录往上一级，进 build 目录
    project_root = os.path.dirname(EXE_DIR)
    checker = os.path.join(project_root, "build", "bump_version.py")
    if not os.path.isfile(checker):
        ui.warn("版本自动同步跳过（找不到 build\\bump_version.py，不影响启动）。")
        return
    try:
        # 调用方式：用当前 Python 跑同步脚本，--apply=同步，--src=源码根目录
        # 注意这里是"同步版本戳"，不是"升级版本号"——号还是 VERSION 文件里手填的那个。
        result = subprocess.run(
            [PY, checker, "--apply", "--src", EXE_DIR],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            universal_newlines=True, encoding="utf-8", errors="replace",
        )
        if result.returncode == 0:
            ui.ok("版本号已自动同步（VERSION → 前后端 5 处）。")
        else:
            # 失败了只提示，不抛异常、不中断——详见函数开头说明
            detail = (result.stdout or result.stderr or "").strip().splitlines()
            ui.warn("版本号自动同步未成功（不影响启动）：%s"
                    % (detail[-1] if detail else "未知原因"))
    except Exception as e:
        ui.warn("版本号自动同步出错（不影响启动）：%s" % e)


def main():
    check_environment()

    # 数据库信息：运行时真实读取后端 config，一行一条打印，不写死任何假数据。
    # 读取失败就把每个字段标成"未读到"，绝不拿 root/root 之类的默认值冒充真实配置。
    cfg = read_backend_config()
    if cfg:
        ui.connection_card(
            [
                ("连接名称", "YOLO 开发库"),
                ("主机", str(cfg["host"])),
                ("端口", str(cfg["port"])),
                ("用户名", str(cfg["user"])),
                ("密码", str(cfg["password"])),
                ("数据库", str(cfg["db"])),
            ],
            note=[
             "开发库为固定账号，仅供本机调试，请勿用于生产。",
            ],
        )
    else:
        ui.warn("数据库配置读取失败，连接信息暂不可用（不影响后端自行连接）。")

    lan_ip = get_lan_ip()
    # 地址区右侧的补充信息：只列真实有意义的三项。
    # 「管理员手机号」已移除——新体系不再预置管理员，首次打开网页自己在初始化页
    # 填手机号+密码；之前那行读的是空的 config.ADMIN_PHONE，白占一行还让人误会。
    ui.addresses(
        "http://127.0.0.1:%d" % PORT,
        "http://%s:%d" % (lan_ip, PORT) if lan_ip else "未检测到局域网 IP",
        [("系统内核号", read_system_version() or "未知"),
         ("结束方式", "Ctrl+C"),
         ("日志输出", "实时显示")],
    )
    
    ui.info("正在初始化运行环境 ...")

    # 启动前先把 VERSION 真源同步到前后端 5 处（B 方案触发点一）。
    # 放在这里是为了让后端加载到的就是最新号，避免前端版本自检号对不上狂刷新。
    auto_sync_version()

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

    ui.info("服务运行中，按 Ctrl+C 停止，不要直接关窗口。")
    ui.info("项目目录：%s" % EXE_DIR)
    ui.info("后端日志：backend\\logs\\app.log（每天滚动，确实落盘）。")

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
