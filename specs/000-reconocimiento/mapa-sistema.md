# Mapa del sistema EMGTRAINNER (reconocimiento 000)

**Fecha del reconocimiento**: 2026-11-29 · **Rama base**: `main` (commit `2e6fd13`) · **Modo**: solo lectura sobre el código.
No se ejecutó nada que mueva hardware, abra puertos seriales ni toque `backend/storage/`.

## Cómo leer este documento

- **Confirmado**: verificado leyendo el código o con el grafo de imports. Lleva evidencia `ruta/fichero:L10-L25`.
- **Inferido**: deducción razonable a partir del código, no verificada en ejecución. Se marca *(Inferido)*.
- **SUPOSICIÓN**: no verificado. Cada una se lista al final en "Preguntas de aclaración".
- **Fuentes no fiables**: `README.md`, `ANALISIS.md`, `docs/*.md`, `paper/*`, comentarios y docstrings se usaron solo como hipótesis. Cuando se citan es para señalar una discrepancia o porque el código las confirma. `.specify/memory/constitution.md` se usó únicamente como norma (criterio de hallazgos), nunca como prueba de existencia.
- **Grafo de imports**: se construyó con un script de AST de Python (backend) y regex sobre `import ... from` (frontend). No detecta imports dinámicos (`importlib`) ni referencias por cadena de texto. Las columnas "Depende de / Lo usan" salen de ese grafo.
- **Un "módulo" es una fila de las tablas** (puede agrupar ficheros hermanos). El total se informa en el resumen.
- **Criticidad**: ALTA si un fallo puede dañar a un paciente o al hardware, exponer datos de pacientes o impedir toda sesión (criterio mínimo del encargo). MEDIA si degrada una función clínica sin riesgo directo. BAJA si es soporte, residuo o está sin uso.

---

## 1. Resumen ejecutivo

EMGTRAINNER es una plataforma de rehabilitación neuromuscular con tres capas de software y un dispositivo físico:

1. **Sensor**: sensores uMyo (BLE) → un ESP32 que no mide nada, solo reenvía por USB una línea de texto `<emg1> <emg2> <emg3>` a 921600 baudios (`codigo_esp32/firmware/src/emgtrainner.ino`, `codigo_esp32/firmware/platformio.ini:L28`).
2. **Backend** FastAPI (Python 3.11.9) que lee ese serial en un hilo, limpia la señal, la reparte por WebSocket, la guarda en CSV y mueve la mano Omnihand (motores Dynamixel XL330 por U2D2) con un interruptor de emergencia que arranca activado (`backend/core/safety/estop.py:L20-L26`).
3. **Frontend** Vue 3 + TypeScript con dos interfaces separadas por rol (médico y paciente) y una sesión supervisada en vivo entre ambos.

**Hechos clave verificados:**

- **El clasificador de gestos NO mueve la mano.** Es un Naive Bayes en Python puro que solo se muestra en pantalla (`backend/app/routers/hand_mirror.py:L42-L43`, `backend/app/services/hand_mirror_service.py:L538-L551`). La mano se mueve por tres vías: (a) gestos del protocolo por etiqueta, (b) modo espejo proporcional a la amplitud del sensor, (c) endpoints `/hand/*`.
- **El e-stop NO cubre todas las vías de movimiento.** La ruta (a) por etiqueta (`POST /v1/monitoring/sensor/emg/label`) llama a `execute_gesture` sin consultar el e-stop (hallazgo H-01).
- **Hay dos estilos de router conviviendo**: `api/v1/*` (legacy, montado bajo `/v1`) y `app/routers/*` (algunos montados bajo `/v1` desde `api/v1/__init__.py`, otros en la raíz desde `core/server.py`). Un mismo recurso puede quedar en `/v1/...` o en la raíz según el estilo, y eso ya produjo un enlace roto en el frontend (H-11).
- **Los roles se aplican en el backend solo en pacientes y usuarios.** Sensores, mano, e-stop, almacenamiento y configuración de hardware exigen JWT pero no rol (H-02, H-07).
- **Hay infraestructura declarada sin uso real**: Alembic, Celery/RabbitMQ, caché Redis, Tailwind, TresJS, GLSL. Postgres está declarado en Docker pero faltaría su driver.
- **El frontend tiene 20 ficheros vacíos (0 bytes) tracked (22 en todo el repositorio)**, tres duplicados de componentes y un prototipo JSX completo que ninguna parte del código referencia.
- **Firmware**: cinco carpetas, con las librerías `uMyo_BLE`/`quat_math` copiadas tres veces. No queda claro cuál es el firmware vigente (ver ZO-E1).
- **Defecto de hardware conocido (se registra tal cual)**: el motor 3 del pulgar (`CMC_FE`) está trabado; recorrido medido de 1.7° (documental: `docs/motion-table.md:L34`, `docs/motion-table.md:L49-L68`). El código no lo refleja: el perfil `Eleven_DOF_Right` declara para ese motor un rango de 0°–45° y un límite de 0.8 A (`backend/app/schemas/hand_profiles.py:L62`).

**Cifras**: ver la sección "Cifras finales" al cierre del documento.

---

## 2. Mapa por bloque

### 2.1 Backend (`backend/`)

#### 2.1.1 Punto de entrada y composición

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| B-01 `main.py` | Arranca el servidor de la plataforma para que médicos y pacientes puedan conectarse. | `core/config` | Makefile, launcher | **ALTA**: sin servidor no hay ninguna sesión. | `backend/main.py:L5-L10`; `Makefile:L51` |
| B-02 `core/server.py` | Ensambla la plataforma: decide qué servicios existen, quién puede entrar y crea las tablas al arrancar. | `api`, `app/routers/*`, `core/config`, `core/database`, `core/fastapi/*`, `core/cache` | `main.py`, tests | **ALTA**: punto único de montaje; un error aquí deja sin sesión o expone rutas. | `backend/core/server.py:L36-L43` (routers), `L74-L97` (lifespan), `L100-L117` (middleware), `L125-L139` |
| B-03 `core/config.py` | Guarda los ajustes del sistema y se niega a arrancar en producción con la clave de ejemplo. | — | server, jwt, database, cache, worker | **ALTA**: de aquí sale la clave que firma las sesiones de pacientes. | `backend/core/config.py:L17-L44` |
| B-04 `worker/` | (Previsto) ejecutar trabajos largos en segundo plano. Hoy no ejecuta ninguno. | `core/config`, `celery` | `docker-compose.yml` (servicio `celery_worker`) | **BAJA**: sin tareas; ver ZO-B1. | `backend/worker/__init__.py:L1-L12`; `backend/worker/tasks/__init__.py` (0 L) |
| B-05 `app/integrations/` | (Previsto) integraciones externas. Vacío. | — | — | **BAJA**: sin código. | `backend/app/integrations/__init__.py` (0 L) |

#### 2.1.2 Capa `api/v1` (estilo legacy, montada bajo `/v1`)

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| B-06 `api/__init__.py` + `api/v1/__init__.py` | Define la puerta de entrada `/v1` y reúne los módulos legacy y dos módulos nuevos (dispositivos, órdenes). **Aquí conviven los dos estilos de router.** | `api/v1/*`, `app/routers/devices`, `app/routers/orders` | `core/server.py` | **MEDIA**: un montaje equivocado desconecta funciones; no daña por sí mismo. | `backend/api/__init__.py:L1-L8`; `backend/api/v1/__init__.py:L9-L20` |
| B-07 `api/v1/users/users.py` | Permite crear la cuenta de un paciente, iniciar sesión y que un administrador dé de alta médicos. | `controllers`, `core/factory`, `dependencies/role`, `permissions`, `schemas/*` | `api/v1/__init__` | **ALTA**: autenticación; si falla nadie entra, o entra quien no debe. | `backend/api/v1/users/users.py:L23-L86` |
| B-08 `api/v1/patients/patients.py` | Permite al médico ver y dar de alta pacientes. | `PatientController`, `RequireDoctor` | `api/v1/__init__` | **ALTA**: lista de pacientes (datos de salud). Sí exige rol médico. | `backend/api/v1/patients/patients.py:L16-L28` |
| B-09 `api/v1/tasks/` (`tasks.py`, `__init__`) | Gestiona tareas con autor. No tiene función clínica visible. | `TaskController`, `Permissions` | `api/v1/__init__` | **BAJA**: residuo de la plantilla; sin consumidor en el frontend (ZO-B5). | `backend/api/v1/tasks/__init__.py:L7-L12`; búsqueda en `frontend/src` sin resultados para `/tasks` |
| B-10 `api/v1/tasks/train_model.py`, `test_model.py` | (Previsto) entrenar y probar el modelo desde la API. Vacíos. | — | — | **BAJA**: 0 bytes. | `backend/api/v1/tasks/train_model.py` (0 L), `test_model.py` (0 L) |
| B-11 `api/v1/monitoring/health.py` | Responde si el servicio está vivo. | `core/config`, schema `health` | `monitoring/__init__` | **MEDIA**: sin esto no se puede diagnosticar caídas. | `backend/api/v1/monitoring/health.py:L1-L11` |
| B-12 `api/v1/monitoring/sensor.py` | Conecta/desconecta el sensor, inicia y detiene la grabación EMG, etiqueta el movimiento en curso y transmite la señal en vivo a la pantalla. | `emg_service`, `websocket_manager`, `authentication`, `websocket_auth` | `monitoring/__init__`, tests | **ALTA**: adquisición EMG (sin ella no hay sesión) y, por `/emg/label`, mueve la mano sin pasar por el e-stop (H-01). | `backend/api/v1/monitoring/sensor.py:L12-L38` (WS), `L41-L108`, `L91-L95` |
| B-13 `api/v1/microcontrollers/health_micro.py` | Permite elegir a qué puertos USB se conectan el sensor y la mano. | `hardware_config`, `emg_service`, `HandService` | `microcontrollers/__init__` | **ALTA**: cambiar el puerto equivocado puede dejar el sensor leyendo el bus de motores (incidente documentado) o la mano sin conexión. | `backend/api/v1/microcontrollers/health_micro.py:L12-L52`; `docs/hardware-inventory.md:L108-L119` (documental) |
| B-14 `api/v1/storage/router.py` | Lista y descarga las grabaciones CSV de los pacientes. | `csv_service`, `AuthenticationRequired` | `api/v1/__init__`, tests | **ALTA**: expone datos fisiológicos; exige JWT pero no rol ni propiedad (H-07). | `backend/api/v1/storage/router.py:L11-L29` |

