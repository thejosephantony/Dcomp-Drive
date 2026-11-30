#!/usr/bin/env python3
"""Captura inventario do host para a Parte 2 sem exportar .env nem segredos.

Uso: python3 scripts/part2_environment.py --output results/parte2/ambiente.json
"""
import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import shutil
import subprocess
import sys


def command(args):
    if shutil.which(args[0]) is None:
        return {"status": "not_installed", "command": " ".join(args)}
    try:
        result = subprocess.run(args, text=True, capture_output=True,
                                timeout=15, check=False)
        return {"status": "ok" if result.returncode == 0 else "error",
                "returncode": result.returncode,
                "stdout": result.stdout[:12000],
                "stderr": result.stderr[:2000]}
    except (OSError, subprocess.TimeoutExpired):
        return {"status": "error", "error": "command failed or timed out"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()
    dest = Path(args.output)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        parser.error("Nao sobrescreve evidencias existentes")
    info = {
        "collected_utc": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_logical": os.cpu_count(),
        "memory": command(["free", "-h"]),
        "cpu": command(["lscpu"]),
        "disk": command(["lsblk", "-o", "NAME,SIZE,TYPE,ROTA,MODEL"]),
        "filesystem": command(["df", "-h", "/"]),
        "docker": command(["docker", "--version"]),
        "compose": command(["docker", "compose", "version"]),
        "git_commit": command(["git", "rev-parse", "HEAD"]),
        "git_status": command(["git", "status", "--short"]),
        "os_kernel": command(["uname", "-a"]),
        "iperf3_version": command(["iperf3", "--version"]),
        "notes": {
            "network_bandwidth": "NAO MEDIDA por este script; rodar iperf3 separadamente",
            "network_latency": "NAO MEDIDA por este script; rodar ping em endpoints apropriados",
            "failure_domain": "Documentar se os storages compartilham o mesmo host fisico",
        }
    }
    dest.write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Inventario salvo em: {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
