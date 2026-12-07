"""Fixtures compartidas: un "mundo" sintético chico con el mismo esquema que el crudo real.

Por qué sintético: los tests tienen que correr en segundos y sin data/. Usamos las 154
columnas reales (de esquema_entrada.csv) para que el FE y la siembra vean lo mismo que en
producción, pero con pocos clientes y valores al azar con semilla fija.
"""
import gzip
import io

import numpy as np
import pandas as pd
import pytest

from comun import config
from comun.almacen import Almacen, Almacenes
from comun.meses import sumar_meses


def columnas_crudo() -> list[str]:
    """Las columnas del crudo, en orden: el esquema del equipo sin la clase."""
    esquema = pd.read_csv(config.ESQUEMA_ENTRADA)
    return [c for c in esquema["variable"] if c != config.CLASE]


def crudo_df(desde=201911, hasta=202008, clientes=60) -> pd.DataFrame:
    """Un crudo chico: cada cliente está en cada mes salvo bajas al azar (semilla fija).

    Los valores son enteros chicos: alcanza para que haya ceros, nulos y lags distintos.
    """
    rng = np.random.default_rng(config.SEMILLA)
    meses, m = [], desde
    while m <= hasta:
        meses.append(m)
        m = sumar_meses(m, 1)
    filas = []
    for cliente in range(1, clientes + 1):
        # cada cliente se va en un mes al azar (o nunca): así hay BAJA_1 y BAJA_2
        ultimo = rng.integers(0, len(meses) + 3)
        for i, mes in enumerate(meses):
            if i <= ultimo:
                filas.append((1000 + cliente, mes))
    df = pd.DataFrame(filas, columns=[config.ID, config.MES])
    otras = [c for c in columnas_crudo() if c not in (config.ID, config.MES)]
    valores = {c: rng.integers(0, 5, size=len(df)).astype(float) for c in otras}
    df = pd.concat([df, pd.DataFrame(valores, index=df.index)], axis=1)
    # un poco de nulos para que el CSV los tenga
    df.loc[df.sample(frac=0.05, random_state=config.SEMILLA).index, "mcomisiones"] = np.nan
    return df[columnas_crudo()]


@pytest.fixture
def crudo_sintetico(tmp_path):
    ruta = tmp_path / "crudo.csv.gz"
    # newline="": en Windows, el modo texto convierte el \r\n de pandas en \r\r\n y DuckDB no lo lee
    with gzip.open(ruta, "wt", newline="") as f:
        crudo_df().to_csv(f, index=False)
    return ruta


@pytest.fixture
def almacenes_tmp(tmp_path):
    raiz = tmp_path / "almacenes"
    return Almacenes(*(Almacen(str(raiz / n)) for n in ("entrada", "datos", "modelos", "salidas")))


def entrenar_modelo_chico(X: pd.DataFrame, y, semilla: int, destino) -> "Path":
    """Un LightGBM mínimo y determinista, guardado como `modelo_test_seed_<s>.txt`.

    Los nombres siguen el patrón `*seed_<s>.txt` que promedio_lgbm usa para elegir semillas.
    """
    import lightgbm as lgb
    params = dict(objective="binary", num_leaves=4, min_data_in_leaf=5, learning_rate=0.3,
                  seed=semilla, deterministic=True, force_row_wise=True, verbose=-1, num_threads=1)
    modelo = lgb.train(params, lgb.Dataset(X, label=y), num_boost_round=10)
    ruta = destino / f"modelo_test_seed_{semilla}.txt"
    modelo.save_model(str(ruta))
    return ruta


# --- El "mundo" de punta a punta ---------------------------------------------

