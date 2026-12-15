# Entrega para Infraestrutura (Handoff) — SafeDataAI

Documento direcionado à equipe de infraestrutura institucional (François) com o resumo técnico da arquitetura empacotada, política de segurança, limites conhecidos e pendências necessárias para concluir a implantação em VM.

- **Organização / Repositório:** `https://github.com/SafeDataAI-Research/synthetic-br-profiles-gan`
- **Imagens GHCR (publicação manual via `workflow_dispatch`; referenciar em produção por digest `@sha256:...`):**
  - Padrão (leve, programático): `ghcr.io/safedataai-research/synthetic-br-profiles-gan-api@sha256:<digest>`
  - Opcional neural (CTGAN, separado): `ghcr.io/safedataai-research/synthetic-br-profiles-gan-api-ctgan@sha256:<digest>`
  - Frontend (SPA + proxy `/api/*`): `ghcr.io/safedataai-research/synthetic-br-profiles-gan-web@sha256:<digest>`
- **Manual operacional detalhado:** `docs/deployment.md`

---

## 1. Resumo dos Serviços e Contratos de Container

| Serviço | Imagem / Base | Usuário | Porta Interna | Porta Pública | Persistência |
| --- | --- | --- | --- | --- | --- |
| `api` | `python:3.12-slim-bookworm` + `.[api]` | `appuser` (`10001`, não-root) | `8000` | **Nenhuma** | `models` (`ro`), `runs` (`ro`), `benchmarks` (`ro`), `web_sessions` (`rw`), `web_audit` (`rw`) |
| `web` | `node:22-alpine` → `nginxinc/nginx-unprivileged:1.27-alpine` | `nginx` (`101`, não-root) | `8080` | Somente `127.0.0.1:8080` em modo local; **nenhuma** com Caddy | Estático imutável na imagem |
| `caddy` *(opcional HTTPS)* | `caddy:2.9-alpine` | Padrão Caddy | — | `80`, `443` | `caddy_data`, `caddy_config` |

### Características Importantes
- **Sem builds na VM:** o GitHub Actions executa testes, build do Vite, build Docker e smoke test ponta a ponta em runners GitHub e, sob acionamento manual (`workflow_dispatch`), publica tags de SHA completo (`sha-<40-hex>`) / semver opcional e registra os **digests SHA-256 imutáveis por conteúdo** (`@sha256:...`) no resumo do workflow.
- **Execução segura com 1 worker (`--workers 1`):** o gerenciador de jobs (`GenerationJobManager`) mantém estado em memória. Reiniciar o container `api` limpa o histórico em memória e interrompe jobs em curso (validado em teste local de restart).
- **Zero dependências externas pesadas:** sem PostgreSQL, Redis, Celery ou Kubernetes nesta fase.
- **Transparência sobre validações:** testes unitários Python/React, `npm audit`, builds Docker e smoke test local HTTP foram validados em ambiente local; a execução real nos runners GitHub Actions, a publicação no GHCR e o TLS real com domínio institucional permanecem pendentes do push e do provisionamento da VM.

---

## 2. Postura de Segurança e Limitações para Exposição Pública

### Controles Já Implementados
- Execução não privilegiada (`appuser` no backend, `nginx-unprivileged` no frontend) e `no-new-privileges:true`.
- API isolada exclusivamente na rede interna Docker (`safedata_internal`); sem publicação direta de porta.
- Comunicação frontend → API em **mesma origem** (`/api/*`), eliminando dependência de `localhost:8000`.
- CORS restrito a origens explícitas (`*` é rejeitado pela aplicação).
- Documentação Swagger/OpenAPI desabilitável por ambiente (`ENABLE_API_DOCS=false` no padrão de produção).
- Proteções configuráveis de abuso na API e no proxy Nginx:
  - Limite de taxa em `POST /api/generations` (Nginx `limit_req` + sliding window na API retornando HTTP `429`).
  - Limite de fila/jobs simultâneos (`MAX_PENDING_JOBS=8` retornando HTTP `429`).
  - Limite de tamanho de payload (`MAX_REQUEST_BODY_BYTES=65536` / Nginx `client_max_body_size 1m`).
  - Headers de segurança (`X-Content-Type-Options`, `X-Frame-Options`, `Referrer-Policy`, `Permissions-Policy`, `CSP`, `HSTS` no Caddy) e `Cache-Control: no-store` em `/api/generations/*`.
