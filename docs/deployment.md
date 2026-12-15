# Guia de Implantação — SafeDataAI (`synthetic-br-profiles-gan`)

Este documento descreve a implantação reproduzível da plataforma **SafeDataAI** em uma máquina virtual (VM) institucional utilizando **Docker Compose** e imagens pré-construídas no **GitHub Container Registry (GHCR)** pelo GitHub Actions, sem necessidade de compilar React ou instalar dependências Python na VM.

Repositório oficial: `https://github.com/SafeDataAI-Research/synthetic-br-profiles-gan`

---

## 1. Arquitetura de Implantação

```text
Internet / Rede Institucional (HTTPS :443 / HTTP :80)
          │
          ▼
  ┌───────────────────┐
  │  Caddy (TLS Edge) │  ← Certificado ACME/Let's Encrypt automático + HSTS
  └─────────┬─────────┘    (opcional caso a instituição já possua proxy HTTPS próprio)
            │ rede interna Docker (safedata_internal)
            ▼
  ┌───────────────────┐
  │  web (Nginx :8080)│  ← Serve SPA React estático (/, /modelos, /governanca)
  │  não-root         │    Encaminha /api/* → http://api:8000 (mesma origem)
  └─────────┬─────────┘
            │ rede interna Docker (safedata_internal)
            ▼
  ┌───────────────────┐
  │ api (FastAPI:8000)│  ← Uvicorn (--workers 1, não-root, SEM porta pública)
  └─────────┬─────────┘
            │ volumes Docker persistentes
            ▼
  /app/artifacts/models        (somente leitura — artefatos neurais aprovados)
  /app/artifacts/web_sessions  (leitura/escrita — exportações efêmeras por sessão)
  /app/artifacts/web_audit     (leitura/escrita — trilha sanitizada events.jsonl)
  /app/artifacts/runs          (somente leitura — evidências de governança)
  /app/artifacts/benchmarks    (somente leitura — resultados de benchmarks)
```

### Decisões Arquiteturais Relevantes

1. **Mesma origem (`/` + `/api/*`):** o frontend compilado usa `VITE_API_BASE_URL=""` em produção. O Nginx serve o SPA e encaminha `/api/*` internamente para `http://api:8000`, preservando o prefixo `/api` (sem `/api/api/...`) e evitando expor a porta `8000` da API na internet.
2. **Worker único obrigatório (`--workers 1`):** o `GenerationJobManager` mantém o estado dos jobs assíncronos em memória. Não escale múltiplos workers Uvicorn nem múltiplas réplicas do serviço `api` nesta arquitetura. Em caso de reinicialização do container `api`, jobs em andamento ou em fila são interrompidos e o histórico em memória é limpo (arquivos já finalizados permanecem no volume `safedata_web_sessions` até a rotina de retenção).
3. **Escolha do Caddy para HTTPS (`docker-compose.https.yml`):** o Caddy 2 gerencia emissão e renovação automática de certificados TLS via ACME/Let's Encrypt, redirecionamento HTTP→HTTPS e HSTS sem scripts externos de `certbot`. Caso a instituição já possua um proxy reverso externo (Nginx, Apache, HAProxy, F5 ou Cloudflare Tunnel) terminando TLS, basta publicar o serviço `web` apenas em `127.0.0.1:8080` e encaminhar o tráfego para ele.
4. **Funcionamento sem modelos neurais:** a imagem padrão da API (`PYTHON_EXTRAS=api`) não embute PyTorch/TensorFlow nem artefatos treinados. A plataforma funciona integralmente com o modelo `programmatic` mesmo com `/app/artifacts/models` vazio.

---

## 2. Requisitos da VM

> **Transparência sobre dimensionamento:** os valores abaixo distinguem **estimativas operacionais iniciais** de resultados comprovados em benchmark local. Não constituem garantia de capacidade sem validação na VM definitiva.

