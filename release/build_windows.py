# -*- coding: utf-8 -*-
"""构建 Windows x64 便携发行包（开发工具，不随发行物发布）。

用法（必须用隔离构建环境的解释器）：
    .build\\dpi-venv\\Scripts\\python.exe -B release\\build_windows.py

产物：
    vocab-app-releases\\Windows-1.5.3\\VocabApp-1.5.3-windows-x64\\
    vocab-app-releases\\Windows-1.5.3\\VocabApp-1.5.3-windows-x64.zip
    vocab-app-releases\\Windows-1.5.3\\SHA256SUMS-v1.5.3.txt

约束：
* 运行资产只按白名单复制，绝不整目录打包；个人记录、恢复文件、日志、
  测试/开发材料一律不进包。
* 只创建版本化 staging/work/config 与新发行目标；发现既有路径即失败，不覆盖或删除任何档案。
"""
import ast
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VERSION = "1.5.3"
BUILD_ID = VERSION + "-windows"
RELEASE_PARENT = os.path.join(ROOT, "vocab-app-releases")
RELEASE_ROOT = os.path.join(RELEASE_PARENT, "Windows-" + VERSION)
DIST_NAME = "VocabApp-%s-windows-x64" % VERSION
STAGE_NAME = DIST_NAME
BUILD = os.path.join(ROOT, ".build")
DIST = os.path.join(BUILD, "win-dist-" + BUILD_ID)
WORK = os.path.join(BUILD, "win-work-" + BUILD_ID)
SPEC = os.path.join(ROOT, "release", "vocab_app.spec")
STAGING_CONFIG = os.path.join(BUILD, "win-config-" + BUILD_ID)
ARCHIVE_TEMP = os.path.join(RELEASE_ROOT, DIST_NAME + ".zip.tmp")
SUMS_PATH = os.path.join(RELEASE_ROOT, "SHA256SUMS-v" + VERSION + ".txt")

REQUIRED = (
    "VocabApp.exe",
    "ResetRecords.exe",
    os.path.join("_internal", "fsrs_fit.exe"),
    os.path.join("_internal", "data", "bank.json"),
    os.path.join("_internal", "data", "books.json"),
    os.path.join("_internal", "data", "phrases.json"),
    os.path.join("_internal", "data", "phrase_books.json"),
    os.path.join("_internal", "data", "level_meanings.json"),
    os.path.join("_internal", "data", "book_meanings.json"),
    os.path.join("_internal", "assets", "vocab-card.ico"),
    os.path.join("_internal", "assets", "vocab-card.svg"),
)

FORBIDDEN_SUFFIXES = (
    ".py", ".pyc", ".pyo", ".spec", ".md", ".bak", ".tmp", ".log", ".lock",
    ".vbs", ".bat", ".lnk", ".zip", ".gz", ".tgz",
)
FORBIDDEN_NAMES = {
    "progress.json", "_win.json", "linguaclip.json", "vocab-app.lock", "startup.log", "debug.log",
    "vocab-card.png",
}

