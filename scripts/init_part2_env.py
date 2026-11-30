#!/usr/bin/env python3
"""Inicializa credenciais EXCLUSIVAS do lab de testes da Parte 2, sem imprimi-las."""
from pathlib import Path
import base64
import os
import secrets
import sys

target = Path(".env.parte2")
if target.exists():
    print("Arquivo .env.parte2 existente; preservado.")
    sys.exit(0)

content = (
    "# Exclusivo da Parte 2 - NUNCA publicar no Git\n"
    "POSTGRES_PASSWORD=" + secrets.token_urlsafe(32) + "\n"
    "ENCRYPTION_KEY_BASE64=" +
    base64.b64encode(secrets.token_bytes(32)).decode("ascii") + "\n"
    "ENCRYPTION_ENABLED=false\n"
    "REPLICATION_FACTOR=3\n"
    "PART2_STORAGE_CAPACITY_BYTES=1073741824\n"
    "PART2_MAX_TRANSFER_BYTES=33554432\n"
    "PART2_SCRUB_INTERVAL_SECONDS=0\n"
    "MAX_CONCURRENT_RECOVERIES=1\n"
    "REPAIR_BANDWIDTH_BYTES_PER_SEC=0\n"
)
fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
with os.fdopen(fd, "w", encoding="utf-8") as f:
    f.write(content)
print("Arquivo .env.parte2 criado com permissoes 0600.")
print("Chave de cifra e senha nao foram exibidas. Preserve backup seguro fora da EC2.")
