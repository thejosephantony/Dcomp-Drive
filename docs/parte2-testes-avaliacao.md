# DComp-Drive — Parte 2: plano de ensaios e relatório de testes

**Base:** enunciado UFS COMP0470, *Atividade Prática: Sistema Distribuído de Armazenamento de Arquivos*, pp. 5–9. **Entrega: 30/11/2026**.

> Esta pasta é um protocolo e um modelo, NÃO um relatório com dados medidos.
> Marque TODO teste não executado como "NÃO EXECUTADO"; nunca invente médias, gráficos, logs ou latências.

## 0. Escopo e prioridade

Parte 2 mede e explica **RF1–RF12, tolerância a falhas, desempenho e escalabilidade**.
O professor requer 3–5 repetições, média e IC95%, variação de uma dimensão por vez,
timestamps UTC de falhas e evidências brutas. O volume grande (100 MiB–1 GiB,
ensaios 5/10 GiB) depende de RAM, disco, limitações de chunking e quotas disponíveis.

O DComp Drive usa **1 host EC2 com storages em Docker**, não máquinas físicas
distintas. Rede interna entre contêineres não mede transferência entre hosts.
O controlador não tem failover; recupera após reinício, graças ao PostgreSQL e
aos volumes persistentes. Relatar isso honestamente.

## 1. Versão congelada

No início da Parte 2, a base conhecida na main é:
`9fc8382513c042db9f5db03c3675e40d5cb6a4da`.

Identifique essa versão com uma tag Git **antes** de contabilizar os resultados:

```bash
cd ~/Dcomp-Drive
git fetch origin main
git tag -a parte2-base-2026-11-29 9fc8382513c042db9f5db03c3675e40d5cb6a4da \
  -m "Codigo congelado para ensaios da Parte 2"
git push origin parte2-base-2026-11-29
```

A tag ainda deve ser criada por quem opera o repositório. A branch
`feature/parte2-testes-avaliacao` contém ferramentas de teste e configurações
separadas, derivadas da base. Registre no relatório tanto a tag da implementação
quanto o SHA da ferramenta de teste; se houver correções, registre erro, causa,
commit e reexecução.

## 2. Laboratório privado isolado na EC2

**NÃO execute sobre o catálogo do site público**. Nunca exponha
`controller:8000` ou portas dos storages na Internet.

```bash
cd ~/Dcomp-Drive
git fetch origin feature/parte2-testes-avaliacao
git worktree add ../Dcomp-Drive-Parte2 origin/feature/parte2-testes-avaliacao
cd ~/Dcomp-Drive-Parte2
python3 scripts/init_part2_env.py
mkdir -p results/parte2

# Verifique antes RAM e disco: ha tambem os laboratorios privado e publico.
free -h
df -h /
sudo docker compose -p dcomp-parte2 -f docker-compose.part2.yml \
  --env-file .env.parte2 config --quiet
sudo docker compose -p dcomp-parte2 -f docker-compose.part2.yml \
  --env-file .env.parte2 up -d --build
sudo docker compose -p dcomp-parte2 -f docker-compose.part2.yml \
  --env-file .env.parte2 ps
curl -fsS http://127.0.0.1:18002/health
curl -fsS http://127.0.0.1:18002/status | python3 -m json.tool

python3 scripts/part2_environment.py --output results/parte2/ambiente-ec2.json
```

A pilha inicia 5 storages e suporta mais três (perfil `scale8`).
Controlador escuta **somente localhost:18002**, sem afetar o dashboard
público HTTPS:443. Banco e volumes da Parte 2 são independentes.
Atenção ao consumo de recursos quando as outras duas pilhas estiverem ativas.

As medições de plano de dados usam **cliente dentro da rede Docker**;
seu PUT/GET vai diretamente aos storages, não pelo gateway web do controlador.
O controlador só recebe `prepare/commit/metadata`.

### Comando base de benchmark

