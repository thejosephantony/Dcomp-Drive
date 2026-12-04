# DComp Drive

**Armazenamento distribuído de arquivos com replicação, integridade e recuperação automática.**

[![Python 3.12](https://img.shields.io/badge/Python-3.12-334155?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-REST-334155?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![PostgreSQL 17](https://img.shields.io/badge/PostgreSQL-17-334155?logo=postgresql&logoColor=white)](https://www.postgresql.org/)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-334155?logo=docker&logoColor=white)](https://docs.docker.com/compose/)

Projeto da disciplina **Sistemas Distribuídos (COMP0470)** da Universidade Federal de Sergipe. Desenvolvido para estudar replicação de dados, detecção de falhas, consistência, recuperação e separação dos planos de controle e de dados.

[**Instalação**](#inicialização) · [**Arquitetura**](#arquitetura) · [**Comandos**](#operações-com-arquivos) · [**Interface web**](#interface-web) · [**Testes**](#testes-e-evidências) · [**Parte 2**](#parte-2--avaliação-experimental) · [**Documentação**](#documentação)


> **Entrega da Parte 2:** [resultados experimentais](#parte-2--avaliação-experimental) · [versão avaliada](https://github.com/thejosephantony/Dcomp-Drive/tree/parte2-avaliada-2026-11-29) · [relatório e evidências (release)](https://github.com/thejosephantony/Dcomp-Drive/releases/tag/parte2-avaliada-2026-11-29)

---

## Visão geral

| Componente | Ambiente da Parte 1 | Função |
| :--- | :--- | :--- |
| Controlador | 1 serviço FastAPI | Namespace, versões, alocação e reparação |
| Metadados | PostgreSQL 17 | Persistência transacional |
| Armazenamento | 5 Storage Nodes | Objetos e réplicas em volumes separados |
| Clientes | CLI e dashboard web | Operações de arquivo e visualização |
| Replicação | N configurável; padrão 3 | Cópias em nós e discos lógicos distintos |

Um arquivo só é publicado após a confirmação das `N` réplicas exigidas. Em caso de falha, o controlador localiza uma cópia íntegra e recompõe o número de réplicas em outros nós elegíveis. O sistema também detecta corrupção por SHA-256, na leitura e em verificações periódicas (*scrubbing*).

### Recursos implementados

| Área | Comportamento |
| :--- | :--- |
| Arquivos | `put`, `get`, `ls`, `mkdir`, `rmdir`, `mv`, `rm` e `stat` |
| Integridade | SHA-256 na escrita, leitura e scrubbing |
| Tolerância a falhas | Heartbeats, estados de nós e re-replicação automática |
| Descoberta | Registro e reconciliação após retorno de nó |
| Capacidade | Seleção por espaço livre, limite de uso e `drain` |
| Concorrência | Versões pendentes; publicação com `W = N` confirmações |
| Segurança dos dados | AES-256-GCM opcional, configurado nos Storage Nodes |
| Observabilidade | `/status`, `/metrics` e logs estruturados |

## Demonstração pública na EC2 (RF1–RF12)

Esta versão inclui uma **stack pública descartável** separada do cluster privado. O objetivo é acessar `https://34.193.62.218/` diretamente pelo navegador, **sem login, token, SSH ou ngrok para o visitante**. A URL só estará disponível depois de concluída a implantação e a emissão de certificado HTTPS na EC2.

**Guia de implantação:** [docs/deploy-ip-publico-ec2.md](docs/deploy-ip-publico-ec2.md).

- `docker-compose.yml`: projeto original privado, com seus próprios arquivos e volumes (controlador em `127.0.0.1:8000`).
- `docker-compose.public.yml`: projeto `dcomp-public`, PostgreSQL e volumes **independentes**, com controlador em `127.0.0.1:18001`. Cinco storages ativos e um sexto em espera para ensaio de descoberta automática.
- `controller/public_gateway.py`: entrada HTTPS diretamente no Uvicorn da EC2 (porta 443), com allowlist de operações de navegador e limite de requisições. Sem Nginx, ngrok ou token para visitante. Controlador privado e APIs administrativas não são publicados.
- `scripts/init_public_lab.py`: gera credenciais internas, senha do banco e chave AES-256-GCM, sem imprimi-las.
- `controller/web/`: explorador RF1, fator N (RF3), SHA-256, falha lógica, re-replicação, sexto nó (RF6), drain (RF7), concorrência (RF8), evidência de cifra física (RF9), reinício real apenas do controlador descartável (RF10), estado (RF11) e eventos sanitizados (RF12).

**Limitações honestas:** os storages compartilham o host EC2; o gateway web transfere conteúdo através do controlador (a CLI mantém transferência direta); a interface pública é um **laboratório de ensino**, não serviço comercial resistente a ataques ou falha física da instância. As operações RF1–RF12 precisam de ensaios reais para serem declaradas aprovadas.

## Arquitetura

O cliente Docker (`client`) separa controle e transferência de arquivos. Ele solicita ao controlador a localização das réplicas e transmite o conteúdo diretamente aos Storage Nodes. O dashboard é uma interface de conveniência: seu upload e download passam pelo gateway HTTP do controlador.

```mermaid
flowchart LR
    CLI["CLI<br/>Typer / HTTP"]
    WEB["Dashboard web<br/>Navegador"]

    subgraph CONTROL["Plano de controle"]
        API["Controlador<br/>FastAPI"]
        PG[("PostgreSQL<br/>Metadados")]
        API <--> PG
    end

    subgraph DATA["Plano de dados · rede Docker"]
        ST["5 Storage Nodes<br/>storage-1 · storage-2 · storage-3<br/>storage-4 · storage-5"]
        VOL[("Volumes persistentes<br/>um por Storage Node")]
        ST --- VOL
    end

    CLI -->|"Alocação, namespace, status"| API
    WEB -->|"REST + gateway de arquivos"| API
    CLI ==>|"PUT / GET direto"| ST
    ST -.->|"Heartbeats, ACKs e inventário"| API
    API -.->|"Comandos de reparação"| ST

    classDef client fill:#edf2f7,stroke:#60758b,color:#182638,stroke-width:1.2px;
    classDef control fill:#e8eef6,stroke:#315d85,color:#17324e,stroke-width:1.2px;
    classDef storage fill:#e8f2ef,stroke:#397a66,color:#194d3c,stroke-width:1.2px;
    class CLI,WEB client;
    class API,PG control;
    class ST,VOL storage;
```

**Plano de controle:** diretórios, versões, hash esperado, alocação, estados de nós, capacidade e tarefas de recuperação. **Plano de dados:** escrita, leitura e cópia dos objetos entre os nós. Cada Storage Node dispõe de um volume Docker independente.

> **Escopo do ambiente:** os cinco storages da Parte 1 e os até oito da Parte 2 são contêineres na **mesma instância EC2**, não máquinas físicas independentes. O laboratório demonstra falhas de nós lógicos; não demonstra resistência à perda do host inteiro.

### Protocolo de gravação

```mermaid
sequenceDiagram
    autonumber
    participant C as Cliente CLI
    participant M as Controlador
    participant DB as PostgreSQL
    participant S as N Storage Nodes

    C->>M: POST /files/prepare
    M->>DB: Versão PENDING e reservas
    M-->>C: write_id e N destinos
    loop Para cada destino
        C->>S: PUT /objects/{write_id}
        S->>S: Persistir e conferir SHA-256
        S-->>M: ACK da réplica
        S-->>C: Resultado e hash
    end
    C->>M: POST /files/uploads/{write_id}/commit
    M->>DB: Publicar versão COMMITTED (W = N)
    M-->>C: Metadados publicados
```

O controlador recusa a publicação se não houver confirmações suficientes. Leituras consultam apenas versões publicadas e conferem o SHA-256 do conteúdo recebido. Esse modelo prioriza consistência de escrita sobre disponibilidade de novas gravações quando não é possível alcançar `W = N`.

## Inicialização

**Requisitos:** Git, Docker Engine e Docker Compose v2. Os comandos abaixo usam Linux ou macOS; no Ubuntu, acrescente `sudo` aos comandos Docker caso necessário.

### 1. Obter e configurar

```bash
git clone https://github.com/thejosephantony/Dcomp-Drive.git
cd Dcomp-Drive
cp .env.example .env
mkdir -p demo-files
```

Edite `.env` e substitua `POSTGRES_PASSWORD` por uma senha privada. A configuração inicial usa `REPLICATION_FACTOR=3` e `ENCRYPTION_ENABLED=false`.

### 2. Iniciar os serviços

```bash
docker compose config --quiet
docker compose up -d --build
docker compose ps
```

O Compose inicializa PostgreSQL, controlador e cinco storages. A primeira execução pode demorar por causa das migrações do banco. Espere o controlador responder:

```bash
curl -fsS http://127.0.0.1:8000/health
curl -fsS http://127.0.0.1:8000/status | python3 -m json.tool
```

A resposta de `/health` deve conter `{"status":"ok"}`. Para acompanhar a inicialização:

```bash
docker compose logs -f controller
```

**Persistência:** os volumes preservam banco e objetos entre reinicializações. Não execute `docker compose down -v` em um ambiente com dados que precisam ser mantidos.

## Operações com arquivos

O cliente principal é executado com `docker compose run --rm client`. Esse serviço usa o backend HTTP e `DCOMP_DIRECT_STORAGE=true`, acessando o controlador e os storages pela rede interna do Compose.

A pasta local `demo-files/` é montada no cliente como `/work`.

### Exemplo completo

```bash
# Preparar o arquivo de demonstração no host
printf 'Arquivo de demonstração do DComp Drive.\n' > demo-files/exemplo.txt

# Criar diretório e enviar
docker compose run --rm client mkdir /documentos
docker compose run --rm client put /work/exemplo.txt /documentos/exemplo.txt

# Consultar diretório e metadados
docker compose run --rm client ls /documentos
docker compose run --rm client stat /documentos/exemplo.txt

# Baixar e comparar o conteúdo
docker compose run --rm client get /documentos/exemplo.txt /work/recuperado.txt
sudo cmp demo-files/exemplo.txt demo-files/recuperado.txt

# Renomear, remover e consultar o estado final
docker compose run --rm client mv /documentos/exemplo.txt /documentos/final.txt
docker compose run --rm client rm /documentos/final.txt
docker compose run --rm client rmdir /documentos
docker compose run --rm client status
```

O `sudo cmp` considera que o contêiner pode criar o arquivo recuperado com permissões de `root` no host. Se `/documentos` já existir, use um caminho novo para evitar conflito.

### Referência rápida da CLI

| Operação | Comando |
| :--- | :--- |
| Estado do cluster | `docker compose run --rm client status` |
| Criar diretório | `docker compose run --rm client mkdir /documentos` |
| Listar | `docker compose run --rm client ls /documentos` |
| Enviar | `docker compose run --rm client put /work/a.txt /documentos/a.txt` |
| Baixar | `docker compose run --rm client get /documentos/a.txt /work/b.txt` |
| Metadados | `docker compose run --rm client stat /documentos/a.txt` |
| Mover/renomear arquivo | `docker compose run --rm client mv /documentos/a.txt /documentos/b.txt` |
| Excluir arquivo | `docker compose run --rm client rm /documentos/b.txt` |
| Remover diretório vazio | `docker compose run --rm client rmdir /documentos` |
| Retirar nó de forma planejada | `docker compose run --rm client drain storage-1` |

**Drain:** antes de parar um nó em drenagem, aguarde a reposição das réplicas e confirme o estado em `/status`. Para permitir novas alocações no nó:

```bash
curl -fsS -X POST http://127.0.0.1:8000/nodes/storage-1/undrain
```

## Interface web

O dashboard acompanha o cluster e oferece upload, download, listagem, detalhes dos arquivos e visualização das réplicas.

**Acesso no próprio host:** [http://127.0.0.1:8000/](http://127.0.0.1:8000/)

O controlador publica a porta somente em `127.0.0.1:8000`. Para acessar uma instância EC2 a partir do computador local, mantenha um túnel SSH aberto:

```bash
ssh -N -L 8000:127.0.0.1:8000 -i /caminho/para/chave.pem ubuntu@IP_PUBLICO_DA_EC2
```

Abra `http://127.0.0.1:8000/` no navegador. **Não abra as portas 8000, 9000 ou 5432 para a internet:** a API não implementa autenticação de usuários.

| No dashboard | O que é apresentado |
| :--- | :--- |
| Visão geral | Quantidade de storages saudáveis, arquivos, réplicas e uso de espaço |
| Arquivos | Upload, listagem, detalhes, SHA-256 e download |
| Storage Nodes | Estado, identificação do nó e espaço utilizado |

O painel utiliza `PUT/GET /files/content` (gateway do controlador, limite padrão de **32 MiB**). Para demonstrar a separação entre planos, use a CLI Docker, que transfere bytes diretamente aos storages.

## Configuração e políticas

A configuração está em [`.env.example`](.env.example) e [`docker-compose.yml`](docker-compose.yml), sem recompilar o sistema.

| Parâmetro | Valor inicial | Finalidade |
| :--- | :--- | :--- |
| `REPLICATION_FACTOR` | `3` | Cópias por arquivo, quando não especificado |
| `NODE_TIMEOUT_SECONDS` | `6` | Detecção de nós sem heartbeat recente |
| `MAX_DISK_USAGE_PERCENT` | `90` | Limite de ocupação para alocação |
| `SCRUB_INTERVAL_SECONDS` | `15` | Intervalo de verificação de integridade |
| `MAX_CONCURRENT_RECOVERIES` | `1` | Número de reparos simultâneos |
| `REPAIR_BANDWIDTH_BYTES_PER_SEC` | `0` | Limite por reparo; zero desativa o limite adicional |
| `ENCRYPTION_ENABLED` | `false` | Habilita cifragem em repouso |
| `ENCRYPTION_KEY_BASE64` | vazio | Chave privada AES-256-GCM com 32 bytes codificados em Base64 |

### Criptografia e integridade

Quando `ENCRYPTION_ENABLED=true`, os **Storage Nodes** cifram o conteúdo antes de gravá-lo em disco usando AES-256-GCM. O SHA-256 é calculado sobre os bytes originais e conferido após a leitura e a decifragem. Arquivos gravados anteriormente sem cifra continuam legíveis.

A chave deve permanecer no `.env` privado e ter cópia segura **fora da máquina que hospeda o cluster**. Perder ou substituir essa chave pode impedir a recuperação dos objetos cifrados. A implementação não oferece KMS nem rotação automática.

## API e observabilidade

| Endpoint | Finalidade |
| :--- | :--- |
| `POST /files/prepare` | Reservar destinos e preparar versão |
| `POST /files/uploads/{write_id}/commit` | Publicar versão após `W=N` confirmações |
| `GET /files/metadata?path=...` | Tamanho, hash, data, estado e réplicas |
| `GET /files/catalog` | Catálogo de arquivos publicados |
| `POST /nodes/{id}/drain` | Iniciar drenagem planejada |
| `POST /nodes/{id}/reconcile` | Reconciliar inventário de nó retornando |
| `GET /status` | Nós, discos, estados dos arquivos e reparos ativos |
| `GET /metrics` | Requisições, latência e contadores operacionais |

O registro de eventos é feito em JSON estruturado. As métricas de bytes do gateway **não incluem** transferências diretas da CLI aos Storage Nodes.

## Testes e evidências

Executar a suíte de testes:

```bash
docker compose exec -T controller python -m pytest -q tests
```

Para um **ambiente de laboratório limpo**, os scripts de integração abaixo verificam concorrência e alocação. Eles criam arquivos de teste com caminhos fixos; evite executá-los repetidamente no mesmo cluster sem remover os respectivos dados descartáveis.

```bash
docker compose exec -T controller python scripts/test_concurrency_live.py
docker compose exec -T controller python scripts/test_rf3_allocation_live.py
```

### Cenários de falha automatizados

Executados no host, com o cluster no ar e os cinco storages `HEALTHY`. Os scripts param e religam os contêineres, encerram com código 1 se o comportamento esperado não ocorrer e religam o nó mesmo quando o cenário falha no meio.

```bash
# Queda e retorno de um nó: tempo até SUSPECT/DEAD e de volta a HEALTHY
python tests/failures/node_failure.py --node storage-3 --runs 3

# Queda de um nó com réplica: re-replicação até N=3, SHA-256 do download e reconciliação no retorno
python tests/failures/recovery.py --runs 3 --size 4194304
```

Os tempos vão para `tests/results/` (JSON por execução e CSV acumulado); `--out docs/evidencias/parte1` grava uma execução como evidência. O timeout esperado segue `NODE_TIMEOUT_SECONDS` do shell ou do `.env`, como o Compose.

### Resultados registrados na AWS — 17/11/2026

| Ensaio | Evidência observada |
| :--- | :--- |
| Suíte automatizada | **64 testes aprovados**, 1 aviso de dependência |
| Replicação | `N=2` e `N=3` em nós lógicos distintos |
| Restrições | HTTP `507` para `N=6` e capacidade insuficiente |
| Falha de nó | `HEALTHY → SUSPECT → DEAD`; re-replicação concluída |
| Retorno | Reconciliação do nó e descarte de cinco cópias obsoletas |
| Drain | Migração das réplicas e reabilitação do nó |
| Concorrência | Duas escritas (HTTP `201`/`409`), 12 leituras íntegras |
| Criptografia | AES-256-GCM verificada no armazenamento e download idêntico |

Os resultados acima foram obtidos na EC2; **não representam medição de desempenho nem execução bem-sucedida do GitHub Actions**. Os registros estão em [evidências da Parte 1](docs/evidencias/parte1/aws-validacao-integrada-2026-11-17.md). O ensaio de corrupção e reparação está documentado em [RF4](docs/rf4-corruption-demo.md).

## Parte 2 — Avaliação experimental

A segunda etapa foi executada em 29–30/11/2026 (registros em UTC), em uma instância AWS EC2 t3.medium (2 vCPUs, 3,7 GiB de RAM utilizável, EBS de 30 GiB, Ubuntu 24.04 LTS). O laboratório independente utiliza PostgreSQL 17, um controlador e até oito Storage Nodes em Docker, sem alterar a stack da Parte 1.

- **Versão avaliada:** [parte2-avaliada-2026-11-29](https://github.com/thejosephantony/Dcomp-Drive/tree/parte2-avaliada-2026-11-29) — `1fb01139c3e51c56091c37a7dac38e7b62467809`.
- **Relatório técnico ABNT e pacote de evidências:** [página da release da Parte 2](https://github.com/thejosephantony/Dcomp-Drive/releases/tag/parte2-avaliada-2026-11-29).
- **Reprodução:** [guia de ensaios e metodologia](docs/parte2-testes-avaliacao.md) · [PR #24](https://github.com/thejosephantony/Dcomp-Drive/pull/24).

### Síntese dos resultados

| Indicador | Resultado observado |
| :--- | :--- |
| Suíte automatizada na EC2 | 81 testes aprovados, 1 aviso |
| CI do commit avaliado | Aprovada |
| Experimentos | 9 de 9 com resultados (cobertura parcial de algumas configurações) |
| Ciclos de benchmark E1/E2/E3/E5/E6/E8/E9 | 2.239 de 2.366 bem-sucedidos; 127 falhas no cenário de 32 clientes do E2 |
| E4 — metadados | 3.300 arquivos experimentais criados ao longo das repetições |
| E7 — recuperação | 9/9 ensaios aprovados, 156 arquivos verificados, 624 MiB de volume lógico acumulado |
| Estado final do laboratório | 8 nós HEALTHY, 49 arquivos HEALTHY, sem arquivos indisponíveis ou sub-replicados |

| Experimento | Configuração avaliada | Resultado em destaque |
| :--- | :--- | :--- |
| E1 — Escalabilidade horizontal | 5, 6 e 8 nós; 4 clientes | Vazão média de 4,11 / 4,45 / 4,43 MiB/s |
| E2 — Carga concorrente | 1, 2, 4, 8, 16 e 32 clientes | Pico médio de aproximadamente 4,86 MiB/s com 4 clientes; saturação com 32 |
| E3 — Tamanho de arquivo | 1 KiB a 10 MiB | Vazão média de 0,0038 a 14,02 MiB/s |
| E4 — Metadados | 100 e 1.000 arquivos adicionais | Listagem média de 0,85 s e 7,26 s |
| E5 — Replicação | N=1 a N=4 | Vazão de 5,94 para 2,58 MiB/s |
| E6 — Criptografia | AES desligada/ligada; 1 e 10 MiB | Redução observada de vazão de 7,5% e 16,2%; 100/100 ciclos válidos |
| E7 — Recuperação em escala | 16, 64 e 128 MiB lógicos; 3 repetições | Recuperação média após detecção de 16,63 / 25,71 / 40,83 s |
| E8 — Expansão sob carga | Entrada real do sexto nó | Primeiro HEALTHY após 4,89 s; 192/192 ciclos válidos |
| E9 — Falha durante carga | 8 nós inicialmente; parada real de um nó | 384/384 ciclos válidos; detecção observada em 9,38 s e catálogo recuperado em 104,80 s |

A vazão dos benchmarks considera bytes lógicos dos ciclos bem-sucedidos por tempo de execução, não a soma do tráfego físico de todas as réplicas. Os resultados detalhados, dados brutos, médias e IC95% constam do relatório e das evidências. O E7 estima vazão a partir do volume afetado e do tempo de recuperação, não da medição direta da rede.

### Requisitos funcionais (RF1–RF12)

| Requisito | Validação na Parte 2 |
| :--- | :--- |
| RF1 / RF2 — Arquivos e comunicação | CLI HTTP real, API REST, operações de arquivos/diretórios e SHA-256 de três réplicas |
| RF3 — Replicação | N=1–4; destinos lógicos distintos e rejeições HTTP 507 |
| RF4 — Integridade | Parcial: corrupção injetada, scrubbing manual e reparo automático; periodicidade não revalidada |
| RF5 — Recuperação | Parcial: falha simples recuperada; na falha dupla, leituras íntegras, mas replicação completa não confirmada dentro de 120 s |
| RF6 — Descoberta | Entrada de novo nó sob carga e reintegração de nós |
| RF7 — Capacidade | Parcial: capacidade e rejeições verificadas; drain não revalidado nesta etapa |
| RF8 — Concorrência | Conflito de escrita e 12 leituras íntegras no ensaio funcional |
| RF9 — Criptografia | AES-256-GCM opcional; inspeção física de três cópias cifradas e leitura íntegra |
| RF10 — Persistência | Dois reinícios do controlador, catálogo e auditoria de réplicas preservados |
| RF11 / RF12 — Observabilidade | Status, métricas e logs estruturados com eventos de falha e reparo |

Classificação conservadora: nove requisitos aprovados nos cenários avaliados e três parcialmente validados. A presença de um resultado experimental não significa cobertura integral de todos os cenários do enunciado.

### Reproduzir a Parte 2

Use uma cópia separada da versão congelada, com Docker e Python 3 disponíveis no host:

```bash
git clone --branch parte2-avaliada-2026-11-29 https://github.com/thejosephantony/Dcomp-Drive.git Dcomp-Drive-Parte2
cd Dcomp-Drive-Parte2
python3 scripts/init_part2_env.py
mkdir -p results/parte2

docker compose -p dcomp-parte2 -f docker-compose.part2.yml --env-file .env.parte2 up -d --build
curl -fsS http://127.0.0.1:18002/status
```

Aguarde os cinco nós iniciais ficarem HEALTHY. Para usar oito nós, acrescente `--profile scale8` ao comando Compose de inicialização. Utilize os procedimentos do [guia experimental](docs/parte2-testes-avaliacao.md) para executar os benchmarks, monitoramento e ensaios de recuperação.

**Atenção:** não reutilize o nome de projeto de uma stack com dados que precisam ser preservados. Não publique `.env.parte2`, chaves AES ou credenciais PostgreSQL; não execute `down -v`. O controlador experimental fica restrito a `127.0.0.1:18002`. Os testes que param nós devem ocorrer apenas no laboratório isolado.

## Limitações conhecidas

- Os storages de ambas as etapas compartilham um único host EC2 e seu armazenamento subjacente; volumes isolados não equivalem a máquinas físicas independentes.
- A avaliação da Parte 2 não cobre todas as escalas propostas (12 nós, arquivos de 100 MiB–1 GiB, catálogos de 10 mil/100 mil arquivos e recuperação em gigabytes); não houve caracterização completa da banda de rede, nem isolamento do custo do SHA-256.
- A saturação observada no E2 inclui evidência de esgotamento do pool de conexões PostgreSQL/SQLAlchemy. O agendamento de reparos e a competição pelos recursos do host também limitam a escalabilidade.
- O controlador e o PostgreSQL não possuem redundância automática.
- A CLI direta e o reparador carregam objetos inteiros em memória; não há fragmentação independente em chunks.
- O dashboard utiliza o gateway do controlador; somente a CLI Docker segue o caminho direto de dados.
- A API de laboratório não possui autenticação individual, autorização de arquivos ou TLS interno.
- Os contadores de tráfego do controlador não agregam as transferências diretas.
- `mv` atua sobre arquivos, não move árvores completas de diretórios.

## Documentação

| Documento | Conteúdo |
| :--- | :--- |
| [Relatório e evidências da Parte 2 (release)](https://github.com/thejosephantony/Dcomp-Drive/releases/tag/parte2-avaliada-2026-11-29) | PDF acadêmico, dados experimentais, gráficos e scripts |
| [Guia da Parte 2](docs/parte2-testes-avaliacao.md) | Protocolo de reprodução E1–E9 e RF1–RF12 |
| [Relatório técnico da Parte 1](docs/relatorio-tecnico-parte1.md) | Arquitetura, protocolos, decisões e divisão das tarefas |
| [Roteiro da demonstração](docs/roteiro-demonstracao-parte1.md) | Apresentação com interface web, falha e corrupção |
| [Checklist de entrega](docs/ENTREGA_PARTE1.md) | Repositório, relatório, vídeo e conferência final |
| [Evidências da execução na AWS](docs/evidencias/parte1/aws-validacao-integrada-2026-11-17.md) | Resultados e procedimentos realizados |

### Equipe

| Integrante | Contribuição documentada |
| :--- | :--- |
| **Thayla Almeida Figueiredo** | Storage Nodes e persistência física — [PR #9](https://github.com/thejosephantony/Dcomp-Drive/pull/9) |
| **Joseph Antony dos Santos Leite** | Arquitetura, controlador, integração e implantação — [PR #20](https://github.com/thejosephantony/Dcomp-Drive/pull/20) |
| **Jeferson Gonzaga dos Santos Filho** | Esqueleto da CLI e backend simulado — [PR #3](https://github.com/thejosephantony/Dcomp-Drive/pull/3); testes de detecção de falhas e retorno de nó — [PR #7](https://github.com/thejosephantony/Dcomp-Drive/pull/7); cenário automatizado de falha com re-replicação (F06/F09) — [PR #21](https://github.com/thejosephantony/Dcomp-Drive/pull/21) |

**Professor:** Rafael Oliveira Vasconcelos · **Disciplina:** Sistemas Distribuídos · **Universidade Federal de Sergipe**
