<!--
Informe de Impacto de Sincronización (temporal; eliminar antes de confirmar el commit)
- Cambio de versión: (plantilla sin completar) → 1.0.0
- Principios modificados: ninguno renombrado; todos los marcadores de la plantilla se completaron
  por primera vez (8 principios en lugar de 5, según lo pedido).
- Secciones agregadas: Restricciones de Hardware y Stack; Flujo de Trabajo de Desarrollo.
- Secciones eliminadas: ninguna.
- Pendientes diferidos: ninguno. RATIFICATION_DATE se fijó en la fecha de adopción (2026-11-28).
- Plantillas dependientes: se leen en tiempo de ejecución; no se modificaron aquí.
-->
# Constitución de EMGTRAINNER

EMGTRAINNER es un sistema de rehabilitación neuromuscular. Sensores sEMG de superficie (uMyo +
ESP32) alimentan un backend FastAPI que clasifica gestos y controla una mano robótica Omnihand
física (motores Dynamixel XL330 sobre un bus U2D2). Médicos y pacientes lo operan mediante una
aplicación web en Vue 3. El sistema maneja datos relacionados con la salud y mueve hardware que
está en contacto con personas; por eso las reglas de esta constitución prevalecen sobre la
comodidad, la velocidad de entrega y las preferencias de estilo.

## Principios Fundamentales

### I. Seguridad ante todo: hardware y pacientes (INNEGOCIABLE)

El código que mueve la mano MUST fallar de forma segura (fail-closed):

- El torque MUST habilitarse únicamente mediante métodos explícitos de movimiento o de
  configuración. El inventario y los escaneos MUST NOT habilitar torque ni escribir registros.
- Todo objetivo de posición MUST limitarse (clamp) a los límites del perfil del motor, y cada
  motor MUST tener un límite de corriente configurado antes de recibir su primer movimiento.
- Un error al leer telemetría MUST deshabilitar el torque del motor afectado antes de lanzar la
  excepción.
- La sobrecorriente es una parada obligatoria: MUST NOT reintentarse en un bucle ni
  "reintentar hasta que pase".
- Ante un estado incierto (comunicación perdida, lectura inconsistente, excepción no prevista),
  el sistema MUST apagar la mano (torque deshabilitado).

**Justificación**: una mano robótica en contacto con un paciente puede causar daño físico; un
fallo debe resultar en inmovilidad, nunca en movimiento no controlado.

### II. Evidencia sobre suposición

Toda afirmación sobre el sistema o el hardware MUST respaldarse con evidencia: archivo y líneas
de código, una prueba, una medición en el dispositivo real, o una decisión del equipo con nombre
y fecha.

- Lo no verificado MUST marcarse como **SUPOSICIÓN** y convertirse en una pregunta de aclaración.
- La documentación MUST separar lo "confirmado" de lo "inferido".
- Los defectos conocidos (por ejemplo, el motor 3 del pulgar trabado) MUST registrarse tal como
  son; MUST NOT ocultarse ni maquillarse.

**Justificación**: en un sistema físico con pacientes, una suposición no verificada se convierte
en un riesgo. Registrar lo que sabemos y lo que no, evita decisiones basadas en certezas falsas.

### III. Calidad con pruebas primero (INNEGOCIABLE)

Todo cambio de comportamiento MUST empezar con una prueba que falle (rojo → verde → refactor).

- Backend: `pytest`. Frontend: `vue-tsc` y build de producción.
- Una tarea NO está terminada hasta que `make verify` y el CI pasen.
- Las pruebas MUST NOT mover hardware real ni usar datos reales de pacientes; el hardware se
  sustituye por dobles de prueba y los datos por fixtures sintéticos.

**Justificación**: las pruebas primero son la única forma segura de verificar la lógica de
seguridad sin exponer a una persona ni a la mano a un comportamiento no probado.

### IV. Protección de datos de pacientes

- `backend/storage/` MUST NOT versionarse jamás.
- Solo se permiten fixtures sintéticos o con consentimiento documentado.
- Los endpoints de sensores, mano y archivos MUST exigir JWT.
- Las rutas de archivos MUST canonicalizarse antes de usarse; las cargas MUST tener límite de
  tamaño y checksum SHA-256.
- Las brechas de autorización conocidas MUST mantenerse registradas en `docs/data-governance.md`
  y MUST NOT ampliarse; cualquier cambio nuevo debe reducirlas o dejarlas igual.

**Justificación**: los datos fisiológicos de pacientes son información de salud sensible; una
filtración es irreversible.

### V. Separación de roles y arquitectura por capas

- Los roles DOCTOR y PATIENT MUST aplicarse en el backend, no solo en la interfaz.
- Las cuentas de médico MUST NOT crearse mediante registro público.
- Los routers MUST limitarse a orquestar HTTP; la lógica vive en controladores, servicios y
  repositorios.
- El frontend MUST NOT fijar hosts absolutos; la ubicación del backend se resuelve por
  configuración o rutas relativas.

**Justificación**: ocultar un botón en la interfaz no es un control de acceso. La autorización
en el servidor y las capas bien separadas mantienen el sistema auditable y probable.