#### 2.1.3 Capa `app/routers` (estilo nuevo)

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| B-15 `app/routers/hand.py` | Inicializa la mano, ejecuta un gesto y arranca una sesión de entrenamiento, solo si el e-stop está liberado. | `HandService`, `TrainingSession`, `estop`, casos de uso | `core/server.py`, tests | **ALTA**: da órdenes de movimiento a la mano. Sin consumidor en el frontend (ZO-B4). | `backend/app/routers/hand.py:L18-L22`, `L97-L128` |
| B-16 `app/routers/safety.py` | Permite activar y liberar la parada de emergencia de la mano. | `estop`, `AuthenticationRequired` | `core/server.py`, tests | **ALTA**: es el freno de la mano. Cualquier usuario autenticado, incluso un paciente, puede liberarlo (H-02). | `backend/app/routers/safety.py:L14-L50` |
| B-17 `app/routers/hand_mirror.py` | Controla el modo espejo (la mano copia en vivo la fuerza muscular), la calibración y el estudio por dedo. | `hand_mirror_service`, `AuthenticationRequired` | `core/server.py` | **ALTA**: mueve la mano de forma continua. | `backend/app/routers/hand_mirror.py:L9-L158` |
| B-18 `app/routers/websocket.py` | Entrega la señal EMG en vivo a quien esté autenticado. | `websocket_manager`, `websocket_auth` | `core/server.py`, tests | **ALTA**: canal de datos fisiológicos en vivo. Exige JWT. Duplica a `/v1/monitoring/sensor/ws/emg-stream` (ZO-B6). | `backend/app/routers/websocket.py:L7-L22` |
| B-19 `app/routers/live_session.py` | Une al médico y al paciente en una sala con un código para hacer la sesión supervisada. | `live_session_manager` | `core/server.py` | **ALTA**: sin él no hay sesión supervisada. **Sin JWT** y con el rol elegido por el cliente (H-04). | `backend/app/routers/live_session.py:L13-L37` |
| B-20 `app/routers/learning.py` | Sugiere el siguiente gesto a practicar según el historial del paciente. | `llc_service` | `core/server.py` | **ALTA** por regla (lee datos de pacientes) y sin JWT (H-03). | `backend/app/routers/learning.py:L4-L19` |
| B-21 `app/routers/devices.py` | Registra que el dispositivo sensor sigue conectado y consulta su estado. | `DeviceRepository`, casos de uso | `api/v1/__init__` | **MEDIA**: telemetría de equipos, no de pacientes; sin JWT (H-05). Sin consumidor en el frontend. | `backend/app/routers/devices.py:L12-L46` |
| B-22 `app/routers/orders.py` | Gestiona "órdenes" de captura y la subida/descarga del CSV de cada una. | repositorios, casos de uso, `ownership` | `api/v1/__init__`, tests | **ALTA**: subida y descarga de CSV de pacientes (`upload_csv`). | `backend/app/routers/orders.py:L17-L129` |

#### 2.1.4 Controladores, casos de uso y repositorios

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| B-23 `app/controllers/auth.py` | Crea cuentas de paciente (y su ficha), cuentas de médico y valida credenciales. | `UserRepository`, `core/security`, modelos | `controllers/__init__` | **ALTA**: decide quién es médico y quién paciente. | `backend/app/controllers/auth.py:L48-L105` |
| B-24 `app/controllers/patient.py` + `repositories/patient.py` | Lista y crea la ficha de cada paciente. | `core/controller`, `core/repository` | `api/v1/patients` | **ALTA**: datos de pacientes. | `backend/app/controllers/patient.py`; `backend/app/repositories/patient.py` |
| B-25 `app/controllers/user.py` + `repositories/user.py` | Busca usuarios y sus roles. | `core/controller`, modelos | `dependencies/role`, `permissions`, `seed_doctors` | **ALTA**: base de la verificación de rol. | `backend/app/controllers/user.py:L1-L15` |
| B-26 `app/controllers/task.py` + `repositories/task.py` | Tareas con autor (residuo de plantilla). | `core/controller` | `api/v1/tasks` | **BAJA**. | `backend/app/controllers/task.py:L7-L55` |
| B-27 `core/use_cases/execute_gesture.py` | Ejecuta un gesto solo después de comprobar que la mano puede moverse. | `HandService`, `estop` | `routers/hand` | **ALTA**: puerta de seguridad de `/hand/gesture`. | `backend/core/use_cases/execute_gesture.py:L35` |
| B-28 `core/use_cases/initialize_hand.py` | Prepara la mano con el perfil elegido. | `HandService` | `routers/hand` | **ALTA**: enciende motores. | `backend/core/use_cases/initialize_hand.py` |
| B-29 `core/use_cases/upload_csv.py` | Recibe el CSV de una sesión, lo valida (tamaño, formato, contenido) y le calcula su huella SHA-256. | `OrderRepository`, `DataFileRepository` | `routers/orders`, test | **ALTA** por regla (carga de datos de pacientes). Cumple límite y checksum. | `backend/core/use_cases/upload_csv.py:L13-L106` |
| B-30 `core/use_cases/{create,start,finish}_order.py` | Crean, inician y cierran una orden de captura. | `OrderRepository`, `DeviceRepository` | `routers/orders` | **MEDIA**. | `backend/core/use_cases/create_order.py` |
| B-31 `core/use_cases/{record_heartbeat,get_device_status}.py` | Registran y consultan el último latido del dispositivo. | `DeviceRepository` | `routers/devices` | **MEDIA**. | `backend/core/use_cases/record_heartbeat.py:L21` |
| B-32 `app/repositories/{order,datafile,device}_repository.py` | Guardan y recuperan órdenes, archivos de datos y dispositivos. | modelos `order`, `device`, schemas | `routers/orders`, `devices`, casos de uso | **ALTA** (datafile: rutas de archivos de pacientes) / MEDIA el resto. | `backend/app/repositories/datafile_repository.py:L1-L24` |

#### 2.1.5 Servicios (`app/services/`)

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| B-33 `emg_service.py` | Lee el sensor, limpia y reparte la señal, la graba en CSV y, al cambiar la etiqueta, ordena a la mano el gesto correspondiente. | `serial/manager`, `dynamixel_interface`, `hand_control_controller`, `csv_service`, `emg_cleaning`, `websocket_manager`, `umyo_parser` | `sensor.py`, `health_micro`, `hand_mirror_service` | **ALTA**: adquisición EMG; además abre la mano al importarse y mueve motores sin e-stop (H-01, H-09). | `backend/app/services/emg_service.py:L26-L81`, `L126-L192`, `L405-L530`, `L580` |
| B-34 `hand_service.py` | Mantiene la mano inicializada y ejecuta sus gestos con el e-stop como condición. | `dynamixel_interface`, `hardware_config`, `estop`, perfiles, gestos | `routers/hand`, casos de uso, `health_micro`, `hand_session_runner` | **ALTA**: control de la mano. | `backend/app/services/hand_service.py:L19-L222`, estop `L120` |
| B-35 `hand_control_controller.py` | Traduce un gesto en ángulos por motor, los limita al rango del perfil y manda moverlos con vigilancia de corriente. | `dynamixel_interface`, `hand_gestures`, `hand_profiles` | `hand_service`, `emg_service` | **ALTA**: único punto con límite de ángulos (`_clamp`); no consulta el e-stop (H-01). | `backend/app/services/hand_control_controller.py:L7-L13`, `L45`, `L65-L93` |
| B-36 `hand_mirror_service.py` | Hace que la mano copie en vivo la fuerza muscular del paciente; incluye calibración y estudio por dedo. Corta si el e-stop se activa. | `emg_service`, `dynamixel_interface`, `estop`, `gesture_recognition`, `mirror_calibration`, `calibration_study`, `emg_cleaning` | `routers/hand_mirror` | **ALTA**: movimiento continuo de la mano y adquisición. | `backend/app/services/hand_mirror_service.py:L168-L197` (estop `L183`), `L798-L833` (estop `L809`) |
| B-37 `hand_session_runner.py` | Ejecuta un bloque de entrenamiento y registra corriente, torque y fuerza estimada. | `hand_service`, `dynamixel_interface`, `physics`, `anthropometry` | `routers/hand` | **ALTA**: mueve la mano. | `backend/app/services/hand_session_runner.py:L12-L105` |
| B-38 `live_session_manager.py` | Administra las salas médico–paciente: genera el código, valida las acciones y mantiene el estado único de la sesión. | — | `routers/live_session` | **ALTA**: sin él no hay sesión supervisada; sin autenticación (H-04). | `backend/app/services/live_session_manager.py:L45-L355` |
| B-39 `websocket_manager.py` | Reparte cada muestra EMG a todas las pantallas conectadas. | — | `sensor.py`, `routers/websocket`, `emg_service` | **ALTA**: sin él la pantalla no recibe señal. | `backend/app/services/websocket_manager.py` (37 L) |
| B-40 `csv_service.py` | Guarda cada sesión de un paciente en un CSV y permite listarlas y descargarlas. | — | `storage/router`, `emg_service`, tests | **ALTA**: rutas de storage con datos de pacientes. | `backend/app/services/csv_service.py:L7-L137` |
| B-41 `emg_cleaning.py` | Quita picos y suaviza la señal para que la mano no reaccione a ruido. | — | `emg_service`, `hand_mirror_service`, tests | **ALTA**: una señal sucia mueve la mano sin que el paciente quiera. | `backend/app/services/emg_cleaning.py:L36-L64` |
| B-42 `gesture_recognition.py`, `gesture_classifier.py`, `gesture_features.py` | Reconocen qué movimiento hace el paciente y lo muestran en pantalla (no mueven la mano). | solo entre sí | `hand_mirror_service`, tests | **MEDIA**: es apoyo informativo, pero se informa al médico. | `backend/app/services/gesture_recognition.py:L28-L76`; `gesture_classifier.py:L49-L155`; `gesture_features.py:L45-L100` |
| B-43 `mirror_calibration.py` | Ajusta la sensibilidad de cada sensor a cada persona. | — | `hand_mirror_service`, tests | **ALTA**: una calibración mala hace que la mano cierre de más. | `backend/app/services/mirror_calibration.py:L40-L146` |
| B-44 `calibration_study.py` | Guía y guarda el estudio de calibración por dedo (datos para entrenar). | — | `hand_mirror_service`, tests | **MEDIA**: guarda datos de pacientes; no mueve la mano. | `backend/app/services/calibration_study.py:L90-L293` |
| B-45 `llc_service.py` | Calcula qué gesto le cuesta más a cada paciente para sugerirlo. | — | `routers/learning` | **ALTA** por regla (lee carpetas de pacientes, sin JWT). | `backend/app/services/llc_service.py:L6-L173` |
| B-46 `free_movement_recorder.py` | Graba movimiento libre del paciente. | — | **nadie** (solo su test) | **BAJA**: sin uso en producción. Ver ZO-B7. | `backend/app/services/free_movement_recorder.py:L45-L106`; grafo: `USEDBY: -` |
| B-47 `hand_safety_manager.py` | (Previsto) apagar el torque de varios motores en una emergencia. 7 líneas, sin ningún importador. | — | **nadie** | **ALTA por criterio, sin uso real**: por nombre es seguridad de la mano, pero no está conectado. Ver ZO-B2. | `backend/app/services/hand_safety_manager.py:L1-L7`; grafo: `USEDBY: -` |
| B-48 `hand_realtime_{manager,mock,serial,udp,planner}.py` | (Previsto) otra vía de control en tiempo real por gestos simulados, serial o UDP. | `hand_realtime_models`, `hand_gestures` | **nadie** (el manager no lo importa nadie) | **BAJA**: código muerto, pero con puerto serial propio. Ver ZO-B3. | `backend/app/services/hand_realtime_manager.py:L1-L25`; grafo `USEDBY: -` |
| B-49 `hand_features_controller.py`, `hand_gesture_library.py`, `hand_motor_gateway.py`, `hand_motor_feedback.py`, `hand_group_motion.py` | Segunda pila de control de la mano, paralela a la vigente y sin conexión. `hand_motor_gateway` redefine su propia clase `DynamixelInterface`. | `hand_features_models`, `motion_math`, `dynamixel_interface` (solo `group_motion`, `gateway`) | **nadie** | **BAJA** hoy; **riesgo latente alto** si se reactiva: salta los límites de `dynamixel_interface`. Ver ZO-B3. | `backend/app/services/hand_features_controller.py:L1-L8`, `L28`, `L87`; `hand_motor_gateway.py:L1-L8` |
| B-50 `hand_identify.py` | Ayuda a averiguar qué motor mueve qué dedo. | `hand_profiles` | solo scripts de `tests/hand` | **MEDIA**: herramienta de diagnóstico manual. | `backend/app/services/hand_identify.py:L1-L46` |

