"""
worker.py — Agente Worker do eng-agents.

Lê o código de uma aplicação Java/Kotlin legada, planeja a modernização,
aplica as mudanças, roda os testes e gera dois artefatos no diretório do
projeto-alvo:

    modernization_plan.md   ← plano detalhado (etapa 1)
    worker_summary.md       ← sumário para o Revisor (etapa 4)

Uso:
    export ANTHROPIC_API_KEY=...
    python worker.py /caminho/para/projeto-legado [--model claude-opus-4-6]

Depois disso, rode reviewer.py manualmente para a revisão independente.
"""

from __future__ import annotations

import argparse
import asyncio
import os
import sys
from pathlib import Path

try:
    from claude_agent_sdk import (
        ClaudeAgentOptions,
        ClaudeSDKClient,
        AssistantMessage,
        TextBlock,
    )
except ImportError as e:  # pragma: no cover
    sys.stderr.write(
        "Erro: claude-agent-sdk não está instalado.\n"
        "Rode: pip install claude-agent-sdk\n"
    )
    raise SystemExit(1) from e


REPO_ROOT = Path(__file__).resolve().parent
SYSTEM_PROMPT_PATH = REPO_ROOT / "prompts" / "worker_system.md"


def load_system_prompt() -> str:
    if not SYSTEM_PROMPT_PATH.exists():
        raise FileNotFoundError(
            f"System prompt não encontrado em {SYSTEM_PROMPT_PATH}"
        )
    return SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")


def build_user_prompt(project_path: Path) -> str:
    return (
        f"Projeto-alvo: {project_path}\n\n"
        "Execute as 4 etapas descritas no seu system prompt:\n"
        "  1) Leia e mapeie o projeto; gere `modernization_plan.md` na raiz dele.\n"
        "  2) Aplique a modernização arquivo por arquivo.\n"
        "  3) Rode os testes e corrija o que você quebrou.\n"
        "  4) Escreva `worker_summary.md` na raiz do projeto e pare.\n\n"
        "Trabalhe somente dentro deste diretório. Não commit, não push, "
        "não toque em credenciais. Quando terminar a etapa 4, encerre."
    )


async def run_worker(project_path: Path, model: str | None) -> int:
    system_prompt = load_system_prompt()

    options = ClaudeAgentOptions(
        system_prompt=system_prompt,
        cwd=str(project_path),
        # Permite ao worker ler, editar, criar arquivos e rodar testes.
        # `Bash` é necessário para `mvn test` / `./gradlew test`.
        allowed_tools=["Read", "Glob", "Grep", "Edit", "Write", "Bash"],
        # Modo automático: o worker decide por si dentro do escopo permitido.
        permission_mode="acceptEdits",
        model=model,
    )

    user_prompt = build_user_prompt(project_path)

    print(f"[worker] Iniciando modernização em: {project_path}")
    print(f"[worker] Modelo: {model or 'default do SDK'}")
    print("[worker] Streaming da execução abaixo:\n")

    async with ClaudeSDKClient(options=options) as client:
        await client.query(user_prompt)
        async for message in client.receive_response():
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        print(block.text, end="", flush=True)
        print()  # newline final

    summary_path = project_path / "worker_summary.md"
    plan_path = project_path / "modernization_plan.md"

    missing = [p for p in (plan_path, summary_path) if not p.exists()]
    if missing:
        print("\n[worker] ⚠️  Arquivos esperados não foram gerados:")
        for p in missing:
            print(f"        - {p}")
        return 2

    print("\n[worker] ✅ Concluído.")
    print(f"        Plano:   {plan_path}")
    print(f"        Sumário: {summary_path}")
    print("\nPróximo passo: rode `python reviewer.py "
          f"{project_path}` para a revisão independente.")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Worker de modernização Java/Kotlin (eng-agents)."
    )
    parser.add_argument(
        "project_path",
        type=Path,
        help="Caminho absoluto para o projeto legado a modernizar.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Modelo a usar (ex.: claude-opus-4-6). Default: do SDK.",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    project_path: Path = args.project_path.expanduser().resolve()

    if not project_path.exists():
        sys.stderr.write(f"Erro: projeto não existe: {project_path}\n")
        return 1
    if not project_path.is_dir():
        sys.stderr.write(f"Erro: caminho não é diretório: {project_path}\n")
        return 1
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.stderr.write(
            "Erro: variável ANTHROPIC_API_KEY não definida.\n"
            "Exporte sua chave antes de rodar o worker.\n"
        )
        return 1

    return asyncio.run(run_worker(project_path, args.model))


if __name__ == "__main__":
    raise SystemExit(main())
