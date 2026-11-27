# Pipeline productivo, parte 1: el pipeline local de punta a punta — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** `python -m pipeline.produccion <yyyymm>` procesa un mes de punta a punta (ledger → validar → reparar → historia → clase → features → drift → 2 estrategias → salida → métricas maduras → reporte) contra carpetas locales, con la siembra de 2019 desde el crudo y los 6 LightGBM del baseline publicados en un catálogo con manifiesto.

**Architecture:** Un script con pasos explícitos (ADR 0007) sobre un módulo de almacenamiento que abstrae "carpeta local" y `gs://` (ADR 0002, 0006). DuckDB siempre lee archivos **locales**: el job baja a disco lo que necesita (ver "Decisión de este plan"). Todo lo que la parte 2 (nube) necesita ya existe acá: la parte 2 solo empaqueta, despliega y conecta eventos.

**Tech Stack:** Python 3.14.2, DuckDB 1.5.5, pandas 3.0.5, LightGBM 4.7.0, pytest; se suman `pyyaml` y `google-cloud-storage` (fijar la versión exacta que resuelva pip en Python 3.14 y anotarla en `requirements.txt`).

**Spec:** `docs/superpowers/specs/2026-11-26-pipeline-arquitectura-design.md` y `docs/adr/0000–0015`. Leer los dos antes de empezar. La parte 2 (nube) es `docs/superpowers/plans/2026-11-26-pipeline-2-nube.md`.

## Decisión de este plan (aprobar con el plan)

- **DuckDB lee local, no `gs://`.** El spec §5.2 dice que DuckDB lee `gs://` con `httpfs`, pero para GCS eso necesita claves HMAC (un secreto más). En vez de eso, `Almacen.bajar()` copia a un directorio temporal lo que el mes necesita: 3 meses de historia de unos 30 MB cada uno y los modelos, de unos 330 MB. Son segundos y no hay credenciales extra. Si se aprueba, va como ADR 0016.
- `puntuar` recibe además los parámetros de la estrategia: `puntuar(features, artefactos, params)`. El spec tiene `puntuar(features, artefactos)`.

## Global Constraints

- Idioma: español rioplatense en código, comentarios y docs; términos técnicos en inglés. Comentarios con el porqué (hay examen sin LLMs).
- Orden de filas fijo: toda lectura tabular termina en `ORDER BY foto_mes, numero_de_cliente`.
- Semillas solo desde `comun/config.py` (`SEMILLAS_FINALES = [1977, 1978, 2000, 2001, 2003, 2007]`); ningún otro archivo escribe un número de semilla.
- Meses: la historia sembrada es 201901–201912; los CSV simulados son 202001–202006; producción acepta meses ≥ 202001. Nada posterior a 202006 sale del crudo. El código lo hace cumplir (Task 2).
- Nada de rutas absolutas ni datos en git: todo bajo `work/` (en `.gitignore`) o en variables de entorno.
- La ganancia usa `comun/ganancia.py` (acierto 1.072.500, costo 27.500, solo paga `BAJA_2`); el AUC usa positivo = `BAJA_1 ∪ BAJA_2` (`config.POSITIVOS_MODELO`).
- `FE_VERSION = "equipo-v1"`: el FE del equipo tal cual (ADR 0009), incluido el cambio de signo de `mactivos_margen` en todos los meses; las reglas por mes solo en sus meses de 2019.
- Salida: `output/churn_<yyyymm>.csv`, separador `,`, con encabezado, columnas `numero_de_cliente,probabilidad,enviar` (+ opcionales `estrategia,ranking`).
- Objetivo de tiempo: < 300 s por mes de punta a punta (ADR 0005).
- Correr los tests: `.venv/bin/python -m pytest -q`. Los tests marcados `@pytest.mark.datos` necesitan `data/` y se saltean si falta.

## Review Focus

1. **El mes llega con clientes nuevos sin historia:** los lags quedan en nulo y el cliente se puntúa igual; no se pierde ninguna fila entre la entrada y `churn_<m>.csv` (test en Task 12: el conteo de filas de salida es igual al de entrada).
2. **El mismo archivo se sube dos veces o se relanza el job:** la segunda corrida no cambia ningún byte de `output/`, `scores/` ni `historia/` (test en Task 12, con huellas).
3. **Un paso falla a la mitad (por ejemplo, un modelo con huella incorrecta):** no queda un `churn_<m>.csv` a medio escribir y el ledger dice `fallido` con el error (test en Task 12).
4. **Scores empatados en el corte top-N:** el desempate es estable por el orden fijo (foto_mes, numero_de_cliente) y `enviar.sum()` es exactamente N (test en Task 8).
5. **Un archivo con una columna toda en cero, una columna de menos y una de más:** la corrida termina `ok`, el reporte lista las tres anomalías y la columna faltante llega al modelo como nulo (test en Task 6, y de punta a punta en Task 12).

---

## Mapa de archivos