#### 2.1.6 Modelos, esquemas y utilidades

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| B-51 `app/models/user.py`, `patient.py` | Definen qué se guarda de cada cuenta y de cada paciente (código, edad, progreso). | `core/database`, `access_control` | controladores, `role`, seeds | **ALTA**: datos de pacientes y roles. | `backend/app/models/user.py:L1-L30`; `backend/app/models/patient.py:L6-L26` |
| B-52 `app/models/task.py` | Tareas (residuo). | `core/database`, `access_control` | `api/v1/tasks` | **BAJA**. | `backend/app/models/task.py:L1-L25` |
| B-53 `app/models/device.py`, `order.py` | Equipos sensor, órdenes de captura y archivos de datos. | `core/database/session` | repositorios, routers | **MEDIA**. | `backend/app/models/order.py:L6-L78`; `device.py:L6-L33` |
| B-54 `app/models/recording.py` | (Previsto) grabaciones en base de datos. Ningún módulo la usa. | `core/database` | **nadie** | **BAJA**. Ver ZO-B8. | `backend/app/models/recording.py:L1-L12`; grafo `USEDBY: -` |
| B-55 `app/schemas/hand_profiles.py` | Describe cada mano (qué motor mueve qué dedo, rangos y corriente máxima). Es la fuente de verdad del hardware. | — | `hand_control_controller`, `hand_service`, `emg_service`, `hand_mirror_service`, etc. | **ALTA**: un rango o ID equivocado mueve el dedo equivocado o lo fuerza. Contiene el motor 3 con rango 0–45° pese a estar trabado. | `backend/app/schemas/hand_profiles.py:L5-L16`, `L44-L53`, `L62`, `L97-L101`, `L144-L154` |
| B-56 `app/schemas/hand_gestures.py` | Catálogo de gestos (ángulos por dedo y perfil). | — | `hand_control_controller`, `hand_service`, `hand_realtime_planner` | **ALTA**: define a qué posición va cada dedo. | `backend/app/schemas/hand_gestures.py` (400 L) |
| B-57 `app/schemas/{hand,hardware,sensor,device,order,datafile}.py`, `extras/*`, `requests/*`, `responses/*`, `hand_features_models.py`, `hand_realtime_models.py` | Formas de los datos que entran y salen de la API. | — | routers, servicios | **MEDIA** (`extras/current_user`: identidad en cada petición) / BAJA el resto. | `backend/app/schemas/extras/current_user.py:L1-L16` |
| B-58 `app/utils/umyo/*` (`umyo_parser`, `umyo_class`, `quat_math`) | Interpretan las tramas binarias del sensor uMyo. | solo entre sí | `emg_service` | **ALTA**: sin esto no se entiende la señal. | `backend/app/utils/umyo/umyo_parser.py:L1-L683` |
| B-59 `app/utils/{physics,anthropometry}.py` | Convierten corriente en torque y fuerza estimada en la yema. | — | `hand_session_runner` | **MEDIA**: métricas, no seguridad. | `backend/app/utils/physics.py:L1-L12` |
| B-60 `app/utils/{kinematics,motion_math}.py` | Geometría de dedos; `kinematics` sin uso, `motion_math` solo lo usa la pila muerta (B-49). | — | `motion_math`: `hand_features_controller` | **BAJA**. | `backend/app/utils/kinematics.py:L1-L12`; grafo `USEDBY: -` |

#### 2.1.7 Hardware y núcleo (`app/core/`, `core/*`)

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| B-61 `app/core/dynamixel_interface.py` | Habla con los motores de la mano, corta el torque si la corriente pasa 0.6 A o si no puede leerla, y encuentra el adaptador USB correcto. | `hardware_config`, `dynamixel_sdk` | servicios de mano, scripts `tests/hand` | **ALTA**: última barrera física. `move_motor_safe` no recorta ángulos y `lock_motor` no pone límite de corriente (H-08). | `backend/app/core/dynamixel_interface.py:L29`, `L254-L288`, `L290-L347`, `L349-L388`, `L398-L406` |
| B-62 `app/core/hardware_config.py` | Recuerda en qué puerto USB está cada dispositivo. | — | `dynamixel_interface`, `hand_service`, `health_micro` | **ALTA**: un puerto equivocado confunde sensor con motores. | `backend/app/core/hardware_config.py:L5`, `L24-L78` |
| B-63 `core/safety/estop.py` | Decide si la mano puede seguir moviéndose o debe apagarse para no lastimar al paciente; arranca siempre "detenida". | `core/exceptions` | `routers/hand`, `safety`, `hand_service`, `hand_mirror_service`, `execute_gesture` | **ALTA**: es el interruptor de seguridad. Solo vive en memoria. | `backend/core/safety/estop.py:L20-L26`, `L47-L53`, `L64` |
| B-64 `core/security/` (`jwt`, `password`, `access_control`) | Firma las sesiones, protege las contraseñas y evalúa permisos. | `core/config`, `passlib`, `jose` | auth, middleware, modelos | **ALTA**: seguridad de cuentas. | `backend/core/security/jwt.py:L19-L53`; `password.py:L1-L16` |
| B-65 `core/fastapi/dependencies/*` (`authentication`, `websocket_auth`, `role`, `permissions`, `ownership`, `current_user`, `logging`) | Piden sesión válida, verifican rol y propiedad de un recurso. | `core/security`, `core/factory` | routers | **ALTA**: única barrera de acceso a datos de pacientes. | `authentication.py:L13-L21`; `websocket_auth.py:L29-L48`; `role.py:L109-L152`; `ownership.py:L19-L32` |
| B-66 `core/fastapi/middlewares/*` | Reconoce al usuario de cada petición y registra respuestas. | `core/security` | `core/server.py` | **ALTA**: sin él ninguna ruta sabe quién llama. | `backend/core/fastapi/middlewares/authentication.py:L13-L40` |
| B-67 `core/serial/manager.py` | Abre el puerto del sensor y evita confundirlo con el adaptador de la mano. | — | `emg_service`, tests | **ALTA**: lectura del sensor y aislamiento del bus de motores. | `backend/core/serial/manager.py:L36-L242` |
| B-68 `core/database/*`, `core/repository/*`, `core/controller/*`, `core/factory/*`, `core/exceptions/*`, `core/utils/*` | Infraestructura común: base de datos, repositorios y controladores genéricos, errores. | `core/config` | toda la aplicación | **ALTA** (`database`: guarda pacientes) / MEDIA el resto. | `backend/core/database/session.py:L19-L22`; `core/repository/base.py` (238 L) |
| B-69 `core/cache/*` | (Previsto) caché en Redis. Se importa pero nunca se inicializa. | `core/config`, `redis`, `ujson` | `core/server.py` (solo import) | **BAJA**. Ver ZO-B1. | `backend/core/server.py:L10`, `L120-L122`, `L138` |

#### 2.1.8 Raíz del backend, scripts y pruebas

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| B-70 `seed_doctors.py`, `data/doctors_seed.json` | Da de alta a los médicos desde un fichero externo. | `User`, `UserRepository`, `PasswordHandler` | manual | **ALTA**: crea cuentas con rol médico y contraseñas. Según su docstring el JSON incluye contraseñas (no se leyó su contenido; ver ZO-B9). | `backend/seed_doctors.py:L1-L40` |
| B-71 `seed_patients.py` | Carga pacientes de ejemplo. | `Patient` | manual | **MEDIA**: puede cargar datos falsos o reales en la base. | `backend/seed_patients.py:L1-L31` |
| B-72 `backend/scripts/train_gesture_classifier.py` | Entrena el clasificador con las sesiones guardadas. Solo biblioteca estándar. | — | manual | **MEDIA**: usa datos de pacientes; el modelo se muestra, no mueve la mano. | `backend/scripts/train_gesture_classifier.py:L1-L45` |
| B-73 `backend/notebook/analysis.ipynb` | Análisis exploratorio. | — | manual | **BAJA**. Ver ZO-B10. | `backend/notebook/analysis.ipynb` |
| B-74 `backend/tests/` (pytest) | Comprueban que seguridad, autenticación y servicios funcionan sin hardware. | casi todo el backend | CI | **ALTA**: son la red de seguridad del e-stop, JWT y límites de corriente. | `backend/tests/core/safety/test_estop_service.py`; `tests/hand/test_overcurrent_safety.py:L27-L93`; `tests/api/v1/hardware/test_hardware_safety.py` |
| B-75 `backend/tests/hand/{grip_test,identify_motors,inventory_scan,test_move_motor,test_scan,test_single_motor}.py` | **Scripts manuales que mueven o escanean la mano real**; no son pruebas pytest. | `dynamixel_interface`, perfiles | manual (`make hand-inventory`) | **ALTA** (uso humano con hardware): `test_move_motor` y `test_single_motor` mueven motores 4 y 10 con ángulos fijos. | `backend/tests/hand/test_move_motor.py:L4-L33`; `test_single_motor.py:L4-L38`; `Makefile:L116-L117` |

### 2.2 Frontend (`frontend/src/`)