class Mundo:
    """2019 sembrado (sintético) + un LightGBM chico publicado + input/ de 202001–202003.

    El modelo se entrena sobre las features reales del FE (mismas columnas que el baseline,
    DESVÍO D5 incluido), con una etiqueta al azar: no importa que prediga bien, importa que
    la tubería sea la de producción.
    """
    MESES_INPUT = (202001, 202002, 202003)

    def __init__(self, raiz, con_br: bool = False):
        import duckdb

        from comun.catalogo import Manifiesto, publicar_modelo
        from comun.features import FE_VERSION, calcular_features
        from comun.huellas import huella_archivo
        from pipeline.config_produccion import ConfigProduccion, Estrategia, Tiempo
        from pipeline.sembrar import sembrar_historia

        self.raiz = raiz
        self.tmp = raiz / "trabajo"
        self.al = Almacenes(*(Almacen(str(raiz / n)) for n in ("entrada", "datos", "modelos", "salidas")))
        self.crudo = crudo_df(desde=201901)  # los hist_* del FE necesitan la historia desde 201901
        ruta_crudo = raiz / "crudo.csv.gz"
        with gzip.open(ruta_crudo, "wt", newline="") as f:  # newline="": ver crudo_sintetico
            self.crudo.to_csv(f, index=False)
        sembrar_historia(ruta_crudo, self.al)

        con = duckdb.connect()
        rutas = [self.al.datos.bajar(f"historia/reparado/foto_mes={m}/data.parquet", raiz / f"h{m}.parquet")
                 for m in range(201901, 201913)]
        lista = ", ".join(f"'{r.as_posix()}'" for r in rutas)
        con.execute(f"CREATE VIEW historia AS SELECT * FROM read_parquet([{lista}], union_by_name=true)")
        X = calcular_features(con, "historia", [201912])
        con.close()
        y = np.random.default_rng(config.SEMILLA).integers(0, 2, size=len(X))
        semillas = config.SEMILLAS_BASE[:2]
        (raiz / "modelo").mkdir()
        archivos = {r.name: r for r in (entrenar_modelo_chico(X, y, s, raiz / "modelo") for s in semillas)}
        publicar_modelo(self.al.modelos, Manifiesto(
            modelo_id="base_lgbm", version="v1", fe_version=FE_VERSION, meses_ajuste=[201912],
            semillas=semillas, features=list(X.columns),
            archivos={n: huella_archivo(r) for n, r in archivos.items()}, params={},
            commit="test", creado="test"), archivos)

        corte = {"tipo": "top_n", "n": 20}
        self.cfg = ConfigProduccion(campeona="base_9s", estrategias={
            "base_9s": Estrategia("base_9s", "promedio_lgbm", ["base_lgbm@v1"], corte, {}),
            "base_1s": Estrategia("base_1s", "promedio_lgbm", ["base_lgbm@v1"], corte,
                                      {"semillas": [semillas[0]]}),
            # Mismo modelo que base_9s, otro corte (ADR 0025): ~10 % de los clientes del mes.
            "base_9s_prop": Estrategia("base_9s_prop", "promedio_lgbm", ["base_lgbm@v1"],
                                       {"tipo": "proporcion", "fraccion": 0.1}, {})},
            tiempo=Tiempo(limite_s=900, margen_s=720, objetivo_uso_s=600))
        if con_br:
            self._publicar_br(rutas, y, semillas)
            self.cfg.estrategias["br_9s"] = Estrategia("br_9s", "promedio_lgbm", ["br_lgbm@v1"], corte, {})
        for m in self.MESES_INPUT:
            self.escribir_csv(m, self.entrada(m))

    def _publicar_br(self, rutas, y, semillas):
        """Un LightGBM chico sobre las features Bayesian Ridge (ADR 0023), publicado como
        br_lgbm@v1 con el imputador REAL de experimentos/bayesian_ridge/ (está en git)."""
        import duckdb

        from comun.catalogo import Manifiesto, publicar_modelo
        from comun.features_br import (ARCHIVO_IMPUTADOR, FE_VERSION, calcular_features_br,
                                       cargar_imputador, imputar_mes)
        from comun.huellas import huella_archivo
        imputador = config.BR_EQUIPO / ARCHIVO_IMPUTADOR
        art = cargar_imputador(imputador)
        con = duckdb.connect()
        lista = ", ".join(f"'{r.as_posix()}'" for r in rutas)
        con.execute(f"CREATE VIEW historia AS SELECT * FROM read_parquet([{lista}], union_by_name=true)")
        imputado = pd.concat([imputar_mes(con, "historia", m, art) for m in range(201901, 201913)])
        con.register("imputado_df", imputado)
        con.execute("CREATE TABLE imputado AS SELECT * FROM imputado_df")
        X = calcular_features_br(con, "imputado", [201912])
        con.close()
        (self.raiz / "modelo_br").mkdir()
        archivos = {r.name: r for r in (entrenar_modelo_chico(X, y, s, self.raiz / "modelo_br") for s in semillas)}
        archivos[ARCHIVO_IMPUTADOR] = imputador
        publicar_modelo(self.al.modelos, Manifiesto(
            modelo_id="br_lgbm", version="v1", fe_version=FE_VERSION, meses_ajuste=[201912],
            semillas=semillas, features=list(X.columns),
            archivos={n: huella_archivo(r) for n, r in archivos.items()}, params={},
            commit="test", creado="test"), archivos)

    def entrada(self, mes) -> pd.DataFrame:
        return self.crudo[self.crudo[config.MES] == mes].reset_index(drop=True)

    def escribir_csv(self, mes, df):
        self.al.entrada.escribir_bytes(f"input/{mes}.csv", df.to_csv(index=False).encode())

    def filas_entrada(self, mes) -> int:
        return len(pd.read_csv(io.BytesIO(self.al.entrada.leer_bytes(f"input/{mes}.csv"))))

    def ruta_salida(self, mes):
        return self.raiz / "salidas" / "output" / f"churn_{mes}.csv"

    def ruta_reporte(self, nombre):
        return self.raiz / "salidas" / "reporte" / nombre

    def meses_en(self, prefijo) -> list[int]:
        return sorted({int(r.split("foto_mes=")[1][:6]) for r in self.al.datos.listar(prefijo)})

    def huellas(self) -> dict[str, str]:
        """sha256 de todo lo que una corrida repetida NO debería tocar."""
        from comun.huellas import huella_archivo
        resultado = {}
        for nombre, prefijos in (("salidas", ["output/"]), ("datos", ["scores/", "historia/"])):
            almacen = getattr(self.al, nombre)
            for p in prefijos:
                for rel in almacen.listar(p):
                    resultado[f"{nombre}/{rel}"] = huella_archivo(self.raiz / nombre / rel)
        return resultado

    def romper_un_byte_del_modelo(self):
        rel = next(r for r in self.al.modelos.listar("catalogo/") if r.endswith(".txt"))
        datos = bytearray(self.al.modelos.leer_bytes(rel))
        datos[-2] ^= 1
        self.al.modelos.escribir_bytes(rel, bytes(datos))

    def romper_csv(self, mes, quitar, cero, agregar):
        df = self.entrada(mes).drop(columns=[quitar]).assign(**{cero: 0, agregar: 1})
        self.escribir_csv(mes, df)


@pytest.fixture
def mundo(tmp_path):
    return Mundo(tmp_path)


@pytest.fixture
def mundo_br(tmp_path):
    """El mundo con una tercera estrategia, br_9s, de FE Bayesian Ridge (ADR 0023)."""
    return Mundo(tmp_path, con_br=True)
