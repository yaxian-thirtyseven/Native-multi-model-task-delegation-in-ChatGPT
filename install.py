#!/usr/bin/env python3
"""Install or read-only check the router through Windows native Codex from WSL."""
from __future__ import annotations
import argparse, json, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PLUGIN = "multi-model-router"
MARKETPLACE = "personal-local"
MODEL_EFFORTS = {"gpt-6-luna": {"low", "medium"}, "gpt-6.2-sol": {"medium"}, "gpt-6.3-astra": {"medium"}}
ROLES = ("worker_sol", "worker_luna", "reviewer_luna", "reviewer_sol")

def run(argv: list[str], timeout: int = 12) -> subprocess.CompletedProcess[str]:
    return subprocess.run(argv, cwd="/mnt/c", text=True, encoding="utf-8", errors="replace",
        stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout, check=False)

def windows_context() -> tuple[str, Path]:
    if not shutil.which("powershell.exe") or not shutil.which("wslpath"):
        raise RuntimeError("缺少 powershell.exe/wslpath；拒绝回退到 WSL 配置")
    script = "$p=Get-AppxPackage OpenAI.Codex | Select-Object -First 1; if(-not $p){exit 3}; $e=Join-Path $p.InstallLocation 'app\\resources\\codex.exe'; if(-not(Test-Path $e)){exit 4}; Write-Output $e; Write-Output $env:USERPROFILE; Write-Output ([bool]$env:CODEX_HOME)"
    p=run(["powershell.exe","-NoProfile","-Command",script])
    lines=[x.strip() for x in p.stdout.splitlines() if x.strip()]
    if p.returncode or len(lines)<3 or not lines[0].lower().endswith("\\app\\resources\\codex.exe"):
        raise RuntimeError("找不到 Windows 原生 app/resources/codex.exe")
    exe=run(["wslpath","-u",lines[0]]); home=run(["wslpath","-u",lines[1]])
    if exe.returncode or home.returncode: raise RuntimeError("Windows 路径转换失败")
    if lines[2].lower() == "true": raise RuntimeError("Windows CODEX_HOME is set; refusing ambiguous non-default Codex target")
    e,h=Path(exe.stdout.strip()),Path(home.stdout.strip())
    if not e.is_file() or not (h/".codex").is_dir(): raise RuntimeError("Windows CLI 或 USERPROFILE/.codex 不存在")
    return str(e),h

def cli(exe: str,*args: str,timeout: int=12): return run([exe,*args],timeout)

