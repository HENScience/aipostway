"""Agent 代码/命令执行沙箱：本地任务专属安全目录 + 多层纵深防御。

分层策略（自动探测并选用最强可用层）：
1. bubblewrap（Linux 且允许非特权 user namespace）：PID/Mount/Net/UTS/IPC 命名空间隔离；
2. Landlock（Linux 内核 >= 5.13，ABI >= 4，无需特权）：内核级强制文件访问白名单 + 默认断网，
   叠加非 root 用户降权（uid/gid 10001）、PR_SET_NO_NEW_PRIVS 与 rlimit；
3. 受限本地安全目录进程（非 Linux 或内核不支持时）：严格路径校验、静态危险命令拦截、
   环境变量白名单、进程组超时强杀与输出截断。

所有执行均限定在 storage/sandbox/{task_id}/，工作区数据只读可见，默认无网络。
"""
from __future__ import annotations

import ctypes
import os
import re
import resource
import shutil
import signal
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("aipostway.agents.sandbox")

SANDBOX_UID = 10001
SANDBOX_GID = 10001
MAX_CODE_CHARS = 20_000
MAX_OUTPUT_CHARS = 12_000
SANDBOX_TIMEOUT_SECONDS = 20
CPU_LIMIT_SECONDS = 12
MEMORY_LIMIT_BYTES = 512 * 1024 * 1024
FILE_LIMIT_BYTES = 10 * 1024 * 1024
MAX_PROCESSES = 64

# Landlock syscall 号（x86_64 / aarch64 通用）
_NR_CREATE_RULESET = 444
_NR_ADD_RULE = 445
_NR_RESTRICT_SELF = 446
# FS 权限位（ABI 4 覆盖到 TRUNCATE）
_LL_ACCESS_FS = 0x7FFF
_LL_ACCESS_NET = 0x3  # BIND_TCP | CONNECT_TCP
_LL_READ_EXEC = 0x1 | 0x4 | 0x8  # READ_FILE | EXECUTE | READ_DIR
_LL_RULE_PATH_BENEATH = 1
_LL_CREATE_VERSION = 1

# 只读系统运行时路径（Python 解释器、标准库与常见第三方库探测所需）
_READONLY_PATHS = (
    "/usr", "/lib", "/lib64", "/bin", "/sbin",
    "/etc/ld.so.cache", "/etc/ld.so.conf", "/etc/ld.so.conf.d",
    "/etc/localtime", "/etc/ssl/certs", "/etc/python3.12", "/etc/nsswitch.conf",
    "/etc/debian_version", "/etc/os-release", "/etc/hosts", "/etc/resolv.conf",
    "/etc/passwd", "/etc/group",
    "/app/.venv", "/app/storage",
)

# 沙箱内使用的 Python 环境：优先项目虚拟环境，保证业务依赖与预装第三方库可见
_SANDBOX_PATH = "/app/.venv/bin:/usr/local/bin:/usr/bin:/bin"

_BLOCKED_PATTERNS = (
    r"(?:^|[;&|]\s*)(?:sudo|su|doas|chroot|mount|umount|mkfs|mkswap|fdisk|parted|shutdown|reboot|halt|systemctl|service)\b",
    r"\brm\s+-[a-zA-Z]*[rfRF][a-zA-Z]*\s+(?:/|~|\.\.|\/app)",
    r"\bdd\s+(?:if|of)\s*=",
    r"(?:curl|wget)[^|\n]*\|\s*(?:bash|sh|zsh|python\d*)",
    r"\b(?:chmod|chown)\s+[^\n]*\s+/",
    r"(?:>>?)\s*/(?:etc|root|home|var|proc|sys|dev|boot|usr|bin|sbin|app)(?:/|\s|$)",
    r"/dev/(?:sd|nvme|disk|tcp|udp)|/proc/kcore|/etc/shadow|/var/run/docker\.sock",
    r"\bnc\s+-[a-zA-Z]*e\b|\bbash\s+-i\s+>&\s*/dev/tcp/",
    r"\b(?:kill|pkill|killall)\s+-9\s+1\b",
    r"\b(?:nohup|setsid)\b",
)


