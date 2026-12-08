# T8: Optuna para la multiclase — plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** una etapa de fábrica, `optuna_multiclase`, que busca con Optuna los hiperparámetros de LightGBM y la forma de entrenar de la multiclase, desempata los mejores trials con otras semillas y deja la receta ganadora lista para `comparar_2019`.

**Architecture:** un módulo nuevo, `fabrica/optuna_multiclase.py`, que reusa de `fabrica/comparar_2019.py` las matrices (`matrices`), el submuestreo y los pesos (`multiclase`), y de `pipeline/estrategias/multiclase_lgbm.py` la conversión a probabilidad (`a_probabilidad`). El estudio vive en un SQLite que se sube al bucket de datos después de cada trial. Los trials son de a uno: el sampler se recrea en cada uno con una semilla derivada del número de trial, así una corrida cortada y retomada propone lo mismo que una entera.

**Tech Stack:** Python 3.14, LightGBM 4.7.0, Optuna 5.1.0 (SQLite vía SQLAlchemy), DuckDB, pandas, pytest. Corre en Cloud Batch spot (`make entrenar`).

**Spec:** `docs/superpowers/specs/2026-12-08-t8-optuna-multiclase-design.md`

## Global Constraints

- Meses: entrenar con 201903–201908 y elegir con 201909. **201910 no entra a la etapa**: se descarta apenas `comparar_2019.matrices` lo devuelve.
- Semillas solo de `comun/config.py`:
  - búsqueda con `config.SEMILLAS_BASE[0]`;
  - desempate con `config.SEMILLAS_BASE[1:4]`;
  - sampler con `config.SEMILLA` + número de trial.
- LightGBM siempre con `deterministic=True` y `force_row_wise=True`.
- Valores del spec, para escribirlos tal cual:
  - 60 trials, 5 al desempate (más el trial 0) y 3 semillas de desempate;
  - límite de tiempo: 1,3 × la referencia;
  - hasta 5.000 rondas, con corte temprano a las 300;
  - el trial 0 es la receta `multiclase` de `referencia/recetas_2019.json`.
- Espacio (tabla del spec):

  | parámetro | rango |
  |---|---|
  | `learning_rate` | 0,01–0,05, log |
  | `num_leaves` | 16–128, log |
  | `feature_fraction` | 0,2–0,5 |
  | `bagging_fraction` | 0,3–1,0 |
  | `min_gain_to_split` | 0,01–0,85 |
  | `min_sum_hessian_in_leaf` | 0,1–150, log |
  | `peso_baja1` | 0,1–1,0 |
  | `continua_conservada` | 0,05–0,5, log |

  Fijos: los de `params` de la receta `multiclase` que no están en el espacio (`min_data_in_leaf=0`, `feature_fraction_bynode=0.2`, `bagging_freq=1`, `max_bin=31`, etc.), más `objective=multiclass` y `num_class=3`.
- Salidas en `<datos>/fabrica/optuna_multiclase/`: `estudio.db`, `trials.csv`, `resumen.json` y `desempate/trial=<n>/seed=<s>.parquet`. La etapa no escribe en el repo.
- Código comentado con el porqué, en español rioplatense (CLAUDE.md: hay examen sin LLMs).

## Review Focus

1. **Corte del spot a mitad de un trial:** al retomar, ese trial queda `FAIL` y la búsqueda sigue hasta 60 terminados (no 60 contando el fallido); los trials ya terminados no se repiten.
2. **Retomar da lo mismo que no cortar:** la misma secuencia de parámetros propuestos con y sin un corte en el medio (sampler con semilla por trial; TPE ignora los `FAIL`).
3. **Un trial más lento que el límite** no entra al desempate, aunque tenga la mejor ganancia; si ninguno cumple, el desempate va solo con el trial 0 y el resumen lo dice.
4. **Re-correr la etapa ya terminada** no entrena nada: lee el resumen y lo imprime.
5. **El trial 0 siempre está** en el desempate, como referencia, aunque no quede entre los 5 mejores.