- Ausência de endpoints de upload de modelos, upload de datasets ou treinamento HTTP.
- Volumes de modelos e evidências montados em modo somente leitura (`:ro`).
- Utilitário `scripts/cleanup_web_sessions.py` para retenção controlada das sessões efêmeras.

### Limitações Críticas e Bloqueios Antes de Exposição Pública Irrestrita

> **Aviso de Segurança:** o projeto está preparado para entrega e homologação em VM institucional, mas **não está aprovado para exposição pública irrestrita na internet** enquanto os itens abaixo não forem decididos pela instituição.

1. **Ausência de autenticação/autorização nativa:** o cabeçalho `X-UI-Session-ID` é **apenas um identificador efêmero de isolamento de sessão visual** — **não é autenticação nem controle de acesso**. Sem camada institucional (SSO/OIDC no proxy, Basic Auth corporativo, restrição por IP/VPN ou WAF), qualquer cliente na internet pode acionar gerações até o limite de taxa.
2. **Estado em memória e concorrência limitada:** 1 worker Uvicorn + `ThreadPoolExecutor(max_workers=1)` processa gerações de forma serializada. Rajadas públicas com muitos registros (até 100.000 linhas no programático) podem enfileirar ou saturar CPU/RAM da VM.
3. **Retenção automática de disco:** o script `cleanup_web_sessions.py` precisa ser agendado (cron/systemd timer) na VM para evitar preenchimento do volume `safedata_web_sessions`.
4. **Política de acesso e uso responsável:** dados gerados são sintéticos; decisões institucionais sobre acesso público vs. acesso restrito à comunidade acadêmica/pesquisa devem preceder a abertura na internet.

---

## 3. Informações e Decisões Pendentes da Equipe Institucional (François)

| Item | Status | Descrição do que precisa ser informado |
| --- | --- | --- |
| Domínio / subdomínio definitivo | Pendente | Ex.: `safedataai.<dominio-institucional>` para `.env` (`DOMAIN` e `CORS_ORIGINS`). |
| IP / hostname da VM | Pendente | Endereço da VM onde os containers serão implantados. |
| Sistema operacional | Pendente | Distribuição e versão exata (ex.: Ubuntu 24.04 LTS / Debian 12). |
| CPU e RAM disponíveis | Pendente | Necessário para ajustar `API_CPU_LIMIT`, `API_MEM_LIMIT` e decidir uso de CTGAN. |
| Capacidade de armazenamento | Pendente | Espaço alocado para volumes Docker (`web_sessions`, `web_audit`, `models`). |
| Política de firewall | Pendente | Confirmação de liberação apenas de `80`/`443` (ou proxy interno) e bloqueio de `8000`/`8080`. |
| Acesso SSH e responsabilidades | Pendente | Quem executa deploy, atualizações, rotação de tokens GHCR e limpeza periódica. |
| Política de backup | Pendente | Periodicidade e destino de backup para `web_audit`, `models` e `.env`. |
| Configuração DNS | Pendente | Criação dos registros `A`/`AAAA`/`CNAME` apontando para a VM ou balanceador. |
| Regras de acesso público | **Bloqueante para exposição pública** | Acesso aberto à internet, restrito à intranet/VPN ou protegido por autenticação institucional (SSO/reverse proxy). |
| Responsável pelo HTTPS | Pendente | Uso do Caddy embutido (`docker-compose.https.yml`) ou terminação TLS em proxy institucional existente. |
| Política de logs e retenção | Pendente | Tempo de retenção de logs Docker, `events.jsonl` e arquivos temporários em `web_sessions`. |
| Visibilidade dos pacotes GHCR | Pendente | Pacotes privados na org `SafeDataAI-Research` (com token `read:packages`) ou públicos. |
