# eng-agents

Repositório central com dois agentes que automatizam a modernização de
aplicações Java/Kotlin legadas:

- **Worker** (`worker.py`) — lê o projeto, planeja, aplica as mudanças e roda
  os testes.
- **Reviewer** (`reviewer.py`) — segundo par de olhos **independente**: vê só o
  resultado (não o raciocínio do Worker) e emite um veredito.

A separação é proposital. O Reviewer é cego ao "porquê" do Worker para evitar
viés: se o código novo diverge do antigo, o Reviewer precisa pegar.

## Estrutura

```
eng-agents/
├── README.md                     ← este arquivo
├── worker.py                     ← script do agente Worker
├── reviewer.py                   ← script do agente Reviewer
├── requirements.txt
├── prompts/
│   ├── worker_system.md          ← instruções fixas do Worker
│   └── reviewer_system.md        ← instruções fixas do Reviewer
└── reports/                      ← relatórios gerados (por projeto/data)
    └── projeto-x_2026-04-21.md
```

## Setup (uma vez)

Requer Python 3.10+ e uma chave da API Anthropic.

```bash
git clone <este-repo> eng-agents
cd eng-agents
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

export ANTHROPIC_API_KEY=sk-ant-...
```

## Uso típico — fluxo end-to-end

O fluxo é em **dois passos manuais** (a separação Worker/Reviewer é por
design — você roda cada um quando estiver pronto).

### 1) Rode o Worker no projeto legado

```bash
python worker.py /caminho/para/projeto-legado
```

O Worker vai:

1. Ler o código e gerar `modernization_plan.md` na raiz do projeto.
2. Aplicar as mudanças (Java/Kotlin moderno, dependências atualizadas, etc.).
3. Rodar os testes (`mvn test` ou `./gradlew test`).
4. Gravar `worker_summary.md` na raiz do projeto.

Quando terminar, **revise você mesmo** o diff (`git diff`) antes de prosseguir.
O Worker é assistente, não substituto.

### 2) Rode o Reviewer

```bash
python reviewer.py /caminho/para/projeto-legado --diff-base origin/main
```

O Reviewer vai:

1. Carregar o `worker_summary.md` (como declaração a verificar, não verdade).
2. Capturar o diff completo via `git diff <base>`.
3. Inspecionar o código atual, rodar os testes de novo, checar segurança,
   compatibilidade, qualidade.
4. Gravar o relatório em `eng-agents/reports/<projeto>_<YYYY-MM-DD>.md`.

O relatório termina com um **veredito** claro: **APROVADO**,
**APROVADO COM RESSALVAS** ou **REPROVADO**.

## O que o Worker faz, etapa por etapa

| Etapa | O quê | Saída |
|-------|-------|-------|
| 1 | Lê e mapeia stack, framework, dependências | `modernization_plan.md` |
| 2 | Aplica modernização preservando comportamento | arquivos modificados |
| 3 | Roda testes; corrige o que quebrou | resultado da suíte + testes novos |
| 4 | Documenta para o Reviewer | `worker_summary.md` |

Princípio do Worker: **forma muda, função não.** Ele não inventa features,
não renomeia contratos públicos, não muda lógica fora do plano.

## O que o Reviewer valida

1. **Equivalência de comportamento** ⚡ (mais crítico) — o código novo faz
   exatamente o que o antigo fazia?
2. **Testes** — suíte passa? cobertura ≥ 80% nos arquivos tocados? casos de
   borda cobertos? testes novos não são falsos positivos?
3. **Segurança** — validação de inputs, queries parametrizadas, sem dados
   sensíveis em log, dependências sem CVEs, CSRF/CORS, autenticação
   preservada.
4. **Compatibilidade** — APIs públicas, contratos de banco, properties,
   eventos de mensageria — tudo preservado.
5. **Qualidade técnica** — sem duplicação, sem `catch (Exception)` silencioso,
   thread safety mantida, logs preservados, `@Transactional` nos lugares
   certos.
6. **Relatório final** — veredito objetivo em `reports/`.

O detalhe completo das checklists está em `prompts/reviewer_system.md`.

## Customização

- **Mudar o tom ou as regras do Worker:** edite `prompts/worker_system.md`.
- **Adicionar novos critérios ao Reviewer:** edite `prompts/reviewer_system.md`.
- **Trocar o modelo:** passe `--model claude-opus-4-6` (ou outro) para
  qualquer dos scripts.

Os prompts de sistema são propositalmente versionados em Markdown para que
qualquer engenheiro possa abrir um PR ajustando-os, sem mexer no Python.

## FAQ

**Por que o Reviewer não é chamado automaticamente pelo Worker?**
Porque queremos que o engenheiro tenha um momento de pausa entre os dois
passos — para olhar o diff manualmente e decidir se vale rodar o Reviewer
agora ou depois de mais um round de ajustes.

**O Reviewer pode editar o código?**
Não. Ele tem `Read`, `Glob`, `Grep`, `Bash` e `Write` apenas no diretório
`reports/`. A única coisa que ele escreve é o próprio relatório.

**E se o projeto-alvo não for git?**
O Reviewer ainda funciona, mas o diff vira `[indisponível]` e ele inspeciona
diretamente os arquivos. Recomendado inicializar git no projeto antes de
rodar o Worker para ter rastreabilidade.

## Custos

Cada execução completa (Worker + Reviewer) consome tokens proporcionalmente
ao tamanho do projeto. Para projetos médios (algumas centenas de arquivos
Java), espere alguns dólares por rodada com Sonnet, mais com Opus.