```
comun/almacen.py          Almacen (local | gs), Almacenes desde variables de entorno
comun/meses.py            (+) sumar_meses, verificar_mes_historia/simulacion/produccion
comun/clase.py            clase_ternaria(claves, ultimo_mes): la reconstrucción BAJA_1/BAJA_2/CONTINUA
comun/features.py         el FE del equipo portado: leer_csv, corregir, calcular_features; FE_VERSION
comun/catalogo.py         Manifiesto, publicar_modelo, cargar_modelo (con los chequeos del ADR 0010)
pipeline/__init__.py
pipeline/sembrar.py       siembra 2019 + genera input/202001..06 simulados
pipeline/ledger.py        reclamar / marcar / liberar / meses_ok
pipeline/validar.py       leer_entrada, validar_entrada, EntradaInvalida
pipeline/reparar.py       detectar, REGLAS, reparar
pipeline/estrategias/__init__.py      cortar (top_n), cargar_estrategia
pipeline/estrategias/promedio_lgbm.py puntuar
pipeline/produccion.yaml  estrategias activas y campeona
pipeline/config_produccion.py         leer_config, ConfigProduccion
pipeline/drift.py         psi, tabla_drift
pipeline/madurar.py       metricas_maduras
pipeline/reporte.py       generar_reporte
pipeline/produccion.py    procesar_mes + main (el orquestador)
pipeline/operar.py        CLI: simular, reset, reprocesar, estado
fabrica/__init__.py
fabrica/publicar_baseline.py          sube los 6 LightGBM al catálogo con manifiesto
tests/conftest.py         mundo sintético chico (historia, CSV de entrada, modelo LightGBM chico)
tests/test_*.py           uno por módulo
Makefile                  atajos locales (la parte 2 suma los de nube)
README.md                 (+) sección "Pipeline productivo: correrlo local"
```

---

### Task 1: Almacenamiento local / GCS

**Files:**
- Create: `comun/almacen.py`
- Modify: `requirements.txt` (sumar `pyyaml==<exacta>` y `google-cloud-storage==<exacta>`), `pytest.ini` o `pyproject` si no existe un registro de markers: registrar el marker `datos`
- Test: `tests/test_almacen.py`

**Interfaces:**
- Produces:
  - `class Almacen(raiz: str)`: `raiz` es una ruta local o `gs://bucket[/prefijo]`. Métodos: `existe(rel) -> bool`, `leer_bytes(rel) -> bytes`, `escribir_bytes(rel, datos: bytes) -> None` (atómico: local escribe a un temporal y hace `os.replace`), `escribir_si_no_existe(rel, datos: bytes) -> bool` (local: `open(..., "xb")`; gs: `if_generation_match=0`; devuelve False si ya existía), `listar(prefijo: str) -> list[str]` (rutas relativas, ordenadas), `borrar(rel) -> None` (no falla si no existe), `borrar_prefijo(prefijo) -> int`, `bajar(rel, destino: Path) -> Path`, `subir(origen: Path, rel) -> None`, `creado(rel) -> datetime` (UTC; local: mtime; gs: `blob.time_created`).
  - `@dataclass Almacenes(entrada, datos, modelos, salidas: Almacen)` y `almacenes_desde_entorno() -> Almacenes`. Lee `EYF_ENTRADA`, `EYF_DATOS`, `EYF_MODELOS` y `EYF_SALIDAS`; si faltan, usa `config.WORK / "local" / {"entrada","datos","modelos","salidas"}`.

- [ ] **Step 1: Write the failing tests** (backend local, en `tmp_path`)

```python
def test_escribir_si_no_existe_es_una_sola_vez(tmp_path):
    a = Almacen(str(tmp_path))
    assert a.escribir_si_no_existe("ledger/202001.json", b"1") is True
    assert a.escribir_si_no_existe("ledger/202001.json", b"2") is False
    assert a.leer_bytes("ledger/202001.json") == b"1"

def test_listar_y_borrar_prefijo(tmp_path):
    a = Almacen(str(tmp_path))
    for r in ["h/foto_mes=202001/data.parquet", "h/foto_mes=201912/data.parquet", "x/y"]:
        a.escribir_bytes(r, b"z")
    assert a.listar("h/") == ["h/foto_mes=201912/data.parquet", "h/foto_mes=202001/data.parquet"]
    assert a.borrar_prefijo("h/") == 2 and a.listar("h/") == []

def test_almacenes_desde_entorno_usa_work_local(monkeypatch):
    for v in ["EYF_ENTRADA", "EYF_DATOS", "EYF_MODELOS", "EYF_SALIDAS"]:
        monkeypatch.delenv(v, raising=False)
    al = almacenes_desde_entorno()
    assert al.datos.raiz.endswith("work/local/datos")
```

- [ ] **Step 2:** Run `.venv/bin/python -m pytest tests/test_almacen.py -q` → FAIL (`ModuleNotFoundError: comun.almacen`).
- [ ] **Step 3: Implement `comun/almacen.py`.** El backend se elige por el prefijo `gs://`. El backend gs usa `google.cloud.storage.Client()` con las credenciales por defecto (ADC), nunca un JSON. Instalar las dependencias nuevas en `.venv` y fijar sus versiones exactas.
- [ ] **Step 4:** Run los tests → PASS, y `.venv/bin/python -m pytest -q` (todo el repo) → PASS.
- [ ] **Step 5: Commit** `git add comun/almacen.py tests/test_almacen.py requirements.txt pytest.ini && git commit -m "Almacen: carpeta local o bucket de GCS con la misma interfaz"`

---

### Task 2: Meses del pipeline

**Files:**
- Modify: `comun/meses.py`
- Test: `tests/test_meses_pipeline.py`

**Interfaces:**
- Produces: `sumar_meses(mes: int, n: int) -> int` (n puede ser negativo, cruza años); `verificar_mes_historia(mes) -> int` (solo 201901–201912: lo que la siembra puede escribir en la historia); `verificar_mes_simulacion(mes) -> int` (solo 202001–202006: lo que se puede generar desde el crudo para `input/`); `verificar_mes_produccion(mes) -> int` (yyyymm válido y ≥ 202001). Todas levantan `ValueError` con un mensaje que nombra la regla. `verificar_meses` (el del colaborativo) no cambia.

- [ ] **Step 1: Write the failing tests**

