# Operación del pipeline en la nube

Guía para cualquiera de los tres integrantes. Todo se hace desde la raíz del repo con `make`. Arquitectura y decisiones: [docs/adr/](adr/README.md).

```
make subir MES=202007 → gs://<prefijo>-entrada/input/202007.csv
  → Pub/Sub "meses-nuevos" → Eventarc → workflow "despachar-mes" → Cloud Run Job "produccion"
  → gs://<prefijo>-salidas/output/churn_202007.csv + reporte/index.html
```

## 1. Una sola vez por laptop

1. Instalar `gcloud` (https://cloud.google.com/sdk/docs/install) y `terraform` (`brew install hashicorp/tap/terraform`).
2. `gcloud auth login` y `gcloud auth application-default login`, con la cuenta que tiene `owner` en el proyecto.
3. `gcloud config set project <id-del-proyecto>`.
4. Copiar `infra/terraform/bootstrap/terraform.tfvars.example` y `infra/terraform/main/terraform.tfvars.example` a `terraform.tfvars` en cada carpeta y completarlos. Están en `.gitignore`: **no se commitean**.
5. `python3 -m venv .venv && .venv/bin/pip install -r requirements.txt`. Para sembrar hace falta, además, el crudo en `data/competencia_02_crudo.csv.gz`. Los modelos de producción vienen en el repo (`experimentos/base/`).
6. `make chequear` tiene que decir `ok`.
7. `make tf-init`, si la infraestructura ya existe (otro integrante la levantó).

## 2. Comandos

Solo leen:

| Comando | Qué hace |
|---|---|
| `make chequear` | herramientas, credenciales y tfvars |
| `make plan` | qué cambiaría Terraform, sin cambiar nada |
| `make estado-nube` | una línea por mes: `ok`, `fallido` (con el paso y el error) o `en_curso` (con la hora de inicio) |
| `make tablero-nube` | baja el reporte y lo abre |
| `make logs MES=202003` | las líneas del job para ese mes |

Crean, cambian o borran cosas en el proyecto:

| Comando | Qué hace |
|---|---|
| `make levantar` | bootstrap, registry, imagen, el resto de la infra, la siembra de 2019 y los modelos del baseline |
| `make imagen` | construye la imagen con Cloud Build y hace que el job la use. Va **después de cada cambio de código**: Cloud Run fija la imagen al desplegar |
| `make subir MES=202007 [ARCHIVO=ruta.csv]` | sube el mes y **dispara el pipeline** |
| `make retroactivo-nube` | puntúa 201911 y 201912 para que el reporte los mida (ADR 0022). Una vez, antes de cargar 202001 y después de cada `reset-nube` |
| `make simular-nube` | sube 202001 → 202006 de a uno, espera el `ok` de cada uno y frena en el primero que no termina bien |
| `make reprocesar-nube MES=202003` | libera el ledger y relanza el job (sin volver a subir el archivo) |
| `make reset-nube` | vuelve los datos a 2019 (borra todo lo de 2020; no toca los modelos) |
| `make destruir` | borra toda la infra menos el bucket de modelos y el estado de Terraform |
| `make entrenar ETAPA=<etapa>` | un job de Cloud Batch en una VM spot, con la misma imagen |

## 3. Si algo sale mal

- **El mes quedó `fallido`.** `make estado-nube` dice en qué paso y con qué error, y `make logs MES=<m>` muestra el stack. Se corrige la causa (y `make imagen` si fue código) y después `make reprocesar-nube MES=<m>`.
- **El mes quedó `en_curso` y no avanza** (el job murió por timeout, memoria o un kill). `make reprocesar-nube MES=<m>`.
- **Subí un archivo con otro nombre** (`notas.txt`, `202007 (1).csv`). El workflow lo ignora y lo deja en su log. No corre nada.
- **Subí dos veces el mismo mes.** El segundo job ve el ledger y termina sin hacer nada (ADR 0004). Si el archivo nuevo es una corrección, `make reprocesar-nube`.
- **Un mes tardó más de 15 min.** El reporte lo marca `SUPERA 15 MIN` (y `SIN MARGEN` desde los 12). La sección Tiempos dice cuál fue el paso más lento. La salida es válida: no hay que reprocesar.
- **Llegaron variables rotas** (una columna que falta, toda en cero, vacía, con texto o de más). El mes no falla: `reparar` la deja en nulo, o la descarta si está de más. La sección Calidad de datos dice cuáles fueron y qué se hizo. Si el origen manda el archivo corregido, se sube y se corre `make reprocesar-nube MES=<m>`.
- **`CALIDAD DE DATOS` en rojo** (10 o más variables rotas y los scores corridos). La salida existe, pero es poco confiable: pedir el archivo corregido y reprocesar.
- **Llegó un mes salteado** (202008 sin 202007). Falla en `validar_entrada`, sin escribir salida. Se procesa el que falta y después `make reprocesar-nube MES=202008`.
- **El archivo no trae `numero_de_cliente`, tiene clientes repetidos, trae la clase u otro `foto_mes`.** Falla en `validar_entrada`: seguir daría un resultado equivocado. Hay que pedir otro archivo, subirlo y reprocesar.
- **Baja el AUC o hay `DRIFT REAL`.** No se toca nada en el momento. El anexo B del reporte dice si conviene evaluar un reentreno.
- **Hay que cambiar la campeona, el corte o sumar una estrategia.** Se edita `pipeline/produccion.yaml` y se corre `make imagen`. Vale desde el mes siguiente.

En local es lo mismo, con los comandos sin `-nube`.

## 4. La clase, paso a paso

1. Antes: `make estado-nube` muestra 202001–202006 `ok`, y `make tablero-nube` abre el reporte.
2. El tutor pasa `202007.csv` → `make subir MES=202007 ARCHIVO=<ruta>`.
3. Mientras corre, unos 3 min: `make logs MES=202007` o la consola de Cloud Run → Jobs → produccion.
4. `make estado-nube` → `202007 ok`, y `make tablero-nube` para mostrar el reporte.
5. Lo mismo con 202008 y 202009. Con 202007 aparece la ganancia de 202005; con 202008, la de 202006; con 202009, la de 202007. La de 202008 y 202009 todavía no se puede medir.