```bash
DC="sudo docker compose -p dcomp-parte2 -f docker-compose.part2.yml --env-file .env.parte2"

# Bash: o --entrypoint da imagem do cliente e 'python'.
$DC run --rm client /app/scripts/part2_benchmark.py \
  --experiment E2 --clients 1,2,4,8 --sizes-kib 1024 --replicas 3 \
  --operations 8 --repeats 5 --output /results/E2-$(date -u +%Y%m%dT%H%M%SZ)
```

O resultado cria `raw.jsonl` (cada operação), `repetitions.csv` (cada
repetição), `summary.json` (média e IC95% entre repetições) e `config.json`.
**Nunca reaproveite o mesmo diretório de resultados.** Todos os uploads do
benchmark usam prefixo `/parte2-*` e são removidos após cada execução.
O código registra falhas em vez de escondê-las.

### Experimentos obrigatórios do enunciado

| ID | Variável / objetivo | Como executar | Evidência |
| --- | --- | --- | --- |
| E1 | Nós 3,5,8,12 (máximo possível) | Variar topologia e rodar benchmark `--experiment E1 --scenario nodes-3` etc | vazão e custos por topologia |
| E2 | Clientes 1,2,4,8,16,32 | `--experiment E2 --clients 1,2,4,8,16,32 --operations 32` | vazão, média, p95, saturação |
| E3 | Tamanhos 1 KiB a muitos MiB | `--experiment E3 --sizes-kib 1,100,1024,10240` | vazão e latência por tamanho |
| E4 | 1k,10k,100k arquivos | `scripts/part2_metadata.py` (cautela: lab oferece até 1k por segurança) | tempo de listagem e consulta |
| E5 | N = 1,2,3,4 | `--experiment E5 --replicas 1,2,3,4` | custo de escrita e sobrecarga ≈N |
| E6 | Hash/AES ligada-desligada | Rodar E3 em **duas stacks isoladas**, uma com cifra e outra sem | percentual de perda de vazão e CPU |
| E7 | Volumes, limites de recuperação | Carregar dados conhecidos, monitorar, parar storage e comparar tempos | detecção, restauração, MiB/s |
| E8 | Nó novo sob carga | Iniciar amostragem, ativar nó 6 pela configuração `scale8`, medir entrada | tempo de descoberta e latência |
| E9 | Operação normal/falha/reparo | Rodar `--experiment E9 --scenario normal\|failure\|repair` em janelas controladas | série temporal de latência/vazão |

**Não registre E1,E4,E6,E7,E8 como concluídos** só porque existe
um comando ou script. Precisam de ensaios reais e parâmetros controlados.

### Exemplos E3, E5, E4

```bash
$DC run --rm client /app/scripts/part2_benchmark.py \
 --experiment E3 --clients 1 --sizes-kib 1,100,1024,10240 \
 --replicas 3 --operations 5 --repeats 5 \
 --output /results/E3-$(date -u +%Y%m%dT%H%M%SZ)

$DC run --rm client /app/scripts/part2_benchmark.py \
 --experiment E5 --clients 1 --sizes-kib 1024 \
 --replicas 1,2,3,4 --operations 5 --repeats 5 \
 --output /results/E5-$(date -u +%Y%m%dT%H%M%SZ)

$DC run --rm client /app/scripts/part2_metadata.py \
 --file-counts 100,1000 --repeats 3 \
 --output /results/E4-$(date -u +%Y%m%dT%H%M%SZ)
```

E2 com 32 clientes merece ensaio separado de uso de CPU/RAM;
reduza carga se a EC2 entrar em swap/OOM e registre o limite do ambiente.
E3 acima de 16 MiB precisa elevar `--max-mib` de forma consciente.
Teste de 100 MiB/1 GiB: planejar depois de confirmar capacidade e fluxo
de streaming/chunking, pois a CLI carrega arquivos na RAM.

### Monitoramento de falhas E7/E8/E9

Em um terminal, inicie antes do evento:

```bash
$DC run --rm client /app/scripts/part2_monitor.py \
 --seconds 120 --interval 1 --focus-node storage-2 \
 --output /results/monitor-$(date -u +%Y%m%dT%H%M%SZ).jsonl
```

