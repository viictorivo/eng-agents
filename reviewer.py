"""
reviewer.py — Agente Revisor independente do eng-agents.

Recebe o caminho do projeto-alvo (já modernizado pelo Worker) e produz uma
revisão neutra. O Revisor **não tem acesso ao raciocínio interno do Worker**:
ele vê apenas

    1. o estado atual do projeto (pode ler arquivos e rodar comandos),
    2. o `worker_summary.md` (declaração do Worker, a ser verificada),
    3. o diff completo das mudanças (`git diff`).

Saída:
    eng-agents/reports/<nome-do-projeto>_<YYYY-MM-DD>.md

Uso:
    export ANTHROPIC_API_KEY=...
    python reviewer.py /caminho/para/projeto-legado [--model claude-opus-4-6] \
        [--diff-base origin/main]
"""

from __future__ import annotations

import argparse
import asyncio
import os
import subprocess
import sys
from datetime import date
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
SYSTEM_PROMPT_PATH = REPO_ROOT / "prompts" / "reviewer_system.md"
REPORTS_DIR = REPO_ROOT / "reports"


def load_system_prompt() -> str:
    if not SYSTEM_PROMPT_PATH.exists():
        raise FileNotFoundError(
            f"System prompt não encontrado em {SYSTEM_PROMPT_PATH}"
        )
    return SYSTEM_PROMPT_PATH.read_text(encoding="utf-8")


def collect_diff(project_path: Path, diff_base: str) -> str:
    """
    Tenta capturar o diff entre `diff_base` e o estado atual.
    Se o projeto não for um repositório git, retorna string explicando isso.
    """
    git_dir = project_path / ".git"
    if not git_dir.exists():
        return (
            "[diff indisponível: o projeto-alvo não é um repositório git. "
            "Inspecione os arquivos diretamente.]"
        )
    try:
        result = subprocess.run(
            ["git", "diff", diff_base, "--"],
            cwd=project_path,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        return f"[falha ao rodar git diff: {e}]"

    if result.returncode != 0:
        # Pode ser que `diff_base` não exista. Tenta fallback contra HEAD~1.
        fallback = subprocess.run(
            ["git", "diff", "HEAD~1", "--"],
            cwd=project_path,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if fallback.returncode == 0 and fallback.stdout.strip():
            return fallback.stdout
        return (
            f"[git diff falhou contra `{diff_base}` "
            f"(stderr: {result.stderr.strip()}). "
            "Inspecione os arquivos diretamente.]"
        )
    return result.stdout or "[diff vazio]"


def load_worker_summary(project_path: Path) -> str:
    summary_path = project_path / "worker_summary.md"
    if not summary_path.exists():
        return (
            "[worker_summary.md ausente — o Worker pode não ter terminado. "
            "Trate isso como sinal de risco e proceda inspecionando o código.]"
        )
    return summary_path.read_text(encoding="utf-8")


def build_user_prompt(
    project_path: Path,
    worker_summary: str,
    diff_text: str,
    report_path: Path,
) -> str:
    # Limita o diff em prompt para não estourar contexto.
    # Se for grande, instrui o Reviewer a re-inspecionar via Bash/Read.
    MAX_DIFF_CHARS = 60_000
    if len(diff_text) > MAX_DIFF_CHARS:
        truncated_note = (
            f"\n\n[diff truncado em {MAX_DIFF_CHARS} caracteres "
            f"de um total de {len(diff_text)}; use `git diff` via Bash "
            "para inspecionar o restante]"
        )
        diff_text = diff_text[:MAX_DIFF_CHARS] + truncated_note

    return (
        "Você está revisando uma modernização aplicada por outro agente.\n"
        "Você NÃO tem acesso ao raciocínio interno dele.\n\n"
        f"Projeto-alvo (estado pós-modernização): {project_path}\n"
        f"Caminho do relatório a gerar: {report_path}\n\n"
        "----- worker_summary.md (declaração do Worker — verifique) -----\n"
        f"{worker_summary}\n"
        "----- fim do worker_summary.md -----\n\n"
        "----- diff completo -----\n"
        f"{diff_text}\n"
        "----- fim do diff -----\n\n"
        "Execute as 6 etapas descritas no seu system prompt. Use Bash para\n"
        "rodar a suíte de testes de verdade (não confie no número que o\n"
        "Worker reportou). Use Read/Grep/Glob para inspecionar arquivos.\n"
        "Você NÃO deve editar arquivos do projeto-alvo. Sua única escrita é\n"
        f"o relatório final em {report_path}.\n\n"
        "Quando terminar de gravar o relatório, encerre."
    )


async def run_reviewer(
    project_path: Path,
    diff_base: str,
    model: str | None,
) -> int:
    system_prompt = load_system_prompt()
    worker_summary = load_worker_summary(project_path)
    diff_text = collect_diff(project_path, diff_base)

    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    report_name = f"{project_path.name}_{date.today().isoformat()}.md"
    report_path = REPORTS_DIR / report_name

    options = ClaudeAgentOptions(
        system_prompt=system_prompt,
        cwd=str(project_path),
        # Reviewer pode ler tudo e rodar comandos, mas só pode escrever no
        # arquivo de relatório (forçamos via add_dirs e instrução textual).
        allowed_tools=["Read", "Glob", "Grep", "Bash", "Write"],
        add_dirs=[str(REPORTS_DIR)],
        permission_mode="acceptEdits",
        model=model,
    )

    user_prompt = build_user_prompt(
        project_path=project_path,
        worker_summary=worker_summary,
        diff_text=diff_text,
        report_path=report_path,
    )

    print(f"[reviewer] Revisando: {project_path}")
    print(f"[reviewer] Diff base: {diff_base}")
    print(f"[reviewer] Modelo:    {model or 'default do SDK'}")
    print(f"[reviewer] Relatório: {report_path}")
    print("[reviewer] Streaming da execução abaixo:\n")

    async with ClaudeSDKClient(options=options) as client:
        await client.query(user_prompt)
        async for message in client.receive_response():
            if isinstance(message, AssistantMessage):
                for block in message.content:
                    if isinstance(block, TextBlock):
                        print(block.text, end="", flush=True)
        print()

    if not report_path.exists():
        print(
            f"\n[reviewer] ⚠️  Relatório não foi escrito em {report_path}."
        )
        return 2

    print(f"\n[reviewer] ✅ Revisão concluída: {report_path}")
    return 0


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Reviewer independente (eng-agents)."
    )
    parser.add_argument(
        "project_path",
        type=Path,
        help="Caminho do projeto-alvo já modernizado pelo Worker.",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Modelo a usar (ex.: claude-opus-4-6). Default: do SDK.",
    )
    parser.add_argument(
        "--diff-base",
        default="HEAD~1",
        help=(
            "Referência git para calcular o diff "
            "(ex.: origin/main, main, HEAD~1). Default: HEAD~1."
        ),
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    project_path: Path = args.project_path.expanduser().resolve()

    if not project_path.exists() or not project_path.is_dir():
        sys.stderr.write(f"Erro: projeto inválido: {project_path}\n")
        return 1
    if not os.environ.get("ANTHROPIC_API_KEY"):
        sys.stderr.write(
            "Erro: variável ANTHROPIC_API_KEY não definida.\n"
        )
        return 1

    return asyncio.run(run_reviewer(project_path, args.diff_base, args.model))


if __name__ == "__main__":
    raise SystemExit(main())
