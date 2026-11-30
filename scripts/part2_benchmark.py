#!/usr/bin/env python3
"""Parte 2: benchmarks reprodutiveis do plano de dados DIRETO do DComp-Drive.

Executar na rede Docker privada (nao no gateway HTTPS publico).
Os arquivos gerados usam prefixo unico /parte2- e sao removidos ao fim.
Resultados: JSONL bruto, CSV por repeticao e metadados JSON.
"""
from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import hashlib
import json
import math
import os
from pathlib import Path
import random
import statistics
import sys
import time
import uuid
from urllib.parse import urlsplit

import httpx

_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571,
        6: 2.447, 7: 2.365, 8: 2.306, 9: 2.262, 10: 2.228,
        11: 2.201, 12: 2.179, 13: 2.160, 14: 2.145, 15: 2.131,
        16: 2.120, 17: 2.110, 18: 2.101, 19: 2.093, 20: 2.086,
        21: 2.080, 22: 2.074, 23: 2.069, 24: 2.064, 25: 2.060,
        26: 2.056, 27: 2.052, 28: 2.048, 29: 2.045, 30: 2.042}


def confidence95(values: list[float]) -> dict:
    """IC t de Student bilateral para MEDIAS DE REPETICOES independentes."""
    clean = [float(v) for v in values if math.isfinite(float(v))]
    n = len(clean)
    if not n:
        return {"n": 0, "mean": None, "ci95_half": None}
    mean = statistics.mean(clean)
    if n < 2:
        return {"n": n, "mean": mean, "ci95_half": None}
    t = _T95.get(n - 1, 1.96 if n > 31 else 2.042)
    return {"n": n, "mean": mean,
            "ci95_half": t * statistics.stdev(clean) / math.sqrt(n)}