#### 2.2.1 Router, capas base y estado

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| F-01 `main.ts`, `App.vue` | Arrancan la aplicación web y su menú lateral. | `router`, `pinia`, `AppSidebar` | — | **ALTA**: sin esto no se abre la aplicación. | `frontend/src/main.ts:L1-L13`; `App.vue:L1-L43` |
| F-02 `router/index.ts` | Define las pantallas y cuáles son de médico o de paciente. | `guards`, vistas | `main.ts` | **ALTA**: separa las interfaces por rol (solo cosmético; ver H-02). Usa `createWebHashHistory`. | `frontend/src/router/index.ts:L9-L91` |
| F-03 `router/guards.ts` | Manda al inicio de sesión a quien no la tiene y aparta a cada rol de las pantallas del otro. | `auth.service` | `router/index` | **ALTA**: la propia nota del código aclara que no es la barrera real. | `frontend/src/router/guards.ts:L104-L130` |
| F-04 `services/auth.service.ts` | Guarda la sesión, lee el rol del token e inicia/cierra sesión. | `lib/auth-redirect`, `lib/constants` | casi todas las vistas y servicios | **ALTA**: token en `localStorage`; el rol se lee del token en el cliente (solo para la interfaz). | `frontend/src/services/auth.service.ts:L59-L178` |
| F-05 `lib/api.ts`, `lib/websocket.ts`, `lib/auth-redirect.ts`, `lib/constants.ts`, `lib/download.ts` | Clientes HTTP y WebSocket con el token, redirección al login y constantes de rutas. | `auth.service` | servicios, vistas | **ALTA** (`api`, `websocket`: pasan el JWT; el WebSocket lo envía en la URL) / MEDIA el resto. | `frontend/src/lib/api.ts:L1-L33`; `lib/websocket.ts:L1-L14` |
| F-06 `lib/demo.ts` | Simula los tres sensores cuando no hay hardware y muestra un distintivo MODO DEMO. | `vue` | `stores/session`, 4 vistas | **MEDIA**: simula datos; riesgo de confundir una sesión simulada con una real (mitigado con el distintivo). | `frontend/src/lib/demo.ts:L1-L51` |
| F-07 `stores/session.ts` | Es el reflejo local de la sesión en vivo médico–paciente y habla con `/ws/live-session`. | `emg.service`, `demo`, `constants` | `DoctorSessionView`, 3 vistas de paciente, `DoctorAlerts` | **ALTA**: sin él no hay sesión supervisada (442 L). | `frontend/src/stores/session.ts:L1-L50` |
| F-08 `services/emg.service.ts` | Pide al backend conectar el sensor, iniciar/parar la grabación y etiquetar el movimiento. | `lib/api` | `stores/session`, vistas | **ALTA**: dispara `/emg/label`, que mueve la mano (H-01). | `frontend/src/services/emg.service.ts:L18-L74` |
| F-09 `services/hand-mirror.service.ts` | Controla el modo espejo, la calibración y el estudio. | `auth.service` | `PatientMirrorView` | **ALTA**: inicia el movimiento continuo de la mano. | `frontend/src/services/hand-mirror.service.ts:L154-L227` |
| F-10 `services/safety.service.ts` | Consulta, activa y libera la parada de emergencia desde la pantalla. | `auth.service` | `DeviceSettingsModal` | **ALTA**: interruptor de seguridad. | `frontend/src/services/safety.service.ts:L30-L47` |
| F-11 `services/health.service.ts` | Lista puertos y guarda la configuración de hardware. | `lib/api` | `DeviceSettingsModal`, `TestView` | **ALTA**: cambia a qué puerto habla el backend. | `frontend/src/services/health.service.ts:L25-L45` |
| F-12 `services/patient.service.ts` | Lista pacientes, crea órdenes y consulta la orden pendiente. | `lib/api` | `PatientFreeView`, `PatientsPanelView` | **ALTA**: datos de pacientes. | `frontend/src/services/patient.service.ts:L42-L79` |

#### 2.2.2 Vistas (`views/`)

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| F-13 `LoginView.vue` | Pantalla de ingreso y registro de pacientes. | `auth.service` | router | **ALTA**: puerta de entrada (977 L). | `frontend/src/views/LoginView.vue` |
| F-14 `HomeView.vue` | Muestra a cada rol solo sus módulos. | `auth.service`, `DeviceSettingsModal` | router | **MEDIA**. | `frontend/src/views/HomeView.vue:L9-L66` |
| F-15 `doctor/DoctorSessionView.vue` | El médico crea el protocolo, genera el código y dirige la sesión con el paciente. | `session.ts`, `TopHeader`, componentes `doctor/*`, `demo` | router | **ALTA**: dirige la sesión (651 L). | `frontend/src/views/doctor/DoctorSessionView.vue` |
| F-16 `patient/PatientSessionView.vue` | El paciente se une con el código y sigue la sesión del médico. | `session.ts`, `emg.service`, `PatientHandVisualization` | router | **ALTA**: Su llamada a `/v1/learning/...` apunta a una ruta inexistente y sin token (H-11). | `frontend/src/views/patient/PatientSessionView.vue:L153` |
| F-17 `patient/PatientFreeView.vue` | Entrenamiento libre del paciente, con descarga de su CSV. | `session.ts`, `emg.service`, `patient.service`, `download`, varios componentes | router | **ALTA**: sesión autónoma (1188 L). | `frontend/src/views/patient/PatientFreeView.vue:L98-L112` |
| F-18 `patient/PatientMirrorView.vue` | Espejo en tiempo real: la mano copia al paciente; calibración y estudio. | `hand-mirror.service`, `EmgSerialPlotter`, `websocket`, `session.ts` | router | **ALTA**: inicia el movimiento de la mano (814 L). | `frontend/src/views/patient/PatientMirrorView.vue` |
| F-19 `storage/StorageView.vue` | El médico ve y descarga las grabaciones CSV. | `emg.service`, `download` | router | **ALTA**: datos de pacientes. | `frontend/src/views/storage/StorageView.vue` |
| F-20 `dashboard/DashboardView.vue` | Panel del médico con resumen de pacientes. | `auth.service`, gráficos `dashboard/*` | router | **MEDIA**. | `frontend/src/views/dashboard/DashboardView.vue:L16-L20` |
| F-21 `patients/PatientsPanelView.vue`, `PatientsDetailsView.vue` | Lista y detalle de pacientes. **Ningún enlace de la interfaz lleva a ellas** (solo el router). | `patient.service`, `TopHeader` | router | **MEDIA**. Ver ZO-F4. | `frontend/src/router/index.ts:L56-L67`; búsqueda en `src/` de `'/patients'` sin enlaces |
| F-22 `ai-console/AiConsoleView.vue` | Consola de modelos de IA del médico. Los componentes que usa (`ModelVersions`, `ConfusionMatrix`...) no se alimentan de ninguna llamada al backend. | `components/ai/*`, `charts/MetricsChart` | router | **BAJA** *(Inferido)*: Ningún servicio del frontend llama a un endpoint de modelos. Ver ZO-F5. | `frontend/src/views/ai-console/AiConsoleView.vue:L1-L216`; búsqueda de `fetch`/`api.` en `components/ai` sin resultados |
| F-23 `test/TestView.vue` | Pantalla del médico para probar el sensor y calibrar, con visor 3D del ESP32. | `emg.service`, `health.service`, `EmgSerialPlotter`, `three` | router | **MEDIA**. | `frontend/src/views/test/TestView.vue` (359 L) |

#### 2.2.3 Componentes por rol, layouts y tipos

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| F-24 `components/common/` (`AppSidebar`, `TopHeader`, `DeviceSettingsModal`, `EmgSerialPlotter`, `PauseButton`) | Menú por rol, cabecera, configuración de puertos y e-stop, gráfico de señal en vivo. | servicios | casi todas las vistas | **ALTA** (`DeviceSettingsModal`: e-stop y puertos) / MEDIA el resto. | `frontend/src/components/common/DeviceSettingsModal.vue:L1-L309`; `EmgSerialPlotter.vue` |
| F-25 `components/common/ModeIndicator.vue` | (Previsto) indicador de modo. 0 bytes. | — | nadie | **BAJA**. ZO-F1. | `frontend/src/components/common/ModeIndicator.vue` (0 L) |
| F-26 `components/doctor/` (`DoctorAlerts`, `DoctorEMGChart`, `DoctorGestureMonitor`) | Alertas, señal y gesto detectado, para el médico durante la sesión. | `session.ts`, `EmgSerialPlotter`, `websocket` | `DoctorSessionView` | **ALTA**: el médico supervisa al paciente con esto. | `frontend/src/components/doctor/DoctorEMGChart.vue:L9` |
| F-27 `components/patient/` (`PatientHandVisualization`, `MirrorHandVisualization`, `GestureProgress`, `RadialTimer`) | Muestra al paciente la mano, el gesto y el cronómetro. | — | vistas de paciente | **MEDIA**. | `frontend/src/components/patient/PatientHandVisualization.vue` (190 L) |
| F-28 `components/patient/{HandVisualization,SessionCodeInput}.vue` | (Previstos) 0 bytes. | — | nadie | **BAJA**. ZO-F1. | ambos 0 L |
| F-29 `components/dashboard/` (`GestureComparisonChart`, `PatientProgressChart`) y `components/ai/` (`ConfusionMatrix`, `GestureDistribution`, `ModelVersions`) y `charts/MetricsChart` | Gráficos del panel y de la consola de IA. | — | `DashboardView`, `AiConsoleView` | **BAJA**: visualización con datos que no vienen del backend *(Inferido)*. | `frontend/src/components/dashboard/GestureComparisonChart.vue` (82 L) |
| F-30 Duplicados vacíos: `charts/{GestureComparisonChart,PatientProgressChart}.vue`, `gesture/{ConfusionMatrix,GestureProgress,GesturePrediction}.vue`, `emg/{EMGMonitor,EMGSignalChart}.vue`, `session/{SessionEvents,SessionSummary}.vue` | Marcadores de posición de una estructura de carpetas que no se completó. | — | nadie | **BAJA**. ZO-F2. | todos 0 L, `USEDBY: -` en el grafo |
| F-31 `components/TheExperience.vue`, `components/home/card_home.vue` + `types/home.ts` | Escena 3D de plantilla TresJS y tarjeta de inicio. Nadie las importa. | `@tresjs/core`, `three` / `vue-router` | **nadie** | **BAJA**. ZO-F3. | `frontend/src/components/TheExperience.vue:L1-L39`; `card_home.vue` |
| F-32 `layouts/*` (`DefaultLayout`, `DoctorLayout`, `PatientLayout`) | (Previstos) plantillas por rol. 0 bytes. | — | nadie | **BAJA**. ZO-F1. | los tres 0 L |
| F-33 `stores/{patient.store,session.store,test.store}.ts`, `services/session.service.ts`, `types/protocol.ts` | (Previstos) 0 bytes. | — | nadie | **BAJA**. ZO-F1. | todos 0 L |
| F-34 `types/{patient,session,home}.ts`, `style.css`, `vite-env.d.ts` | Tipos y estilos. | — | vistas | **BAJA**. | `frontend/src/types/patient.ts` |
| F-35 `frontend/EMGtrainner/` (prototipo JSX) | Maqueta anterior hecha en React por CDN con 9 capturas PNG. Ningún fichero fuera de ella la referencia. | React 18.3.1, Babel (CDN) | **nadie** | **BAJA**. ZO-F6. | `frontend/EMGtrainner/index.html:L9-L21`; 9 PNG en `uploads/` |
| F-36 Configuración: `vite.config.ts`, `tsconfig*.json`, `eslint.config.js`, `nginx.conf`, `Dockerfile`, `pnpm-workspace.yaml` | Empaquetan, prueban y sirven el frontend; definen a dónde se reenvía la API. | — | build | **MEDIA**: el proxy decide qué rutas del backend son alcanzables (H-12). | `frontend/vite.config.ts:L15-L54`; `frontend/nginx.conf:L13-L17` |
| F-37 `frontend/public/` (modelo GLB, imágenes y videos de movimientos) | Material visual de apoyo al paciente. | — | vistas | **BAJA**. | `frontend/public/models/ESP32Wroom.glb` |