```python
def test_sumar_meses():
    assert sumar_meses(201912, 1) == 202001
    assert sumar_meses(202001, -2) == 201911
@pytest.mark.parametrize("f,ok,mal", [
    (verificar_mes_historia, 201912, 202001),
    (verificar_mes_simulacion, 202006, 202007),
    (verificar_mes_simulacion, 202001, 201912),
    (verificar_mes_produccion, 202009, 201912),
    (verificar_mes_produccion, 202007, 202013),
])
def test_guardas(f, ok, mal):
    assert f(ok) == ok
    with pytest.raises(ValueError):
        f(mal)
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `"Guardas de meses del pipeline: historia, simulación y producción"`

---

### Task 3: Reconstrucción de la clase

**Files:**
- Create: `comun/clase.py`
- Test: `tests/test_clase.py`

**Interfaces:**
- Consumes: `sumar_meses` (Task 2).
- Produces: `clase_ternaria(claves: pd.DataFrame, ultimo_mes: int) -> pd.DataFrame`. Recibe las columnas `numero_de_cliente` y `foto_mes` de todos los meses conocidos y devuelve `numero_de_cliente, foto_mes, clase_ternaria`, ordenado. Regla por cliente y mes t:
  - `BAJA_1` si no está en t+1;
  - `BAJA_2` si está en t+1 y no en t+2;
  - `CONTINUA` si está en los dos.
  - Lo que todavía no se puede saber queda en nulo. Si t+1 > `ultimo_mes`, todo es nulo. Si t+2 > `ultimo_mes`, solo puede ser `BAJA_1`, y lo demás es nulo. Es la misma regla de 201911 y 201912 del FE del equipo, y vale sola para cualquier mes.
  - Se calcula con DuckDB (`LEAD` sobre una grilla cliente × mes, igual que `../EyF/competencia/preparar_datos.py`) o con pandas; tiene que ser determinista.

- [ ] **Step 1: Write the failing tests**

```python
def test_clase_basica():
    # cliente 1: 3 meses seguidos; 2: se va después de 201910; 3: se va después de 201911
    claves = pd.DataFrame({"numero_de_cliente": [1,1,1, 2, 3,3],
                           "foto_mes": [201910,201911,201912, 201910, 201910,201911]})
    c = clase_ternaria(claves, ultimo_mes=201912).set_index(["numero_de_cliente","foto_mes"])["clase_ternaria"]
    assert c[(1,201910)] == "CONTINUA"
    assert c[(2,201910)] == "BAJA_1"
    assert c[(3,201910)] == "BAJA_2"
    assert c[(3,201911)] == "BAJA_1"     # t+1 conocido, no está
    assert pd.isna(c[(1,201911)])        # t+2 desconocido y está en t+1
    assert pd.isna(c[(1,201912)])        # t+1 desconocido

@pytest.mark.datos
def test_conteos_2019_contra_la_catedra():
    # reconstruir 2019 desde el crudo y comparar con target_y_filas_por_mes.csv (etapa == "entrada")
    ...
```

Para el test con `datos`: hay que leer solo las claves de 201901–201912 del `.gz` con DuckDB. Con `ultimo_mes=201912`, los conteos por (foto_mes, clase) tienen que coincidir **exactos** con las filas `etapa == "entrada"` de `referencia/fe_duckdb/reportes_corrida/target_y_filas_por_mes.csv`, para 201901–201910. 201911 y 201912 se comparan después de aplicar la anulación del FE: en 201911 solo queda BAJA_1 y en 201912 no hay clase.

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run `pytest tests/test_clase.py -q` → PASS (incluido el de `datos` si hay datos).
- [ ] **Step 5: Commit** `"Reconstrucción de clase_ternaria por presencia en t+1 y t+2"`

---

### Task 4: Features del equipo, portadas y con paridad

**Files:**
- Create: `comun/features.py`
- Test: `tests/test_features.py`

**Interfaces:**
- Produces:
  - `FE_VERSION = "equipo-v1"`.
  - `opciones_csv() -> str`: el fragmento de `read_csv` del FE del equipo (`header=true`, `delim=','`, `sample_size=-1`, `auto_type_candidates=['BIGINT','DOUBLE','VARCHAR']`, `types={'numero_de_cliente':'BIGINT','foto_mes':'INTEGER'}`, `nullstr=['','NA','NaN','nan','NULL','null']`), para que la siembra y la entrada lean igual.
  - `calcular_features(con: duckdb.DuckDBPyConnection, tabla: str, meses: list[int]) -> pd.DataFrame`. `tabla` es una tabla o vista de DuckDB con la historia reparada (claves + 152 predictores, sin clase), que tiene que traer los meses m−1 y m−2 de cada mes pedido. Devuelve las filas de `meses`, ordenadas. Las columnas van en el orden del FE del equipo: las originales y después, por cada predictor numérico, `_lag_1`, `_delta_1`, `_lag_2`, `_delta_2`. **Verificar el orden exacto contra el parquet** y ajustarlo para que coincida: el orden lo define `create_features` del FE, que itera `for n in (1,2)` y emite lag y delta.
  - Constantes portadas tal cual de `referencia/fe_duckdb/feature_engineering_duckdb.py`: `ZERO_MONTHS`, `CLOSING_COLUMNS` y las expresiones de corrección (`correction_condition`, `corrected_expression`). El lag es por mes calendario exacto; el delta es `CAST(actual AS DOUBLE) - CAST(lag AS DOUBLE)`. No se excluye 2020 (`retained` no se porta: producción necesita 2020). Cada constante lleva un comentario que la referencia al FE original.

- [ ] **Step 1: Write the failing tests**

```python
def test_lags_por_mes_calendario_y_correcciones():
    # 3 meses, 2 clientes, columnas: claves + mrentabilidad + mactivos_margen + chomebanking_transacciones
    #   + las demás de CORRECTION_COLUMNS en 1.0
    # cliente 2 falta en el mes del medio → su lag_1 del último mes es NULL y su lag_2 no
    # mrentabilidad = 0 en 201905 → NULL (regla de ZERO_MONTHS); en 202005 = 0 se conserva
    # mactivos_margen cambia de signo en todos los meses, incluido 2020
    ...