---

### Task 1: dependencia y piezas puras (espacio, trial 0, `feval`)

**Files:**
- Modify: `requirements.txt` (sumar `optuna==5.1.0` y sus dependencias con versión exacta, tal como queden en `pip freeze`: `sqlalchemy`, `alembic`, `colorlog`, `tqdm`, `Mako`, `MarkupSafe`, `greenlet` si aparece)
- Create: `fabrica/optuna_multiclase.py`
- Test: `tests/test_optuna_multiclase.py`

**Interfaces:**
- Produces:
  - constantes `N_TRIALS = 60`, `N_DESEMPATE = 5`, `LIMITE_TIEMPO = 1.3`, `RONDAS_MAX = 5000`, `PARADA = 300`, `SEMILLA_BUSQUEDA = config.SEMILLAS_BASE[0]`, `SEMILLAS_DESEMPATE = config.SEMILLAS_BASE[1:4]`, `CARPETA = "fabrica/optuna_multiclase/"`, `RECETA_BASE = "multiclase"`;
  - `receta_del_trial(trial: optuna.Trial) -> dict`: una receta con la forma de las de `recetas_2019.json` (`{"modelo", "params", "entrenamiento"}`, sin `rondas`);
  - `valores_actuales() -> dict[str, float]`: los 8 valores de la receta `multiclase` de hoy, con los nombres del espacio, para `enqueue_trial`;
  - `feval_ganancia(clase: pd.Series, q: float) -> Callable`: un `feval` de LightGBM que devuelve `("ganancia", max ganancia acumulada, True)`.

- [ ] **Step 1: Tests que fallan**

```python
def test_trial_0_es_la_receta_de_hoy():
    v = o.valores_actuales()
    receta = json.loads(comparar.RECETAS.read_text())["recetas"]["multiclase"]
    assert v["peso_baja1"] == 0.5 and v["continua_conservada"] == 0.2
    assert v["num_leaves"] == receta["params"]["num_leaves"] and v["learning_rate"] == 0.01
    t = optuna.trial.FixedTrial(v)
    r = o.receta_del_trial(t)
    assert r["params"] == receta["params"] | {"objective": "multiclass", "num_class": 3}  # mismos params
    assert r["entrenamiento"] == receta["entrenamiento"]

def test_espacio_es_el_del_spec():
    # Un FixedTrial con un valor fuera de rango tiene que fallar (Optuna lo valida).
    v = o.valores_actuales() | {"continua_conservada": 0.9}
    with pytest.raises(ValueError):
        o.receta_del_trial(optuna.trial.FixedTrial(v))

def test_feval_es_la_ganancia_de_produccion():
    clase = pd.Series(["CONTINUA"] * 50 + ["BAJA_2"] * 5 + ["BAJA_1"] * 5)
    p = np.random.default_rng(config.SEMILLA).dirichlet([5, 1, 1], len(clase))
    nombre, valor, mas_es_mejor = o.feval_ganancia(clase, 0.2)(p, None)
    esperado = ganancia_acumulada(clase.to_numpy(), a_probabilidad(p, 0.2)).max()
    assert (nombre, mas_es_mejor) == ("ganancia", True) and valor == pytest.approx(esperado)
```

- [ ] **Step 2:** `.venv/bin/python -m pytest tests/test_optuna_multiclase.py -q` → FAIL (`No module named optuna` o `fabrica.optuna_multiclase`).

- [ ] **Step 3:** `.venv/bin/pip install optuna==5.1.0`; pasar a `requirements.txt` optuna y sus dependencias nuevas con la versión exacta de `pip freeze`. Implementar las cuatro piezas en `fabrica/optuna_multiclase.py`. El docstring del módulo resume el spec (qué busca, por qué el desempate, el límite de tiempo, 201910 afuera).

- [ ] **Step 4:** el mismo comando → PASS.