USAGE = """背单词 V{version}（Windows x64 便携版）

怎么用
  1. 把整个文件夹解压到任意位置（可以有中文或空格）。
  2. 双击 VocabApp.exe 打开。无需安装 Python、Anaconda 或任何运行库。
  3. 学习记录保存在同一文件夹的 userdata\\ 内；换电脑时连文件夹一起复制即可。
     如果放在只读目录（例如 Program Files），记录会自动改存到
     %LOCALAPPDATA%\\VocabAppWindows\\。
  4. 窗口大小和文字跟随 Windows 显示缩放，普通窗和紧凑窗均适用。

学习安排
  默认穿插学习新词与复习到期词。也可在设置里选择复习优先或新词优先。
  选书时的「乱序」打乱新词顺序。上次没答出的词会标为「重考」，其余到期词标为「复习」。
  每日新词不限。选择新词优先时，本书仍有新词就会优先出新词。

复习规则
  刷词：不认识 / 模糊（费劲但想起）/ 认识。
  四选一：答对认识，选错或主动不知道均不认识。
  复习方式由所有词书共用。更改设置后，已有到期时间不变，下次作答按新设置安排。
  FSRS 自适应（默认）根据每个词的作答历史和实际间隔安排复习。
  目标保持率为 90%。记录不足时使用默认权重。数据够用后，在本机后台自动优化。
  后续有新增跨日样本时，完整优化每天最多一次。不会改动已经排好的复习时间。
  简单等级从 10 分钟到 1、3、7、15、30、60、120 天。认识升一级，模糊保级，
  不认识降两级并在 1 分钟后重考。未升级的词选模糊，5 分钟后再考。
  新词第一次答错，1 分钟后到期重考。

从 1.5.0 至 1.5.2 升级
  关闭旧版，先备份原有 userdata\\ 文件夹，再复制到解压后新程序的同级目录。
  可沿用已有词书、学习记录和复习计划。

清空记录
  先关闭 VocabApp，再双击 ResetRecords.exe。它会先列出将要删除的文件，
  输入 CLEAR 回车才会删除，输入其它任何内容即取消；词库不会被删除。
  清空不可撤销：中途失败时可能已删掉部分文件，请以它打印的结果为准。

注意
  * 同一记录目录只允许开一个窗口；重复双击会提示"已在运行"。
  * 本程序未做代码签名，Windows 可能显示 SmartScreen 提示。
  * 本包不含任何学习记录；userdata\\ 是首次运行时新建的。

文件说明
  VocabApp.exe      主程序
  ResetRecords.exe  清空使用记录（控制台）
  _internal\\        运行库与词库（请勿删除或改名）
  userdata\\         你的学习记录（首次运行后出现）
"""