### Sistema Operacional e Runtime
- **SO recomendado:** Ubuntu Server 24.04 LTS ou Debian 12 (Bookworm), arquitetura `x86_64` (`linux/amd64`).
- **Docker Engine:** `>= 24.0` com plugin **Docker Compose v2** (`docker compose version`).
- **Acesso de rede de saída (egress):** HTTPS (`443`) para `ghcr.io` (pull de imagens) e `acme-v02.api.letsencrypt.org` (se utilizar Caddy com Let's Encrypt).

### Recursos Estimados por Perfil de Uso

| Perfil | vCPU (estimativa) | RAM (estimativa) | Disco (estimativa) | Observação |
| --- | --- | --- | --- | --- |
| **Modo Programático (padrão inicial)** | 2 vCPU | 2–4 GB | 20 GB SSD | Imagem leve (`PYTHON_EXTRAS=api`), limite padrão interativo de 100.000 linhas em `configs/api.yaml`. |
| **Com CTGAN (`api,ctgan`)** | 4 vCPU | 8–16 GB | 30–50 GB SSD | Artefato aprovado atual ocupa ~3 MB em disco (`ctgan/20260730T123208Z-income-v3-geo-v2-approved`), mas o runtime PyTorch/CTGAN aumenta o consumo de RAM na inferência. |

### Portas e Firewall
- **Entrada pública (com Caddy):** TCP `80` (ACME HTTP-01 + redirecionamento) e TCP `443` (HTTPS).
- **Entrada administrativa:** SSH (`22` ou porta institucional) restrito à rede/VPN da equipe de infraestrutura.
- **Portas bloqueadas para a internet:** `8000` (API FastAPI — nunca publicada) e `8080` (Nginx interno — publicada apenas em `127.0.0.1` na homologação local).

---

## 3. Procedimento de Instalação na VM

### 3.1 Preparar a VM e instalar Docker
```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl gnupg
# Siga a instalação oficial do Docker Engine para Ubuntu/Debian:
# https://docs.docker.com/engine/install/
docker --version
docker compose version
```

### 3.2 Obter os arquivos de implantação
Na VM, basta manter o diretório de implantação (clone raso ou apenas os arquivos `docker-compose*.yml`, `docker/caddy/Caddyfile` e `.env.example`):

```bash
sudo mkdir -p /opt/safedataai
sudo chown "$USER":"$USER" /opt/safedataai
cd /opt/safedataai
git clone --depth 1 https://github.com/SafeDataAI-Research/synthetic-br-profiles-gan.git .
```

### 3.3 Autenticar no GHCR (caso os pacotes sejam privados)
Crie um Personal Access Token (classic ou fine-grained) com escopo mínimo `read:packages` em uma conta de serviço institucional:

```bash
echo "<GHCR_READ_PACKAGES_TOKEN>" | docker login ghcr.io -u <USUARIO_INSTITUCIONAL> --password-stdin
```

> Se os pacotes da organização `SafeDataAI-Research` forem configurados como públicos no GitHub Packages, o `docker login` não é obrigatório para `pull`.

### 3.4 Configurar variáveis de ambiente
```bash
cp .env.example .env
chmod 600 .env
nano .env
```

Preencha obrigatoriamente no `.env`:
- `API_IMAGE_REF` e `WEB_IMAGE_REF`: referências **fixadas por digest SHA-256** (`ghcr.io/safedataai-research/synthetic-br-profiles-gan-api@sha256:...` e `ghcr.io/safedataai-research/synthetic-br-profiles-gan-web@sha256:...`) copiadas diretamente do resumo do workflow manual `Publish Container Images (GHCR)`. Tags de SHA completo (`:sha-<40-hex>`) ou semver (`:v0.2.0`) servem para rastreio humano, mas **somente o digest `@sha256:...` garante imutabilidade por conteúdo** no pull. **Não use `:latest` em produção.**
- `DOMAIN`: domínio/subdomínio institucional definitivo (ex.: `safedataai.instituicao.edu.br`).
- `ACME_EMAIL`: e-mail da equipe de infraestrutura para alertas do certificado TLS.
- `CORS_ORIGINS`: exatamente `https://<DOMAIN>` (sem `*`).
- `ENABLE_API_DOCS`: manter `false` em exposição pública/institucional.

### 3.5 Baixar imagens versionadas e iniciar os serviços

**Modo institucional com HTTPS (Caddy):**
```bash
docker compose -f docker-compose.yml -f docker-compose.https.yml pull
docker compose -f docker-compose.yml -f docker-compose.https.yml up -d
```

**Modo atrás de proxy reverso institucional externo (TLS terminado fora da VM):**
Crie um arquivo `docker-compose.override.yml` expondo `web` somente em `127.0.0.1:8080:8080` e execute:
```bash
docker compose -f docker-compose.yml up -d
```

### 3.6 Verificar saúde e testar interface/API
```bash
docker compose -f docker-compose.yml -f docker-compose.https.yml ps
curl -fsS "https://${DOMAIN}/api/health"
curl -fsSI "https://${DOMAIN}/"
curl -fsSI "https://${DOMAIN}/modelos"
curl -fsSI "https://${DOMAIN}/governanca"
```

---

## 4. Homologação Local via HTTP (Sem Domínio)

Para validar a stack completa localmente com build das imagens a partir do repositório:

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml up --build -d
```

Acesse `http://127.0.0.1:8080/`. Para encerrar:

```bash
docker compose -f docker-compose.yml -f docker-compose.local.yml down
```

---

## 5. Instalação Controlada de Artefatos Neurais Aprovados

Modelos neurais (`ctgan`, `simple_gan`) utilizam formatos serializados (`pickle`/Keras) e **não são incluídos no Git nem nas imagens Docker**.

1. **Somente artefatos produzidos e aprovados pela equipe** devem ser copiados para o volume `safedata_models` (montado em `/app/artifacts/models` como **somente leitura** `:ro`).
2. **Verificação de integridade obrigatória antes de copiar:**
   ```bash
   sha256sum -c artifact-manifest.sha256
   ```
3. **Instalação no volume Docker:**
   ```bash
   # Exemplo copiando um diretório aprovado previamente validado
   docker run --rm \
     -v safedataai_safedata_models:/target \
     -v /caminho/seguro/staging/ctgan:/source:ro \
     alpine:3.21 sh -c "mkdir -p /target/ctgan && cp -a /source/. /target/ctgan/ && chown -R 10001:10001 /target"
   ```
4. **Runtime compatível (imagem separada):** para executar `ctgan`, acione o workflow manual `Publish Container Images (GHCR)` com `python_extras=api,ctgan`. Essa execução publica em repositório separado (`ghcr.io/safedataai-research/synthetic-br-profiles-gan-api-ctgan@sha256:...`), sem sobrescrever a imagem padrão leve (`synthetic-br-profiles-gan-api`). Em seguida, atualize apenas `API_IMAGE_REF` no `.env`.
5. **Reinicie apenas a API** e valide `GET /api/models/ctgan/recommended`:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.https.yml restart api
   ```

---

## 6. Operação e Manutenção

### Atualização para nova versão (fixada por digest SHA-256)
1. Após a CI passar em `main`, execute manualmente o workflow `Publish Container Images (GHCR)` (`workflow_dispatch`) na aba **Actions** do GitHub.
2. Copie o bloco `API_IMAGE_REF` / `WEB_IMAGE_REF` com digests `@sha256:...` do resumo da execução (`Step Summary`).
3. Atualize `API_IMAGE_REF` e `WEB_IMAGE_REF` no `.env` (registrando os digests anteriores para eventual rollback).
4. Execute:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.https.yml pull
   docker compose -f docker-compose.yml -f docker-compose.https.yml up -d
   ```

### Rollback para versão anterior (por digest SHA-256)
1. Restaure em `.env` os valores exatos `API_IMAGE_REF=<repo>@sha256:...` e `WEB_IMAGE_REF=<repo>@sha256:...` da versão estável anterior.
2. Execute:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.https.yml pull
   docker compose -f docker-compose.yml -f docker-compose.https.yml up -d
   ```
3. Confirme que os containers estão saudáveis e servindo o digest esperado:
   ```bash
   docker compose -f docker-compose.yml -f docker-compose.https.yml ps
   docker inspect --format '{{.Name}} -> {{.Image}}' safedataai-api-1 safedataai-web-1
   ```

### Logs, reinicialização e monitoramento básico
```bash
# Logs recentes sem expor secrets
docker compose -f docker-compose.yml -f docker-compose.https.yml logs --tail=100 -f

# Status de healthchecks
docker compose -f docker-compose.yml -f docker-compose.https.yml ps

# Uso de CPU e memória dos containers
docker stats --no-stream
```

### Renovação de certificados HTTPS
Com Caddy (`docker-compose.https.yml`), a renovação é automática enquanto os volumes `caddy_data` e `caddy_config` forem preservados e as portas `80`/`443` permanecerem acessíveis.

### Retenção e limpeza de sessões efêmeras
Execute periodicamente (ex.: cron diário no host) o utilitário de limpeza incluído na imagem da API:

```bash
# Simulação (dry-run)
docker compose exec -T api python /app/scripts/cleanup_web_sessions.py \
  --root /app/artifacts/web_sessions --max-age-hours 24 --dry-run

# Execução real
docker compose exec -T api python /app/scripts/cleanup_web_sessions.py \
  --root /app/artifacts/web_sessions --max-age-hours 24
```

### Backup e restauração
- **Volumes críticos para backup:** `safedataai_safedata_web_audit` (trilha de auditoria) e `safedataai_safedata_models` / `safedataai_safedata_runs` (caso artefatos neurais/evidências estejam instalados na VM), além de `safedataai_caddy_data` (certificados) e `.env` (em cofre seguro, fora do Git).
- **Volume efêmero (não requer backup):** `safedataai_safedata_web_sessions`.

```bash
# Exemplo de backup do volume de auditoria
docker run --rm -v safedataai_safedata_web_audit:/data:ro -v "$(pwd)/backups":/backup \
  alpine:3.21 tar czf /backup/web_audit-$(date +%Y%m%d).tar.gz -C /data .
```

### Tratamento de indisponibilidade
- Se `api` falhar no healthcheck, o Docker reinicia automaticamente (`restart: unless-stopped`).
- Caso a fila em memória retorne HTTP `429` (`generation_capacity_exceeded` ou `rate_limit_exceeded`), aguarde a conclusão dos jobs ativos ou ajuste `MAX_PENDING_JOBS` / `GENERATION_RATE_LIMIT_PER_MINUTE` no `.env` de acordo com a capacidade real da VM.

---

## 7. Configuração Manual no GitHub (Organização `SafeDataAI-Research`)

Após aprovar e fazer push dos workflows:
1. Confirme que a CI (`.github/workflows/ci.yml`) passou integralmente em `main` (backend, frontend e `docker-smoke`). O primeiro push para `main` **não** publica imagens automaticamente.
2. Em **Repository Settings → Actions → General → Workflow permissions**, confirme que o `GITHUB_TOKEN` permite permissões granulares definidas no workflow (`Read repository contents and packages permissions` no default; apenas o job `publish` solicita `packages: write`).
3. Acione manualmente **Actions → Publish Container Images (GHCR) → Run workflow** (`workflow_dispatch`) para publicar as primeiras imagens.
4. Após a primeira publicação no GHCR, acesse **Organization → Packages** para definir a visibilidade desejada (`Private` com token `read:packages` para a VM, ou `Public`) e confirmar que os pacotes `synthetic-br-profiles-gan-api`, `synthetic-br-profiles-gan-web` (e, quando publicado, `synthetic-br-profiles-gan-api-ctgan`) estão vinculados ao repositório `SafeDataAI-Research/synthetic-br-profiles-gan`.
5. Opcionalmente, proteja a branch `main` exigindo aprovação dos jobs `Backend Python & FastAPI`, `Frontend React + TypeScript + Vite` e `Docker Build & Smoke Test da Stack`.

## 8. Estado das Validações (Transparência Operacional)

- **Validado localmente:** build real das imagens `api` (Python 3.12) e `web` (Node 22 + Nginx unprivileged), stack Docker Compose local HTTP, healthchecks, rotas SPA, proxy `/api/*`, geração programática ponta a ponta, isolamento de sessão, volumes persistentes, limpeza de sessões e comportamento de reinicialização do container `api`.
- **Pendente após push no GitHub:** primeira execução real dos workflows `CI` e `Publish Container Images (GHCR)` nos runners do GitHub Actions e configuração de visibilidade no GHCR.
- **Pendente na VM institucional:** emissão real de certificado TLS/HTTPS via Caddy (ou integração com proxy institucional), agendamento da limpeza de `web_sessions` e eventual instalação controlada de artefatos neurais aprovados.