### 2.3 Firmware (`codigo_esp32/`)

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| E-01 `firmware/` (PlatformIO, `src/emgtrainner.ino` + `lib/uMyo_BLE`) | Proyecto autocontenido que convierte la señal de los sensores en líneas de texto por USB. Compilable con una orden, apunta a ESP32-S3. | ArduinoBLE, `espressif32@7.0.1` | backend por serial (`emg_service`) | **ALTA**: sin él no entra señal. Ver ZO-E1 (puede fallar en S3). | `codigo_esp32/firmware/platformio.ini:L14-L38`; `firmware/src/emgtrainner.ino` |
| E-02 `emgtrainner/` (IDE Arduino) | Mismo sketch que `firmware/src` con las librerías en la misma carpeta. Idéntico byte a byte. | ArduinoBLE | nadie en el repo | **MEDIA**: duplicado exacto. | `cmp` idéntico a `firmware/src/emgtrainner.ino` y a `firmware/lib/uMyo_BLE/*` |
| E-03 `umyo_bridge/` | Versión alternativa con la pila BLE nativa del ESP32, hecha porque ArduinoBLE se cuelga en el S3. Un solo fichero. | `BLEDevice.h` | nadie en el repo | **ALTA** *(Inferido)*: puede ser el firmware realmente funcional en S3. | `codigo_esp32/umyo_bridge/umyo_bridge.ino` (cabecera L1-L45) |
| E-04 `umyo_diag/` | Herramienta de diagnóstico del anuncio BLE; no graba sesiones. | `BLEDevice.h` | nadie | **BAJA**: diagnóstico puntual. | `codigo_esp32/umyo_diag/umyo_diag.ino` (cabecera L1-L25) |
| E-05 `hola/` | Ejemplo original de uMyo a 115200 baudios, sin relación con los 921600 del backend. Última modificación 2026-02-03. | ArduinoBLE | nadie | **BAJA**: ejemplo del proveedor. | `codigo_esp32/hola/hola.ino:L1-L27`; `git log` |

### 2.4 Hardware físico

| Elemento | Responsabilidad de negocio | Evidencia | Estado |
|---|---|---|---|
| H-HW1 Mano Omnihand: 11 motores Dynamixel XL330-M288-T (IDs 1–11) | Mover los dedos del paciente. | `docs/hardware-inventory.md:L15-L19` (documental, medición del 2026-08-20; **no verificada por esta exploración**) | Confirmado por el código: perfiles declaran IDs 1–13 (`hand_profiles.py:L50-L53`) |
| H-HW2 Adaptador U2D2 (FTDI, 1 Mbps, protocolo 2.0) | Conectar la computadora con los motores. | `backend/app/core/dynamixel_interface.py:L7-L13` | Confirmado |
| H-HW3 Motor 3 del pulgar (`CMC_FE`) trabado | **Defecto conocido**: recorrido útil de 1.7°. | `docs/motion-table.md:L34`, `L49-L68` (documental); el código lo configura con rango 0–45° y 0.8 A: `hand_profiles.py:L62` | **Se registra tal cual**, sin corregir (H-10) |
| H-HW4 Sensores uMyo (BLE) + ESP32 | Medir la actividad muscular. | `codigo_esp32/firmware/src/emgtrainner.ino:L1-L30` | Confirmado |
| H-HW5 `Circuito Eléctrico Omnihand.pdf`, `Componentes_planos` | Plano eléctrico (PDF de 1 página) y una nota de 51 bytes ("Planos mecánicos de piezas que conforman la mano") sin planos. | raíz del repo | ZO-R2 |

### 2.5 Material de apoyo

| Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y justificación | Evidencia |
|---|---|---|---|---|---|
| S-01 `Makefile` | Atajos para instalar, probar y diagnosticar. Usa rutas Linux (`.venv/bin/...`). | uv, pnpm, scripts | CI no; humanos | **MEDIA**: es la puerta de calidad (`make verify`). | `Makefile:L18-L121` |
| S-02 `install.sh`, `scripts/emgtrainner-launcher.sh` | Instalan y lanzan el programa (backend + vista previa del frontend). | Makefile | humanos | **MEDIA**: al correr con `vite preview` faltan proxys (H-12). | `install.sh:L29-L41`; `scripts/emgtrainner-launcher.sh:L19-L26` |
| S-03 `scripts/doctor.sh`, `check-repo-contract.sh`, `99-emgtrainner-u2d2.rules` | Verifican el entorno y fijan la latencia del U2D2 en Linux. | — | Makefile, CI | **MEDIA**. | `scripts/check-repo-contract.sh:L1-L91` |
| S-04 `scripts/compare_sessions_vs_free.py` | Compara sesiones del protocolo contra movimiento libre. | — | manual | **BAJA**: pareja de `free_movement_recorder` sin uso. | `scripts/compare_sessions_vs_free.py:L1-L30` |
| S-05 `docker-compose.yml`, `backend/Dockerfile`, `frontend/Dockerfile` | Levantan base de datos, mensajería, backend y frontend en contenedores. | — | humanos | **BAJA** hoy: no funciona completo (H-13, H-14). | `docker-compose.yml:L1-L96` |
| S-06 `.github/workflows/ci.yml` | Corre contrato, pruebas del backend y compila el frontend en cada cambio. | — | GitHub | **ALTA** por la constitución (puerta de calidad). | `.github/workflows/ci.yml:L12-L69` |
| S-07 `.specify/`, `.claude/skills/` | Flujo de especificación guiada (Spec Kit). | — | equipo | **BAJA** respecto al producto. | `.specify/init-options.json` |
| S-08 `docs/` (5), `README.md`, `ANALISIS.md` | Documentación; **fuente no fiable**, ver cada discrepancia. | — | equipo | **BAJA**. | `docs/*.md` |
| S-09 `paper/` | Artículo académico (LaTeX + vista HTML). Habla de TinyML, que el código no implementa (ZO-R3). | — | — | **BAJA**. | `paper/emg_trainer.tex:L1-L3`, `L68`, `L95` |

---

## 3. (a) Diagrama de dependencias

### 3.1 Flujo de datos: sensor → backend → mano / espejo → frontend

```
 uMyo (BLE) x3
     │  BLE (anuncios)
     ▼
 ESP32  codigo_esp32/firmware/src/emgtrainner.ino   (¿o umyo_bridge? ver ZO-E1)
     │  USB-serial 921600 baud, texto "<emg1> <emg2> <emg3>"
     ▼
 core/serial/manager.py (SerialManager, excluye FTDI)
     ▼
 app/services/emg_service.py  (hilo _streaming_loop)           app/utils/umyo/* (parser binario)
     │   ├─► emg_cleaning (SignalCleaner) ──► latest_raw
     │   ├─► csv_service ──► storage/sessions/<paciente>/*.csv   [datos de pacientes]
     │   └─► websocket_manager ──► /v1/monitoring/sensor/ws/emg-stream  y  /ws/emg   (JWT)
     │                                          │
     │                                          ▼
     │                                  Frontend: EmgSerialPlotter, DoctorEMGChart (gráficos)
     │
     ├─► (A) ETIQUETA  POST /v1/monitoring/sensor/emg/label
     │        emg_service.set_current_label ─► hand_control_controller.execute_gesture
     │              ─► dynamixel_interface ─► U2D2 ─► MANO         ⚠ SIN e-stop (H-01)
     │
     └─► (B) ESPEJO  hand_mirror_service
              latest_raw ─► mirror_calibration ─► cierre proporcional
              ─► estop_service.assert_movement_allowed()  (L183 y L809)
              ─► dynamixel_interface.move_motors_sync_fast ─► U2D2 ─► MANO
              └─► gesture_recognition (Naive Bayes) ─► SOLO pantalla ("gesture"), NO mueve la mano

 (C) /hand/gesture, /hand/session/start  ─► HandService ─► estop ─► dynamixel_interface ─► MANO
     (sin consumidor en el frontend)

 Frontend ◄─ GET /hand/mirror/status (sondeo)  ◄─ _status_payload()
 Frontend ─► /hand/safety/{status,estop,reset} ─► core/safety/estop.py (en memoria, arranca ACTIVADO)

 Aprendizaje:  /learning/next-gesture/{paciente} ─► llc_service ─► lee storage/sessions   (SIN JWT, H-03)
 Sesión en vivo: Frontend stores/session.ts ◄──► /ws/live-session ◄──► live_session_manager   (SIN JWT, H-04)
```

### 3.2 Flujo de autenticación y roles

```
 LoginView ─► authService.login ─► POST /v1/users/login
                                      │ api/v1/users/users.py ─► AuthController.login (L91-L105)
                                      │    ─► JWTHandler.encode({user_id, role})   core/security/jwt.py
                                      ▼
                         token ─► localStorage (frontend/src/services/auth.service.ts)
 Cada petición HTTP:  axios (lib/api.ts) añade  Authorization: Bearer <token>
 Cada WebSocket:      lib/websocket.ts añade  ?token=<token>   (en la URL)
                                      ▼
 core/fastapi/middlewares/authentication.py  (AuthBackend decodifica y deja request.user = CurrentUser(id))
                                      ▼
 Dependencias por ruta:
   AuthenticationRequired  ──► 401 sin token         (sensor, hand, safety, mirror, storage, orders, microcontrollers, tasks)
   RequireDoctor/RequirePatient/RequireAdmin ──► 403 por rol (SOLO patients.py y users.py/doctors)
   ensure_owner ──► 403 si no es dueño              (SOLO orders, salvo /orders/pending)
   authenticate_websocket ──► cierra 1008           (/ws/emg y /ws/emg-stream)
   (ninguna)                                        (/learning/*, /ws/live-session, /v1/live-session/*, /v1/devices/*)
 Frontend: router/guards.ts (authGuard + roleGuard por meta.role)  →  solo experiencia de usuario
```

### 3.3 Dónde conviven los dos estilos de router

```
 core/server.py:init_routers  (L36-L43)
   ├─ include_router(api.router)  prefijo /v1  ◄── ESTILO LEGACY  api/v1/*
   │     └─ api/v1/__init__.py (L9-L20)
   │           ├─ monitoring (sensor, health)  /v1/monitoring/...
   │           ├─ tasks, users, patients, microcontrollers, storage
   │           ├─ app.routers.devices   /v1/devices/...   ◄── ESTILO NUEVO colgado bajo /v1
   │           └─ app.routers.orders    /v1/orders/...    ◄── ESTILO NUEVO colgado bajo /v1
   ├─ learning       /learning/...         ◄── ESTILO NUEVO en la RAÍZ
   ├─ websocket      /ws/emg
   ├─ hand           /hand/...
   ├─ hand_mirror    /hand/mirror/...
   ├─ safety         /hand/safety/...
   └─ live_session   /v1/live-session/{code}  (ruta escrita a mano con /v1) y /ws/live-session

 Consecuencias: el mismo prefijo /v1 se obtiene de dos maneras; el frontend necesita dos clientes
 (axios con baseURL /v1 y fetch con rutas absolutas); y PatientSessionView llama a /v1/learning
 (inexistente) mientras PatientFreeView llama a /learning (correcta).
```