- [ ] **Step 5: Commit** `T8: espacio de búsqueda, trial 0 y feval de ganancia para la multiclase`.

### Task 2: entrenar un trial y medir el tiempo de puntuar

**Files:**
- Modify: `fabrica/optuna_multiclase.py`
- Test: `tests/test_optuna_multiclase.py`

**Interfaces:**
- Consumes: `comparar_2019.multiclase(clase, entrenamiento, semilla) -> (keep, y, w)`, `feval_ganancia` (Task 1).
- Produces:
  - `entrenar_trial(datos: dict[int, pd.DataFrame], receta: dict, semilla: int, rondas_max: int = RONDAS_MAX) -> tuple[lgb.Booster, int, float]`: devuelve (modelo, `best_iter`, ganancia máxima en 201909). Entrena con `MESES_AJUSTE` de `comparar_2019`, con `valid_sets` de 201909 y `lgb.early_stopping(PARADA)`, usando `feval_ganancia` y `metric="None"`;
  - `tiempo_puntuar(modelo: lgb.Booster, X: pd.DataFrame) -> float`: segundos, el menor de 2 `predict` (con `num_iteration=modelo.best_iteration`).

- [ ] **Step 1: Tests que fallan** (datos chicos armados con `mundo`: `comparar.matrices(mundo.al, "base_lgbm@v1", tmp)` sin 201910)

```python
def test_entrenar_trial_corta_temprano_y_es_determinista(datos_chicos):
    r = o.receta_del_trial(optuna.trial.FixedTrial(o.valores_actuales()))
    m1, it1, g1 = o.entrenar_trial(datos_chicos, r, config.SEMILLAS_BASE[0], rondas_max=30)
    m2, it2, g2 = o.entrenar_trial(datos_chicos, r, config.SEMILLAS_BASE[0], rondas_max=30)
    assert 1 <= it1 <= 30 and (it1, g1) == (it2, g2)

def test_tiempo_puntuar_es_positivo(datos_chicos):
    r = o.receta_del_trial(optuna.trial.FixedTrial(o.valores_actuales()))
    m, _, _ = o.entrenar_trial(datos_chicos, r, config.SEMILLAS_BASE[0], rondas_max=5)
    assert o.tiempo_puntuar(m, datos_chicos[201909].drop(columns=[config.CLASE])) > 0
```

- [ ] **Step 2:** correr → FAIL.
- [ ] **Step 3:** implementar. El `Dataset` de validación usa `reference=` al de entrenamiento (mismos bins).
- [ ] **Step 4:** correr → PASS.
- [ ] **Step 5: Commit** `T8: entrenar un trial con corte temprano y medir el tiempo de puntuar`.

### Task 3: la búsqueda, que se guarda y retoma

**Files:**
- Modify: `fabrica/optuna_multiclase.py`
- Test: `tests/test_optuna_multiclase.py`

**Interfaces:**
- Consumes: `receta_del_trial`, `valores_actuales`, `entrenar_trial`, `tiempo_puntuar`.
- Produces: `buscar(al, datos: dict[int, pd.DataFrame], ref_s: float, tmp: Path, n_trials: int = N_TRIALS, rondas_max: int = RONDAS_MAX) -> optuna.Study`.
  - Baja `CARPETA + "estudio.db"` si existe; si no, crea el estudio (`direction="maximize"`, nombre `"optuna_multiclase"`).
  - Pasa a `FAIL` los trials `RUNNING`.
  - Si el estudio está vacío, encola `valores_actuales()`.
  - Mientras haya menos de `n_trials` trials `COMPLETE`:
    - recrea el sampler con `TPESampler(seed=config.SEMILLA + len(study.trials), constraints_func=...)`;
    - corre 1 trial;
    - sube `estudio.db` con `al.datos.subir`.
  - Cada trial guarda en `user_attrs`: `best_iter`, `segundos_puntuar`, `razon_tiempo` (= segundos / `ref_s`), `restriccion` (= `razon_tiempo - LIMITE_TIEMPO`, que cumple si es ≤ 0) y `segundos_entrenar`.

