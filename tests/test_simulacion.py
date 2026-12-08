"""La simulación de la arquitectura (docs/simulacion/pipeline.html) no se queda vieja.

La simulación dibuja todo a partir de dos bloques JSON que tiene adentro ("arquitectura" y
"tiempos"). Estos tests los comparan con la fuente de verdad:
- Terraform (infra/terraform/{bootstrap,main}): cada recurso aparece en la simulación y la
  simulación no nombra recursos que no existen.
- pipeline/produccion.py: los pasos del job son los mismos y en el mismo orden.
- docs/adr/README.md: el mismo índice, con el mismo estado.
- pipeline/produccion.yaml: las mismas estrategias, con sus modelos, y la misma campeona.

Si uno falla después de cambiar la arquitectura, se actualiza el JSON de la simulación
(ver el comentario MANTENIMIENTO al principio del HTML), no el test.
"""
import json
import re
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[1]
HTML = RAIZ / "docs" / "simulacion" / "pipeline.html"
TF = [RAIZ / "infra" / "terraform" / "main", RAIZ / "infra" / "terraform" / "bootstrap"]


def _bloque(nombre: str) -> dict:
    texto = HTML.read_text(encoding="utf-8")
    m = re.search(rf'<script id="{nombre}" type="application/json">(.*?)</script>', texto, re.S)
    assert m, f"falta el bloque JSON {nombre!r} en {HTML.name}"
    return json.loads(m.group(1))


@pytest.fixture(scope="module")
def arq() -> dict:
    return _bloque("arquitectura")


@pytest.fixture(scope="module")
def tiempos() -> dict:
    return _bloque("tiempos")


def _recursos_terraform() -> set[str]:
    """Las direcciones `tipo.nombre` de todos los `resource` (los `data` no cuentan)."""
    direcciones = set()
    for carpeta in TF:
        for tf in carpeta.glob("*.tf"):
            direcciones |= {f"{t}.{n}" for t, n in re.findall(r'^resource "(\w+)" "(\w+)"', tf.read_text(), re.M)}
    return direcciones


def _recursos_simulacion(arq: dict) -> set[str]:
    """Lo que la simulación dice que existe, sin el índice: b["entrada"] → b."""
    nombres = [r for n in arq["nodos"] for r in n["terraform"]]
    nombres += [p["tf"] for n in arq["nodos"] for p in n["permisos"]]
    return {re.sub(r"\[.*\]$", "", r) for r in nombres}


def test_cada_recurso_de_terraform_esta_en_la_simulacion(arq):
    faltan = _recursos_terraform() - _recursos_simulacion(arq)
    assert not faltan, f"recursos de Terraform que la simulación no muestra: {sorted(faltan)}"


def test_la_simulacion_no_inventa_recursos(arq):
    sobran = _recursos_simulacion(arq) - _recursos_terraform()
    assert not sobran, f"la simulación nombra recursos que no están en Terraform: {sorted(sobran)}"


def test_los_nombres_reales_estan_en_la_infra(arq):
    """Los nombres que se muestran (meses-nuevos, sa-produccion…) salen de la infra, no de la memoria."""
    infra = "".join(p.read_text() for c in TF for p in c.rglob("*") if p.suffix in (".tf", ".yaml"))
    for n in arq["nodos"]:
        if "nombre" in n:
            assert f'"{n["nombre"]}"' in infra or f"{n['nombre']} =" in infra, f"{n['id']}: {n['nombre']!r} no aparece en la infra"


def test_los_archivos_citados_existen(arq):
    for n in arq["nodos"]:
        for archivo in n["archivos"]:
            assert (RAIZ / archivo).exists(), f"{n['id']}: no existe {archivo}"
    for p in arq["pasos"]:
        assert (RAIZ / p["archivo"]).exists(), f"paso {p['id']}: no existe {p['archivo']}"


def test_los_pasos_del_job_son_los_de_produccion(arq, tiempos):
    from pipeline.produccion import PASOS
    # reclamar y cerrar los hace procesar_mes() antes y después del bucle de PASOS.
    esperado = ["reclamar"] + [nombre for nombre, _ in PASOS] + ["cerrar"]
    assert [p["id"] for p in arq["pasos"]] == esperado
    assert list(tiempos["pasos_s"]) == esperado


def test_las_aristas_unen_nodos_que_existen(arq):
    ids = {n["id"] for n in arq["nodos"]}
    for a in arq["aristas"]:
        assert a["de"] in ids and a["a"] in ids, f"arista {a['id']}: {a['de']} → {a['a']}"
    for p in arq["pasos"]:
        for t in p["toca"]:
            assert t["nodo"] in ids, f"paso {p['id']} toca {t['nodo']}, que no es un nodo"