---

## 4. (b) Tecnologías y versiones reales

**Convenciones**: *Declarada* = rango o pin en el fichero de dependencias. *Instalada* = versión en lockfile (frontend) o fijada con `==` (backend, **sin lockfile; no hay `.venv` en esta copia, por lo que no se pudo verificar lo realmente instalado**). *Usada* = importada por código del repositorio. Una tecnología citada solo en documentación y sin uso real va a las zonas oscuras, no a esta lista.

### 4.1 Backend (Python)

| Tecnología | Declarada | Instalada | Usada (evidencia) |
|---|---|---|---|
| Python | `3.11.9` (`backend/.python-version`); `python:3.11-slim` (Dockerfile); `3.11.9` (CI `ci.yml:L36`); raíz `.python-version` = `3.7.4` (**discrepa**, ZO-R1) | no verificable | sí |
| FastAPI | `==0.109.0` | pin | sí — `core/server.py:L4-L9` |
| Starlette | `==0.35.1` | pin | sí — `core/fastapi/middlewares/authentication.py:L3-L7` |
| Uvicorn | `==0.27.0` | pin | sí — `backend/main.py:L1` |
| Pydantic / pydantic-settings | `==2.5.3` / `==2.1.0` | pin | sí — `core/config.py:L3-L4` |
| SQLAlchemy (async) | `==2.0.25` | pin | sí — `core/database/session.py:L3-L10` |
| aiosqlite | `==0.20.0` | pin | sí, vía URL por defecto `sqlite+aiosqlite` — `core/config.py:L21` |
| python-jose (JWT) | `==3.3.0` | pin | sí — `core/security/jwt.py:L3` |
| passlib + bcrypt | `passlib==1.7.4`, `bcrypt==3.2.2` | pin | sí — `core/security/password.py:L1-L9` |
| dynamixel-sdk | `==3.7.31` | pin | sí — `app/core/dynamixel_interface.py:L5` |
| pyserial | `==3.5` | pin | sí — `core/serial/manager.py:L5-L6` |
| python-multipart | `==0.0.6` | pin | *(Inferido)* — requerido por `UploadFile` en `orders.py:L1` |
| email-validator | `==2.1.0.post1` | pin | *(Inferido)* — requerido por `EmailStr` en `schemas/requests/users.py` |
| redis / ujson | `redis==5.0.1`, `ujson==5.9.0` | pin | importados solo en `core/cache/redis_backend.py:L1-L8`; la caché no se inicializa (ZO-B1) |
| pytest / pytest-asyncio / httpx / faker | `9.1.1` / `1.4.0` / `0.27.2` / `40.36.0` (`requirements-dev.txt`) | pin | sí, solo pruebas |
| uv | `0.11.32` (`scripts/check-repo-contract.sh:L33`) | no verificable | sí, `Makefile:L19-L28` |

**Declaradas pero sin uso real en código**: `alembic==1.13.1`, `celery==5.3.6` (solo `worker/__init__.py`, sin tareas), `kombu`, `amqp`, `billiard` (dependencias de Celery), `orjson`, `jinja2`, `itsdangerous`, `watchfiles`, `httptools`, `websockets==12.0` (las usa uvicorn indirectamente *(Inferido)*). No hay `asyncpg` ni `psycopg` en `requirements.txt`. No hay numpy, scikit-learn ni ningún paquete de aprendizaje automático: el clasificador es Python puro (`app/services/gesture_classifier.py:L1-L49`).

### 4.2 Frontend (Node)

| Tecnología | Declarada | Instalada (`pnpm-lock.yaml`) | Usada (evidencia) |
|---|---|---|---|
| Node | `>=22 <23`; `.node-version` = `22.23.2`; CI `22.23.2`; Dockerfile `node:20-alpine` (**discrepa**, H-14) | n/a | sí |
| pnpm | `pnpm@11.17.0` (`packageManager`); `>=11 <12` | `lockfileVersion 9.0` | sí; CI `ci.yml:L57` |
| Vue | `^3.5.21` | `3.5.26` | sí — `main.ts` |
| vue-router | `^4.6.4` | `4.6.4` | sí — `router/index.ts:L1` (hash history) |
| Pinia | `^3.0.4` | `3.0.4` | sí — `stores/session.ts:L1` |
| axios | `^1.13.2` | `1.13.3` | sí — `lib/api.ts:L1` |
| lucide-vue-next | `^0.562.0` | `0.562.0` | sí — varias vistas |
| three | `^0.180.0` | `0.180.0` | sí — `views/test/TestView.vue` (con `GLTFLoader`) |
| @types/three | `0.185.0` (exacta) | `0.185.0` | solo tipos; **no coincide** con `three 0.180.0` |
| TypeScript | `6.0.3` | `6.0.3` | sí |
| Vite / @vitejs/plugin-vue | `^7.1.6` / `6.0.7` | `7.3.1` / `6.0.7` | sí — `vite.config.ts` |
| vue-tsc | `3.3.6` | `3.3.6` | sí — script `build` |
| ESLint + `@tresjs/eslint-config` | `^9.16.0` / `^1.1.0` | `9.39.2` / `1.5.1` | sí — `eslint.config.js:L1-L8` |
| @tresjs/core | `^5.0.0` | `5.2.1` | solo `TheExperience.vue` (huérfano) y `vite.config.ts:L4`, `L56-L58` |
| React 18.3.1 + Babel 7.29.0 (CDN) | solo en `frontend/EMGtrainner/index.html` | n/a | prototipo sin uso (ZO-F6) |
| IBM Plex / Instrument Serif (Google Fonts) | `style.css:L1` | n/a | sí |

**Declaradas sin uso real**: `@tresjs/cientos`, `three-stdlib` (ninguna importación en `src/` ni en config), `tailwindcss 4.1.18`, `tailwindcss-animate`, `autoprefixer`, `postcss` (no hay `tailwind.config.*`, `postcss.config.*` ni `@import "tailwindcss"` en `style.css`), `vite-plugin-glsl 1.5.5` (cargado en `vite.config.ts:L59`, pero no hay ningún fichero `.glsl`, `.vert` ni `.frag` en el repositorio). Hay un único lockfile (`pnpm-lock.yaml`).

### 4.3 Firmware

| Tecnología | Declarada | Instalada | Usada |
|---|---|---|---|
| PlatformIO platform `espressif32` | `@7.0.1` (`platformio.ini:L15`) | no verificable | sí |
| Placa | `esp32-s3-devkitc-1` (`L16`); framework Arduino | n/a | sí |
| ArduinoBLE | sin versión (`lib_deps = ArduinoBLE`, `L37-L38`) | no verificable | sí (`firmware`, `emgtrainner`, `hola`) |
| BLE nativo ESP32 (`BLEDevice.h`) | incluido en el core | n/a | `umyo_bridge`, `umyo_diag` |
| Baudrate | `921600` (`platformio.ini:L28-L29`) y `emg_service.py:L30` (`SerialManager(baudrate=921600)`) | coinciden | confirmado |

### 4.4 Infraestructura y CI

| Tecnología | Declarada | Usada |
|---|---|---|
| PostgreSQL | `postgres:15-alpine` en `docker-compose.yml:L5`; URL `postgresql+asyncpg://...` (`L48`) | **no funcionaría**: falta `asyncpg` (H-13); el CI y `.env.example` usan SQLite |
| Redis | `redis:7-alpine` (`L15`) | declarado; la caché no se activa (ZO-B1) |
| RabbitMQ | `rabbitmq:3-management-alpine` (`L20`) | solo sirve a Celery sin tareas (ZO-B1) |
| Nginx | `nginx:alpine` (`frontend/Dockerfile:L22`) | solo proxy de `/v1/` (H-12) |
| GitHub Actions | `actions/checkout@v4`, `setup-python@v5`, `pnpm/action-setup@v4`, `setup-node@v4` (`ci.yml`) | sí; `TEST_POSTGRES_URL=sqlite+aiosqlite:///./test.db` (`ci.yml:L30`) |
| Docker Compose | `version: "3.8"` | `version` es un campo obsoleto *(Inferido)* |

---

## 5. (c) Zonas oscuras y hallazgos

### 5.1 Hallazgos de la constitución (se registran, **no se corrigen**)

Severidad: **A** = puede dañar al paciente o al hardware; **B** = expone datos o permisos; **C** = funcional/entorno.

