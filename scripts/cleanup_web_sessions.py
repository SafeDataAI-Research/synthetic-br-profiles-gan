"""Utilitário de retenção e limpeza controlada de sessões efêmeras web.

Remove apenas subdiretórios de `artifacts/web_sessions` cuja última modificação
ultrapasse o limite de retenção informado, preservando diretórios recentes.
"""

from __future__ import annotations

import argparse
import shutil
import time
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CleanupSummary:
    scanned: int
    removed: int
    preserved: int
    removed_paths: tuple[str, ...]


def cleanup_expired_sessions(
    sessions_root: Path,
    *,
    max_age_hours: float = 24.0,
    dry_run: bool = False,
    now_timestamp: float | None = None,
) -> CleanupSummary:
    """Remove diretórios de sessão expirados sob `sessions_root`."""
    if max_age_hours <= 0:
        raise ValueError("max_age_hours deve ser maior que zero.")
    root = Path(sessions_root).resolve()
    if not root.exists() or not root.is_dir():
        return CleanupSummary(scanned=0, removed=0, preserved=0, removed_paths=())

    now = time.time() if now_timestamp is None else float(now_timestamp)
    cutoff = now - (float(max_age_hours) * 3600.0)
    scanned = 0
    removed_paths: list[str] = []
    preserved = 0

    for child in sorted(root.iterdir()):
        if not child.is_dir() or child.is_symlink():
            continue
        scanned += 1
        latest_mtime = _latest_tree_mtime(child)
        if latest_mtime < cutoff:
            removed_paths.append(child.name)
            if not dry_run:
                shutil.rmtree(child)
        else:
            preserved += 1

    return CleanupSummary(
        scanned=scanned,
        removed=len(removed_paths),
        preserved=preserved,
        removed_paths=tuple(removed_paths),
    )


def _latest_tree_mtime(directory: Path) -> float:
    latest = directory.stat().st_mtime
    for item in directory.rglob("*"):
        try:
            mtime = item.stat().st_mtime
        except OSError:
            continue
        if mtime > latest:
            latest = mtime
    return latest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Limpa sessões efêmeras expiradas da interface web.")
    parser.add_argument(
        "--root",
        default="artifacts/web_sessions",
        help="Diretório raiz de sessões web (padrão: artifacts/web_sessions).",
    )
    parser.add_argument(
        "--max-age-hours",
        type=float,
        default=24.0,
        help="Retenção máxima em horas antes da remoção (padrão: 24).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Lista quantas sessões seriam removidas sem apagar arquivos.",
    )
    args = parser.parse_args(argv)
    summary = cleanup_expired_sessions(
        Path(args.root),
        max_age_hours=args.max_age_hours,
        dry_run=args.dry_run,
    )
    mode = "DRY-RUN" if args.dry_run else "EXECUTADO"
    print(
        f"[{mode}] sessoes_verificadas={summary.scanned} removidas={summary.removed} preservadas={summary.preserved}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
