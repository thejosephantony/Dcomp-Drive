#!/usr/bin/env python3
"""Parte 2: massa de dados e verificacao SHA-256 antes/depois de falhas.

NUNCA injeta falhas. Usa somente a API privada Docker e caminhos /parte2-*.
Operacoes: prepare, verify, cleanup. Preserve o manifesto JSON como evidencia.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import uuid

import httpx
from part2_benchmark import assert_private_target, run_operation, trusted_storage


def expected_digest(path: str, size: int) -> str:
    block = hashlib.sha256(path.encode()).digest()
    data = (block * ((size + len(block)-1)//len(block)))[:size]
    return hashlib.sha256(data).hexdigest()


def inspect(client: httpx.Client, url: str, item: dict) -> dict:
    output = {"path": item["path"], "hash_valid": False, "healthy_replicas": 0,
              "desired_replicas": item["replicas"], "status": "UNKNOWN"}
    resp = client.get(url + "/files/metadata", params={"path": item["path"]})
    if resp.status_code != 200:
        output["error"] = f"metadata HTTP {resp.status_code}"
        return output
    info = resp.json()
    output["status"] = info["status"]
    output["healthy_replicas"] = len(info.get("replicas", []))
    if info.get("sha256") != item["sha256"] or info.get("size_bytes") != item["size_bytes"]:
        output["error"] = "metadados nao correspondem ao manifesto"
        return output
    for target in info.get("replicas", []):
        try:
            address = trusted_storage(target["address"])
            response = client.get(address + "/objects/" + info["version_id"])
            if (response.status_code == 200 and
                len(response.content) == item["size_bytes"] and
                hashlib.sha256(response.content).hexdigest() == item["sha256"]):
                output["hash_valid"] = True
                break
        except (httpx.HTTPError, ValueError):
            continue
    if not output["hash_valid"]:
        output["error"] = "nenhuma copia integra foi lida"
    return output


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("action", choices=["prepare", "verify", "cleanup"])
    ap.add_argument("--url", default="http://controller:8000")
    ap.add_argument("--manifest", required=True)
    ap.add_argument("--count", type=int, default=20)
    ap.add_argument("--size-kib", type=int, default=1024)
    ap.add_argument("--replicas", type=int, default=3)
    ap.add_argument("--wait-seconds", type=int, default=0,
                    help="So verify: espera o retorno a N copias (max 600s)")
    ap.add_argument("--output", default="", help="So verify: resultado JSON novo")
    args = ap.parse_args()
    assert_private_target(args.url)
    base = args.url.rstrip("/")
    manifest = Path(args.manifest)
    if args.action == "prepare":
        if not (1 <= args.count <= 500 and 1 <= args.size_kib <= 16384
                and 1 <= args.replicas <= 8):
            ap.error("Limites de seguranca de dataset excedidos")
        if manifest.exists():
            ap.error("Manifesto existente: use outro caminho")
        manifest.parent.mkdir(parents=True, exist_ok=True)
        with httpx.Client(timeout=10, trust_env=False) as client:
            s = client.get(base + "/status")
            s.raise_for_status()
            healthy = sum(node["state"] == "HEALTHY" for node in s.json().get("nodes", []))
        if healthy < max(5, args.replicas):
            ap.error("Exige ao menos cinco nós HEALTHY antes do prepare")
        marker = uuid.uuid4().hex[:12]
        document = {"created_utc": datetime.now(timezone.utc).isoformat(),
                    "prefix": "/parte2-fail-" + marker, "replicas": args.replicas,
                    "size_bytes_each": args.size_kib * 1024, "files": []}
        manifest.write_text(json.dumps(document, indent=2), encoding="utf-8")
        for i in range(args.count):
            path = f"{document['prefix']}-{i:04d}.bin"
            result = run_operation(base, path, args.size_kib*1024,
                                   args.replicas, 90, cleanup_after=False)
            if not result["ok"]:
                print(f"ERRO ao preparar {path}: {result['error']}")
                print(f"Manifesto parcial preservado em {manifest}")
                return 2
            document["files"].append({
                "path": path, "sha256": expected_digest(path, args.size_kib*1024),
                "size_bytes": args.size_kib*1024, "replicas": args.replicas})
            manifest.write_text(json.dumps(document, indent=2), encoding="utf-8")
            print(f"Preparado {i+1}/{args.count} {path} N={args.replicas}", flush=True)
        print("Massa preparada com hashes de referencia:", manifest)
        return 0

    if not manifest.exists():
        ap.error("Manifesto inexistente")
    document = json.loads(manifest.read_text(encoding="utf-8"))
    files = document.get("files", [])
    if not files or not all(str(f["path"]).startswith("/parte2-fail-") for f in files):
        ap.error("Manifesto invalido ou fora do prefixo de laboratorio")
    if args.action == "cleanup":
        with httpx.Client(timeout=90, trust_env=False) as client:
            for item in files:
                response = client.delete(base + "/files/entry", params={"path": item["path"]})
                print(f"Cleanup {item['path']} -> HTTP {response.status_code}")
        return 0

    if not 0 <= args.wait_seconds <= 600:
        ap.error("--wait-seconds deve estar entre 0 e 600")
    if not args.output:
        ap.error("verify precisa de --output para guardar evidencia")
    dest = Path(args.output)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        ap.error("Arquivo de evidencia ja existe")
    deadline = time.monotonic() + args.wait_seconds
    history = []
    while True:
        with httpx.Client(timeout=90, trust_env=False) as client:
            checked = [inspect(client, base, item) for item in files]
        all_valid = all(x["hash_valid"] for x in checked)
        fully_replicated = all(
            x["status"] == "HEALTHY" and x["healthy_replicas"] >= x["desired_replicas"]
            for x in checked)
        history.append({
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "files": len(checked), "hash_valid": sum(x["hash_valid"] for x in checked),
            "fully_replicated": sum(x["status"] == "HEALTHY" and
                                    x["healthy_replicas"] >= x["desired_replicas"]
                                    for x in checked),
            "details": checked})
        dest.write_text(json.dumps({"manifest": str(manifest),
                                    "observations": history}, ensure_ascii=False, indent=2),
                        encoding="utf-8")
        print(f"verify: SHA OK {sum(x['hash_valid'] for x in checked)}/{len(files)}; "
              f"replicacao completa={fully_replicated}", flush=True)
        if fully_replicated and all_valid:
            return 0
        if time.monotonic() >= deadline:
            print("Teste parcial/falhou: verifique dados e cronologia. Evidencia preservada.")
            return 1
        time.sleep(3)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (httpx.HTTPError, OSError, ValueError, KeyError) as exc:
        print("ERRO:", exc, file=sys.stderr)
        sys.exit(2)
