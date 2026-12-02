# Deploy — API Central (Render + Neon, planos gratuitos)

Roteiro para colocar a API no ar e apontar os desktops para ela. Tudo aqui usa plano
gratuito; os limites estão no fim do documento.

| Peça | Onde | Custo |
|---|---|---|
| API (Docker) | Render, plano *free*, a partir de [render.yaml](../render.yaml) | R$ 0 |
| Banco | Neon, plano *free* | R$ 0 |
| Migrações | GitHub Actions, workflow manual "Migrar banco (Neon)" | R$ 0 |
| Manter acordada | UptimeRobot, monitor HTTP a cada 5 min | R$ 0 |
| Erros | Sentry, plano *Developer* | R$ 0 |
| Fotos e assinaturas | Backblaze B2, 10 GB grátis (sem cartão) | R$ 0 até ~2 meses de fotos; depois centavos de dólar/mês |
| Limpeza diária | GitHub Actions, workflow "Manutencao diaria" | R$ 0 |

---

## 0. Região: banco ao lado da API

O Render **não tem região no Brasil**; o serviço fica em Virginia (`region: virginia` no
`render.yaml`). O Neon original está em **São Paulo** (`sa-east-1`), a ~120 ms de Virginia,
e cada consulta da API pagaria esse tempo. **Decisão (2026-10-21):** o banco vai para um
projeto Neon novo em **AWS us-east-1** (N. Virginia), a ~1–2 ms da API. O projeto antigo
fica como backup até tudo estar validado.

> A API processa os dados nos EUA nas duas configurações. A transferência internacional
> (LGPD, art. 33) existe de qualquer forma e deve constar na política de privacidade.

### 0.1 Mover o banco (uma vez)

1. **Crie o projeto novo** no console do Neon: região **AWS US East 1 (N. Virginia)**,
   **mesma versão major do Postgres** do projeto antigo (veja em *Settings* do antigo). Se o
   plano gratuito não permitir dois projetos, fale comigo antes: o caminho muda.
2. **Secrets no GitHub** (*Settings → Secrets and variables → Actions*), ambos com a URL
   **DIRECT** (host sem `-pooler`):
   - `NEON_ORIGEM_URL` — projeto antigo (São Paulo);
   - `NEON_DESTINO_URL` — projeto novo (us-east-1).
3. **Copie:** *Actions* → **Copiar banco (Neon -> Neon)** → *Run workflow*, informando a
   versão do Postgres. O job só lê a origem, recusa destino com tabelas, e no fim compara
   as contagens tabela a tabela. Se alguma diferir, ele falha.
4. **Troque os endereços:** `MIGRATION_DATABASE_URL` (secret do GitHub) e o `api/.env`
   local passam a apontar para o projeto novo. O antigo **não recebe mais escrita**.
5. Siga para o passo 2 (migração), já no banco novo.
6. Depois de uma semana de uso sem problema, apague os secrets `NEON_ORIGEM_URL` e
   `NEON_DESTINO_URL` e, se quiser, o projeto antigo.

## 1. Pré-requisitos (uma vez)

1. **Sentry** — crie uma conta em <https://sentry.io> (plano Developer) e dois projetos
   *Python*: `roteirizacao-api` e `roteirizacao-desktop`. Anote o DSN de cada um.
2. **GitHub** — em *Settings → Secrets and variables → Actions*, crie o secret
   `MIGRATION_DATABASE_URL` com a URL **DIRECT** do Neon (host **sem** `-pooler`).
   Em *Settings → Environments*, o ambiente `producao` aparece após a primeira execução do
   workflow; dá para exigir aprovação antes de cada migração.
3. **Render** — conta em <https://render.com> ligada ao GitHub.
4. **UptimeRobot** — conta em <https://uptimerobot.com>.

## 2. Banco: backup e migração

> Rode **depois** que o PR com a migração estiver na `main`.

1. **Backup:** no console do Neon, crie um *branch* a partir do principal (ex.:
   `antes-0005`). É uma cópia instantânea; para voltar, basta promovê-lo.
2. **Migre:** GitHub → *Actions* → **Migrar banco (Neon)** → *Run workflow* (alvo `head`).
   O log mostra a revisão antes e depois. A 0005 cria `licenciado` e `estacao_chave` e põe
   os tenants existentes no licenciado **"Cliente inicial"**.

## 3. Chaves de estação (CLI)

A API não usa mais uma `APP_API_KEY` única: cada instalação tem a sua chave, ligada a um
licenciado. Rode de `api/`, com o `api/.env` apontando para o Neon:

```bash
uv run python -m app.cli licenciado renomear "Cliente inicial" "Nome do cliente"

# A chave que os desktops já usam (APP_API_KEY do desktop/.env) continua valendo:
uv run python -m app.cli chave importar --licenciado "Nome do cliente" --descricao "chave atual"

# Instalação nova: gera uma chave e mostra UMA vez (guarde no .env da estação).
uv run python -m app.cli chave criar --licenciado "Nome do cliente" --descricao "PDV-02 Filial"

uv run python -m app.cli chave listar          # prefixo, estado, último uso
uv run python -m app.cli chave revogar rtz_AbCdEfGh
```