def percentile95(values: list[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def assert_private_target(url: str) -> None:
    parsed = urlsplit(url)
    if (parsed.scheme != "http" or parsed.hostname not in
            ("controller", "localhost", "127.0.0.1") or
            parsed.username or parsed.password or parsed.path not in ("", "/") or
            parsed.query or parsed.fragment):
        raise ValueError(
            "Benchmark somente no laboratorio Docker privado: "
            "http://controller:8000 ou http://127.0.0.1:8000"
        )


def request_ok(response: httpx.Response, expected: int, operation: str) -> dict:
    if response.status_code != expected:
        raise RuntimeError(f"{operation} HTTP {response.status_code}: {response.text[:220]}")
    return response.json()


def trusted_storage(url: str) -> str:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if (parsed.scheme != "http" or parsed.port != 9000 or
            not host.startswith("storage-") or not host[8:].isdigit() or
            parsed.username or parsed.password or
            parsed.path not in ("", "/") or parsed.query or parsed.fragment):
        raise ValueError("Storage com endereco fora da rede privada Docker")
    return url.rstrip("/")


def run_operation(base: str, path: str, size: int, replicas: int, timeout: float, cleanup_after: bool = True) -> dict:
    """Escrita N copias + leitura direta, com hash conferido em cada etapa."""
    payload = hashlib.sha256(path.encode()).digest()
    data = (payload * ((size + len(payload) - 1) // len(payload)))[:size]
    digest = hashlib.sha256(data).hexdigest()
    started_utc = datetime.now(timezone.utc).isoformat()
    started = time.perf_counter()
    write_id = None
    committed = False
    stored = []
    try:
        with httpx.Client(timeout=timeout, trust_env=False) as client:
            prep = request_ok(client.post(f"{base}/files/prepare", json={
                "path": path, "size_bytes": size, "sha256": digest,
                "replication_factor": replicas
            }), 201, "prepare")
            write_id = prep["write_id"]
            targets = prep["targets"]
            if (len(targets) != replicas or
                len({x["machine_id"] for x in targets}) != replicas or
                len({x["disk_id"] for x in targets}) != replicas):
                raise RuntimeError("Violacao do isolamento de replicas")
            for target in targets:
                storage = trusted_storage(target["address"])
                response = request_ok(client.put(
                    f"{storage}/objects/{write_id}", content=data,
                    headers={"X-Write-Id": write_id, "X-Expected-Sha256": digest}
                ), 201, "storage PUT")
                if (response.get("sha256") != digest or
                    response.get("controller_acked") is not True or
                    response.get("node_id") != target["node_id"]):
                    raise RuntimeError("ACK invalido")
                stored.append(storage)
            request_ok(client.post(f"{base}/files/uploads/{write_id}/commit"),
                       200, "commit")
            committed = True
            write_ms = (time.perf_counter() - started) * 1000
            info = request_ok(client.get(f"{base}/files/metadata",
                                         params={"path": path}), 200, "metadata")
            if (info.get("sha256") != digest or info.get("size_bytes") != size or
                    info.get("replication_factor") != replicas):
                raise RuntimeError("Metadados divergentes")
            t_read = time.perf_counter()
            # Leitura percorre replicas em ordem e aceita apenas conteudo integro.
            valid = False
            for target in info.get("replicas", []):
                storage = trusted_storage(target["address"])
                try:
                    response = client.get(f"{storage}/objects/{info['version_id']}")
                except httpx.RequestError:
                    continue
                if (response.status_code == 200 and len(response.content) == size
                        and hashlib.sha256(response.content).hexdigest() == digest):
                    valid = True
                    break
            read_ms = (time.perf_counter() - t_read) * 1000
            if not valid:
                raise RuntimeError("Nenhuma leitura com SHA-256 valido")
            return {"path": path, "utc_start": started_utc, "utc_end": datetime.now(timezone.utc).isoformat(),
                    "ok": True, "write_ms": round(write_ms, 3),
                    "read_ms": round(read_ms, 3), "bytes": size,
                    "replicas_requested": replicas, "replicas_reported": len(info["replicas"]),
                    "hash_valid": True, "error": ""}
    except (httpx.HTTPError, RuntimeError, ValueError, KeyError) as exc:
        if write_id and not committed:
            try:
                with httpx.Client(timeout=10, trust_env=False) as client:
                    state = client.get(f"{base}/files/uploads/{write_id}")
                    if state.status_code == 200 and state.json().get("status") == "PENDING":
                        client.post(f"{base}/files/uploads/{write_id}/abort")
                        for storage in stored:
                            try:
                                client.delete(f"{storage}/objects/{write_id}")
                            except httpx.HTTPError:
                                pass
            except httpx.HTTPError:
                pass
        return {"path": path, "utc_start": started_utc, "utc_end": datetime.now(timezone.utc).isoformat(),
                "ok": False, "write_ms": None, "read_ms": None,
                "bytes": size, "replicas_requested": replicas, "hash_valid": False,
                "error": str(exc)}
    finally:
        # So apaga o path criado para este experimento; NAO apaga outros arquivos.
        if committed and cleanup_after:
            try:
                with httpx.Client(timeout=timeout, trust_env=False) as cleanup:
                    cleanup.delete(f"{base}/files/entry", params={"path": path})
            except httpx.HTTPError:
                pass


def write_jsonl(path: Path, rows: list[dict]) -> None:
    with path.open("a", encoding="utf-8") as dest:
        for row in rows:
            dest.write(json.dumps(row, ensure_ascii=False) + "\n")


def scenarios(args: argparse.Namespace):
    sizes = [int(s) for s in args.sizes_kib.split(",")]
    workers = [int(x) for x in args.clients.split(",")]
    n_values = [int(x) for x in args.replicas.split(",")]
    if not sizes or min(sizes) < 1 or max(sizes) > args.max_mib * 1024:
        raise ValueError("Tamanhos fora de 1 KiB .. --max-mib")
    if not workers or min(workers) < 1 or max(workers) > 32:
        raise ValueError("Clientes devem estar entre 1 e 32")
    if not n_values or min(n_values) < 1 or max(n_values) > 12:
        raise ValueError("N deve estar entre 1 e 12")
    if args.experiment == "E2":
        return [(c, sizes[0] * 1024, n_values[0]) for c in workers]
    if args.experiment == "E3":
        return [(workers[0], s * 1024, n_values[0]) for s in sizes]
    if args.experiment == "E5":
        return [(workers[0], sizes[0] * 1024, n) for n in n_values]
    # E1 e E9 exigem orquestracao manual da topologia/falha via --scenario.
    return [(workers[0], sizes[0] * 1024, n_values[0])]


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://controller:8000")
    parser.add_argument("--experiment", choices=["E1", "E2", "E3", "E5", "E9"], required=True)
    parser.add_argument("--scenario", default="baseline",
                        help="Ex.: nodes-5, normal, node-dead, repairing")
    parser.add_argument("--clients", default="1,2,4,8")
    parser.add_argument("--sizes-kib", default="1,100,1024")
    parser.add_argument("--replicas", default="1,2,3,4")
    parser.add_argument("--operations", type=int, default=8,
                        help="Operacoes por repeticao e configuracao (>= clientes)")
    parser.add_argument("--repeats", type=int, default=5)
    parser.add_argument("--max-mib", type=int, default=16)
    parser.add_argument("--timeout", type=float, default=90)
    parser.add_argument("--output", default="",
                        help="Diretorio persistente de evidencias (volume /results)")
    args = parser.parse_args()
    assert_private_target(args.url)
    if args.repeats < 3 or args.repeats > 30:
        parser.error("--repeats deve estar entre 3 e 30")
    if not 1 <= args.operations <= 1000:
        parser.error("--operations fora do intervalo 1..1000")
    tests = scenarios(args)
    if any(c > args.operations for c, _, _ in tests):
        parser.error("--operations deve ser >= ao numero de clientes da configuracao")
    if args.experiment in ("E1", "E9") and args.scenario == "baseline":
        parser.error("Informe --scenario: topologia ou fase da falha, explicitamente")
    with httpx.Client(timeout=10, trust_env=False) as client:
        request_ok(client.get(args.url.rstrip("/") + "/health"), 200, "health")
        cluster = request_ok(client.get(args.url.rstrip("/") + "/status"), 200, "status")
    healthy = sum(n.get("state") == "HEALTHY" for n in cluster.get("nodes", []))
    if healthy < 1:
        parser.error("Nenhum Storage Node saudavel")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_id = stamp + "-" + uuid.uuid4().hex[:8]
    out = Path(args.output or ("results/parte2/" + run_id))
    out.mkdir(parents=True, exist_ok=False)
    metadata = {"run_id": run_id, "utc_start": datetime.now(timezone.utc).isoformat(),
                "target": args.url, "experiment": args.experiment, "scenario": args.scenario,
                "healthy_nodes_start": healthy, "args": vars(args),
                "data_path_prefix": "/parte2-" + run_id.replace(":", "")}
    (out / "config.json").write_text(json.dumps(metadata, indent=2), encoding="utf-8")
    print(f"Resultados: {out} | {args.experiment}/{args.scenario} | {healthy} nos saudaveis",
          flush=True)
    raw = out / "raw.jsonl"
    repeats = []
    for clients, size, factor in tests:
        for repeat in range(1, args.repeats + 1):
            t0 = time.perf_counter()
            with ThreadPoolExecutor(max_workers=clients) as executor:
                futures = []
                for seq in range(args.operations):
                    path = f"/parte2-{run_id}-{clients}-{size}-{factor}-{repeat}-{seq}.bin"
                    futures.append(executor.submit(
                        run_operation, args.url.rstrip("/"), path, size, factor, args.timeout))
                results = [f.result() for f in as_completed(futures)]
            elapsed = time.perf_counter() - t0
            successful = [x for x in results if x["ok"]]
            samples = [x["write_ms"] + x["read_ms"] for x in successful]
            row = {"experiment": args.experiment, "scenario": args.scenario,
                   "run_id": run_id, "repeat": repeat, "clients": clients,
                   "size_bytes": size, "replicas": factor, "seconds": round(elapsed, 3),
                   "operations": len(results), "successes": len(successful),
                   "success_rate": len(successful) / len(results),
                   "integrity_rate": sum(bool(x["hash_valid"]) for x in results) / len(results),
                   "ops_per_sec": len(successful) / elapsed if elapsed else 0,
                   "throughput_mib_s": (len(successful) * size / (1024**2) / elapsed)
                                        if elapsed else 0,
                   "mean_latency_ms": statistics.mean(samples) if samples else None,
                   "p95_latency_ms": percentile95(samples)}
            repeats.append(row)
            write_jsonl(raw, [{**row, **x} for x in results])
            print(f"rep {repeat}: clientes={clients} KiB={size//1024} N={factor} "
                  f"ok={len(successful)}/{len(results)} "
                  f"MiB/s={row['throughput_mib_s']:.3f}", flush=True)
    import csv
    with (out / "repetitions.csv").open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=list(repeats[0]))
        writer.writeheader()
        writer.writerows(repeats)
    aggregated = []
    groups = sorted({(r["clients"], r["size_bytes"], r["replicas"]) for r in repeats})
    for clients, size, factor in groups:
        subset = [r for r in repeats if (r["clients"], r["size_bytes"], r["replicas"])
                  == (clients, size, factor)]
        aggregated.append({
            "experiment": args.experiment, "scenario": args.scenario,
            "clients": clients, "size_bytes": size, "replicas": factor,
            "throughput_mib_s": confidence95([r["throughput_mib_s"] for r in subset]),
            "ops_per_sec": confidence95([r["ops_per_sec"] for r in subset]),
            "success_rate": confidence95([r["success_rate"] for r in subset]),
            "latency_mean_ms": confidence95([
                r["mean_latency_ms"] for r in subset if r["mean_latency_ms"] is not None]),
            "latency_p95_ms": confidence95([
                r["p95_latency_ms"] for r in subset if r["p95_latency_ms"] is not None]),
        })
    (out / "summary.json").write_text(
        json.dumps({"method": "IC95% t-Student sobre medias das repeticoes independentes; "
                              "taxa de vazao = dados LOGICOS bem-sucedidos / tempo total; "
                              "p95 = percentil por operacao, em cada repeticao",
                    "results": aggregated}, ensure_ascii=False, indent=2),
        encoding="utf-8")
    failures = sum(r["operations"] - r["successes"] for r in repeats)
    print(f"FINAL: {out} | falhas de operacao={failures} | "
          f"configuracoes={len(aggregated)} | repeticoes={args.repeats}")
    if failures:
        print("ATENCAO: falhas foram registradas nos dados brutos e NAO foram ocultadas.")
        # Em E9 o erro durante falha pode ser parte do experimento.
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ValueError, RuntimeError, httpx.HTTPError, OSError) as exc:
        print("ERRO:", exc, file=sys.stderr)
        sys.exit(2)