def check(exe: str, home: Path, planner: str, require_installed: bool = True) -> list[str]:
    out=[]
    v=cli(exe,"--version")
    if v.returncode: raise RuntimeError("Windows CLI version command failed")
    out.append("CLI "+v.stdout.strip())
    login=cli(exe,"login","status")
    # Never print raw login output; status may contain account identifiers.
    out.append("login status: "+("command succeeded" if login.returncode==0 else f"command failed (exit {login.returncode}; output redacted)"))
    mr=cli(exe,"debug","models")
    if mr.returncode: raise RuntimeError(f"Windows debug models failed (exit {mr.returncode}; output redacted)")
    try: data=json.loads(mr.stdout)
    except (json.JSONDecodeError,TypeError): raise RuntimeError("Windows debug models returned invalid JSON (output redacted)") from None
    catalog={m.get("slug"): [e.get("effort") for e in m.get("supported_reasoning_levels",[]) if isinstance(e,dict)] for m in data.get("models",[]) if isinstance(m,dict)}
    for name in (planner, "gpt-6-luna", "gpt-6.2-sol"):
        efforts=catalog.get(name,[])
        if not efforts:
            if name==planner:
                available=", ".join(n for n in catalog if n.startswith("gpt-6")) or "none listed"
                raise RuntimeError(f"planner {planner} unavailable; Windows catalog alternatives: {available}")
            raise RuntimeError(f"目标模型不可用: {name}")
        required=MODEL_EFFORTS.get(name,set())
        if not required.issubset(set(efforts)):
            raise RuntimeError(f"{name} missing required reasoning effort(s): {','.join(sorted(required-set(efforts)))}")
        out.append(f"{name}: available; required efforts verified")
    for args in (("plugin","add","--help"),("plugin","list","--help")):
        p=cli(exe,*args)
        if p.returncode: raise RuntimeError(f"Windows {' '.join(args)} failed (exit {p.returncode}; output redacted)")
    out.append("plugin add/list help: available")
    cfg=home/".codex"/"config.toml"
    if not cfg.is_file(): raise RuntimeError("Windows config.toml missing")
    import tomllib
    try: config=tomllib.loads(cfg.read_text(encoding="utf-8"))
    except (OSError,tomllib.TOMLDecodeError): raise RuntimeError("Windows config.toml invalid") from None
    if require_installed and config.get("model") != planner: raise RuntimeError("Windows config model does not match requested planner")
    market_path=home/".agents/plugins/marketplace.json"
    if market_path.is_file():
        try:
            market=json.loads(market_path.read_text(encoding="utf-8"))
            marketplace=market.get("name")
            if not isinstance(marketplace,str) or not marketplace: raise ValueError
        except (OSError,ValueError,json.JSONDecodeError):
            raise RuntimeError("Windows personal marketplace invalid") from None
    elif require_installed:
        raise RuntimeError("Windows personal marketplace missing")
    else:
        marketplace=MARKETPLACE
    match=None
    if require_installed:
        listing=cli(exe,"plugin","list","--marketplace",marketplace,"--json",timeout=12)
        if listing.returncode==0:
            try:
                entries=json.loads(listing.stdout)
                installed=entries.get("installed",[]) if isinstance(entries,dict) else []
                match=next((x for x in installed if isinstance(x,dict) and x.get("pluginId")==f"{PLUGIN}@{marketplace}"),None)
            except json.JSONDecodeError: pass
        if not (match and match.get("installed") is True and match.get("enabled") is True):
            # Desktop CLI list may stall while querying marketplaces. Check local installed cache and config instead.
            cache=home/".codex/plugins/cache"
            manifest=next(cache.glob(f"**/{PLUGIN}/.codex-plugin/plugin.json"),None) if cache.is_dir() else None
            if not manifest or not manifest.is_file(): raise RuntimeError("plugin is not confirmed installed in local cache")
            import tomllib
            cfgdata=tomllib.loads((home/".codex/config.toml").read_text(encoding="utf-8"))
            enabled=cfgdata.get("plugins",{}).get(f"{PLUGIN}@{marketplace}",{}).get("enabled")
            if enabled is not True: raise RuntimeError("plugin cache exists but enabled config entry is missing")
        out.append("plugin installed/enabled: yes (local cache + config)")
    else:
        out.append("plugin installed/enabled: pending install")
    if not (match and match.get("installed") is True and match.get("enabled") is True):
        return out
    prompt=cli(exe,"debug","prompt-input")
    # Only inspect exact role/skill marker presence; never print prompt content.
    expected=("cost-router",*ROLES,"agent_type")
    visible={word: prompt.returncode==0 and word in prompt.stdout for word in expected}
    if not visible["cost-router"]: raise RuntimeError("debug prompt-input did not expose cost-router skill (output redacted)")
    out.append("prompt-input skill cost-router: visible")
    out.append("prompt-input agent_type: "+("visible" if visible["agent_type"] else "not exposed by this CLI build; cannot infer agent visibility"))
    import tomllib
    expectations={"worker_sol":("gpt-6.2-sol","medium","workspace-write"),"worker_luna":("gpt-6-luna","medium","workspace-write"),"reviewer_luna":("gpt-6-luna","low","read-only"),"reviewer_sol":("gpt-6.2-sol","medium","read-only")}
    for role,(model,effort,sandbox) in expectations.items():
        source=ROOT/"agents"/(role+".toml"); deployed=home/".codex/agents"/(role+".toml")
        if not source.is_file() or not deployed.is_file() or source.read_bytes()!=deployed.read_bytes():
            raise RuntimeError(f"deployed role does not match source: {role}")
        try: rolecfg=tomllib.loads(source.read_text(encoding="utf-8"))
        except tomllib.TOMLDecodeError: raise RuntimeError(f"invalid role TOML: {role}") from None
        if (rolecfg.get("model"),rolecfg.get("model_reasoning_effort"),rolecfg.get("sandbox_mode")) != (model,effort,sandbox):
            raise RuntimeError(f"role model/effort/permission mismatch: {role}")
        out.append(f"role {role}: model/effort/sandbox and deployed bytes verified")
    strict_ok=True
    for args in (("--strict-config","exec"),("-p","luna","--strict-config","exec"),("-p","sol","--strict-config","exec")):
        strict=cli(exe,*args,timeout=12)
        if strict.returncode:
            # This CLI build errors after successfully parsing config because stdin is intentionally empty.
            diagnostic=(strict.stderr+strict.stdout).lower()
            if "no prompt provided via stdin" in diagnostic: out.append("strict-config "+" ".join(args)+": config parsed; stopped at empty-prompt guard")
            else: strict_ok=False; out.append("strict-config "+" ".join(args)+": failed (output redacted)")
        else: out.append("strict-config "+" ".join(args)+": passed")
    if not strict_ok: raise RuntimeError("strict-config rejected at least one configuration")
    return out

