# research/: auditoría del clasificador sEMG

Código para reproducir la sección 5.3 y 5.4 del paper *DynaTrain* (Biomimetics 2026):
la CNN-1D de la etapa de diseño, su réplica con fuga de datos, la evaluación sin fuga
y el diagnóstico de la señal. Vive aparte del backend a propósito: el backend en vivo
no depende de numpy, scikit-learn ni TensorFlow y el clasificador que corre en el
sistema es el Naive Bayes Gaussiano de `backend/app/services/gesture_classifier.py`.

El modelo original de la etapa de diseño está en `backend/notebook/analysis.ipynb`
(commit `b0c1bc1`, "add cnn model", 2026-02-13, celdas 18 a 22). Este paquete lo
convierte en código ejecutable y lo corrige donde difería del paper.

## Instalación

```bash
cd research
uv venv --python 3.11.9
uv pip install -r requirements.txt
python -m pytest -q
```

Las pruebas usan datos sintéticos y no requieren sesiones reales.

## Anonimización

Las sesiones reales (`backend/storage/sessions`, no versionadas, ver
`docs/data-governance.md`) traen el nombre del participante en la carpeta y en la
columna `nombre`. Antes de compartir o analizar fuera de la máquina de captura:

```bash
python -m emg_audit.anonymize --src ../backend/storage/sessions --dst data/anonimizado
```

El resultado tiene carpetas `Paciente N/Sesion K.csv` y la columna `nombre` igual a
`Paciente N`. Solo se conservan `nombre`, `edad`, `emg1..3` y la etiqueta; cualquier
otra columna se descarta. La asignación de números es aleatoria (`--seed`), así que el
orden alfabético no se puede recuperar. `--drop-age` quita también la edad (el paper
reporta edad media, por eso se conserva por defecto). `--mapping-out` guarda la
correspondencia real a seudónimo: mantenerla fuera del repositorio.

Todos los módulos de análisis seudonimizan al cargar, así que funcionan igual sobre
la carpeta original o la anonimizada y nunca escriben nombres reales en sus salidas.
`data/` y `outputs/` están ignorados por Git.

## Correspondencia con el paper

| Paper | Comando |
| --- | --- |
| Tabla 9 y Tabla 12, Sec. 5.4.3 | `python -m emg_audit.signal_report --root data/anonimizado` |
| Sec. 5.4.1, réplica (W=157) | `python -m emg_audit.replicate --root data/anonimizado` |
| Tabla 11, Sec. 5.4.2 | `python -m emg_audit.audit --root data/anonimizado` |

Las salidas quedan en `outputs/` (JSON y, para la auditoría, una tabla en Markdown).

| Elemento del paper | Módulo |
| --- | --- |
| Reglas de depuración (Sec. 5.2) | `data.py` |
| Z-Score por sesión (Ec. 1) y ventanas (Ec. 2) | `data.py`, `windows.py` |
| CNN-1D (Fig. 12, Tabla 10) | `model.py` |
| Particiones aleatoria, por bloque y por participante | `splits.py` |
| LDA y bosque aleatorio sobre media, desviación, longitud de onda y pendiente | `baselines.py` |
| Valores repetidos, valores fuera de rango, d de Cohen, cobertura de bloques | `diagnostics.py` |

## Decisiones que el paper no fija

Hay que confirmarlas o ajustarlas antes de citar cifras:

- Hiperparámetros de LDA y bosque aleatorio: LDA por defecto; bosque de 200 árboles con
  pesos de clase balanceados.
- Modelo usado en la tarea binaria gesto-reposo: se corre con todos los de `--models`.
- Pliegues agrupados: `GroupKFold` con barajado y semilla; validación interna con el 15 %
  de los participantes (o bloques) de entrenamiento. En la partición aleatoria, 15 % de las
  ventanas de entrenamiento.
- d de Cohen: se calcula sobre `log1p` de la señal cruda. La escala intercuartílica no
  cambia d, por eso no se aplica.
- Tipo de pérdida: `sparse_categorical_crossentropy`, equivalente a la entropía cruzada
  categórica del cuaderno.

## Diferencias con el cuaderno de diseño

- Tamaño de lote 64 (Tabla 10); el cuaderno usaba 32.
- La réplica usa `legacy_range`, que reproduce el bucle `range(0, L - W, S)` del cuaderno
  y descarta la última ventana de cada bloque. La Ec. 2 del paper sí la cuenta. El
  cuaderno generó 6.311 ventanas; la Tabla 11 reporta 6.333. Si el 6.333 viene de otro
  script, falta en el repositorio.
- El comentario del cuaderno ("50 muestras, ~200 ms si 250 Hz") no corresponde a W=157.

## Pendiente

- No se generan las Fig. 11, 13 y 14; los módulos entregan los datos para hacerlas.
- Estas rutinas se probaron solo con datos sintéticos. Las cifras del paper (F1 macro
  0,087, 82 a 91 % de muestras repetidas, etc.) deben contrastarse ejecutando sobre las
  sesiones reales.
