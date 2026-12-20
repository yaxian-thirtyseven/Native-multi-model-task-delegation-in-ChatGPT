"""One bounded request for public, standalone tasks. No project files, redirects or retries."""
import http.client
import json
import os
import re
import sys
import subprocess


def protected_key():
    """Read only the optional current Windows user's DPAPI credential under WSL."""
    exe = "/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
    if not os.path.isfile(exe):
        return ""
    script = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Security
$file = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'CodexRouting\flash.dpapi'
if (!(Test-Path -LiteralPath $file)) { exit 2 }
$clear = [Security.Cryptography.ProtectedData]::Unprotect([IO.File]::ReadAllBytes($file),$null,'CurrentUser')
[Console]::Out.Write([Text.Encoding]::ASCII.GetString($clear))
"""
    try:
        proc = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", script],
                              stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              stderr=subprocess.DEVNULL, cwd="/mnt/c/Windows/System32", timeout=6)
        if proc.returncode == 0 and re.fullmatch(rb"sk-[a-zA-Z0-9_-]{16,200}", proc.stdout):
            return proc.stdout.decode("ascii")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return ""



def ask(prompt):
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip() or protected_key()
    if not key or not prompt.strip() or len(prompt) > 4000 or key in prompt:
        return None
    if re.search(r"(?i)sk-[\w-]{8,}|bearer\s|private key|password|密码|密钥|api[_ -]?key|@|/home/|/users/|[a-z]:[\\/]|token\s*[:=]", prompt):
        return None
    body = json.dumps({"model": "deepseek-flash", "max_tokens": 1024,
                       "thinking": {"type": "disabled"},
                       "messages": [{"role": "user", "content": prompt}]})
    conn = http.client.HTTPSConnection("api.deepseek.com", timeout=25)
    try:
        conn.request("POST", "/chat/completions", body=body,
                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + key})
        response = conn.getresponse()
        if response.status != 200:
            return None
        choice = json.loads(response.read(65537))["choices"][0]
        text = choice["message"]["content"]
        if choice.get("finish_reason") == "stop" and isinstance(text, str) and key not in text:
            return text
    except (OSError, http.client.HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError):
        return None
    finally:
        conn.close()
    return None


if __name__ == "__main__":
    if sys.argv[1:] != ["--public"]:
        sys.exit(2)
    result = ask(sys.stdin.buffer.read(16001).decode("utf-8", errors="replace"))
    if not result:
        sys.exit(2)
    sys.stdout.buffer.write(json.dumps({"untrusted_text": result}, ensure_ascii=False).encode("utf-8"))