@pytest.mark.datos
def test_paridad_con_el_parquet_del_equipo():
    # historia 201904–201906 desde el crudo → calcular_features(..., [201906])
    # comparar con leer_meses([201906], "ajuste") sin clase_ternaria:
    #   mismas columnas en el mismo orden, mismos valores (NaN == NaN), mismas filas
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS. Si la paridad falla, el FE portado está mal: no se "arregla" el test.
- [ ] **Step 5: Commit** `"FE del equipo portado a comun/features.py, con test de paridad contra el parquet"`

---

### Task 5: Siembra de 2019 y CSV simulados

**Files:**
- Create: `pipeline/__init__.py`, `pipeline/sembrar.py`
- Test: `tests/test_sembrar.py`

**Interfaces:**
- Consumes: `Almacenes` (Task 1), `verificar_mes_historia` / `verificar_mes_simulacion` (Task 2), `clase_ternaria` (Task 3), `opciones_csv` (Task 4).
- Produces:
  - `sembrar_historia(crudo: Path, al: Almacenes) -> None`. Lee 201901–201912 del crudo con `opciones_csv()` y `ORDER BY`. Escribe `historia/crudo/foto_mes=<m>/data.parquet` y la misma tabla en `historia/reparado/...` (en 2019 son iguales). Escribe también `historia/clase/foto_mes=<m>/data.parquet` con `ultimo_mes=201912` y `historia/esquema.json` (columna → tipo DuckDB, el "esquema esperado" de `reparar`). Llama `verificar_mes_historia` sobre cada mes que escribe.
  - `generar_simulados(crudo: Path, destino: Path) -> list[Path]`. Escribe `destino/202001.csv` … `202006.csv` con las columnas del crudo, sin clase. Llama `verificar_mes_simulacion` sobre cada mes.
  - CLI: `python -m pipeline.sembrar --crudo data/competencia_02_crudo.csv.gz [--simulados work/simulacion/input]`.

- [ ] **Step 1: Write the failing tests** con un "crudo" sintético (un `.csv.gz` de 201911–202008 escrito en `tmp_path`):

```python
def test_sembrar_solo_2019(tmp_path, almacenes_tmp, crudo_sintetico):
    sembrar_historia(crudo_sintetico, almacenes_tmp)
    meses = [r.split("foto_mes=")[1][:6] for r in almacenes_tmp.datos.listar("historia/crudo/")]
    assert max(meses) == "201912"

def test_simulados_hasta_202006_y_sin_clase(tmp_path, crudo_sintetico):
    rutas = generar_simulados(crudo_sintetico, tmp_path / "sim")
    assert [p.name for p in rutas] == [f"2020{m:02d}.csv" for m in range(1, 7)]
    assert "clase_ternaria" not in pd.read_csv(rutas[0], nrows=1).columns
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. Los fixtures `almacenes_tmp` y `crudo_sintetico` van en `tests/conftest.py` y los reusan las Tasks 6–12. **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `"Siembra de la historia 2019 y generación de input/ simulado 202001–202006"`

---

### Task 6: Ledger, validación mínima y reparar

**Files:**
- Create: `pipeline/ledger.py`, `pipeline/validar.py`, `pipeline/reparar.py`
- Test: `tests/test_ledger.py`, `tests/test_validar.py`, `tests/test_reparar.py`

**Interfaces:**
- Consumes: `Almacen` (Task 1), `opciones_csv` (Task 4), `sumar_meses` (Task 2).
- Produces:
  - `ledger.reclamar(datos: Almacen, mes: int, objeto: str) -> bool`. Escribe `ledger/<mes>.json` = `{"estado": "en_curso", "objeto": ..., "inicio": iso}` con `escribir_si_no_existe`.
  - `ledger.marcar(datos, mes, estado: Literal["ok","fallido"], **extra) -> None` y `ledger.liberar(datos, mes) -> None`.
  - `ledger.meses_ok(datos) -> list[int]` y `ledger.ultimo_ok(datos) -> int` (201912 si no hay ninguno).
  - `validar.EntradaInvalida(Exception)`.
  - `validar.leer_entrada(ruta: Path) -> pd.DataFrame`: con `opciones_csv()`, ordenado por `numero_de_cliente`.
  - `validar.validar_entrada(df, mes: int, ultimo_ok: int) -> pd.DataFrame`. Aplica las reglas del ADR 0008. Si falta `foto_mes`, lo agrega con `mes`. Levanta `EntradaInvalida` si `mes != sumar_meses(ultimo_ok, 1)`, si hay `numero_de_cliente` nulo o repetido, si `foto_mes` es distinto de `mes` o si hay una columna `clase_ternaria`.
  - `reparar.Anomalia(columna: str, tipo: str, detalle: str)`. Los tipos son `faltante`, `toda_cero`, `toda_nula`, `tipo_no_convertible` y `extra`.
  - `reparar.detectar(df, esquema: dict[str, str], previo: pd.DataFrame) -> list[Anomalia]`. `toda_cero` / `toda_nula` se marcan solo si la columna en `previo` (el mes anterior reparado) tiene menos de 100 % de ceros o de nulos.
  - `reparar.REGLAS: dict[str, Callable[[pd.DataFrame, Anomalia, pd.DataFrame], pd.DataFrame]]` y `reparar.REGLA_POR_TIPO: dict[str, str]`. Por defecto: `faltante`, `toda_cero`, `toda_nula` y `tipo_no_convertible` → `"a_nulo"`, y `extra` → `"descartar"`.
  - `reparar.reparar(df, esquema, previo) -> tuple[pd.DataFrame, list[dict]]`. El DataFrame sale con exactamente las columnas y los tipos de `esquema`, en ese orden. La lista dice qué se hizo con cada anomalía. **Nunca levanta por calidad de datos.**

- [ ] **Step 1: Write the failing tests**

```python
def test_reclamar_dos_veces(almacenes_tmp):
    assert ledger.reclamar(almacenes_tmp.datos, 202001, "input/202001.csv")
    assert not ledger.reclamar(almacenes_tmp.datos, 202001, "input/202001.csv")

