"""Prepare portable Codex routing files under a system user's home directory."""
from __future__ import annotations

import fcntl
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import tomllib

import tomlkit

ROOT = Path(__file__).resolve().parent
PLUGIN = ROOT / "plugins/multi-model-router"
MANAGED = (
    ("skills/cost-router/scripts/flash.py", PLUGIN / "skills/cost-router/scripts/flash.py"),
    (".codex-plugin/plugin.json", PLUGIN / ".codex-plugin/plugin.json"),
    ("skills/cost-router/SKILL.md", PLUGIN / "skills/cost-router/SKILL.md"),
    ("skills/cost-router/agents/openai.yaml", PLUGIN / "skills/cost-router/agents/openai.yaml"),
)
ROLES = ("worker_sol.toml", "worker_luna.toml", "reviewer_luna.toml", "reviewer_sol.toml")


BATCH_HINT = """<!-- cost-router:batch:start -->
仅主线程：若可用技能中有 multi-model-router:cost-router，批量改名、转换、查重、核对名单及需要分析、编写或修改函数、脚本和业务逻辑的任务，须在操作前读取并遵循该技能。规则明确的批处理整批只派一次 worker_luna，当前已是 Luna 则直接完成。
<!-- cost-router:batch:end -->"""


def batch_hint(original: bytes) -> bytes:
    start, _, end = BATCH_HINT.splitlines()
    a, b = start.encode(), end.encode()
    if a in original or b in original:
        if original.count(a) != 1 or original.count(b) != 1 or original.index(a) > original.index(b):
            raise ValueError("路由提示标记异常")
        return original.partition(a)[0] + BATCH_HINT.encode() + original.partition(b)[2]
    return original + (b"\n\n" if original else b"") + BATCH_HINT.encode() + b"\n"


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def _validate_home(home: Path, *, create: bool = False) -> Path:
    """Reject symlinked path components before any data file is read or written."""
    home = Path(os.path.abspath(os.fspath(home)))
    # Check existing components as supplied, before resolve() can erase symlink evidence.
    probe = Path(home.anchor)
    for part in home.parts[1:]:
        probe = probe / part
        if probe.is_symlink():
            raise ValueError("拒绝用户目录路径中的符号链接")
    if create:
        home.mkdir(mode=0o700, parents=True, exist_ok=True)
    # Resolve the deepest existing ancestor and ensure missing descendants stay beneath it.
    ancestor = home
    while not ancestor.exists():
        ancestor = ancestor.parent
    resolved_ancestor = ancestor.resolve(strict=True)
    try:
        resolved_ancestor.relative_to(ancestor)
    except ValueError as exc:
        raise ValueError("拒绝解析到外部目录的路径") from exc
    return home


def _validate_targets(home: Path, paths) -> None:
    home = _validate_home(home)
    for path in paths:
        path = Path(path)
        try:
            path.relative_to(home)
        except ValueError as exc:
            raise ValueError("拒绝用户目录之外的目标路径") from exc
        cur = home
        for part in path.relative_to(home).parts:
            cur = cur / part
            if cur.is_symlink():
                raise ValueError("拒绝目标路径中的符号链接")
        parent = path.parent
        while not parent.exists():
            parent = parent.parent
        if not parent.resolve(strict=True).is_relative_to(home.resolve(strict=True)):
            raise ValueError("拒绝解析到用户目录之外的目标路径")


def _render(home: Path, planner: str = "gpt-6.2-sol") -> dict[Path, bytes]:
    if planner not in {"gpt-6.2-sol", "gpt-6.3-astra"}:
        raise ValueError("不支持的规划模型")
    codex = home / ".codex"
    config = codex / "config.toml"
    doc = tomlkit.parse(_read(config))
    doc.update(model=planner, model_reasoning_effort="medium",
               sandbox_mode="workspace-write", approval_policy="on-request")
    agents = doc.setdefault("agents", tomlkit.table())
    agents.update(max_concurrent_threads_per_session=3, max_depth=1)

    files: dict[Path, bytes] = {config: tomlkit.dumps(doc).encode()}
    guide = codex / "AGENTS.md"
    files[guide] = batch_hint(guide.read_bytes() if guide.exists() else b"")
    for profile, model in (("luna", "gpt-6-luna"), ("sol", "gpt-6.2-sol")):
        p = codex / f"{profile}.config.toml"
        pd = tomlkit.parse(_read(p))
        pd.update(model=model, model_reasoning_effort="medium")
        files[p] = tomlkit.dumps(pd).encode()

    for role in ROLES:
        src = ROOT / "agents" / role
        files[codex / "agents" / role] = src.read_bytes()
    dest_plugin = codex / "local-plugins/multi-model-router"
    for rel, src in MANAGED:
        files[dest_plugin / rel] = src.read_bytes()

    market = home / ".agents/plugins/marketplace.json"
    existing = json.loads(_read(market) or '{"name":"personal-local","interface":{"displayName":"Personal Local Plugins"},"plugins":[]}')
    if not isinstance(existing, dict) or not isinstance(existing.get("plugins"), list):
        raise ValueError("marketplace.json 必须包含对象和 plugins 数组")
    existing.setdefault("name", "personal-local")
    existing.setdefault("interface", {}).setdefault("displayName", "Personal Local Plugins")
    entry = {
        "name": "multi-model-router",
        "source": {"source": "local", "path": "./.codex/local-plugins/multi-model-router"},
        "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"},
        "category": "productivity",
    }
    found = [i for i, item in enumerate(existing["plugins"])
             if isinstance(item, dict) and item.get("name") == entry["name"]]
    if found:
        existing["plugins"][found[0]] = entry
        for i in reversed(found[1:]):
            del existing["plugins"][i]
    else:
        existing["plugins"].append(entry)
    files[market] = (json.dumps(existing, ensure_ascii=False, indent=2) + "\n").encode()

    for path, data in files.items():
        if path.suffix == ".toml":
            tomllib.loads(data.decode())
        elif path.suffix == ".json":
            json.loads(data)
    return files