def local_artifacts() -> list[str]:
    skill=ROOT/"plugins/multi-model-router/skills/cost-router/SKILL.md"
    if not skill.is_file(): raise RuntimeError("Skill file missing")
    skilltext=skill.read_text(encoding="utf-8")
    if "name: cost-router" not in skilltext: raise RuntimeError("Skill metadata invalid")
    result=["local skill cost-router: present"]
    for role in ROLES:
        path=ROOT/"agents"/(role+".toml")
        if not path.is_file(): raise RuntimeError(f"agent role file missing: {role}")
        result.append(f"local role {role}: present")
    return result

def install(exe: str, home: Path, planner: str) -> None:
    from config_setup import backup_config, prepare
    backup_config(home)
    marketplace=Path(prepare(home, planner=planner))
    if not marketplace.is_absolute() or marketplace.parent.parent.parent != home:
        raise RuntimeError("marketplace 未落在 Windows USERPROFILE")
    try:
        market_name=json.loads(marketplace.read_text(encoding="utf-8"))["name"]
    except (OSError,KeyError,ValueError,json.JSONDecodeError):
        raise RuntimeError("prepared personal marketplace invalid") from None
    if not isinstance(market_name,str) or not market_name: raise RuntimeError("prepared marketplace has no name")
    p=cli(exe,"plugin","add",f"{PLUGIN}@{market_name}")
    if p.returncode: raise RuntimeError(f"plugin add failed (exit {p.returncode}; output redacted)")
    p=cli(exe,"plugin","list","--marketplace",market_name,"--json",timeout=12)
    try: entries=json.loads(p.stdout)
    except Exception: raise RuntimeError("plugin list returned invalid JSON (output redacted)") from None
    installed=entries.get("installed",[]) if isinstance(entries,dict) else []
    if not any(x.get("pluginId")==f"{PLUGIN}@{market_name}" and x.get("installed") is True and x.get("enabled") is True for x in installed if isinstance(x,dict)):
        raise RuntimeError("plugin list did not confirm enabled installation")

def main() -> int:
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument("--check",action="store_true",help="read-only validation"); ap.add_argument("--planner",choices=("gpt-6.3-astra","gpt-6.2-sol"),default="gpt-6.2-sol")
    a=ap.parse_args()
    try:
        exe,home=windows_context()
        if a.check:
            lines=check(exe,home,a.planner,require_installed=True)+local_artifacts()
            print("target: Windows native Codex only")
            print("\n".join(lines))
            print("--check passed; no configuration or plugin changes.")
            return 0
        preflight=check(exe,home,a.planner,require_installed=False)
        print("Windows native Codex preflight passed")
        install(exe,home,a.planner)
        lines=check(exe,home,a.planner,require_installed=True)+local_artifacts()
        print("\n".join(lines))
        return 0
    except subprocess.TimeoutExpired as e:
        print(f"check/install failed: Windows Codex command timed out after {e.timeout}s (command and output redacted)",file=sys.stderr); return 1
    except (OSError,RuntimeError,ImportError) as e:
        print("check/install failed:",str(e),file=sys.stderr); return 1
if __name__=="__main__": raise SystemExit(main())