NOTICE = """第三方组件与许可提醒（请务必阅读）

本发行包内含以下第三方运行库，它们各自保留原有许可：
  * Python {python_version}           PSF License
  * PyQt5 5.15.11           GNU GPL v3（或 Riverbank 商业许可）
  * Qt 5.15.2               GNU LGPL v3 / GPL v3（随 PyQt5 分发）
  * PyInstaller 6.16.0      GPL v2 + bootloader 例外条款
  * fsrs-rs 6.6.2          BSD-3-Clause (Open Spaced Repetition)
  * py-fsrs 6.3.0           MIT License (Open Spaced Repetition)

因为 PyQt5 采用 GPL v3，本程序若对外**公开发布**（不再只是自己在本机使用），
需要同时满足 GPL v3 的源码提供义务，或取得 Riverbank 的商业许可。
本项目自有代码许可见仓库 LICENSE；第三方组件保留各自许可。

词库数据（data/ 下的 JSON）来自公开词表与词典整理，其再分发条件
尚未逐项核实；公开发布前必须单独确认，不能默认沿用本程序代码的许可。

本程序不联网、不上传学习记录，记录只存在本机。
"""


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as stream:
        for chunk in iter(lambda: stream.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fail(message):
    sys.stderr.write("构建失败：" + message + "\n")
    raise SystemExit(1)


def check_environment():
    if "venv" not in sys.executable.replace("\\", "/"):
        fail("请使用 .build\\dpi-venv\\Scripts\\python.exe 运行本脚本，避免污染现有 Anaconda。")
    # Parse the version without importing Qt or touching the user's study profile.
    with open(os.path.join(ROOT, "app", "main.py"), encoding="utf-8-sig") as source:
        module = ast.parse(source.read())
    versions = [node.value.value for node in module.body
                if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
                and any(isinstance(t, ast.Name) and t.id == "VERSION" for t in node.targets)]
    if versions != [VERSION]:
        fail("app/main.py 与发行包版本号不一致，应为 " + VERSION)
    try:
        from importlib.metadata import version
        import PyInstaller  # noqa: F401
        from PyQt5.QtCore import QT_VERSION_STR, PYQT_VERSION_STR
        fsrs_version = version("fsrs")
    except Exception as error:  # pragma: no cover - 构建期诊断
        fail("构建环境缺少 PyInstaller/PyQt5/fsrs：%s" % error)
    if fsrs_version != "6.3.0":
        fail("构建需要 fsrs 6.3.0，当前版本为 " + fsrs_version)
    print("构建环境：Python %s / PyQt5 %s / Qt %s / PyInstaller %s"
          % (sys.version.split()[0], PYQT_VERSION_STR, QT_VERSION_STR,
             __import__("PyInstaller").__version__))
    if not os.path.isfile(os.path.join(BUILD, "fsrs-fit-target", "release", "fsrs_fit.exe")):
        fail("请先按 README 构建 fsrs_fit.exe")
    for name in ("bank.json", "books.json", "phrases.json", "phrase_books.json",
                 "level_meanings.json", "book_meanings.json"):
        path = os.path.join(ROOT, "data", name)
        if not os.path.isfile(path):
            fail("缺少运行资产：%s" % path)
    for name in ("vocab-card.svg", "vocab-card.ico"):
        if not os.path.isfile(os.path.join(ROOT, "assets", name)):
            fail("缺少图标资源：%s" % name)


def require_fresh_paths():
    for path in (DIST, WORK, STAGING_CONFIG):
        if os.path.lexists(path):
            fail("构建路径已存在，拒绝覆盖或删除：" + path)
    if os.path.lexists(RELEASE_PARENT) and (os.path.islink(RELEASE_PARENT) or
                                            (hasattr(os.path, "isjunction") and os.path.isjunction(RELEASE_PARENT))):
        fail("发行父目录为链接，拒绝写入：" + RELEASE_PARENT)
    if os.path.lexists(RELEASE_ROOT):
        if os.path.islink(RELEASE_ROOT) or not os.path.isdir(RELEASE_ROOT):
            fail("版本发行目标不是普通目录，拒绝写入：" + RELEASE_ROOT)
        allowed = {"安装说明.txt"}
        entries = set(os.listdir(RELEASE_ROOT))
        if not entries.issubset(allowed):
            fail("版本发行目录含非准备说明文件，拒绝写入：" + RELEASE_ROOT)
        note = os.path.join(RELEASE_ROOT, "安装说明.txt")
        if "安装说明.txt" in entries and (os.path.islink(note) or not os.path.isfile(note)):
            fail("准备说明不是普通文件，拒绝写入：" + note)


def run_pyinstaller():
    os.makedirs(DIST)
    os.makedirs(WORK)
    os.makedirs(STAGING_CONFIG)
    config = tempfile.mkdtemp(prefix="pyinstaller-", dir=STAGING_CONFIG)
    os.environ["PYINSTALLER_CONFIG_DIR"] = config
    command = [
        sys.executable, "-B", "-m", "PyInstaller",
        "--noconfirm", "--clean", "--log-level", "WARN",
        "--distpath", DIST, "--workpath", WORK,
        SPEC,
    ]
    print("执行：" + " ".join(command))
    result = subprocess.run(command, cwd=ROOT)
    if result.returncode != 0:
        fail("PyInstaller 返回 %d" % result.returncode)


def reject_links(root):
    for base, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            full = os.path.join(base, name)
            if os.path.islink(full):
                fail("源或构建产物含链接，拒绝打包：" + full)
            if hasattr(os.path, "isjunction") and os.path.isjunction(full):
                fail("源或构建产物含目录联接，拒绝打包：" + full)


def check_layout(source):
    reject_links(source)
    reject_links(os.path.join(ROOT, "data"))
    reject_links(os.path.join(ROOT, "assets"))
    for relative in REQUIRED:
        if not os.path.isfile(os.path.join(source, relative)):
            fail("构建产物缺少：" + relative)
    from PyInstaller.archive.readers import CArchiveReader
    exe = CArchiveReader(os.path.join(source, "VocabApp.exe"))
    modules = exe.open_embedded_archive("PYZ.pyz").toc
    missing = {"main", "scheduler", "study_queue", "study_plan", "reviews", "fsrs",
               "fsrs_auto", "fsrs_optimizer", "fsrs_history", "linguaclip_book"}.difference(modules)
    if missing:
        fail("程序缺少运行模块：" + ", ".join(sorted(missing)))
    problems = []
    # 顶层只允许两个 exe、_internal 与两份说明文本；源码/脚本/文档/记录一律不许出现。
    top_level_exe = {"VocabApp.exe", "ResetRecords.exe"}
    for name in sorted(os.listdir(source)):
        full = os.path.join(source, name)
        lower = name.casefold()
        if os.path.isdir(full):
            if name != "_internal":
                problems.append(name + "（多余目录）")
            continue
        if name in top_level_exe:
            continue
        if name in {"使用说明.txt", "第三方组件与许可.txt"}:
            continue
        problems.append(name + "（多余文件）")
    # 编译运行库必须保留；只例外允许 Python 的 base_library.zip。
    forbidden_dirs = {"docs", "scripts", "test", "tests", ".git", "__pycache__", "node_modules", "userdata"}
    for base, dirs, files in os.walk(source):
        for name in dirs:
            full = os.path.join(base, name)
            if name.casefold() in forbidden_dirs or os.path.islink(full):
                problems.append(os.path.relpath(full, source))
        for name in files:
            full = os.path.join(base, name)
            relative = os.path.relpath(full, source)
            lower = name.casefold()
            bootstrap = relative.replace("\\", "/") == "_internal/base_library.zip"
            record = (lower in FORBIDDEN_NAMES or lower.startswith(("progress.json.", "_win.json.", "vocab-v140-")))
            forbidden = lower.endswith(FORBIDDEN_SUFFIXES) and not bootstrap
            if record or forbidden or os.path.islink(full):
                problems.append(relative)
    for folder, allowed in (("data", {os.path.basename(p) for p in REQUIRED if os.path.dirname(p) == os.path.join("_internal", "data")}),
                            ("assets", {"vocab-card.svg", "vocab-card.ico"})):
        actual = set(os.listdir(os.path.join(source, "_internal", folder)))
        if actual != allowed:
            problems.append("_internal/%s（资产白名单不匹配）" % folder)
    if problems:
        fail("发行目录出现不该发布的文件：\n  " + "\n  ".join(sorted(problems)[:20]))


def stage_release():
    target = os.path.join(RELEASE_ROOT, STAGE_NAME)
    if os.path.lexists(target) or os.path.lexists(RELEASE_ROOT):
        fail("发行目录已存在，拒绝覆盖：" + target)
    os.makedirs(RELEASE_ROOT)
    shutil.copytree(os.path.join(DIST, "VocabApp"), target, symlinks=True)
    reject_links(target)
    with open(os.path.join(target, "使用说明.txt"), "w", encoding="utf-8", newline="\r\n") as stream:
        stream.write(USAGE.format(version=VERSION))
    with open(os.path.join(target, "第三方组件与许可.txt"), "w", encoding="utf-8", newline="\r\n") as stream:
        stream.write(NOTICE.format(python_version=sys.version.split()[0]))
        with open(os.path.join(ROOT, "tools", "fsrs_fit", "THIRD_PARTY.txt"), encoding="utf-8") as license_file:
            stream.write("\nFSRS 优化器及依赖许可：\n" + license_file.read())
        from importlib.metadata import distribution
        fsrs_dist = distribution("fsrs")
        for file in fsrs_dist.files:
            if str(file).replace("\\", "/").endswith("/licenses/LICENSE"):
                stream.write("\npy-fsrs 完整许可：\n" + fsrs_dist.locate_file(file).read_text(encoding="utf-8"))
    return target


def zip_release(source):
    archive = os.path.join(RELEASE_ROOT, DIST_NAME + ".zip")
    if os.path.lexists(archive) or os.path.lexists(ARCHIVE_TEMP):
        fail("发行压缩包或临时包已存在，拒绝覆盖：" + archive)
    with zipfile.ZipFile(ARCHIVE_TEMP, "x", zipfile.ZIP_DEFLATED, compresslevel=9) as package:
        for base, dirs, files in os.walk(source):
            dirs.sort()
            for name in sorted(files):
                full = os.path.join(base, name)
                relative = os.path.relpath(full, os.path.dirname(source))
                package.write(full, relative.replace(os.sep, "/"))
    os.link(ARCHIVE_TEMP, archive)
    os.unlink(ARCHIVE_TEMP)
    return archive


def write_sums(archive):
    line = "%s  %s\n" % (sha256_file(archive), os.path.basename(archive))
    with open(SUMS_PATH, "x", encoding="utf-8", newline="\r\n") as stream:
        stream.write(line)
    print("SHA-256：" + line.strip())


def main():
    require_fresh_paths()
    check_environment()
    run_pyinstaller()
    built = os.path.join(DIST, "VocabApp")
    check_layout(built)
    target = stage_release()
    archive = zip_release(target)
    write_sums(archive)
    size = os.path.getsize(archive) / (1024.0 * 1024.0)
    print("完成：%s（%.1f MiB）" % (archive, size))


if __name__ == "__main__":
    main()