def test_ultimo_ok_arranca_en_201912(almacenes_tmp):
    assert ledger.ultimo_ok(almacenes_tmp.datos) == 201912

@pytest.mark.parametrize("cambio", ["mes_salteado", "id_duplicado", "id_nulo", "foto_mes_distinto", "con_clase"])
def test_validar_rechaza(cambio, df_entrada_202001): ...

def test_validar_completa_foto_mes(df_entrada_202001):
    df = validar_entrada(df_entrada_202001.drop(columns="foto_mes"), 202001, 201912)
    assert (df["foto_mes"] == 202001).all()

def test_reparar_no_falla_y_anota(df_entrada_202001, esquema, previo):
    roto = df_entrada_202001.drop(columns=["mcomisiones"]).assign(mrentabilidad=0, columna_nueva=1)
    df, registro = reparar(roto, esquema, previo)
    assert list(df.columns) == list(esquema)
    assert df["mcomisiones"].isna().all() and df["mrentabilidad"].isna().all()
    assert {(r["columna"], r["tipo"]) for r in registro} == {
        ("mcomisiones", "faltante"), ("mrentabilidad", "toda_cero"), ("columna_nueva", "extra")}
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `"Ledger de una sola vez, validación mínima y paso reparar con registro de reglas"`

---

### Task 7: Catálogo de modelos y publicación del baseline

**Files:**
- Create: `comun/catalogo.py`, `fabrica/__init__.py`, `fabrica/publicar_baseline.py`
- Test: `tests/test_catalogo.py`

**Interfaces:**
- Consumes: `Almacen` (Task 1), `huella_archivo` (`comun/huellas.py`), `FE_VERSION` (Task 4), `verificar_mes_historia` (Task 2).
- Produces:
  - `@dataclass Manifiesto`: `modelo_id: str`, `version: str`, `fe_version: str`, `meses_ajuste: list[int]`, `semillas: list[int]`, `features: list[str]`, `archivos: dict[str, str]` (nombre → sha256), `params: dict`, `commit: str`, `creado: str`. Con `a_json() -> bytes` y `desde_json(b) -> Manifiesto`.
  - `publicar_modelo(modelos: Almacen, manifiesto: Manifiesto, archivos: dict[str, Path]) -> None`. Escribe en `catalogo/<id>/<version>/`. Falla si la versión ya existe: las versiones no se pisan.
  - `ModeloInvalido(Exception)`.
  - `cargar_modelo(modelos: Almacen, ref: str, destino: Path) -> tuple[Manifiesto, dict[str, Path]]`. `ref` = `"<id>@<version>"`. Baja los archivos y levanta `ModeloInvalido` si un sha256 no coincide, si `fe_version != FE_VERSION` o si algún mes de ajuste no pasa `verificar_mes_historia`.
  - `fabrica.publicar_baseline.main()`. Publica `baseline_lgbm@v1` con los 6 `.txt` de `config.MODELOS_BASELINE` (`modelo_baseline_201903_201908_seed_<s>.txt`), `meses_ajuste` = 201903–201908, `semillas` = `config.SEMILLAS_FINALES`, `features` = `feature_name()` del primer modelo y los sha256 verificados contra `config.MANIFIESTO_BASELINE`. CLI: `python -m fabrica.publicar_baseline`.

- [ ] **Step 1: Write the failing tests** (con archivos falsos en `tmp_path`)