@dataclass
class SandboxResult:
    ok: bool
    stdout: str
    stderr: str
    exit_code: int
    duration_ms: int
    backend: str
    workdir: str
    violation: str = ""


class _RulesetAttr(ctypes.Structure):
    _fields_ = [("handled_access_fs", ctypes.c_uint64), ("handled_access_net", ctypes.c_uint64)]


class _PathBeneathAttr(ctypes.Structure):
    _pack_ = 1
    _fields_ = [("allowed_access", ctypes.c_uint64), ("parent_fd", ctypes.c_int32)]


def _libc() -> ctypes.CDLL | None:
    if sys.platform != "linux":
        return None
    try:
        return ctypes.CDLL(None, use_errno=True)
    except OSError:
        return None


def landlock_abi() -> int:
    """返回内核 Landlock ABI 版本；0 表示不可用。"""
    lib = _libc()
    if not lib:
        return 0
    try:
        abi = lib.syscall(_NR_CREATE_RULESET, ctypes.c_void_p(0), ctypes.c_size_t(0), ctypes.c_uint(1))
        return int(abi) if abi > 0 else 0
    except OSError:
        return 0


def bwrap_available() -> bool:
    """探测 bubblewrap 是否真正可用（需要非特权 user namespace）。"""
    if sys.platform != "linux" or not shutil.which("bwrap"):
        return False
    try:
        res = subprocess.run(
            ["bwrap", "--ro-bind", "/", "/", "--unshare-all", "--die-with-parent", "true"],
            capture_output=True, timeout=5, check=False,
        )
        return res.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _apply_landlock_and_drop(workdir: Path, sandbox_root: Path) -> None:
    """在 preexec_fn 中执行：内核级路径白名单 + 断网 + 降权 + rlimit。"""
    lib = _libc()
    if lib is None:
        raise RuntimeError("当前平台不支持 Landlock 沙箱")
    attr = _RulesetAttr(_LL_ACCESS_FS, _LL_ACCESS_NET)
    ruleset_fd = lib.syscall(_NR_CREATE_RULESET, ctypes.byref(attr), ctypes.sizeof(attr), 0)
    if ruleset_fd < 0:
        raise OSError(ctypes.get_errno(), "创建 Landlock 规则集失败")

    def _allow(path: Path, access: int) -> None:
        if not path.exists():
            return
        fd = os.open(str(path), os.O_RDONLY | os.O_CLOEXEC)
        try:
            # Landlock 单文件只允许文件级权限：READ_FILE=0x4 / WRITE_FILE=0x2；
            # EXECUTE=0x1 / READ_DIR=0x8 仅适用于目录
            rule_access = access if path.is_dir() else (access & (0x4 | 0x2))
            rule = _PathBeneathAttr(rule_access, fd)
            rc = lib.syscall(_NR_ADD_RULE, ctypes.c_int(ruleset_fd), ctypes.c_uint(_LL_RULE_PATH_BENEATH),
                             ctypes.byref(rule), ctypes.c_uint(0))
            if rc < 0:
                raise OSError(ctypes.get_errno(), f"添加 Landlock 规则失败：{path}")
        finally:
            os.close(fd)

    try:
        for raw in _READONLY_PATHS:
            _allow(Path(raw), _LL_READ_EXEC)
        _allow(sandbox_root, _LL_READ_EXEC)
        _allow(workdir, _LL_ACCESS_FS)
        _allow(Path("/tmp"), _LL_ACCESS_FS)
        if lib.prctl(38, 1, 0, 0, 0) < 0:  # PR_SET_NO_NEW_PRIVS
            raise OSError(ctypes.get_errno(), "设置 no_new_privs 失败")
        if lib.syscall(_NR_RESTRICT_SELF, ctypes.c_int(ruleset_fd), ctypes.c_uint(0)) < 0:
            raise OSError(ctypes.get_errno(), "启用 Landlock 限制失败")
    finally:
        os.close(ruleset_fd)

    # 降权为非 root 沙箱用户，防止以容器 root 身份执行模型生成代码
    if os.geteuid() == 0:
        try:
            os.setgroups([])
            os.setgid(SANDBOX_GID)
            os.setuid(SANDBOX_UID)
        except OSError as exc:
            raise RuntimeError(f"切换沙箱用户失败：{exc}") from exc

    resource.setrlimit(resource.RLIMIT_CPU, (CPU_LIMIT_SECONDS, CPU_LIMIT_SECONDS + 2))
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))
    resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_LIMIT_BYTES, FILE_LIMIT_BYTES))
    resource.setrlimit(resource.RLIMIT_NPROC, (MAX_PROCESSES, MAX_PROCESSES))


