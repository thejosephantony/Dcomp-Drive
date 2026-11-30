#!/usr/bin/env python3
"""Parte 2 E7/E8/E9: amostra estados do cluster em JSONL com timestamps UTC.

Somente observa /status e /metrics. NAO injeta falhas nem altera arquivos.
Producao de evidencias: execute antes, durante e depois de stop/restart de no.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time
from urllib.parse import urlsplit

import httpx


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--url", default="http://controller:8000")
    ap.add_argument("--seconds", type=int, default=120)
    ap.add_argument("--interval", type=float, default=1.0)
    ap.add_argument("--output", required=True, help="Caminho do JSONL persistente")
    ap.add_argument("--focus-node", default="", help="Ex.: storage-2")
    args = ap.parse_args()
    url = urlsplit(args.url)
    if url.scheme != "http" or url.hostname not in ("controller", "localhost", "127.0.0.1"):
        ap.error("Somente controller privado via rede Docker ou localhost")
    if args.seconds < 1 or args.seconds > 3600 or args.interval < 0.2:
        ap.error("Amostragem deve ter duracao 1..3600 segundos e intervalo >=0.2")
    dest = Path(args.output)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists():
        ap.error("Arquivo ja existe. Use outro nome para nao sobrescrever evidencias.")
    start = time.monotonic()
    with httpx.Client(timeout=5, trust_env=False) as client, dest.open("x", encoding="utf-8") as fp:
        while time.monotonic() - start < args.seconds:
            sampled = datetime.now(timezone.utc).isoformat()
            elapsed = round(time.monotonic() - start, 3)
            record = {"timestamp_utc": sampled, "elapsed_s": elapsed, "ok": False}
            try:
                status = client.get(args.url.rstrip("/") + "/status")
                metrics = client.get(args.url.rstrip("/") + "/metrics")
                status.raise_for_status()
                metrics.raise_for_status()
                s, m = status.json(), metrics.json()
                nodes = s.get("nodes", [])
                record.update({
                    "ok": True,
                    "nodes": {n["node_id"]: n["state"] for n in nodes},
                    "healthy_nodes": sum(n["state"] == "HEALTHY" for n in nodes),
                    "files_by_state": s.get("files_by_state", {}),
                    "repairs_in_progress": s.get("repairs_in_progress"),
                    "storage_used_bytes": sum(int(n.get("used_bytes", 0)) for n in nodes),
                    "request_latency_avg_ms_since_start": m.get("request_latency_avg_ms"),
                    "requests_total_since_start": m.get("requests_total"),
                })
                if args.focus_node:
                    record["focus_node_state"] = record["nodes"].get(args.focus_node, "ABSENT")
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                record["error"] = type(exc).__name__
            fp.write(json.dumps(record, ensure_ascii=False) + "\n")
            fp.flush()
            print(f"{sampled} {record.get('focus_node_state','')} "
                  f"ok={record['ok']} healthy={record.get('healthy_nodes','?')} "
                  f"states={record.get('files_by_state',{})}", flush=True)
            delay = max(0, start + (int(elapsed / args.interval) + 1) * args.interval
                        - time.monotonic())
            if delay:
                time.sleep(min(delay, args.interval))
    print(f"Coleta concluida: {dest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
