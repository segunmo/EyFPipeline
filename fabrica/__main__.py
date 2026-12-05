"""Entrypoint de la fábrica: `python -m fabrica <etapa> [args]` (ADR 0012).

Cada etapa es un módulo `fabrica/<etapa>.py` con `main(argv) -> int`. Por ahora hay una sola,
`publicar_base` (los 9 modelos de experimentos/base/, ADR 0019). Las que vengan (armado, FE, BO, final) siguen el mismo contrato:
idempotentes, con checkpoints en <datos>/fabrica/<etapa>/ y la salida en el catálogo.
"""
import importlib
import sys


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("uso: python -m fabrica <etapa> [args]   (etapas: publicar_base)")
        return 2
    etapa = importlib.import_module(f"fabrica.{argv[0]}")
    return etapa.main(argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