def _restricted_preexec(workdir: Path) -> None:
    """无 Landlock 时的降级限制：rlimit + 降权 + no_new_privs。"""
    if os.geteuid() == 0:
        try:
            os.setgroups([])
            os.setgid(SANDBOX_GID)
            os.setuid(SANDBOX_UID)
        except OSError:
            pass
    try:
        resource.setrlimit(resource.RLIMIT_CPU, (CPU_LIMIT_SECONDS, CPU_LIMIT_SECONDS + 2))
        resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT_BYTES, MEMORY_LIMIT_BYTES))
        resource.setrlimit(resource.RLIMIT_FSIZE, (FILE_LIMIT_BYTES, FILE_LIMIT_BYTES))
        resource.setrlimit(resource.RLIMIT_NPROC, (MAX_PROCESSES, MAX_PROCESSES))
        resource.setrlimit(resource.RLIMIT_NOFILE, (256, 256))
    except (ValueError, OSError):
        pass


def validate_command(command: str, workdir: Path) -> str:
    """静态安全校验：返回拒绝原因，空字符串表示通过。"""
    cmd = str(command or "").strip()
    if not cmd:
        return "命令不能为空"
    if len(cmd) > 4000:
        return "命令过长（上限 4000 字符）"
    if "\x00" in cmd:
        return "命令包含非法空字符"
    for pattern in _BLOCKED_PATTERNS:
        if re.search(pattern, cmd, re.I):
            return "命令命中危险操作黑名单，已在安全目录沙箱外拦截"
    if ".." in cmd:
        return "命令包含上级目录跳转（..），已拒绝越界访问"
    for forbidden in ("/etc/", "/root/", "/home/", "/var/", "/proc/", "/sys/", "/dev/", "/app/"):
        if forbidden in cmd:
            return f"命令包含受限系统路径 {forbidden}，已拒绝访问"
    return ""


def safe_workdir(task_id: str) -> Path:
    """创建并返回任务专属安全目录 storage/sandbox/{task_id}/。"""
    safe_id = re.sub(r"[^A-Za-z0-9_-]+", "_", task_id)[:64] or "default"
    root = Path(get_settings().storage_dir).resolve() / "sandbox"
    root.mkdir(parents=True, exist_ok=True)
    workdir = (root / safe_id).resolve()
    if not workdir.is_relative_to(root):
        raise ValueError("沙箱目录越界")
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(root, 0o755)
        os.chown(workdir, SANDBOX_UID, SANDBOX_GID)
        os.chmod(workdir, 0o750)
    except (OSError, PermissionError):
        pass
    return workdir


