# Prompt de reconocimiento del sistema (000-reconocimiento)

Explora el proyecto EMGTRAINNER (raíz del repo) y genera
specs/000-reconocimiento/mapa-sistema.md con el mapa del sistema.
La carpeta specs/ no existe todavía: créala. Es un trabajo de solo lectura
sobre el código; el único fichero que se escribe es ese. No ejecutes nada
que mueva hardware, abra puertos seriales ni toque backend/storage/.

## Contexto del proyecto
Plataforma de rehabilitación neuromuscular con cuatro bloques físicos:
  - backend/        API FastAPI (Python)
  - frontend/       Vue 3 + TypeScript (src/) y un prototipo JSX en frontend/EMGtrainner/
  - codigo_esp32/   firmware/sketches del sensor sEMG (uMyo + ESP32)
  - hardware        mano robótica Omnihand sobre bus Dynamixel/U2D2
Y material de apoyo: scripts/, docs/, paper/, .specify/, .github/, Makefile,
docker-compose.yml, install.sh.

## Qué documentar
Para cada módulo o fichero relevante, agrupa por bloque y por capa
(backend: api/v1, app/routers, app/controllers, app/services, app/repositories,
app/models, app/schemas, app/core, app/utils, core/*; frontend: views,
components por rol, stores, services, lib, router, layouts; firmware:
cada carpeta de codigo_esp32/). Para cada uno:

1. Responsabilidad en UNA frase de negocio, no técnica.
   Correcto:   "Decide si la mano puede seguir moviéndose o debe apagarse
                para no lastimar al paciente."
   Incorrecto: "Singleton que gestiona el torque de los motores Dynamixel."
   Escríbela pensando en quien dirige la clínica, no en quien programa.
2. Dependencias: de qué otros módulos depende y quién depende de él
   (verificado con imports/grep, no por intuición).
3. Criticidad para el negocio (alta/media/baja) con justificación.
   Criterio mínimo: es ALTA todo lo que, si falla, puede dañar a un
   paciente o al hardware (seguridad de la mano: core/safety/,
   hand_safety_manager, hand_motor_*, dynamixel_interface, hardware_config),
   exponer datos de pacientes (core/security/, core/fastapi/dependencies/,
   rutas de storage, upload_csv) o impedir toda sesión (auth, live_session,
   websocket, adquisición EMG). Justifica las demás con el mismo criterio.

## Secciones finales obligatorias
(a) Diagrama de dependencias en texto (ASCII), mostrando como mínimo los flujos:
    sensor ESP32 → backend (EMG) → clasificador de gestos → mano / modo espejo
    → frontend, y el flujo de autenticación/roles. Indica dónde conviven los
    dos estilos de router (api/v1 legacy vs app/routers).
(b) Tecnologías y versiones REALES, deducidas del código y de estos ficheros:
      backend/requirements.txt, backend/requirements-dev.txt,
      backend/.python-version, .python-version,
      frontend/package.json, frontend/pnpm-lock.yaml, frontend/.node-version,
      codigo_esp32/firmware/platformio.ini,
      docker-compose.yml, backend/Dockerfile, frontend/Dockerfile,
      .github/workflows/ci.yml, Makefile.
    Distingue versión declarada (rango/pin) de versión instalada (lockfile) y
    usada (imports reales). Una tecnología que solo aparece en la
    documentación NO entra en la lista: va a "Zonas oscuras" si no hay uso real.
(c) "Zonas oscuras": todo lo que exista y no encaje en el mapa.

## Fuentes NO fiables (contrastar siempre con el código)
README.md, ANALISIS.md, docs/*.md, frontend/README.md, backend/storage/README.md,
paper/*, comentarios y docstrings. Úsalos solo como hipótesis; si el código
los contradice, gana el código y la discrepancia se anota en "Zonas oscuras".
(.specify/memory/constitution.md es la norma del proyecto, no una descripción
del sistema: no la uses como prueba de que algo existe.)

## Candidatos a revisar en "Zonas oscuras" (hipótesis, verifícalas una por una)
  - Tecnologías citadas en README pero de uso dudoso: Alembic, Celery/Redis
    (backend/worker/ y backend/app/integrations/ parecen casi vacíos),
    PostgreSQL vs SQLite, TresJS/three.js.
  - Backend: api/v1/tasks/train_model.py y test_model.py, app/models/order.py
    y use_cases/* sin router que los llame, hand_realtime_mock/serial/udp,
    llc_service, calibration_study, backend/notebook/analysis.ipynb,
    seed_*.py, scripts/*.py.
  - Frontend: componentes con el mismo nombre en dos carpetas
    (GestureProgress, ConfusionMatrix, GestureComparisonChart,
    PatientProgressChart), stores/session.ts vs session.store.ts,
    vistas/rutas sin enlazar desde router/index.ts, lib/demo.ts, y todo
    frontend/EMGtrainner/ (prototipo JSX con uploads/*.png ¿se usa o es residuo?).
  - Firmware: codigo_esp32/ contiene emgtrainner/, firmware/, hola/,
    umyo_bridge/, umyo_diag/ con copias de uMyo_BLE y quat_math: indica cuál
    es el firmware vigente y cuáles son duplicados o pruebas.
  - Backend/tests/hand/*: scripts de hardware que no son pruebas pytest.
  - Raíz: "Circuito Eléctrico Omnihand.pdf", "Componentes_planos" (51 bytes),
    paper/, diferencias entre .python-version raíz y backend/.
  - Funcionalidades a medias: endpoints sin consumidor en el frontend,
    servicios del frontend sin vista, TODO/FIXME/NotImplemented.
Para cada hallazgo indica: qué es, evidencia, por qué no encaja y una
sugerencia (eliminar / documentar / completar / preguntar al equipo).

## Constitución aplicable (.specify/memory/constitution.md)
  - II. Evidencia sobre suposición: TODA afirmación lleva evidencia con el
    formato `ruta/fichero.py:L10-L25`. Lo no verificado se marca
    **SUPOSICIÓN** y se lista al final como "Preguntas de aclaración".
    Separa "Confirmado" de "Inferido". Los defectos conocidos (p. ej. el
    motor 3 del pulgar trabado) se registran tal cual, sin maquillar.
  - VIII. Idioma: todo en español latinoamericano, sin giros de España.
  - I y IV: si ves código que viole fail-closed de la mano o exponga
    datos de pacientes sin JWT, anótalo como hallazgo; no lo corrijas.

## Método y entregable
  1. Inventario: lista de ficheros con git ls-files (no node_modules, .git ni
     datos de backend/storage/).
  2. Para cada bloque, lee los ficheros reales; construye el grafo de imports
     con grep (Python: `^from|^import`; TS/Vue: `import .* from`).
  3. Si el volumen lo justifica, reparte la exploración por bloque
     (backend / frontend / firmware+scripts+docs) y consolida tú el resultado.
  4. Estructura del .md: Resumen ejecutivo → Mapa por bloque (tabla:
     Módulo | Responsabilidad de negocio | Depende de | Lo usan | Criticidad y
     justificación | Evidencia) → (a) Diagrama → (b) Tecnologías →
     (c) Zonas oscuras → Preguntas de aclaración.
  5. No modifiques código, configuración ni la constitución (que tiene
     cambios sin commitear). Al terminar, informa: ruta del fichero, nº de
     módulos mapeados, nº de zonas oscuras y las 3 mayores incertidumbres.