def backup_config(home: Path) -> Path | None:
    """Back up an existing config.toml before an external CLI may edit it."""
    home = _validate_home(Path(home))
    path = home / ".codex/config.toml"
    _validate_targets(home, [path])
    if not path.exists():
        return None
    if path.is_symlink():
        raise ValueError("拒绝备份符号链接配置")
    stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns()}"
    backup = path.with_name(path.name + ".bak." + stamp)
    fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(path.read_bytes())
            f.flush()
            os.fsync(f.fileno())
    except BaseException:
        backup.unlink(missing_ok=True)
        raise
    return backup


def _atomic(path: Path, data: bytes, mode: int) -> None:
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".route-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.chmod(name, mode)
        os.replace(name, path)
    finally:
        Path(name).unlink(missing_ok=True)


def prepare(home: Path, planner: str = "gpt-6.2-sol") -> Path:
    """Install managed config/plugin files and return the personal marketplace path."""
    home = _validate_home(Path(home), create=True)
    # Validate every potential read/write location before lock creation or rendering.
    destinations = [home / ".codex/AGENTS.md", home / ".codex/config.toml", home / ".codex/luna.config.toml",
                    home / ".codex/sol.config.toml", home / ".agents/plugins/marketplace.json",
                    home / ".codex/.routing-setup.lock"]
    destinations += [home / ".codex/agents" / role for role in ROLES]
    destinations += [home / ".codex/local-plugins/multi-model-router" / rel for rel, _ in MANAGED]
    _validate_targets(home, destinations)
    lockpath = home / ".codex/.routing-setup.lock"
    lockpath.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with lockpath.open("a+b") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        # Snapshot every managed destination before rendering, since rendering reads
        # existing config and marketplace content. Compare again before backup/write.
        snapshots = {path: ((path.read_bytes(), path.stat().st_mode & 0o777)
                            if path.exists() else None) for path in destinations if path != lockpath}
        files = _render(home, planner)
        _validate_targets(home, files)
        changed = {p: (old, data) for p, data in files.items()
                   if (old := snapshots[p]) is None or old[0] != data}
        if not changed:
            return home / ".agents/plugins/marketplace.json"
        stamp = time.strftime("%Y%m%d-%H%M%S") + f"-{time.time_ns()}"
        backups = []
        for path, (old, _) in changed.items():
            _validate_targets(home, [path])
            current = (path.read_bytes(), path.stat().st_mode & 0o777) if path.exists() else None
            if current != old:
                raise RuntimeError("渲染期间目标文件发生变化")
            if old is not None:
                backup = path.with_name(path.name + ".bak." + stamp)
                fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "wb") as stream:
                    stream.write(old[0])
                backups.append(backup)
        applied = []
        try:
            for path, (old, data) in changed.items():
                _validate_targets(home, [path])
                current = (path.read_bytes(), path.stat().st_mode & 0o777) if path.exists() else None
                if current != old:
                    raise RuntimeError("安装期间目标文件发生变化")
                _atomic(path, data, old[1] if old else 0o600)
                applied.append(path)
        except BaseException:
            for path in reversed(applied):
                old, data = changed[path]
                if path.is_symlink() or not path.exists() or path.read_bytes() != data:
                    continue
                if old is None:
                    path.unlink()
                else:
                    _atomic(path, old[0], old[1])
            for backup in backups:
                backup.unlink(missing_ok=True)
            raise
    return home / ".agents/plugins/marketplace.json"