```python
def test_cargar_ok(almacenes_tmp, manifiesto_falso): ...
def test_huella_distinta(almacenes_tmp, manifiesto_falso):   # se pisa un byte del archivo publicado
    with pytest.raises(ModeloInvalido, match="sha256"): ...
def test_fe_version_distinta(...):  with pytest.raises(ModeloInvalido, match="fe_version"): ...
def test_mes_2020_en_ajuste(...):   with pytest.raises(ModeloInvalido, match="202001"): ...
def test_no_pisa_versiones(...):    with pytest.raises(FileExistsError): ...
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `"Catálogo de modelos con manifiesto y chequeos al cargar; publicación del baseline"`

---

### Task 8: Estrategias y configuración de producción

**Files:**
- Create: `pipeline/estrategias/__init__.py`, `pipeline/estrategias/promedio_lgbm.py`, `pipeline/config_produccion.py`, `pipeline/produccion.yaml`
- Test: `tests/test_estrategias.py`

**Interfaces:**
- Consumes: `cargar_modelo` (Task 7).
- Produces:
  - `pipeline/produccion.yaml`, exactamente con:
    ```yaml
    campeona: baseline_6s
    estrategias:
      baseline_6s: {modulo: promedio_lgbm, modelos: [baseline_lgbm@v1], corte: {tipo: top_n, n: 4500}}
      baseline_1s: {modulo: promedio_lgbm, modelos: [baseline_lgbm@v1], semillas: [1977], corte: {tipo: top_n, n: 4500}}
    ```
  - `@dataclass Estrategia(id: str, modulo: str, modelos: list[str], corte: dict, params: dict)`. `params` junta las claves restantes, por ejemplo `semillas`.
  - `@dataclass ConfigProduccion(campeona: str, estrategias: dict[str, Estrategia])`.
  - `leer_config(ruta: Path = <pipeline/produccion.yaml>) -> ConfigProduccion`. Levanta `ValueError` si la campeona no está entre las estrategias o si el corte no es un tipo conocido.
  - `estrategias.cortar(probabilidad: np.ndarray, corte: dict) -> np.ndarray[int8]`. `top_n`: los N mayores, con desempate estable por posición (las filas llegan en orden fijo).
  - `estrategias.cargar_estrategia(modulo: str) -> ModuleType` (`importlib`).
  - `promedio_lgbm.puntuar(features: pd.DataFrame, artefactos: dict[str, tuple[Manifiesto, dict[str, Path]]], params: dict) -> np.ndarray`. Carga cada `lgb.Booster(model_file=...)` de los archivos cuyo nombre termina en `seed_<s>.txt`, con `s` en `params.get("semillas", manifiesto.semillas)`. Predice con `features[manifiesto.features]` (si falta una columna, falla con el nombre) y promedia.

- [ ] **Step 1: Write the failing tests**

```python
def test_top_n_con_empates():
    p = np.array([0.9, 0.5, 0.5, 0.5, 0.1])
    assert cortar(p, {"tipo": "top_n", "n": 2}).tolist() == [1, 1, 0, 0, 0]

def test_top_n_mayor_que_filas():
    assert cortar(np.array([0.2, 0.1]), {"tipo": "top_n", "n": 4500}).sum() == 2

def test_config_real():
    c = leer_config()
    assert c.campeona == "baseline_6s" and c.estrategias["baseline_1s"].params["semillas"] == [1977]

def test_promedio_lgbm_filtra_semillas(modelo_chico_2_semillas, features_chicas): ...
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `"Estrategias como módulos, corte top-N y produccion.yaml con baseline_6s y baseline_1s"`

---

### Task 9: Drift y métricas maduras

**Files:**
- Create: `pipeline/drift.py`, `pipeline/madurar.py`
- Test: `tests/test_drift.py`, `tests/test_madurar.py`

**Interfaces:**
- Consumes: `comun.ganancia`, `comun.metricas.auc`, `config.POSITIVOS_MODELO`.
- Produces:
  - `drift.psi(referencia: np.ndarray, actual: np.ndarray, n_bins: int = 10) -> float`. Los bins son cuantiles de la referencia y los nulos van a un bin propio. Si un bin queda en 0, se suaviza con 1e-4.
  - `drift.tabla_drift(referencia: pd.DataFrame, actual: pd.DataFrame, columnas: list[str]) -> pd.DataFrame`. Columnas: `variable, psi, nulos_ref, nulos_actual`, ordenada por `psi` descendente. La referencia es 201912 de `historia/reparado`, y el mes anterior se compara aparte, con la misma función.
  - `madurar.metricas_maduras(scores: pd.DataFrame, clase: pd.DataFrame) -> pd.DataFrame`. `scores` tiene `foto_mes, estrategia, numero_de_cliente, probabilidad, enviar`. `clase` es la salida de `clase_ternaria`. Solo entran los meses donde la clase no tiene nulos. Columnas de salida: `foto_mes, estrategia, envios, ganancia_real` (la suma de la ganancia de los `enviar == 1`), `auc, envios_optimo, ganancia_optima` (el máximo de `curva_ganancia`).

- [ ] **Step 1: Write the failing tests**

```python
def test_psi_igual_es_cero():
    x = np.random.default_rng(config.SEMILLA).normal(size=5000)
    assert psi(x, x) == pytest.approx(0, abs=1e-9)

def test_psi_corrido_es_grande():
    rng = np.random.default_rng(config.SEMILLA)
    assert psi(rng.normal(size=5000), rng.normal(1, 1, size=5000)) > 0.25

def test_madurar_solo_meses_completos():
    # scores de 202001 y 202002; la clase de 202002 tiene nulos → solo sale 202001
    # 202001: 2 enviados, uno BAJA_2 y uno CONTINUA → ganancia_real == 1_072_500 - 27_500
    ...
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `"PSI de drift y métricas de los meses con clase madura"`

---

### Task 10: Reporte acumulativo

**Files:**
- Create: `pipeline/reporte.py`
- Test: `tests/test_reporte.py`

**Interfaces:**
- Produces: `generar_reporte(tablas: dict[str, pd.DataFrame], destino: Path) -> Path`. Escribe `destino/index.html`, un `destino/<tabla>.csv` por tabla y los PNG embebidos en base64 (un solo archivo autocontenido). Claves de `tablas`:
  - `corridas` (`foto_mes, paso, segundos` + una fila `total`);
  - `reparaciones` (`foto_mes, columna, tipo, regla`);
  - `drift` (`foto_mes, contra, variable, psi`);
  - `scores` (`foto_mes, estrategia, p50, p90, p99, envios`);
  - `solapamiento` (`foto_mes, estrategia_a, estrategia_b, jaccard_top`);
  - `maduras` (Task 9).
  - Secciones con títulos fijos: "Operación", "Datos", "Scores", "Resultados con clase". Una tabla vacía muestra "todavía no hay meses con clase completa".
  - Los meses cuyo `total` pasa de 300 s quedan marcados con el texto `SUPERA 5 MIN`.
  - Gráficos con matplotlib (backend `Agg`): ganancia real por mes y estrategia, PSI máximo por mes, tiempo total por mes contra la línea de 300 s.

- [ ] **Step 1: Write the failing test**

```python
def test_reporte_secciones_y_alerta(tmp_path, tablas_minimas):
    tablas_minimas["corridas"].loc[len(tablas_minimas["corridas"])] = [202002, "total", 301.0]
    html = generar_reporte(tablas_minimas, tmp_path).read_text()
    for t in ["Operación", "Datos", "Scores", "Resultados con clase", "SUPERA 5 MIN"]:
        assert t in html
    assert (tmp_path / "maduras.csv").exists()
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `"Reporte acumulativo HTML + CSV"`

