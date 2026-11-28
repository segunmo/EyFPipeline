"""El entrypoint de la fábrica despacha a fabrica.<etapa>.main."""
from fabrica.__main__ import main


def test_sin_etapa():
    assert main([]) == 2


def test_despacha(monkeypatch):
    import fabrica.publicar_baseline as etapa
    llamado = []
    monkeypatch.setattr(etapa, "main", lambda argv: llamado.append(argv) or 0)
    assert main(["publicar_baseline", "--version", "v9"]) == 0
    assert llamado == [["--version", "v9"]]