### VI. Entornos reproducibles

- El toolchain MUST fijarse en: uv 0.11.32, Python 3.11.9, Node 22.23.2 y pnpm 11.17.0, con
  lockfiles congelados.
- Toda dependencia nueva MUST justificarse por escrito y MUST mantener en verde `make doctor` y
  `make check-contract`.
- En producción, el arranque MUST fallar si `SECRET_KEY` conserva el valor por defecto.

**Justificación**: un entorno que se comporta igual en cada computadora hace que un fallo sea
reproducible y evita que una dependencia inesperada afecte la lógica de seguridad.

### VII. Simplicidad

Se implementa el cambio más pequeño que cumpla la especificación. MUST NOT agregarse
abstracciones, configuraciones ni capas especulativas "por si acaso". Toda complejidad adicional
MUST justificarse en la sección de Seguimiento de Complejidad del plan.

**Justificación**: menos código significa menos superficie de fallo en un sistema crítico para
la seguridad.

### VIII. Idioma: español latinoamericano

Todo MUST redactarse y comunicarse en español latinoamericano: constitución, especificaciones,
planes, tareas, checklists, documentación, mensajes de commit, comentarios, textos de la
interfaz y comunicación del equipo.

- Se usa voseo o tuteo neutro según el contexto; MUST NOT usarse español de España (por ejemplo,
  "computadora" y no "ordenador").
- Los identificadores de código, nombres de API y términos técnicos sin traducción establecida
  pueden permanecer en inglés.

**Justificación**: un idioma único y consistente reduce malentendidos entre médicos, pacientes y
desarrolladores, y mantiene el material accesible para todo el equipo.

## Restricciones de Hardware y Stack

- **Hardware**: sensores sEMG uMyo con ESP32; mano robótica Omnihand con motores Dynamixel XL330
  sobre un bus U2D2. Las dimensiones físicas, los perfiles y los límites de cada motor MUST
  documentarse en `docs/hardware-inventory.md` y `docs/motion-table.md`, con la evidencia que
  los respalda (Principio II).
- **Backend**: Python 3.11.9, FastAPI, gestionado con uv 0.11.32. Pruebas con `pytest`.
- **Frontend**: Vue 3 con TypeScript, Node 22.23.2 y pnpm 11.17.0. Validación con `vue-tsc` y
  build de producción.
- **Contrato**: `make check-contract` MUST pasar antes de combinar cualquier cambio que toque la
  interfaz entre backend y frontend.
- **Entorno**: `make doctor` MUST pasar en un entorno limpio; el entorno reproducible está
  descrito en `docs/reproducible-environment.md`.
- **Hardware real**: ninguna prueba automatizada ni pipeline de CI MUST accionar el hardware
  real. Las pruebas en el dispositivo son manuales, supervisadas y quedan registradas con fecha
  y responsable.

## Flujo de Trabajo de Desarrollo

- **Desarrollo guiado por especificación**: `specify → clarify → plan → tasks → analyze →
  implement`. No se salta ninguna etapa para cambios no triviales.
- **Verificación de Constitución**: todo `plan.md` MUST incluir una Verificación de Constitución
  que evalúe cada principio (I–VIII). Una violación MUST justificarse en el Seguimiento de
  Complejidad o el plan se rechaza.
- **Ramas**: `feat/*`, `fix/*` o `chore/*` → `develop` → `test` → `main`. Ningún cambio llega a
  `main` sin pasar por `develop` y `test`.
- **Revisión explícita obligatoria**: los cambios en movimiento (control de motores, torque,
  límites, corriente), autenticación o autorización, y almacenamiento de datos MUST ser
  revisados explícitamente por al menos otra persona antes de combinarse.
- **Puertas de calidad**: `make verify` (que ejecuta `doctor`, `check-contract`, `test-backend`
  y `build-frontend`) y el CI MUST estar en verde antes de combinar.
- **Commits**: mensajes en español latinoamericano, con prefijo convencional (`feat`, `fix`,
  `chore`, `docs`).

## Gobernanza

- Esta constitución prevalece sobre cualquier otra práctica, guía o preferencia del proyecto.
- **Enmiendas**: se proponen por escrito con su justificación, se aprueban mediante revisión del
  equipo e incluyen un plan de migración cuando afecten código o documentación existente.
- **Versionado semántico**:
  - MAJOR: eliminación o redefinición incompatible de un principio o regla de gobernanza.
  - MINOR: nuevo principio o sección, o ampliación material de una guía.
  - PATCH: aclaraciones, redacción o correcciones que no cambian el significado.
- **Cumplimiento**: toda revisión de cambios (PR) MUST verificar el cumplimiento de esta
  constitución; la complejidad adicional MUST justificarse. Los principios marcados como
  INNEGOCIABLES (I y III) solo pueden modificarse mediante enmienda MAJOR.
- **Guía operativa**: `docs/SPEC_KIT.md` describe el uso diario del flujo guiado por
  especificación.

**Versión**: 1.0.0 | **Ratificada**: 2026-11-28 | **Última enmienda**: 2026-11-28
