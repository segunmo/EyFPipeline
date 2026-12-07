"""Entrypoint de la fábrica: `python -m fabrica <etapa> [args]` (ADR 0012).

Cada etapa es un módulo `fabrica/<etapa>.py` con `main(argv) -> int`. Hoy: `publicar_base` (los modelos
de experimentos/, ADR 0019 y 0022) y `comparar_2019` (base contra Bayesian Ridge en 2019, T6). Las que vengan (armado, FE, BO, final) siguen el mismo contrato:
idempotentes, con checkpoints en <datos>/fabrica/<etapa>/ y la salida en el catálogo.
"""
import importlib
import sys


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("uso: python -m fabrica <etapa> [args]   (etapas: publicar_base, comparar_2019)")
        return 2
    etapa = importlib.import_module(f"fabrica.{argv[0]}")
    return etapa.main(argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