---

### Task 11: El orquestador del mes

**Files:**
- Create: `pipeline/produccion.py`
- Test: `tests/test_produccion.py` (los casos de punta a punta van en Task 12)

**Interfaces:**
- Consumes: todo lo anterior.
- Produces:
  - `procesar_mes(mes: int, al: Almacenes, cfg: ConfigProduccion, trabajo: Path) -> dict`. Corre los pasos del spec §5.2 en orden: `reclamar, validar_entrada, reparar, agregar_historia, reconstruir_clase, features, drift, puntuar, elegir, madurar, reporte, cerrar`.
    - Devuelve `{"estado": "ok" | "ya_procesado", "segundos": {paso: s}, "total": s}`.
    - Si `reclamar` devuelve False, retorna `ya_procesado` sin tocar nada.
    - Ante cualquier excepción después de reclamar: `ledger.marcar(..., "fallido", error=repr(e), paso=...)` y relanza.
    - `elegir` escribe `output/churn_<m>.csv` con `escribir_bytes` (atómico). Es lo último que se escribe en `salidas` antes del reporte.
    - `agregar_historia` sobrescribe la partición del mes.
    - `reconstruir_clase` recalcula y reescribe `historia/clase` de m−2 y m−1 con `ultimo_mes = m`.
    - `features` baja m−2…m de `historia/reparado` a `trabajo/` y arma la vista DuckDB.
    - `reparar` escribe `reparaciones/<m>.json` (la lista que devuelve `reparar`). `drift` escribe `metricas/drift/foto_mes=<m>/data.parquet` (`foto_mes, contra, variable, psi`, con `contra` ∈ {`201912`, `mes_anterior`}).
    - `puntuar` escribe `scores/foto_mes=<m>/estrategia=<id>/data.parquet` (`numero_de_cliente, probabilidad, enviar`).
    - `reporte` arma las tablas de Task 10. Calcula `scores` (p50/p90/p99 y envíos) y `solapamiento` (Jaccard de los `enviar == 1` entre cada par de estrategias) desde `scores/`; el resto lo lee de lo que escribieron los pasos.
    - `madurar` y `reporte` releen todo `scores/`, `historia/clase`, `reparaciones/` y `corridas/` y regeneran desde cero.
    - `total` se mide desde `al.entrada.creado(f"input/{m}.csv")`.
    - `cerrar` escribe `corridas/<m>/<timestamp>.json` y marca `ok`.
  - `main(argv: list[str] | None = None) -> int`. `python -m pipeline.produccion <yyyymm>`. Llama a `verificar_mes_produccion` (si falla, loguea el mensaje y devuelve 2), usa `almacenes_desde_entorno()`, `leer_config()` y un `tempfile.TemporaryDirectory()`, y loguea una línea por paso: `[<m>] <paso> <s>s`. Devuelve 0 en `ok` / `ya_procesado` y 1 si falla.

- [ ] **Step 1: Write the failing test**

```python
def test_main_rechaza_mes_2019():
    assert main(["201912"]) == 2   # 2 = argumento inválido (la guarda de meses); 1 = falló un paso
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement `procesar_mes` y `main`. Cada paso es una función privada `_paso_<nombre>(ctx)` sobre un `dict` de contexto; el bucle principal la cronometra. **Step 4:** Run → PASS.
- [ ] **Step 5: Commit** `"Orquestador del mes: pasos explícitos, cronometrados y con ledger"`

---

### Task 12: De punta a punta en el mundo sintético

**Files:**
- Test: `tests/test_punta_a_punta.py`
- Modify: `tests/conftest.py`. Suma el fixture `mundo` con:
  - la historia sintética de 2019 sembrada (unos 200 clientes, todas las `CORRECTION_COLUMNS` y dos predictores más);
  - un LightGBM chico entrenado en el fixture con 2 semillas de `config.SEMILLAS_FINALES`, publicado como `baseline_lgbm@v1`, con `fe_version = FE_VERSION` y meses de 2019;
  - los CSV de 202001–202003 en `entrada/input/`;
  - una `ConfigProduccion` con `top_n: 20`.

**Interfaces:**
- Consumes: `procesar_mes` (Task 11).

- [ ] **Step 1: Write the tests**

```python
def test_tres_meses(mundo):
    for m in (202001, 202002, 202003):
        assert procesar_mes(m, mundo.al, mundo.cfg, mundo.tmp)["estado"] == "ok"
    out = pd.read_csv(mundo.ruta_salida(202003))
    assert list(out.columns[:3]) == ["numero_de_cliente", "probabilidad", "enviar"]
    assert len(out) == mundo.filas_entrada(202003) and out["enviar"].sum() == 20
    maduras = pd.read_csv(mundo.ruta_reporte("maduras.csv"))
    assert set(maduras["foto_mes"]) == {202001}            # 202001 madura recién con 202003
    assert set(maduras["estrategia"]) == {"baseline_6s", "baseline_1s"}