class SandboxExecutor:
    def __init__(self) -> None:
        self._abi = landlock_abi()
        self._bwrap = bwrap_available()
        if self._bwrap:
            self.backend = "bubblewrap"
        elif self._abi >= 4:
            self.backend = f"landlock-abi{self._abi}"
        else:
            self.backend = "restricted-local"

    @property
    def description(self) -> str:
        return {
            "bubblewrap": "bubblewrap 命名空间 + 断网 + 非 root + rlimit",
            "landlock": "Landlock 内核文件/网络隔离 + 非 root + rlimit",
        }.get(self.backend.split("-")[0], "受限本地安全目录 + rlimit + 超时熔断")

    def write_file(self, task_id: str, rel_path: str, content: str) -> tuple[str, bool]:
        """在任务安全目录内写入文件（禁止路径越界）。"""
        workdir = safe_workdir(task_id)
        target = (workdir / str(rel_path or "")).resolve()
        if not target.is_relative_to(workdir):
            return "禁止写入沙箱安全目录之外的路径", False
        text = str(content)
        if len(text) > MAX_CODE_CHARS:
            return f"文件内容超过 {MAX_CODE_CHARS} 字符上限", False
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8")
        try:
            os.chown(target, SANDBOX_UID, SANDBOX_GID)
        except (OSError, PermissionError):
            pass
        return f"已写入 {rel_path}（{len(text.encode('utf-8'))} 字节）", True

    def run_python(self, task_id: str, code: str, filename: str = "main.py") -> SandboxResult:
        text = str(code or "")
        if not text.strip():
            return SandboxResult(False, "", "代码不能为空", -1, 0, self.backend, str(safe_workdir(task_id)), "代码不能为空")
        if len(text) > MAX_CODE_CHARS:
            return SandboxResult(False, "", "代码过长", -1, 0, self.backend, str(safe_workdir(task_id)), "代码超过上限")
        clean_name = re.sub(r"[^A-Za-z0-9_.-]+", "_", filename or "main.py").lstrip(".") or "main.py"
        if not clean_name.endswith(".py"):
            clean_name += ".py"
        msg, ok = self.write_file(task_id, clean_name, text)
        if not ok:
            return SandboxResult(False, "", msg, -1, 0, self.backend, str(safe_workdir(task_id)), msg)
        return self.run_command(task_id, f"python3 {clean_name}")

    def run_command(self, task_id: str, command: str) -> SandboxResult:
        workdir = safe_workdir(task_id)
        sandbox_root = workdir.parent
        violation = validate_command(command, workdir)
        if violation:
            return SandboxResult(False, "", violation, -1, 0, self.backend, str(workdir), violation)

        cmd_list = self._build_argv(command, workdir, sandbox_root)
        use_bwrap = bool(cmd_list and Path(cmd_list[0]).name == "bwrap")
        env = {
            "PATH": _SANDBOX_PATH,
            "HOME": str(workdir),
            "TMPDIR": str(workdir),
            "LANG": "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
        }
        started = time.monotonic()

        def _preexec() -> None:
            if use_bwrap:
                _restricted_preexec(workdir)
            elif self._abi >= 4:
                _apply_landlock_and_drop(workdir, sandbox_root)
            else:
                _restricted_preexec(workdir)

        try:
            proc = subprocess.Popen(
                cmd_list,
                cwd=str(workdir),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=True,
                preexec_fn=_preexec,
            )
            try:
                out, err = proc.communicate(timeout=SANDBOX_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                out, err = proc.communicate(timeout=5)
                return SandboxResult(
                    False, out.decode("utf-8", "replace")[:MAX_OUTPUT_CHARS],
                    f"执行超时（>{SANDBOX_TIMEOUT_SECONDS}s），已强制终止",
                    -1, int((time.monotonic() - started) * 1000), self.backend, str(workdir), "超时熔断",
                )
        except (OSError, RuntimeError, ValueError) as exc:
            return SandboxResult(
                False, "", f"沙箱启动失败：{exc}", -1,
                int((time.monotonic() - started) * 1000), self.backend, str(workdir), str(exc),
            )

        stdout = out.decode("utf-8", "replace")[:MAX_OUTPUT_CHARS]
        stderr = err.decode("utf-8", "replace")[:MAX_OUTPUT_CHARS]
        return SandboxResult(
            proc.returncode == 0, stdout, stderr, proc.returncode,
            int((time.monotonic() - started) * 1000), self.backend, str(workdir),
        )

    @staticmethod
    def _build_argv(command: str, workdir: Path, sandbox_root: Path) -> list[str]:
        base = ["/bin/sh", "-c", command]
        bwrap_bin = shutil.which("bwrap")
        if bwrap_bin and bwrap_available():
            return [
                bwrap_bin, "--unshare-all", "--die-with-parent",
                "--ro-bind", "/", "/",
                "--bind", str(workdir), str(workdir),
                "--tmpfs", "/tmp",
                "--chdir", str(workdir),
                "--clearenv",
                "--setenv", "PATH", _SANDBOX_PATH,
                "--setenv", "HOME", str(workdir),
                "--setenv", "TMPDIR", str(workdir),
                "--setenv", "PYTHONDONTWRITEBYTECODE", "1",
                "--", *base,
            ]
        return base


_executor: SandboxExecutor | None = None


def get_sandbox_executor() -> SandboxExecutor:
    global _executor
    if _executor is None:
        _executor = SandboxExecutor()
    return _executor