| ID | Sev. | Hallazgo | Evidencia | Principio | Sugerencia |
|---|---|---|---|---|---|
| H-01 | A | La ruta por etiqueta mueve la mano **sin consultar el e-stop**. `POST /v1/monitoring/sensor/emg/label` → `set_current_label` → hilo `_move_hand` → `execute_gesture` del controlador. Ni `emg_service.py` ni `hand_control_controller.py` mencionan `estop` (búsqueda sin coincidencias). Las otras vías sí lo consultan. El frontend la usa. | `backend/api/v1/monitoring/sensor.py:L91-L95`; `app/services/emg_service.py:L126-L176`; `app/services/hand_control_controller.py:L65-L93`; contraste `app/services/hand_service.py:L120` | I | Completar: decidir si `emg/label` debe respetar el e-stop; preguntar al equipo. |
| H-02 | B | Las rutas de mano, e-stop, espejo, sensor y configuración de hardware exigen JWT pero **no rol**. Un paciente autenticado puede **liberar el e-stop** y mover la mano. `RequireDoctor/RequirePatient` solo se usan en `patients.py` y `users.py`. | `app/routers/safety.py:L14-L18`; `app/routers/hand.py:L18-L22`; `app/routers/hand_mirror.py:L9-L13`; `core/fastapi/dependencies/role.py:L150-L152` (usos: grafo `USEDBY`) | V, I | Completar: aplicar rol en backend. |
| H-03 | B | `GET /learning/next-gesture/{paciente}` **sin JWT**. Lee datos de sesiones de ese paciente por nombre. | `app/routers/learning.py:L4-L19`; `app/services/llc_service.py:L10-L14` | IV | Completar. |
| H-04 | B | `/ws/live-session` y `/v1/live-session/{code}` **sin JWT**; el rol (`doctor`/`patient`) lo elige el cliente en la URL. El snapshot incluye `patientName`. La seguridad depende del código de sala (longitud: **SUPOSICIÓN**, ver preguntas). | `app/routers/live_session.py:L13-L37`; `app/services/live_session_manager.py:L116-L123`; `frontend/src/stores/session.ts:L19-L42` | IV, V | Completar. |
| H-05 | C | `GET /v1/devices/{id}/status` sin JWT; el latido se valida con `api_key` en el caso de uso. Solo telemetría del equipo. | `app/routers/devices.py:L36-L46`; `core/use_cases/record_heartbeat.py:L21` | IV | Documentar. |
| H-06 | B | `GET /v1/orders/pending?device_id=` devuelve la orden pendiente de un dispositivo a cualquier usuario autenticado, sin comprobar propiedad. El resto de órdenes sí exige dueño. **`docs/data-governance.md:L38-L40` dice que no hay ownership; el código ya lo aplica a órdenes** (discrepancia). | `app/routers/orders.py:L51-L60` vs `L30-L36` | IV | Completar y actualizar el documento. |
| H-07 | B | `GET /v1/storage/sessions` lista y descarga **todas** las grabaciones a cualquier usuario autenticado, incluido un paciente. El filtro por rol existe solo en el router del frontend. Coincide con la brecha ya registrada en `docs/data-governance.md:L38-L40`. | `api/v1/storage/router.py:L11-L29`; `frontend/src/router/index.ts:L68-L73` | IV, V | Completar. |
| H-08 | A | `lock_motor` habilita torque y manda una posición **sin límite de corriente ni vigilancia**; `move_motor_safe` no recorta el ángulo al rango del motor. Los scripts manuales envían ángulos fijos sin consultar el perfil. | `app/core/dynamixel_interface.py:L254-L288`, `L398-L401`; `tests/hand/test_move_motor.py:L4-L27` | I | Completar. |
| H-09 | A | `HandService` y `EMGDataService` abren cada uno su propia `DynamixelInterface` sobre el puerto de la mano; `emg_service` la abre **al importarse** (`EMGDataService()` llama a `connect_hand()`, que escanea motores; no habilita torque). Efecto de dos dueños del mismo puerto: **SUPOSICIÓN**. | `app/services/emg_service.py:L81`, `L580`; `app/services/hand_service.py:L45-L54`, `L86-L94` | I | Preguntar. |
| H-10 | A | **Defecto del motor 3 del pulgar sin reflejo en el código.** `Eleven_DOF_Right` declara el motor 3 con rango 0°–45°, ángulo base 0°, 0.8 A y `locked=False`; `initialize_hand_profile` lo configura como motor libre (activa torque con ese límite de corriente). La medición documentada indica 1.7° de recorrido y retorno a −14.7°. Además, la lista `locked_motors` **no la lee ninguna lógica**: lo que bloquea es el campo `locked` de cada `MotorConfig`; así, lo que advierte `docs/motion-table.md:L63-L68` ("no lista el motor 3 en `locked_motors`") no tiene el efecto descrito. | `hand_profiles.py:L25`, `L53`, `L62`, `L100`, `L154`; `hand_control_controller.py:L7-L13`; búsqueda de `locked_motors` en `app/`: solo `hand_features_models.py:L28` | I, II | Preguntar al equipo; **no ocultar** el defecto. |
| H-11 | C | `PatientSessionView` llama a `/v1/learning/next-gesture/...` (ruta inexistente: el router está en `/learning`) y sin token. Siempre cae al gesto aleatorio. | `frontend/src/views/patient/PatientSessionView.vue:L153`; `app/routers/learning.py:L4-L7`; correcta: `PatientFreeView.vue:L102-L105` | — | Completar. |
| H-12 | C | El modo "programa instalado" (`vite preview`) solo reenvía `/v1` y `/learning`; faltan `/hand` (e-stop, espejo) y `/ws` (sesión en vivo). Nginx solo reenvía `/v1/`. *(Inferido)*: en esos modos fallan el e-stop de pantalla, el espejo y la sesión supervisada. | `frontend/vite.config.ts:L15-L37` (dev completo) vs `L42-L54` (preview); `frontend/nginx.conf:L13-L17`; `services/safety.service.ts:L30-L40`; `stores/session.ts:L51` | V | Completar. |
| H-13 | C | `docker-compose` define `postgresql+asyncpg://` pero `requirements.txt` no incluye `asyncpg`: el backend en contenedor no podría conectarse *(Inferido: falla al crear el motor)*. | `docker-compose.yml:L48`; `backend/requirements.txt`; `core/database/session.py:L19-L22` | VI | Completar o eliminar. |
| H-14 | C | Contenedores y entorno no respetan el toolchain fijado: `node:20-alpine` frente a `>=22 <23`, `npm install -g pnpm` sin versión, `python:3.11-slim` sin `3.11.9`, raíz con `.python-version` `3.7.4`. | `frontend/Dockerfile:L2-L5`; `backend/Dockerfile:L1`; `.python-version:L1` | VI | Completar. |
| H-15 | C | `@types/three@0.185.0` frente a `three@0.180.0`. | `frontend/package.json:L25`, `L33`; `pnpm-lock.yaml` | VI | Documentar. |

**Cumplimientos observados** (no son hallazgos): el e-stop arranca activado (`estop.py:L23-L26`); un error al leer corriente corta el torque antes de lanzar la excepción (`dynamixel_interface.py:L268-L276`); la sobrecorriente exige 3 muestras consecutivas y no reintenta (`L277-L286`); el arranque falla en producción con `SECRET_KEY` por defecto (`config.py:L35-L44`); los WebSockets de EMG exigen JWT (`websocket_auth.py:L29-L48`); las subidas tienen límite de 25 MB y SHA-256 (`upload_csv.py:L13`, `L83`); las cuentas de médico no se crean por registro público (`users.py:L34-L69`); `backend/storage/**` está en `.gitignore` y solo se versiona su `README.md` (`.gitignore:L43-L45`).

### 5.2 Zonas oscuras

Cada ítem: qué es · evidencia · por qué no encaja · sugerencia.

#### Backend

| ID | Qué es | Evidencia | Por qué no encaja | Sugerencia |
|---|---|---|---|---|
| ZO-B1 | **Alembic, Celery/RabbitMQ y caché Redis**: declarados, sin uso. Alembic: ningún `import alembic`, ni carpeta ni `.ini`; solo un comentario. Celery: solo `worker/__init__.py`, y su `task_routes` apunta a `worker.celery_worker.test_celery`, módulo que no existe. Redis: `init_cache()` hace `pass` y su llamada está comentada. | `core/server.py:L55-L62`, `L120-L122`, `L138`; `worker/__init__.py:L12`; `README.md:L18-L20` (hipótesis) | El README los presenta como parte del sistema; el código los contradice (también `ANALISIS.md:L106`, `L118`). El esquema se crea con `create_all` y un parche manual. | Documentar como "no activos" o eliminar; **preguntar al equipo**. |
| ZO-B2 | `hand_safety_manager.py` (`SafetyManager.emergency_stop`) | `app/services/hand_safety_manager.py:L1-L7`; ningún importador | Por nombre es seguridad de la mano (ALTA), pero no está conectado; el apagado real vive en el e-stop. | Preguntar: ¿se eliminará o se conectará? |
| ZO-B3 | **Dos pilas de control de la mano muertas**: `hand_realtime_{manager,mock,serial,udp,planner}` y `hand_features_controller` + `hand_gesture_library` + `hand_motor_gateway` + `hand_motor_feedback` + `hand_group_motion`. `hand_motor_gateway` redefine `DynamixelInterface`; `hand_realtime_serial` abre un puerto. | `hand_realtime_manager.py:L1-L25`; `hand_motor_gateway.py:L1-L8`; `hand_features_controller.py:L7-L8`; grafo `USEDBY: -` | Código paralelo sin ruta que lo llame. Si se reactiva, evade límites y e-stop. | Eliminar o documentar como archivado. |
| ZO-B4 | Endpoints sin consumidor en el frontend: `/hand/initialize`, `/hand/gesture`, `/hand/session/start`, `/hand/status`, `/hand/profiles`, `/hand/gestures`; `/v1/monitoring/sensor/emg/{sample,disconnect}`; `/v1/devices/*`; `/v1/orders/{id}/upload` y `/csv`; `/v1/users/doctors`; `/v1/tasks/*`. | Búsqueda en `frontend/src` sin resultados | Son movimiento real o carga de datos sin pantalla que los use (probablemente para otros clientes o pruebas). | Preguntar quién los consume. |
| ZO-B5 | **`tasks`** (router, controlador, repositorio, modelo, esquemas): residuo de plantilla; el servidor se titula "FastAPI Boilerplate". | `core/server.py:L127-L128`; `api/v1/tasks/tasks.py` | No tiene función clínica. | Eliminar. |
| ZO-B6 | Dos WebSockets de EMG con el mismo cometido: `/ws/emg` y `/v1/monitoring/sensor/ws/emg-stream`. El frontend usa solo el segundo. | `app/routers/websocket.py:L7-L22`; `api/v1/monitoring/sensor.py:L12-L38`; `DoctorEMGChart.vue:L9` | Duplicado. | Documentar o eliminar `/ws/emg`. |
| ZO-B7 | `free_movement_recorder.py` + `scripts/compare_sessions_vs_free.py` | grafo `USEDBY: -`; solo su prueba lo carga (con `importlib`) | La grabación libre no se invoca desde ningún servicio. | Preguntar. |
| ZO-B8 | Modelos `Recording`, y `Order`/`Device`/`DataFile`+`use_cases` de órdenes: `Recording` sin uso; las órdenes sí tienen router, pero no consumidor en el frontend salvo `create/get/pending/start/finish`. | `app/models/recording.py:L1-L12`; `frontend/src/services/patient.service.ts:L52-L79` | Funcionalidad a medias. | Preguntar. |
| ZO-B9 | `data/doctors_seed.json`: contiene datos y contraseñas de médicos versionados. **No se leyó su contenido** para no exponerlo. | `backend/data/doctors_seed.json` | Posible exposición de credenciales en Git. | **SUPOSICIÓN**: confirmar si son datos de ejemplo. |
| ZO-B10 | `backend/notebook/analysis.ipynb` | no se pudo abrir con el intérprete disponible (pyenv sin la versión de la raíz) | Sin usar ni documentado. | Preguntar. |
| ZO-B11 | `tests/hand/`: mezcla de pruebas pytest con dobles (`test_identify`, `test_inventory`, `test_overcurrent_safety`, `test_port_discovery`) y **scripts de hardware** que no son pruebas aunque se llaman `test_*.py` (`test_move_motor`, `test_scan`, `test_single_motor`) o no (`grip_test`, `identify_motors`, `inventory_scan`). No definen funciones `test_*`, por lo que pytest no las ejecuta. | `tests/hand/test_move_motor.py:L7-L33`; `test_identify.py:L5`; `Makefile:L117` | Nombres engañosos; hay riesgo si alguien los renombra. | Documentar o mover a `scripts/`. |
| ZO-B12 | `llc_service`, `calibration_study`, `mirror_calibration`: sí están conectados (`learning`, `hand_mirror_service`); el nombre `llc` y la sigla "LLC/TLC" no se explican en el código. | `app/services/llc_service.py:L6-L173`; `frontend/src/lib/constants.ts:L1` | La sigla no está definida en el código. | Documentar. |
| ZO-B13 | Persistencia en ficheros locales: `backend/fastapi.db`, `backend/hardware_config.json` El estado del e-stop vive solo en memoria (se pierde al reiniciar y arranca activado). | `.gitignore:L51-L52`; `core/safety/estop.py:L20-L26` | El estado de seguridad no se conserva entre reinicios. Es coherente con fail-closed. | Documentar. |

#### Frontend

