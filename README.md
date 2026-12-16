# 基于 YOLO 的智能检测平台 · 业务源码

> 本仓库只纳管**业务源码**。打包构建脚本、便携运行环境、安装包（全量 `YOLO-Detection-Setup.exe` / 增量 `YOLO-Detection-Update.exe`）与项目文档位于上层项目目录，不在本仓库内。
> 前端自检版本号真源是本仓库根目录的 `VERSION`（当前 `20261124a5`），改它用 `build/bump_version.py`，不要在四处散落的地方手改。

## 产品定位

支持自定义训练多类型目标检测模型、动态切换模型权重，对任意目标进行识别推理；在 YOLO 基础推理能力之上可扩展各类业务功能，适用于**企业项目、教学实训与学科竞赛**。安全帽检测只是其中一个比赛项目分支，平台本身不绑定任何具体被检测物体。

## 目录结构

| 路径 | 说明 |
|---|---|
| `index.html` / `css/` / `js/` / `assets/` | 前端页面（含 ECharts 离线库与演示图） |
| `backend/app.py` | Flask 后端主程序与全部 152 条 API 路由（含增量包装前查忙的 `/api/system/busy`） |
| `backend/db.py` | MySQL 12 张表的建表、纯增量迁移与连接管理 |
| `backend/detector.py` | YOLO 推理封装（图片 / 视频 / 实时流） |
| `backend/trainer.py` | 自定义训练流程 |
| `backend/config.py` | 数据库连接、目录、端口、管理员配置 |
| `backend/action_group.py` / `arm_controller.py` / `sorter.py` | 业务扩展模块 |
| `backend/db_export.py` / `db_reset.py` | 运维用导入导出脚本（遗留状态，见上层《项目结构与数据库字典.md》） |
| `VERSION` | 前端自检版本号真源，由 `build/bump_version.py` 同步到四处 |
| `console_ui.py` | 控制台输出样式（开发版/打包版共用一份） |
| `launcher.py` / `启动后端.bat` | 开发环境启动入口（连系统 3306） |
| `requirements.txt` | Python 依赖清单 |

## 本地开发环境

- **Python 3.12 + conda 虚拟环境**（项目约定不使用系统 Python），`pip install -r requirements.txt`
- GPU 版 `torch` 需按本机 CUDA 版本单独从 PyTorch 源安装，详见 `requirements.txt` 注释
- **MySQL 8.x**：库名 `yolo_console`，开发环境默认连接本机 `3306`（`root/root`）
- 双击 `启动后端.bat` 启动；后端默认监听 `5000`

> ⚠ `启动后端.bat` 与 `launcher.py` 中写有开发机的 conda 解释器绝对路径。clone 到新机器后，请把它们改成你本机虚拟环境的 `python.exe` 路径；`requirements.txt` 与代码注释里若出现本机路径，同理按实际情况调整。

## 模型权重不入库

`pretrained_models/`（官方预训练权重）与 `models_lib/`（检测权重）在开发机上可能合计数百 MB，其中部分权重超过 GitHub **100 MB 单文件硬上限**，因此已在 `.gitignore` 中排除。

发布包**只预装 `models_lib/yolo26n.pt`**，`pretrained_models/` 不随包（保持空目录，客户在训练页按需下载）。开发机上的其余权重仅用于本地自测，不会进包（由 `build/build_portable.py` 的 `PRESET_MODELS` / `INCLUDE_PRETRAINED` 控制）。

请自行下载官方 YOLO 权重或备份自训权重，并保持两个目录**语义分离、不做去重**：前者是训练新模型的起跑点，后者是已训练产物，不可互换。

## 功能要点

- 支持模型**改名**（只改显示名，不影响历史记录）、详情徽章显示模型显示名、删除后标记「已删除」。
- 支持用户**自助注销**（两级确认 + 密码核验）；注销后全设备踢下线，历史记录保留并标「用户已注销」。
- 管理员只有在用户**已注销**后才能删除其反馈；未注销用户的反馈无权删除。
- 前端展示用户输入统一走 `js/app.js` 的 `escHtml` / `escAttrJs` 转义，防 XSS 注入。

## 安全提示

- **出厂没有任何默认管理员凭据**（2026-12-16 起）：数据库初始为空，首次打开网页进入初始化页，自己填手机号+密码创建唯一超级管理员（owner）。`config.ADMIN_PHONE` 已停用。超管不可注销/删除/降级/禁用。
- Flask 会话签名密钥 `backend/.secret_key` 由程序首次启动自动生成，已排除入库。数据库凭据、上传文件、日志、训练产物同样不入库。
- 本系统「密码登录」按手机号查账号（不按用户名）；在个人中心改了手机号后请用新号码登录。
- ⚠ 客户反馈「历史为空」时先别启动后端，先核对数据库名与行数——开机孤儿回收会硬删无引用图片，连错空库会误删老数据。

## 打包与发布

便携安装包由上层 `build/build_portable.py` 生成，有两条线：

- **全量包** `YOLO-Detection-Setup.exe`（约 3.1 GB）：新客户首次安装。Cython `.pyd` 后端保护、前端混淆压缩、随包便携 MySQL（独立端口 3307，不碰系统 3306）、Inno Setup 安装向导。
- **增量包** `YOLO-Detection-Update.exe`（4.1 MB）：老客户升级，只覆盖前端+后端代码，装前查忙（`/api/system/busy`）、只停后端不停 MySQL、装完自动重启。

发版流程与两套版本号（前端自检号 vs 安装包号）的完整说明见上层项目文档《开发者手册》§3.10、§4.17、§5。