Em outro terminal **somente na stack dcomp-parte2** (NUNCA na pública):

```bash
date -u +%Y-%m-%dT%H:%M:%S.%NZ
$DC stop storage-2
# Aguarde DEAD e reparacao de arquivos pre-carregados.
date -u +%Y-%m-%dT%H:%M:%S.%NZ
$DC start storage-2
```

Preserve os logs com `$DC logs --timestamps --since 10m controller storage-2`.
Para E9 execute carga contínua em **outra** sessão durante a falha.
Anote tempo de injeção, estado SUSPECT/DEAD, início e fim de repairs,
mínimo de réplicas e latência durante recuperação.

**Aviso:** o monitor registra estados a cada 1 s, mas não injeta
falhas nem é um cronômetro oficial de eventos; combine-o aos logs
estruturados com timestamp para obter tempos mais precisos.

### Preparação metodológica

- Faça uma execução de aquecimento separada, descarte-a da análise se houver
  efeito de cache e registre essa decisão.
- Mantenha fixos tamanho, N, clientes, criptografia e topologia, variando
  apenas uma dimensão.
- Repita no mínimo 3–5 vezes, registrando média ± IC95% (t de Student).
- Use pelo menos 1 controlador e 5 storages no cenário de referência;
  8/12 se hardware permitir. Não confunda contêineres com hosts físicos.
- Para IP/latência/banda entre hosts, use `ping` e `iperf3` se houver
  outras máquinas disponíveis; **não invente medições de rede externa**.
- `docker stats --no-stream`, `free -h`, `df -h` e `/metrics` são
  evidência suplementar para CPU, RAM, disco e tráfego.

### Dataset reprodutivel para falhas: E7/E9 e RF5

```bash
# Prepare a massa antes de parar qualquer no (20 MiB logicos, N=3).
$DC run --rm client /app/scripts/part2_failure_dataset.py prepare \
  --count 20 --size-kib 1024 --replicas 3 \
  --manifest /results/falha-20mib-manifest.json

# Com os dados preservados, rode o monitor do bloco anterior e pare
# o storage-2 em outro terminal; anote os horarios UTC de cada evento.
# Em seguida confirme leitura e recomposicao (tempo maximo 120 s).
$DC run --rm client /app/scripts/part2_failure_dataset.py verify \
  --manifest /results/falha-20mib-manifest.json --wait-seconds 120 \
  --output /results/falha-20mib-verificacao-$(date -u +%Y%m%dT%H%M%SZ).json

# Somente DEPOIS de guardar as evidencias e confirmar os hashes:
$DC run --rm client /app/scripts/part2_failure_dataset.py cleanup \
  --manifest /results/falha-20mib-manifest.json
```

*20 MiB logicos nao sao 5 GiB/10 GiB*. Este é um ensaio inicial de
correcao e recuperacao, nao substitui o experimento de escala do E7.
Se uma validacao retornar falha ou estado parcial, guarde o arquivo
JSON e o log completo antes de corrigir.

### Graficos usando exclusivamente valores medidos

```bash
# Rodar no host EC2 ou em maquina com os resultados copiados:
python3 scripts/part2_graphs.py results/parte2/E2-*/summary.json \
  --output results/parte2/graficos
python3 scripts/part2_graphs.py results/parte2/E3-*/summary.json \
  --output results/parte2/graficos
python3 scripts/part2_graphs.py results/parte2/E5-*/summary.json \
  --output results/parte2/graficos
```

Os graficos SVG mostram medias e barras de IC95% calculadas a partir
dos arquivos de resultados reais. **Nao e possivel gera-los sem
executar os experimentos primeiro.** Para E1/E9, combine resultados
de topologias/fases controladas usando o mesmo comando com varios
`summary.json`.

## 3. Testes funcionais (RF1–RF12)

Cada caso documenta: ID, objetivo, passos, resultado esperado, resultado
obtido, PASS/FAIL/PARCIAL/NÃO EXECUTADO, evidência.

