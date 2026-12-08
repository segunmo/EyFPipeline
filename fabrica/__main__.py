"""Entrypoint de la fábrica: `python -m fabrica <etapa> [args]` (ADR 0012).

Cada etapa es un módulo `fabrica/<etapa>.py` con `main(argv) -> int`. Hoy: `publicar_base` (los modelos
de experimentos/, ADR 0019 y 0023), `comparar_2019` (candidatos contra el base en 2019: Bayesian Ridge en T6, las piezas de T7) `entrenar_multiclase` (los modelos de `mc_9s`, ADR 0026) y `optuna_multiclase` (T8: busca la receta de la multiclase). Las que vengan (armado, FE, BO, final) siguen el mismo contrato:
idempotentes, con checkpoints en <datos>/fabrica/<etapa>/ y la salida en el catálogo.
"""
import importlib
import sys


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print("uso: python -m fabrica <etapa> [args]   (etapas: publicar_base, comparar_2019, entrenar_multiclase, optuna_multiclase)")
        return 2
    etapa = importlib.import_module(f"fabrica.{argv[0]}")
    return etapa.main(argv[1:])


if __name__ == "__main__":
    raise SystemExit(main())