Uma chave revogada derruba a estação em até 1 hora (validade do token de acesso).

## 4. API no Render

1. Render → *New* → **Blueprint** → escolha o repositório. O Render lê o `render.yaml` e
   pede os valores marcados como segredo:
   - `DATABASE_URL` — URL **pooled** do Neon (host **com** `-pooler`);
   - `SENTRY_DSN` — DSN do projeto `roteirizacao-api`;
   - `NOMINATIM_USER_AGENT` — ex.: `Roteirizacao/1.0 (contato@suaempresa.com.br)`. A
     política do Nominatim exige um contato real.

   O `JWT_SECRET` é gerado pelo próprio Render.
2. Espere o primeiro deploy e confira:
   - `https://<servico>.onrender.com/health` → `{"status":"ok", ...}`;
   - `https://<servico>.onrender.com/health/db` → `{"status":"ok","db":"up"}`.
3. Novos deploys acontecem sozinhos a cada push na `main` que altere `api/`.

## 4.1 Bucket de comprovantes (Backblaze B2)

Fotos e assinaturas da entrega vão do celular direto para o bucket; a API só assina as URLs.

1. Crie uma conta em <https://www.backblaze.com/b2> (10 GB grátis, sem cartão).
2. *Buckets* → **Create a Bucket**: nome ex. `roteirizacao-comprovantes`, **Private**.
3. No bucket, *Lifecycle Settings* → **Use custom lifecycle rules**: caminho em branco,
   *Days Till Hide* = **180** e *Days Till Delete* = **1** (decisão D6). É essa regra que
   apaga as fotos; a API não faz isso.
4. *Application Keys* → **Add a New Application Key**, restrita a esse bucket, com
   leitura e escrita. Anote o *keyID* e a *applicationKey* (aparece uma vez).
5. Na página do bucket, anote o **Endpoint** (ex.: `s3.us-east-005.backblazeb2.com`); a
   região é o trecho do meio (`us-east-005`).
6. No Render, preencha:
   - `ARMAZENAMENTO_ENDPOINT` = `https://` + endpoint;
   - `ARMAZENAMENTO_REGIAO`, `ARMAZENAMENTO_BUCKET`;
   - `ARMAZENAMENTO_CHAVE_ID` = keyID, `ARMAZENAMENTO_CHAVE_SECRETA` = applicationKey.

Sem essas variáveis o app ainda registra a entrega, mas o envio da foto responde 503 e o
comprovante fica "pendente" no painel.

## 4.2 Limpeza diária

O workflow **Manutencao diaria** chama `POST /admin/manutencao` às 04:00 (Brasília) e apaga
posições GPS com mais de 60 dias. No GitHub, crie os secrets:

- `API_URL` — `https://<servico>.onrender.com`;
- `ADMIN_CHAVE` — o valor que o Render gerou para `ADMIN_CHAVE` (painel do serviço →
  *Environment*).

Enquanto os dois não existirem, o workflow termina sem fazer nada.

## 5. Manter acordada (UptimeRobot)

O Render gratuito hiberna após 15 min sem tráfego e leva ~1 min para acordar.

- Monitor **HTTP(s)**, URL `https://<servico>.onrender.com/health`, intervalo **5 min**.
- Use **`/health`**, nunca `/health/db`: o primeiro não toca o banco, e o Neon continua
  podendo hibernar (o plano gratuito tem 100 CU-hora/mês).

## 6. Desktops

No `.env` de cada estação, em `%PROGRAMDATA%\CEOSoftware\Roteirizacao\.env`:

```ini
API_BASE_URL=https://<servico>.onrender.com
APP_API_KEY=<chave da estação>
SENTRY_DSN=<DSN do projeto roteirizacao-desktop>
```

## 7. Voltar atrás

- **Código:** Render → serviço → *Events* → *Rollback* para o deploy anterior.
- **Banco:** rode o workflow com o alvo da revisão anterior (ex.: `0004`). Se algo deu
  errado nos dados, promova o branch de backup do passo 2.
- **Versão mínima:** se uma mudança de contrato exigir desktop novo, defina
  `VERSAO_MINIMA_DESKTOP` no Render. Versões abaixo dela recebem a mensagem de atualizar.

## Limites dos planos gratuitos

Os valores mudam; confira na hora de contratar.

| Serviço | Limite | Quando subir de plano |
|---|---|---|
| Render free | 750 h/mês **por workspace** (dá para 1 serviço ligado 24 h); hiberna após 15 min; sem disco persistente | segundo serviço sempre ligado, ou se o keep-alive falhar com frequência (Starter ~US$ 7/mês) |
| Neon free | 0,5 GB de armazenamento; 100 CU-hora/mês; hiberna após 5 min | telemetria GPS do motorista (Etapa 3) vai exigir retenção para caber |
| Sentry Developer | cota mensal de eventos; 1 usuário | equipe maior ou volume alto de erros |
| GitHub Actions | 2.000 min/mês em repositório privado (o job Windows do desktop conta em dobro); uma rodada completa do CI gasta ~17 min | mais de ~100 rodadas/mês |