| Requisito | Teste observável sugerido |
| --- | --- |
| RF1 | mkdir; put/get; rename/move; ls/stat; rm/rmdir; conferir metadados |
| RF2 | CLI direta e API REST: mesmos arquivos e hashes |
| RF3 | N=1..4, destinos distintos; insuficiência deve devolver 507 |
| RF4 | sha256 na escrita/leitura, corrupção e scrubbing com substituição |
| RF5 | stop de nó com N=3 e 5 ativos; medir detecção e reparação |
| RF6 | ativar sexto storage e reconciliar objetos no retorno |
| RF7 | medir capacidade, rejeitar 507 e executar drain |
| RF8 | duas escritas simultâneas e leituras sem conteúdo parcial |
| RF9 | AES-256-GCM ligada/desligada, conferir ciphertext vs plaintext |
| RF10 | reiniciar controller, comparar catálogo e hashes pós-reinício |
| RF11 | /status + /metrics, estados e armazenamento por nó |
| RF12 | logs JSON com timestamp, componente, evento e ID |

Exemplos de testes já disponíveis na Parte 1:
`scripts/test_rf3_allocation_live.py`,
`scripts/test_concurrency_live.py`, `python -m pytest -q tests`.
Resultados históricos da Parte 1 não substituem medições frescas da Parte 2.

## 4. Protocolo estatístico e métricas

Para cada configuração, calcule **média das repetições independentes**,
IC95% bilateral: `média ± t(0.975, n-1) × desvio_amostral / √n`.
Não trate dezenas de chamadas correlacionadas dentro da mesma repetição
como repetições independentes. p95: percentil dos tempos por operação
na repetição; relate sua variação entre repetições.

Conceitos do enunciado:
- Correção = downloads com SHA-256 correto / downloads efetivos.
- Disponibilidade = operações bem-sucedidas / operações tentadas na falha.
- Tempo detecção = timestamp DEAD − timestamp injeção.
- Tempo recuperação = todas réplicas restauradas − timestamp injeção.
- Vazão de reparação = MiB recompostos / segundos.
- Janela vulnerável = período com menos que N réplicas.
- Throughput lógico = soma dos bytes úteis / tempo de parede.
- Sobrecarga = total bytes físicos usados / bytes lógicos.
- E6: comparar CPU e vazão nas duas configurações.
- E1: speedup com normalização pelo cenário-base e eficiência.

O benchmark `part2_benchmark.py` produz **vazão lógica** de downloads
verificados e escritas confirmadas por segundo de parede, **não**
largura de banda de rede agregada nem vazão física entre hosts. Registre
essa diferença no relatório.

## 5. Modelo do relatório final (substituir campos somente após execução)

1. Identificação: equipe, commit congelado/tag, datas e links.
2. Ambiente: vCPU, RAM, disco, banda e latência **medidas**, versões,
   5–8 nós em uma EC2, limitações de hardware.
3. Método: massa de dados, geração, repetições, aquecimento, variáveis
   controladas e estatística.
4. Funcionais RF1–RF12: tabela ID/objetivo/esperado/observado/status/evidência.
5. Falhas: cronologia UTC, gráfico estados vs tempo, detecção/recuperação,
   vazão MiB/s, disponibilidade e hash depois do evento.
6. E1–E9: tabelas e gráficos média ± IC95%, comparação com hipótese e
   gargalos; marcar experimento inviável como NÃO EXECUTADO, explicando.
7. Erros e correções: sintoma, causa, alteração, commit, reexecução.
8. Análise crítica: único host EC2, único controlador e PostgreSQL,
   carga em memória, limites de dados, planos de controle/dados,
   comparação arquitetural com HDFS, Ceph ou MinIO, plano para 10×/100×.
9. Anexos: scripts, JSONL bruto, CSV, logs, gráficos e comandos exatos.

**Status neste commit:** ferramentas criadas, experimentos de carga na
EC2 **NÃO EXECUTADOS**, resultados estatísticos **NÃO MEDIDOS**.
A execução e a confirmação de resultados exigem rodar os comandos
na máquina e preservar os arquivos em `results/parte2`.