- [ ] **Step 1: Tests que fallan**

```python
def test_busqueda_arranca_por_el_trial_0_y_llega_a_n(datos_chicos, mundo, tmp_path):
    s = o.buscar(mundo.al, datos_chicos, ref_s=1.0, tmp=tmp_path, n_trials=3, rondas_max=5)
    completos = [t for t in s.trials if t.state.name == "COMPLETE"]
    assert len(completos) == 3 and s.trials[0].params == o.valores_actuales()
    assert mundo.al.datos.existe(o.CARPETA + "estudio.db")

def test_retomar_despues_de_un_corte_propone_lo_mismo(datos_chicos, mundo, tmp_path, monkeypatch):
    entera = o.buscar(mundo.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "a", n_trials=4, rondas_max=5)
    mundo.al.datos.borrar(o.CARPETA + "estudio.db")                       # empezar de cero
    original, llamadas = o.entrenar_trial, []
    def cortar_en_la_segunda(*a, **k):
        llamadas.append(1)
        if len(llamadas) == 2:
            raise RuntimeError("spot")
        return original(*a, **k)
    monkeypatch.setattr(o, "entrenar_trial", cortar_en_la_segunda)
    with pytest.raises(RuntimeError, match="spot"):
        o.buscar(mundo.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "b", n_trials=4, rondas_max=5)
    monkeypatch.setattr(o, "entrenar_trial", original)
    cortada = o.buscar(mundo.al, datos_chicos, ref_s=1.0, tmp=tmp_path / "c", n_trials=4, rondas_max=5)
    completos_entera = [t for t in entera.trials if t.state.name == "COMPLETE"]
    completos_cortada = [t for t in cortada.trials if t.state.name == "COMPLETE"]
    assert [t.params for t in completos_cortada] == [t.params for t in completos_entera]
    assert any(t.state.name == "FAIL" for t in cortada.trials)
```

- [ ] **Step 2:** correr → FAIL.
- [ ] **Step 3:** implementar. El corte se simula con un `monkeypatch` de `entrenar_trial` que tira `RuntimeError("spot")` en la segunda llamada; `buscar` no atrapa esa excepción (el reintento de Batch relanza todo). Si el test de "retomar da lo mismo" no pasa porque TPE usa los `FAIL`, se documenta en el docstring y se ajusta el test para que compare solo hasta el corte; no se cambia el diseño sin avisar.
- [ ] **Step 4:** correr → PASS.
- [ ] **Step 5: Commit** `T8: búsqueda de Optuna con un trial a la vez, guardada en el bucket y retomable`.

### Task 4: desempate, resumen y la etapa completa

**Files:**
- Modify: `fabrica/optuna_multiclase.py`, `fabrica/__main__.py` (docstring y lista de etapas)
- Test: `tests/test_optuna_multiclase.py`

**Interfaces:**
- Consumes: `buscar`, `entrenar_trial`, `comparar_2019.matrices`, `comparar_2019._clase_eval`, `catalogo.cargar_modelo`.
- Produces:
  - `candidatos(estudio: optuna.Study, n: int = N_DESEMPATE) -> list[int]`: números de trial. Son los `n` `COMPLETE` con más ganancia entre los que tienen `restriccion <= 0`, más el trial 0 si no está;
  - `desempatar(al, datos, estudio, tmp, rondas_max) -> pd.DataFrame`: una fila por candidato con la ganancia máxima en 201909 del promedio de sus 3 modelos (`SEMILLAS_DESEMPATE`, cada uno con `best_iter` fijo y sin corte temprano). Usa un checkpoint por (trial, semilla) en `desempate/trial=<n>/seed=<s>.parquet`;
  - `optuna_multiclase(al, n_trials=N_TRIALS, rondas_max=RONDAS_MAX) -> dict`: la etapa completa:
    1. si `resumen.json` existe, lo devuelve;
    2. arma las matrices sin 201910;
    3. mide `ref_s` con un modelo de `mc_lgbm@v1`;
    4. corre `buscar` y `desempatar`;
    5. escribe `trials.csv` y `resumen.json` (con `ganador`, `receta`, `desempate`, `ref_s`) y devuelve el resumen.

    La `receta` del resumen es la de `recetas_2019.json`: `modelo`, `entrenamiento`, `params` y `rondas` = `best_iter` del ganador.
  - `main(argv)` con `--trials` y `--rondas-max` (para pruebas).