| ID | Qué es | Evidencia | Por qué no encaja | Sugerencia |
|---|---|---|---|---|
| ZO-F1 | **20 ficheros vacíos tracked en el frontend** (layouts x3, stores x3, `session.service.ts`, `types/protocol.ts`, `ModeIndicator`, `EMGMonitor`, `EMGSignalChart`, `GesturePrediction`, `SessionEvents`, `SessionSummary`, `SessionCodeInput`, `HandVisualization` y los 5 duplicados de ZO-F2) y 2 en el backend (`train_model.py`, `test_model.py`). | lista de `git ls-files` con tamaño 0 | Estructura planeada que no se implementó. | Eliminar. |
| ZO-F2 | **Componentes con el mismo nombre en dos carpetas**: `GestureComparisonChart` y `PatientProgressChart` (`charts/` 0 L vs `dashboard/` 82 L y 79 L), `ConfusionMatrix` (`gesture/` 0 L vs `ai/` 83 L), `GestureProgress` (`gesture/` 0 L vs `patient/` 84 L). La versión con contenido es la que se usa. | grafo de imports | Duplicados vacíos que confunden. | Eliminar los vacíos. |
| ZO-F3 | `TheExperience.vue` (escena TresJS) y `components/home/card_home.vue` + `types/home.ts`: sin importadores. | grafo `USEDBY: -` | Plantilla y componente huérfanos. | Eliminar. |
| ZO-F4 | `/patients` y `/patients/:id` existen en el router pero nada en la interfaz enlaza a ellos. | `router/index.ts:L56-L67`; búsqueda de `/patients` | Funcionalidad a medias. | Preguntar. |
| ZO-F5 | `AiConsoleView` y sus componentes (`ModelVersions`, `ConfusionMatrix`, `GestureDistribution`, `MetricsChart`) no llaman a ningún endpoint; los datos son *(Inferido)* estáticos. | búsqueda de `fetch`/`api.` en `components/ai` sin resultados | "Consola de IA" sin datos reales mientras el modelo real vive en `storage/models/` y no tiene API. | Preguntar. |
| ZO-F6 | **`frontend/EMGtrainner/`**: prototipo React por CDN (621+615+342+297+120+57 líneas JSX, 549 de CSS) y 9 capturas PNG en `uploads/`. Ningún fichero del repositorio lo referencia; las capturas no se citan en los `.jsx` (búsqueda de "uploads" sin resultados). *(Inferido)*: el frontend Vue conserva la marca "EMGtrainner" y las mismas tipografías (IBM Plex, Instrument Serif), lo que sugiere que el prototipo fue la maqueta de origen (`frontend/src/components/common/AppSidebar.vue:L71`, `frontend/src/style.css:L1`, `frontend/EMGtrainner/index.html:L9-L10`). | `frontend/EMGtrainner/index.html:L9-L21`; búsquedas | Maqueta de diseño que no ejecuta nada del producto. | Archivar fuera de `frontend/` o eliminar; preguntar. |
| ZO-F7 | **`lib/demo.ts`** (modo demo): simula sensores; se activa por variable de entorno o `localStorage`. | `lib/demo.ts:L1-L51` | Útil, pero una sesión simulada podría confundirse con real si falla el distintivo. | Documentar. |
| ZO-F8 | **`stores/session.ts` vs `session.store.ts`**: el primero tiene 442 líneas y se usa; el segundo es un fichero vacío con nombre convencional. Los tres `*.store.ts` vacíos sugieren una convención de nombres no aplicada. | grafo | Convención dividida. | Eliminar los vacíos. |
| ZO-F9 | **TresJS / three.js**: el README dice que se usan para la visualización 3D de la mano. Realidad: `three` solo se usa en `TestView` (modelo del ESP32, `GLTFLoader`); la mano se dibuja con SVG (`PatientHandVisualization.vue`); `@tresjs/*` solo en el componente huérfano. | `README.md:L12` (hipótesis); `TestView.vue`; grafo | La documentación contradice el código. | Corregir el README. |
| ZO-F10 | **Tailwind, `tailwindcss-animate`, `postcss`, `autoprefixer`, `vite-plugin-glsl`, `@tresjs/cientos`, `three-stdlib`**: dependencias sin uso. | ver 4.2 | Peso y superficie innecesarios. | Eliminar (constitución VII). |

#### Firmware

| ID | Qué es | Evidencia | Por qué no encaja | Sugerencia |
|---|---|---|---|---|
| ZO-E1 | **¿Cuál es el firmware vigente?** `firmware/` (PlatformIO, ArduinoBLE, S3) y `emgtrainner/` (mismo sketch, mismas librerías) son **idénticos**. `umyo_bridge/` explica que ArduinoBLE **falla al arrancar en el ESP32-S3** (`Guru Meditation Error`) y ofrece la versión BLE nativa. Pero `platformio.ini` compila precisamente el sketch de ArduinoBLE para `esp32-s3-devkitc-1`. `hola/` es el ejemplo del proveedor. `umyo_diag/` es herramienta de diagnóstico. `emgtrainner/`, `firmware/`, `umyo_bridge/` y `umyo_diag/` tienen su último commit en `4115b61` (2026-11-01); `hola/` en `6910501` (2026-02-03). | `platformio.ini:L14-L16`; `umyo_bridge.ino:L1-L45`; `cmp` entre `emgtrainner/*`, `hola/*` y `firmware/lib/uMyo_BLE/*` | Hay una contradicción documentada: el proyecto "oficial" apunta a una combinación que el propio equipo reporta como inestable. | **Preguntar al equipo**: qué placa se usa y cuál sketch está cargado. |
| ZO-E2 | `quat_math` y `uMyo_BLE` copiados en tres carpetas (`emgtrainner/`, `hola/`, `firmware/lib/uMyo_BLE/`), idénticos byte a byte. A su vez, `backend/app/utils/umyo/quat_math.py` es un cuarto port en Python. | `cmp` | Duplicación sin fuente única. | Dejar una sola copia (la de `firmware/lib`). |

#### Raíz y apoyo

| ID | Qué es | Evidencia | Por qué no encaja | Sugerencia |
|---|---|---|---|---|
| ZO-R1 | **`.python-version` raíz = `3.7.4`** frente a `backend/.python-version` = `3.11.9`. Con pyenv, ejecutar Python en la raíz falla si 3.7.4 no está instalada (ocurrió durante esta exploración). Python 3.7 no soporta el código del backend. | `.python-version:L1`; `backend/.python-version:L1` | Pin contradictorio. | Eliminar el de la raíz. |
| ZO-R2 | `Componentes_planos` (51 bytes, texto sin planos) y `Circuito Eléctrico Omnihand.pdf` (1 página, sin referencias desde el código). | raíz | Documentación de hardware suelta sin enlazar. | Mover a `docs/hardware/` y documentar. |
| ZO-R3 | **`paper/`**: el artículo habla de plataforma **TinyML** y de `Celery` con un "pipeline de entrenamiento de modelos TinyML". El código no incluye TinyML, TensorFlow ni cuantización; el clasificador es Naive Bayes en Python puro en el backend. | `paper/emg_trainer.tex:L68`, `L95`; `gesture_classifier.py:L1-L49` | El texto no describe el sistema real. | Revisar el artículo o aclarar que es una visión futura. |
| ZO-R4 | **Convención de idioma**: la mayoría de comentarios, docstrings y mensajes están en español, pero hay mucho código en inglés (incluso docstrings de seguridad). | `core/safety/estop.py:L1-L6` | Principio VIII indica español para todo. | Documentar la política. |
| ZO-R5 | `docs/SPEC_KIT.md`, `.claude/skills/*`, `.specify/*`: infraestructura de flujo de trabajo, no del producto. | `.specify/init-options.json` | No encaja en el mapa del sistema. | Mantener aparte. |
| ZO-R6 | `Makefile` y `install.sh` asumen Linux/macOS (`.venv/bin/python`); el equipo trabaja también en Windows (consta en `docs/hardware-inventory.md:L125`, documental) y `doctor.sh` no corre allí. | `Makefile:L51`, `L111`, `L117` | `make verify` no es ejecutable tal cual en Windows. | Documentar. |

---

## 6. Preguntas de aclaración (SUPOSICIONES)

1. **H-01**: ¿Es intencional que `POST /v1/monitoring/sensor/emg/label` mueva la mano sin pasar por el e-stop? ¿Debe respetarlo?
2. **H-02**: ¿Un paciente debe poder liberar el e-stop o configurar los puertos? **SUPOSICIÓN**: que no.
3. **H-04**: ¿Qué longitud y alfabeto tiene el código de sala (`CODE_LENGTH`, `CODE_ALPHABET`)? No se leyeron esas constantes; la fortaleza del código como único control es **SUPOSICIÓN**.
4. **H-09**: ¿Dos instancias de `DynamixelInterface` sobre el mismo puerto (una en `HandService` y otra en `EMGDataService`) pueden quedar abiertas a la vez en la práctica?
5. **H-10**: Motor 3 del pulgar: ¿se liberará mecánicamente, se bloqueará o se excluirá del perfil? Hoy el perfil lo trata como móvil de 0° a 45° con 0.8 A.
6. **ZO-E1**: ¿Cuál sketch está cargado en el ESP32 real y en qué placa (S3 u otra)? ¿Se compila el de `firmware/` o `umyo_bridge/`?
7. **ZO-B1**: ¿Se piensa usar Alembic, Celery/RabbitMQ y Redis, o se retiran?
8. **ZO-B4**: ¿Quién consume `/hand/gesture`, `/hand/session/start`, `/v1/devices/*`, `/v1/orders/{id}/upload`?
9. **ZO-B9**: ¿`doctors_seed.json` contiene datos de ejemplo o credenciales reales?
10. **ZO-F5**: ¿La Consola de IA debería leer el modelo de `storage/models/`?
11. **ZO-F6**: ¿El prototipo `frontend/EMGtrainner/` se archiva o se elimina?
12. **ZO-R3**: ¿El artículo (`paper/`) describe un plan futuro (TinyML) o el sistema actual?
13. **Documental, no verificado**: las medidas del 2026-08-20 (IDs 1–11 responden, modelo XL330-M288-T, recorridos medidos) provienen de `docs/hardware-inventory.md` y `docs/motion-table.md`; esta exploración **no pudo comprobarlas** porque no se tocó el hardware.
14. **Versiones instaladas del backend**: no hay `.venv` ni lockfile; **SUPOSICIÓN** de que lo instalado coincide con `requirements.txt`.
15. Qué significan **TLC** y **LLC** (`frontend/src/lib/constants.ts:L1`); `llc_service` menciona "índice de separabilidad".

---

## 7. Cifras finales

- Ficheros inventariados con `git ls-files` (sin `backend/storage/`): **434**.
- Módulos mapeados (filas de las tablas de la sección 2): **131** (75 backend, 37 frontend, 5 firmware, 5 elementos de hardware, 9 material de apoyo).
- Hallazgos de la constitución: **15** (H-01 a H-15).
- Zonas oscuras: **31** (ZO-B1 a ZO-B13, ZO-F1 a ZO-F10, ZO-E1, ZO-E2, ZO-R1 a ZO-R6).
