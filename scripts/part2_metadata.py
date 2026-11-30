#!/usr/bin/env python3
"""Parte 2 - E4: medir consulta/listagem com catalogo crescente.

Cria apenas caminhos /parte2-*, mede e tenta removê-los. Apenas lab privado.
Arquivos 1 KiB, N=1 por padrao para reduzir custo no host EC2 pequeno.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import random
import statistics
import sys
import time
import uuid

import httpx

from part2_benchmark import assert_private_target, run_operation, confidence95


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://controller:8000")
    parser.add_argument("--file-counts", default="100,1000")
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--size-kib", type=int, default=1)
    parser.add_argument("--output", required=True)
    parser.add_argument("--timeout", type=float, default=90.0)
    args = parser.parse_args()
    assert_private_target(args.url)
    file_counts = [int(n) for n in args.file_counts.split(",")]
    if (min(file_counts) < 1 or max(file_counts) > 1000 or args.repeats < 3
            or args.repeats > 10 or args.size_kib < 1 or args.size_kib > 1024):
        parser.error("Limites seguros: 1..1000 arquivos, 3..10 repeticoes, 1..1024 KiB")
    out = Path(args.output)
    out.mkdir(parents=True, exist_ok=False)
    measurements = []
    base = args.url.rstrip("/")
    with httpx.Client(timeout=args.timeout, trust_env=False) as client:
        client.get(base + "/health").raise_for_status()
    for files in file_counts:
        for repeat in range(args.repeats):
            prefix = "/parte2-e4-" + uuid.uuid4().hex[:14]
            paths = [f"{prefix}-{j:05d}.bin" for j in range(files)]
            created = []
            errors = []
            time_create = time.perf_counter()
            try:
                for i, path in enumerate(paths):
                    result = run_operation(base, path, args.size_kib * 1024, 1,
                                           args.timeout, cleanup_after=False)
                    if result["ok"]:
                        created.append(path)
                    else:
                        errors.append({"path": path, "error": result["error"]})
                    if (i + 1) % 100 == 0:
                        print(f"E4: {i+1}/{files} arquivos processados", flush=True)
                create_s = time.perf_counter() - time_create
                if not created:
                    raise RuntimeError("Nao houve nenhum arquivo criado")
                with httpx.Client(timeout=args.timeout, trust_env=False) as client:
                    t0 = time.perf_counter()
                    listed = client.get(base + "/files/entries", params={"path": "/"})
                    list_ms = (time.perf_counter() - t0) * 1000
                    listed.raise_for_status()
                    entries = listed.json()
                    rng = random.Random(7000 + repeat)
                    sample = rng.sample(created, min(25, len(created)))
                    latency = []
                    for path in sample:
                        t0 = time.perf_counter()
                        response = client.get(base + "/files/metadata", params={"path": path})
                        latency.append((time.perf_counter() - t0) * 1000)
                        response.raise_for_status()
                        if response.json().get("status") != "HEALTHY":
                            errors.append({"path": path, "error": "metadata not HEALTHY"})
                record = {
                    "timestamp_utc": datetime.now(timezone.utc).isoformat(),
                    "target_files": files, "repeat": repeat + 1,
                    "created_files": len(created), "create_seconds": create_s,
                    "list_latency_ms": list_ms, "listing_entries": len(entries),
                    "metadata_mean_ms": statistics.mean(latency),
                    "metadata_p95_ms": sorted(latency)[max(0, int(0.95*len(latency))-1)],
                    "errors": errors,
                }
                measurements.append(record)
                print(f"E4 {files} arquivos rep={repeat+1}: "
                      f"criados={len(created)} listagem={list_ms:.2f}ms "
                      f"erros={len(errors)}", flush=True)
            finally:
                # Limpa somente os caminhos gerados nesta repeticao.
                with httpx.Client(timeout=args.timeout, trust_env=False) as client:
                    for path in created:
                        try:
                            response = client.delete(base + "/files/entry",
                                                     params={"path": path})
                            if response.status_code != 200:
                                print(f"AVISO: nao removeu {path} HTTP {response.status_code}")
                        except httpx.HTTPError:
                            print(f"AVISO: erro de rede removendo {path}")
    summary = []
    for files in file_counts:
        samples = [m for m in measurements if m["target_files"] == files]
        summary.append({
            "target_files": files,
            "list_latency_ms": confidence95([m["list_latency_ms"] for m in samples]),
            "metadata_mean_ms": confidence95([m["metadata_mean_ms"] for m in samples]),
            "create_seconds": confidence95([m["create_seconds"] for m in samples]),
            "errors_total": sum(len(m["errors"]) for m in samples),
        })
    (out / "raw.json").write_text(json.dumps(measurements, ensure_ascii=False, indent=2),
                                   encoding="utf-8")
    (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2),
                                       encoding="utf-8")
    print(f"E4 evidencias escritas em {out}.")
    print("NOTA: 10 mil e 100 mil arquivos NAO executados; documentar limitacao de recursos.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, httpx.HTTPError, OSError) as e:
        print("ERRO E4:", e, file=sys.stderr)
        sys.exit(2)