def test_resubir_no_cambia_nada(mundo):
    for m in (202001, 202002): procesar_mes(m, mundo.al, mundo.cfg, mundo.tmp)
    antes = mundo.huellas()                     # sha256 de todo output/, scores/ e historia/
    assert procesar_mes(202002, mundo.al, mundo.cfg, mundo.tmp)["estado"] == "ya_procesado"
    assert mundo.huellas() == antes

def test_falla_sin_salida(mundo):
    mundo.romper_un_byte_del_modelo()
    with pytest.raises(ModeloInvalido): procesar_mes(202001, mundo.al, mundo.cfg, mundo.tmp)
    assert not mundo.al.salidas.existe("output/churn_202001.csv")
    assert json.loads(mundo.al.datos.leer_bytes("ledger/202001.json"))["estado"] == "fallido"

def test_archivo_roto_termina_ok(mundo):
    mundo.romper_csv(202001, quitar="mcomisiones", cero="mrentabilidad", agregar="columna_nueva")
    assert procesar_mes(202001, mundo.al, mundo.cfg, mundo.tmp)["estado"] == "ok"
    assert len(pd.read_csv(mundo.ruta_reporte("reparaciones.csv"))) == 3

def test_cliente_nuevo_se_puntua(mundo): ...   # un id que no está en 2019 aparece en la salida

def test_determinismo(mundo_a, mundo_b):       # dos mundos idénticos → mismas huellas de output/ y scores/
    ...
```

- [ ] **Step 2:** Run `pytest tests/test_punta_a_punta.py -q` → PASS. Si alguno falla, el bug está en las Tasks 1–11: hay que arreglarlo ahí, con su test.
- [ ] **Step 3: Commit** `"Tests de punta a punta del pipeline local"`

---

### Task 13: Operación local, Makefile y corrida con datos reales

**Files:**
- Create: `pipeline/operar.py`, `Makefile`
- Modify: `README.md` (sección "Pipeline productivo: correrlo local"), `HANDOFF.md` (Estado)
- Test: `tests/test_operar.py`

**Interfaces:**
- Consumes: `Almacenes`, `ledger`, `procesar_mes`.
- Produces: CLI `python -m pipeline.operar <comando>`:
  - `simular --desde 202001 --hasta 202006 [--origen work/simulacion/input]`: por cada mes, copia el CSV a `entrada/input/` y, **en modo local** (los almacenes no son `gs://`), llama a `procesar_mes` en el mismo proceso. En modo nube solo sube y espera el `ok` del ledger; eso se completa en la parte 2.
  - `reset`: borra de `datos` la historia (`crudo`, `reparado`, `clase` y features) de los meses ≥ 202001, más `scores/`, `metricas/`, `ledger/`, `corridas/` y `reparaciones/`. De `salidas` borra `output/` y `reporte/`, y de `entrada`, `input/`. Recalcula `historia/clase` de 201911–201912 con `ultimo_mes=201912`. Pide confirmación salvo con `--si`.
  - `reprocesar --mes M`: `ledger.liberar` + `procesar_mes` (local).
  - `estado`: una tabla con cada mes, el estado del ledger y el tiempo total.
  - Makefile: `sembrar`, `publicar-baseline`, `simular`, `reset`, `reprocesar MES=`, `estado`, `test`. Cada uno llama al módulo con `.venv/bin/python`.

- [ ] **Step 1: Write the failing test**

```python
def test_reset_vuelve_a_2019(mundo):
    for m in (202001, 202002): procesar_mes(m, mundo.al, mundo.cfg, mundo.tmp)
    operar.main(["reset", "--si"])  # con los almacenes del mundo vía variables de entorno
    assert ledger.ultimo_ok(mundo.al.datos) == 201912
    assert max(mundo.meses_en("historia/crudo/")) == 201912
    assert mundo.al.modelos.listar("catalogo/")            # los modelos siguen
```

- [ ] **Step 2:** Run → FAIL. **Step 3:** Implement. **Step 4:** Run → PASS.
- [ ] **Step 5: Corrida real (manual, con `data/`)**. En orden:
  - `make sembrar`
  - `make publicar-baseline`
  - `make simular`

  Para que pase:
  - los 6 meses quedan `ok` en `make estado`;
  - cada `total` local da menos de 300 s (anotar los tiempos por paso);
  - `work/local/salidas/reporte/index.html` muestra la ganancia real de 202001–202004.

  Repetir con `make reset` y `make simular`: las huellas de `output/` y `scores/` tienen que ser iguales a las de la primera corrida.
- [ ] **Step 6: Paridad de punta a punta (manual).** Con los módulos de las Tasks 3, 4 y 7, armar las features de 201910 desde la historia sembrada y puntuar con `baseline_6s`. La ganancia media de las 6 semillas a 4.000 tiene que dar **288.567M** y a 4.500, **288.750M**, como en `referencia/modelos_baseline_equipo_manifiesto.csv`. Es una comprobación de reproducibilidad con `uso="test"`, no una decisión. Dejarla como `python -m pipeline.verificar_paridad` (un archivo, `pipeline/verificar_paridad.py`). Si no da exacto, la diferencia está en la siembra, el FE o la clase, y hay que encontrarla antes de seguir.
- [ ] **Step 7:** Escribir la sección del README (comandos locales en orden y qué mirar) y la fila de Estado en `HANDOFF.md`, con los tiempos medidos.
- [ ] **Step 8: Commit** `"Operación local (simular, reset, reprocesar, estado), Makefile y corrida real 202001–202006"`