- [ ] **Step 1: Tests que fallan**

```python
def test_trial_lento_no_va_al_desempate():
    # Estudio en memoria con 4 trials COMPLETE: el mejor tiene restriccion = +0.5.
    assert lento not in o.candidatos(estudio, n=2) and 0 in o.candidatos(estudio, n=2)

def test_etapa_completa_y_reanudable(mundo, monkeypatch):
    entrenar_multiclase.entrenar_multiclase(mundo.al, "v1", config.SEMILLAS_BASE[:1], rondas=3)  # la referencia
    meses_vistos = []
    original = o.comparar.matrices
    monkeypatch.setattr(o.comparar, "matrices", lambda *a, **k: (r := original(*a, **k), meses_vistos.append(sorted(r)))[0])
    r = o.optuna_multiclase(mundo.al, n_trials=3, rondas_max=5)
    assert r["receta"]["entrenamiento"]["objetivo"] == "multiclase" and r["receta"]["rondas"] >= 1
    assert 0 in [f["trial"] for f in r["desempate"]]
    # 201910 no se usa: cada trial y el desempate reciben solo 201903–201909.
    assert meses_vistos and all(201910 not in ms for ms in vistos_por_entrenar_trial)
    monkeypatch.setattr(o, "entrenar_trial", lambda *a, **k: pytest.fail("reentrenó"))
    assert o.optuna_multiclase(mundo.al, n_trials=3, rondas_max=5) == r
```

`vistos_por_entrenar_trial`: lista de `sorted(datos)` que junta un `monkeypatch` de `o.entrenar_trial` que envuelve al original (se pone antes de la primera llamada a `optuna_multiclase` y se saca antes de la de "reentrenó").

- [ ] **Step 2:** correr → FAIL.
- [ ] **Step 3:** implementar.
- [ ] **Step 4:** `.venv/bin/python -m pytest tests/test_optuna_multiclase.py -q` → PASS; `make test` → todo verde.
- [ ] **Step 5: Commit** `T8: desempate con otras semillas, resumen y etapa optuna_multiclase`.

### Task 5: documentación y lanzamiento (con OK)

**Files:**
- Modify:
  - `TASKS.md` (T8: estado y cómo correrla);
  - `HANDOFF.md` §12;
  - `docs/simulacion/pipeline.html` (nodo `batch`: sumar la etapa a la lista y `fabrica/optuna_multiclase.py` a `archivos`);
  - `README.md` (la línea de `fabrica/`).

- [ ] **Step 1:** actualizar los cuatro archivos. `.venv/bin/python -m pytest tests/test_simulacion.py -q` → PASS.
- [ ] **Step 2: Commit** `T8: documentación de la etapa optuna_multiclase`.
- [ ] **Step 3: Pedir OK al alumno** para push, `make imagen` y `make entrenar ETAPA=optuna_multiclase MAQUINA=e2-highmem-16`. Sin OK no se lanza.
- [ ] **Step 4:** con el resultado:
  1. sumar la receta `multiclase_optuna` a `referencia/recetas_2019.json` (copiada de `resumen.json`), con su test en `tests/test_comparar_2019.py` (que tenga `entrenamiento` y `rondas`);
  2. con otro OK, correr `make entrenar ETAPA=comparar_2019 MAQUINA=e2-highmem-16`;
  3. presentar el bootstrap contra `base` y contra `multiclase`.