def test_el_indice_de_adr_coincide(arq):
    indice = (RAIZ / "docs" / "adr" / "README.md").read_text(encoding="utf-8")
    filas = dict(re.findall(r"^\| \[(\d{4})\]\([^)]*\) \| .*? \| (.+?) \|$", indice, re.M))
    assert filas, "no se pudo leer la tabla de docs/adr/README.md"
    assert set(arq["adrs"]) == set(filas), "la simulación y el índice de ADR tienen ADR distintos"
    for num, adr in arq["adrs"].items():
        assert adr["estado"] == filas[num].strip(), f"ADR {num}: estado {adr['estado']!r} y en el índice {filas[num]!r}"
        assert (RAIZ / "docs" / "adr" / adr["archivo"]).exists(), f"ADR {num}: no existe {adr['archivo']}"
    citados = {a for n in arq["nodos"] for a in n["adr"]} | {a for p in arq["pasos"] for a in p["adr"]}
    assert citados <= set(arq["adrs"]), f"ADR citados que no están en el índice: {citados - set(arq['adrs'])}"


def test_el_job_y_el_timeout_coinciden_con_terraform(arq, tiempos):
    job = (RAIZ / "infra" / "terraform" / "main" / "job.tf").read_text()
    variables = (RAIZ / "infra" / "terraform" / "main" / "variables.tf").read_text()
    timeout = int(re.search(r'timeout\s*=\s*"(\d+)s"', job).group(1))
    assert tiempos["limites_s"]["timeout_job"] == timeout
    sub = next(n for n in arq["nodos"] if n["id"] == "job")["sub"]
    cpu = re.search(r'variable "job_cpu".*?default\s*=\s*"(\d+)"', variables, re.S).group(1)
    memoria = re.search(r'variable "job_memoria".*?default\s*=\s*"(\d+)Gi"', variables, re.S).group(1)
    assert f"{cpu} vCPU" in sub and f"{memoria} GiB" in sub and f"timeout {timeout} s" in sub


def test_los_limites_de_tiempo_son_los_de_produccion(tiempos):
    """Los umbrales que dibuja la simulación son los de produccion.yaml (ADR 0018)."""
    from pipeline.config_produccion import leer_config
    t = leer_config().tiempo
    lim = tiempos["limites_s"]
    assert (lim["limite"], lim["margen"], lim["objetivo_uso"]) == (t.limite_s, t.margen_s, t.objetivo_uso_s)


def test_sin_datos_privados():
    """Repo público: ni IDs de proyecto, ni cuentas de facturación, ni nombres reales de buckets."""
    texto = HTML.read_text(encoding="utf-8")
    assert not re.search(r"\b[0-9A-F]{6}-[0-9A-F]{6}-[0-9A-F]{6}\b", texto), "parece una cuenta de facturación"
    tfvars = RAIZ / "infra" / "terraform" / "main" / "terraform.tfvars"
    if tfvars.exists():  # solo en la máquina de quien levantó la nube (está fuera de git)
        for clave, valor in re.findall(r'^(\w+)\s*=\s*"([^"]+)"', tfvars.read_text(), re.M):
            if clave in ("proyecto", "prefijo", "cuenta_facturacion"):
                assert valor not in texto, f"la simulación contiene el valor real de {clave}"


def _corte_en_texto(corte: dict) -> str:
    """Cómo escribe la simulación cada corte: top_n 4500 → "top 4.500"; proporcion 0.035 → "3,5 % de los clientes"."""
    if corte["tipo"] == "top_n":
        return f"top {corte['n']:,}".replace(",", ".")
    return f"{corte['fraccion'] * 100:g} % de los clientes".replace(".", ",")


def test_las_estrategias_son_las_de_produccion(arq):
    """El desglose de `puntuar` dibuja las estrategias de produccion.yaml, con sus modelos y su corte."""
    from pipeline.config_produccion import leer_config
    c, e = leer_config(), arq["estrategias"]
    assert e["campeona"] == c.campeona
    assert [x["id"] for x in e["lista"]] == list(c.estrategias)
    for x in e["lista"]:
        assert x["modelos"] == c.estrategias[x["id"]].modelos
        assert x["corte"] == _corte_en_texto(c.estrategias[x["id"]].corte)
    assert {m for x in e["lista"] for m in x["modelos"]} == set(e["modelos"])
    assert {v["fe"] for v in e["modelos"].values()} == set(e["fes"])


def test_los_meses_medidos_son_coherentes(tiempos):
    for m in tiempos["meses_medidos"]:
        assert abs(m["espera"] + m["job"] - m["total"]) <= 1, m
    esperas = [m["espera"] for m in tiempos["meses_medidos"]]
    assert tiempos["espera_medida_s"]["min"] == min(esperas) and tiempos["espera_medida_s"]["max"] == max(esperas)
