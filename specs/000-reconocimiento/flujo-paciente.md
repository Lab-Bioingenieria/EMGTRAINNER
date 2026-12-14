# Ciclo de vida del paciente (reconocimiento 000)

Documento de solo lectura sobre el código en la rama `chore/mapa-sistema`. Nada del código se modificó.

**Convención de evidencia.** Cada afirmación lleva `archivo:línea` (rutas relativas a la raíz del repo). Cuando algo es una deducción y no se ejecutó, se marca *(Inferido)*. Lo único ejecutado fue `pytest tests/api/v1/users tests/api/v1/patients` sobre una SQLite temporal: **17 passed**, lo que confirma los caminos 1 y 2 de extremo a extremo en el backend (no el frontend).

---

## 0. Resumen

1. **Existen tres caminos que crean filas en `patients`** (no uno). Solo el primero crea además una cuenta que puede iniciar sesión.

   | # | Camino | Quién lo dispara | Crea `User` | Crea `Patient` | Enlace `patients.user_id` |
   |---|--------|------------------|-------------|----------------|---------------------------|
   | 1 | Autorregistro | El propio paciente (público, sin token) | Sí (`role="patient"`) | Sí | Sí |
   | 2 | Alta manual | Un médico autenticado | No | Sí | `NULL` |
   | 3 | Script `seed_patients.py` | Operador, por consola | No | Sí (6 filas fijas) | `NULL` |

2. **Búsqueda negativa (lo que no existe).** No hay migraciones Alembic, ni importación de CSV/Excel de pacientes, ni fixtures SQL, ni arranque de Docker que ejecute seeds. Ver §5.
3. **Hallazgo principal del ciclo de vida:** después de crearse, la ficha `Patient` **no se vuelve a leer ni escribir con la identidad del paciente**. Las sesiones de entrenamiento se identifican por un **nombre escrito a mano** en cada pantalla, no por la cuenta ni por la ficha (§6). `sessions_count`, `last_session` y `progress` nunca se calculan (§7).
4. El docstring de `AuthController.register` (`app/controllers/auth.py:51-56`) dice que el registro es «the ONLY way a patient account is created, and it is also how the patient roster (`patients` table) is populated». Es cierto para *cuentas* con login, pero **falso para la tabla `patients`**: los caminos 2 y 3 también la pueblan (§2, §3).

---

## 1. Camino 1 — Autorregistro de paciente

Cadena pedida: `/login` en modo registro → `POST /v1/users/` → `POST /v1/users/login` → token en `localStorage` → Home. Se verificó completa; abajo el detalle con lo que ocurre en cada salto.

### 1.1 Entradas

Formulario de `frontend/src/views/LoginView.vue`:

| Campo | Variable | Línea | Notas |
|-------|----------|-------|-------|
| Nombre | `name` | `LoginView.vue:17`, input `:208` | Etiquetado «Nombre completo *» pero **no es obligatorio**: ver §1.3 |
| Edad | `age` | `:21`, input `:221` | `type=number min=1 max=120` (solo HTML) |
| Correo | `email` | `:18`, input `:233` | |
| Contraseña / confirmar | `pwd` / `pwd2` | `:19-20`, inputs `:247`, `:277` | |
| Selector de rol | `selectedRole` | `:15`, botones `:144-163` | **No se envía al backend** (§1.7) |

Cuerpo HTTP real: `{ email, password, username, age }` (`frontend/src/services/auth.service.ts:169`).

### 1.2 Entrada a la pantalla

1. Sin token válido, el router redirige a Login: `frontend/src/router/guards.ts:12-15` (`authGuard`), registrado en `frontend/src/router/index.ts:87-90`. La ruta `/login` es pública (`guards.ts:5`, `index.ts:10-13`).
2. `mode` arranca en `'register'` si no hay sesión: `LoginView.vue:16` (`authService.isLoggedIn() ? 'login' : 'register'`). Es decir, **un visitante nuevo aterriza directamente en el registro**.
3. Elegir «Soy doctor» fuerza `mode = 'login'` (`LoginView.vue:30-33`): el médico no se registra desde aquí.

### 1.3 Frontend: validación y cálculos antes de enviar (`submit`, `LoginView.vue:49-74`)

| Paso | Función / línea | Efecto |
|------|-----------------|--------|
| Contraseñas iguales | `LoginView.vue:51-54` | Si `pwd !== pwd2`, error y no envía |
| Edad presente | `LoginView.vue:55-58` | `!age || Number(age) <= 0` → error. **No** valida el máximo 120 (solo el atributo HTML `max` en `:221`) |
| **Cálculo del `username`** | `LoginView.vue:62`: `name.value.trim() \|\| email.value.split('@')[0]` | Si el nombre está vacío se usa la parte local del correo. Ese valor viaja como `username` |
| Medidor de fuerza | `LoginView.vue:35-42` (`strength`) | **Solo visual**; no bloquea el envío |
| Casilla de términos | `LoginView.vue:296-300` | Sin `v-model` *(verificado: `grep v-model` solo lista name/age/email/pwd/pwd2)*; no se exige |

Llamada: `authService.register(email, pwd, username, Number(age))` (`LoginView.vue:63`).

### 1.4 Frontend → Backend: dos peticiones encadenadas

`frontend/src/services/auth.service.ts:165-177` (`register`):

1. `fetch POST ${API_BASE_URL}/users/` (`:166`), con `API_BASE_URL = "/v1"` (`frontend/src/lib/constants.ts:25`).
2. Si `!res.ok`, lanza `Error(err.message || 'Error al registrar usuario')` (`:171-174`).
3. Si OK, **auto-login**: `authService.login(email, password)` (`:176`) → `fetch POST /v1/users/login` (`:146-150`) → guarda **solo** `data.access_token` con `setToken` (`:156`) en `localStorage` bajo la clave `emgt_access_token` (`:4`, `:74`). El `refresh_token` de la respuesta se **descarta** (§1.8).

**Nota de UX verificable:** el backend responde los errores de validación de Pydantic como `422 {"detail": [...]}` (no hay manejador propio de `RequestValidationError`; `backend/core/server.py:46-52` solo captura `CustomException`). El frontend lee `err.message` (`auth.service.ts:173`), que no existe en ese cuerpo, y muestra siempre el texto genérico «Error al registrar usuario». Solo los `400` de `CustomException` (p. ej. correo duplicado) traen `message` útil.

### 1.5 Backend: módulos que atraviesa, en orden

Middlewares de la app (`backend/core/server.py:100-117`): CORS → `AuthenticationMiddleware` (no hace nada sin cabecera `Authorization`, `core/fastapi/middlewares/authentication.py:14-19`) → `SQLAlchemyMiddleware` (abre el contexto de sesión por petición, `core/fastapi/middlewares/sqlalchemy.py:13-14`, y la cierra en `:21`) → `ResponseLoggerMiddleware`.

| # | Módulo | Evidencia |
|---|--------|-----------|
| 1 | Router raíz `/v1/users` | `backend/api/v1/__init__.py:15`; `backend/api/v1/users/__init__.py:5-6` |
| 2 | Endpoint `register_user` (público: **sin** `AuthenticationRequired`) | `backend/api/v1/users/users.py:34-49` |
| 3 | Validación del cuerpo `RegisterUserRequest` | `backend/app/schemas/requests/users.py:8-51` |
| 4 | Inyección del controlador: `Factory().get_auth_controller` | `users.py:37`; `backend/core/factory/factory.py:37-40` |
| 5 | `AuthController.register` (decorado `@Transactional`) | `backend/app/controllers/auth.py:47-75` |
| 6 | `AuthController._create_user` | `auth.py:21-45` |
| 7 | `UserRepository.get_by_email` / `get_by_username` | `backend/app/repositories/user.py:31-47`, `:13-29` |
| 8 | `PasswordHandler.hash` | `backend/core/security/password.py:11-12` |
| 9 | `BaseRepository.create` | `backend/core/repository/base.py:20-31` |
| 10 | `Transactional._run_required` → `session.commit()` | `backend/core/database/transactional.py:46-49` |

**Validaciones del schema** (`RegisterUserRequest`, `schemas/requests/users.py`):

- `email`: `EmailStr` (`:20`).
- `password`: 8–64 caracteres (`:21`); además debe tener número (`:27-30`), mayúscula (`:34-37`) y minúscula (`:41-44`).
- `username`: 3–64 caracteres (`:22`); regex `[^a-zA-Z0-9 áéíóúÁÉÍÓÚñÑ_.-]` prohibida (`:48-51`).
- `age`: entero 1–120 (`:23`).
- No existe campo `role`: la cuenta pública **siempre** es paciente (`schemas/requests/users.py:10-13`, `users.py:39-43`, `auth.py:58`).

### 1.6 Qué se graba, en qué tablas y en qué orden

Todo ocurre dentro de **una sola transacción** abierta por `@Transactional(Propagation.REQUIRED)` (`auth.py:47`). Si algo lanza, `session.rollback()` deshace ambas filas (`transactional.py:38-40`).

| Orden | Acción | Evidencia | Tabla |
|-------|--------|-----------|-------|
| 1 | `SELECT` por email; si existe → `400 "User already exists with this email"` | `auth.py:25-28` | `users` |
| 2 | `SELECT` por username; si existe → `400 "...with this username"` | `auth.py:31-34` | `users` |
| 3 | Hash bcrypt de la contraseña | `auth.py:36` → `password.py:11-12` (esquema bcrypt `:6`) | — |
| 4 | `session.add(User(email, password=hash, username, role="patient"))` | `auth.py:38-44`; `base.py:29-30`; rol por `role.value` `auth.py:58` | `users` (pendiente) |
| 5 | `flush()` → **INSERT users**; aquí se asignan `id` y `uuid` | `auth.py:60-62` | `users` |
| 6 | Se construye `Patient(patient_code, name=username, age, status="active", user_id=user.id)` | `auth.py:64-71` | — |
| 7 | `session.add(patient)` + `flush()` → **INSERT patients** | `auth.py:72-73` | `patients` |
| 8 | `commit()` al salir de `register` | `transactional.py:48` | ambas |

Columnas que rellena el esquema por defecto en esos INSERT:

- `users`: `uuid = uuid4()` Python (`models/user.py:43`); `is_admin = False` (`:47`); `created_at/updated_at = now()` (`backend/core/database/mixins/timestamp.py:9-19`).
- `patients`: `sessions_count = 0` (`models/patient.py:13`), `progress = 0` (`:15`), `last_session = NULL` (`:14`); timestamps igual que arriba.

La respuesta es `UserResponse` (`email, username, uuid, role`) (`schemas/responses/users.py`, declarada en `users.py:38`). **No devuelve el `patient_code` ni el `id` de la ficha.**

### 1.7 Cómo se obtiene cada identificador

| Identificador | Cómo se genera | Evidencia |
|---------------|----------------|-----------|
| `users.id` | Autoincremental `BigIntPk` (BIGINT en Postgres, INTEGER en SQLite) | `models/user.py:42`; `core/database/types.py:8` |
| `users.uuid` | `uuid4()` en Python al insertar | `models/user.py:43` |
| `patients.id` | Autoincremental `Integer` | `models/patient.py:9` |
| `patients.patient_code` | **Cálculo:** `f"P-{user.id:05d}-{random.randint(100, 999)}"`. Ej.: usuario 7 → `P-00007-482` | `auth.py:64` |
| `patients.user_id` | Copia de `user.id` tras el `flush` | `auth.py:70` |

Observaciones *(Inferido, no ejecutado salvo donde se indica)*:

- El `id` ya garantiza unicidad de `patient_code`; el sufijo aleatorio `100-999` no aporta unicidad. Un médico podría, a mano, crear el código `P-00007-482` antes (camino 2) y entonces el INSERT del camino 1 violaría la restricción `UNIQUE` (`models/patient.py:10`); no hay comprobación previa en este camino (a diferencia del camino 2, ver §4.2).
- Dos registros simultáneos con el mismo correo pasan ambos las comprobaciones de `auth.py:25-34` y chocan en la restricción `UNIQUE` (`models/user.py:44,46`). Esa excepción no es una `CustomException`, por lo que saldría como `500`. No se reprodujo.

### 1.8 Login, token y llegada a Home

`POST /v1/users/login` (`users.py:72-79`) → `AuthController.login` (`auth.py:91-105`):

1. `get_by_email` (`auth.py:92`); si no existe → `400 "Invalid credentials"` (`:94-95`).
2. `PasswordHandler.verify(user.password, password)` (`:97`; `password.py:15-16`); si falla, el mismo `400` (`:98`).
3. Genera el token con `JWTHandler.encode(payload={"user_id": user.id, "role": user.role})` (`:101-103`). **Cálculo de la caducidad:** `exp = datetime.utcnow() + timedelta(minutes=JWT_EXPIRE_MINUTES)` (`core/security/jwt.py:25-27`), con `JWT_EXPIRE_MINUTES = 60*24` (`core/config.py:27`) → **24 h**. Algoritmo HS256 (`config.py:26`).
4. Genera también un `refresh_token` (`auth.py:104`). Nada lo usa: no hay endpoint que llame a `AuthController.refresh_token` (`auth.py:107-116`; `grep refresh_token` solo lo encuentra en el controlador, el schema `Token` y un test, `tests/api/v1/users/test_users.py:86`), y el frontend lo descarta (`auth.service.ts:156`). Es **código muerto**.

Frontend tras el login:

- Token guardado en `localStorage['emgt_access_token']` (`auth.service.ts:4`, `:74`, `:156`).
- Redirección: `router.push(redirect ?? '/')` (`LoginView.vue:67-68`). `'/'` es la ruta `Home` (`router/index.ts:15-19`), sin `meta.role`, por lo que la ve cualquier usuario autenticado.
- El rol que usa la UI sale de **decodificar el JWT sin verificar firma**: `decodePayload` (`auth.service.ts:22-42`) y `getRole` (`:94-100`). La caducidad se evalúa en cliente con 5 s de margen (`:7`, `inspectToken` `:48-56`).
- `HomeView` filtra los módulos por rol (`frontend/src/views/HomeView.vue:9`, `:77-79`); un paciente ve tres: `/patient`, `/patient/free`, `/patient/mirror` (`HomeView.vue:45-74`).
- Las rutas con `meta.role` se protegen con `roleGuard` (`guards.ts:30-37`): un rol equivocado vuelve a Home.

**El rol decide la UI, pero no es la autoridad.** En cada petición protegida por rol, el backend relee el rol desde la base de datos, no desde el token (`backend/core/fastapi/dependencies/role.py:45-47`). El token solo aporta `user_id` (`core/fastapi/middlewares/authentication.py:32-40`).

**El selector «Soy paciente / Soy doctor» no se envía ni se contrasta.** `submit` (`LoginView.vue:49-74`) no usa `selectedRole`. Un médico que inicie sesión en la pestaña «paciente» entra igualmente como médico, porque el rol viene del servidor.

### 1.9 Estados posteriores y quién los cambia (camino 1)

| Dato | Valores posibles | Quién lo cambia | Evidencia |
|------|------------------|-----------------|-----------|
| `users.role` | `patient` (nace así), `doctor` | **Ningún endpoint ni código de aplicación convierte un paciente en médico.** Solo edición directa en BD (los tests lo simulan: `backend/tests/utils/login.py:43-44`) y la migración de arranque, que añade la columna con `DEFAULT 'doctor'` a bases **ya existentes sin esa columna** | `models/user.py:21-36,48-51`; `core/server.py:86-90` |
| `users.is_admin` | `False` por defecto | **Nada en el código lo pone a `True`**: `grep is_admin` solo lo lee. Consecuencia: `POST /v1/users/doctors` (`users.py:52-69`, exige `RequireAdmin`) es inalcanzable sin tocar la BD a mano | `models/user.py:47`; `role.py:46,59` |
| `patients.status` | libre (`String(50)`); por convención `active`/`inactive`/`completed` | Nace `"active"` (`auth.py:69`). **No hay endpoint ni código que lo modifique** (la API de pacientes solo tiene `GET` y `POST`, `patients.py:16,23`) | `models/patient.py:16` |
| `patients.sessions_count`, `last_session`, `progress` | `0`, `NULL`, `0` al nacer | **Nada los actualiza** (§7) | `models/patient.py:13-15` |
| Token | válido → expirado | Pasan 24 h (`jwt.py:25-27`); el cliente lo borra al detectarlo (`auth.service.ts:58-66`) o ante un `401` (`:114-117`, `lib/api.ts:26-28`) | — |
| Cuenta | sin baja | No hay endpoint de borrado de usuario ni de paciente. La FK `ON DELETE SET NULL` (`models/patient.py:21`) nunca se ejercita desde la aplicación | `models/patient.py:20-22` |

---

## 2. Camino 2 — Alta manual por un médico (`POST /v1/patients/`)

### 2.1 Entradas

Modal «Nuevo Paciente» en `frontend/src/views/patients/PatientsPanelView.vue:181-205`:
código (`:187`), nombre completo (`:191`), edad (`:195`, `min=0`). Estado en `:52-54`.

### 2.2 Cadena frontend

1. `submitNewPatient` (`PatientsPanelView.vue:66-86`): valida solo que los tres campos sean «truthy» (`:67`).
2. `PatientService.createPatient` (`frontend/src/services/patient.service.ts:46-49`) → `api.post("/patients/", patient)` (cliente **axios**, `lib/api.ts:5-10`, con interceptor que añade el `Authorization`, `:12-18`).
3. Tras crear, recarga el listado (`PatientsPanelView.vue:80`, `getPatients` `patient.service.ts:41-44`).
4. **El error mostrado nunca viene del backend:** lee `e.response.data.detail` (`PatientsPanelView.vue:82`), pero el backend responde `{"error_code","message"}` (`server.py:47-52`), así que siempre cae en el texto fijo «No se pudo crear el paciente.».

> Acceso a la pantalla: la ruta `/patients` existe con `meta.role: 'doctor'` (`router/index.ts:57-61`), pero según el mapa del sistema **ningún enlace de la interfaz lleva a ella** (`specs/000-reconocimiento/mapa-sistema.md`, fila F-21). Hoy solo se llega escribiendo la URL.

### 2.3 Backend, en orden

| # | Módulo | Evidencia |
|---|--------|-----------|
| 1 | `POST /v1/patients/` con `RequireDoctor` | `backend/api/v1/__init__.py:16`; `api/v1/patients/patients.py:23-28` |
| 2 | `RequireRole.__call__`: exige JWT, relee el usuario en BD y compara rol (`is_admin` pasa siempre) | `core/fastapi/dependencies/role.py:39-48` |
| 3 | Validación `CreatePatientRequest` | `app/schemas/requests/patients.py:3-7` |
| 4 | `Factory().get_patient_controller` | `patients.py:26`; `factory.py:27-30` |
| 5 | `PatientController.create_patient` (`@Transactional`) | `app/controllers/patient.py:15-20` |
| 6 | `PatientRepository.get_by_code` | `app/repositories/patient.py:6-9` |
| 7 | `BaseRepository.create` | `core/repository/base.py:20-31` |
| 8 | `commit()` | `transactional.py:48` |

### 2.4 Cálculos, identificador y escritura

- **No hay cálculos.** Los campos del cuerpo se pasan tal cual: `patient_controller.create_patient(**request.model_dump())` (`patients.py:28`) → `repository.create(kwargs)` (`controllers/patient.py:20`).
- **Identificador:** `patient_code` lo escribe el médico (descripción «e.g. P-1234», `schemas/requests/patients.py:4`). `patients.id` es autoincremental (`models/patient.py:9`).
- **Orden de escritura:** (1) `SELECT` por `patient_code`; si existe → `400 "A patient with this code already exists"` (`controllers/patient.py:17-19`); (2) `INSERT patients` al hacer `commit` (`transactional.py:48`). **No se toca `users`.**
- Valores por defecto: `status = "active"` (`schemas/requests/patients.py:7`; también `models/patient.py:16`), `sessions_count = 0`, `progress = 0`, `user_id = NULL` (`models/patient.py:13,15,20-22`).
- Validaciones del schema: `age` es `int` **sin límites** (`:6`); `status` es `str` libre (`:7`, el texto dice «active, inactive, completed» pero no se impone); `name` y `patient_code` sin límites de longitud ni formato.
- Verificado por test: `backend/tests/api/v1/patients/test_patients.py:13-27` (alta), `:39-49` (código duplicado → 400).

### 2.5 Estados posteriores

Igual que §1.9 para `status`, `sessions_count`, `last_session`, `progress`. Diferencia clave: `user_id = NULL`, es decir **esta persona no tiene cuenta y no puede iniciar sesión**. `PatientResponse` no expone `user_id` (`schemas/responses/patients.py:5-13`), así que desde la API no se distingue una ficha enlazada de una huérfana.

---

## 3. Camino 3 — Script `backend/seed_patients.py`

- **Disparo:** manual, `python seed_patients.py`. No lo invoca `Makefile`, `docker-compose.yml`, `backend/Dockerfile` (su `CMD` es solo `uvicorn`, `:19`), `.github/workflows/ci.yml` ni `README.md`: `grep -i seed` sobre esos archivos no devuelve nada.
- **Entradas:** ninguna; seis pacientes fijos en el código (`seed_patients.py:15-20`): `P-2341`, `P-1892`, `P-3021`, `P-4156`, `P-5234`, `P-6789`.
- **Módulos:** `core.database.get_session` y `set_session_context` (`:3-4,11,13`) → modelo `Patient` directamente. **No pasa por controlador, repositorio, schema ni `@Transactional`.**
- **Cálculos:** ninguno.
- **Identificador:** `patient_code` codificado a mano (formato `P-NNNN`); `id` autoincremental.
- **Escritura:** un único `session.add_all(...)` + `commit()` (`:22-24`). Si una fila viola la unicidad (p. ej. ejecutar el script dos veces), el `commit` falla y **ninguna** de las seis se guarda; el script solo imprime el error (`:26-27`) y **no hace `rollback`**.
- **Estados:** es el **único** punto del repositorio que escribe `sessions_count`, `last_session`, `progress` con valores distintos de los de defecto y que crea pacientes `inactive` y `completed` (`:15-20`). Esos números (p. ej. `progress=89`) son **datos de ejemplo inventados**, no mediciones.
- `user_id = NULL` en todas: no tienen cuenta.

---

## 4. Puntos donde dos caminos hacen «lo mismo» con código distinto

### 4.1 Crear la fila `Patient` — tres implementaciones

| Camino | Cómo construye la fila | Evidencia |
|--------|------------------------|-----------|
| 1. Autorregistro | `Patient(...)` instanciado a mano + `session.add` directo, **saltándose** `PatientRepository` y `PatientController` | `auth.py:65-73` |
| 2. Médico | `PatientRepository.create(kwargs)` vía `PatientController` | `controllers/patient.py:20`; `base.py:20-31` |
| 3. Seed | `Patient(...)` ×6 + `add_all` + `commit` directo | `seed_patients.py:15-24` |

Consecuencias reales: la regla «el código no puede repetirse» existe **solo** en el camino 2 (`controllers/patient.py:17-19`); los caminos 1 y 3 dependen de la restricción `UNIQUE` de la BD.

### 4.2 Generar `patient_code` — tres formatos

| Camino | Formato | Evidencia |
|--------|---------|-----------|
| 1 | `P-{id:05d}-{rand 100-999}` (p. ej. `P-00007-482`) | `auth.py:64` |
| 2 | Texto libre del médico (p. ej. `P-1234`) | `schemas/requests/patients.py:4` |
| 3 | `P-NNNN` fijo (p. ej. `P-2341`) | `seed_patients.py:15-20` |

No hay una función única que decida el formato. El roster mezcla los tres.

### 4.3 Validar la edad

| Camino | Regla | Evidencia |
|--------|-------|-----------|
| 1 (frontend) | `> 0` (HTML dice 1-120) | `LoginView.vue:55`, `:221` |
| 1 (backend) | entero 1–120 | `schemas/requests/users.py:23` |
| 2 (frontend) | «truthy» (el HTML permite `min=0`, y `0` es falsy → rechazado) | `PatientsPanelView.vue:67`, `:195` |
| 2 (backend) | cualquier `int`, incluso negativo o 500 | `schemas/requests/patients.py:6` |
| 3 | sin validación | `seed_patients.py:15-20` |

### 4.4 Valor inicial de `status`

Se fija en **tres sitios distintos**: `auth.py:69` (literal `"active"`), `schemas/requests/patients.py:7` (default del schema) y `models/patient.py:16` (default de columna).

### 4.5 Transacciones y errores

- Caminos 1 y 2 usan `@Transactional` (`auth.py:47`, `controllers/patient.py:15`), que hace `rollback` y relanza (`transactional.py:38-40`).
- Camino 3 hace `commit` a mano **sin** `rollback` (`seed_patients.py:23-27`); su gemelo `seed_doctors.py` **sí** hace `rollback` (`seed_doctors.py:65-70`). Dos scripts con la misma estructura y distinto manejo de errores.

### 4.6 Dos clientes HTTP para el mismo endpoint de lectura

`GET /v1/patients/` se consume con **axios** en `PatientsPanelView` (`patient.service.ts:41-44`, `lib/api.ts`) y con **`fetch` crudo** en `DashboardView` (`DashboardView.vue:16-18`, que arma la cabecera `Authorization` a mano en `:17`). Solo el cliente axios (`lib/api.ts:20-31`) y `authService.authFetch` (`auth.service.ts:126-143`) aplican el cierre de sesión ante un `401`; el `fetch` de `DashboardView` no pasa por ninguno de los dos. Además `AppSidebar.vue:17` repite el mismo patrón de `fetch` manual para `/users/me`.

### 4.7 Decodificar el JWT — tres implementaciones

| Dónde | Para qué | Evidencia |
|-------|----------|-----------|
| Middleware HTTP | Identificar al usuario en cada petición | `core/fastapi/middlewares/authentication.py:32-40` |
| WebSocket | Igual, para sockets | `core/fastapi/dependencies/websocket_auth.py:37-48` |
| Frontend | Leer rol y caducidad **sin verificar firma** | `auth.service.ts:22-42` |

El backend repite la misma lógica (`decode` + `payload.get("user_id")` + `CurrentUser`) en los dos primeros, con la misma excepción capturada.

### 4.8 Crear la fila `User` (adyacente: cuentas de médico, no de paciente)

- `AuthController._create_user` (`auth.py:21-45`): comprueba **email y username**, y la contraseña ya pasó por los validadores de `RegisterDoctorRequest` (`schemas/requests/users.py:61-91`).
- `seed_doctors.py:48-62`: comprueba **solo el email** (`:49`), construye `User(...)` a mano (`:56-61`) y **no aplica** esos validadores de contraseña, aunque el docstring de `RegisterDoctorRequest` afirma que el script «reads this same shape» (`schemas/requests/users.py:57-58`). Un `username` repetido hace fallar todo el lote (el `commit` de `:66` lanza y se hace `rollback`, `:69`).
- Además, `data/doctors_seed.json` contiene contraseñas en claro de ejemplo (`CambiaEsta123`) para estas cuentas.

---

## 5. Búsqueda de otros caminos de creación (resultado negativo explícito)

**No se encontró ningún cuarto camino que cree pacientes.** Qué se buscó y con qué resultado:

| Búsqueda | Resultado |
|----------|-----------|
| `Patient(` y `patient_code`, `patients` en `*.py` de todo el repo | Solo `auth.py:65` (camino 1), `controllers/patient.py` (2), `seed_patients.py` (3). Ninguna otra referencia al modelo `Patient` fuera de factory/controlador/repositorio/modelo |
| Archivos de datos: `git ls-files` con `*.sql, *.db, sqlite, fixture, alembic, migrations, *.csv, *.xls*, seed, import` | Solo `backend/data/doctors_seed.json`, `seed_doctors.py`, `seed_patients.py` (no hay SQL, CSV, Excel, fixtures ni Alembic) |
| Migraciones / DDL | El esquema se crea con `Base.metadata.create_all` (`core/server.py:81`); la única «migración» es `_add_column_if_missing` para `users.role` y `patients.user_id` (`server.py:55-71`, `:86-95`), que solo altera columnas y **no inserta filas** |
| Arranque: `Makefile`, `docker-compose.yml`, `backend/Dockerfile`, `.github/workflows/ci.yml`, `README.md`, `docs/*.md`, `ANALISIS.md` (`grep -i seed`) | Sin coincidencias: ningún seed se ejecuta automáticamente |
| Importaciones | `csv_service.py` solo **escribe** grabaciones EMG (`csv_service.py:18-45`); `upload_csv.py` sube CSV de sesión asociado a una `Order`, no a pacientes |
| Endpoints que insertan en `patients` | Solo `POST /v1/patients/` (`patients.py:23`) y `POST /v1/users/` (`users.py:34`) |
| Frontend: llamadas a `createPatient` / `/users/` / `/patients/` | `createPatient` solo lo llama `PatientsPanelView.vue:74`; `register` solo `LoginView.vue:63` |
| Tests | Crean pacientes por los caminos 1 y 2 (`tests/utils/login.py:22-46`, `tests/api/v1/patients/test_patients.py`); no son un camino de producción |
| Alta desde otro rol | `POST /v1/users/doctors` (`users.py:52-69`) crea **médicos**, no pacientes; además requiere `is_admin`, que nada activa (§1.9) |

Límite de esta búsqueda: es estática (el repo). No se puede descartar que alguien inserte filas por SQL directo contra la BD de un despliegue real.

---

## 6. Después de crear: cómo se identifica realmente al paciente

Este es el corte del ciclo de vida. La cuenta y la ficha **no** viajan hasta el entrenamiento.

| Etapa | Cómo se identifica al paciente | Evidencia |
|-------|--------------------------------|-----------|
| Sesión supervisada (con código del médico) | Nombre escrito en un input; se envía por WebSocket (`identify`) y se guarda en memoria de la sala | `PatientSessionView.vue:27`, input `:410`; `stores/session.ts:336-340`; `app/services/live_session_manager.py:277-279` |
| Entrenamiento libre | Nombre y edad escritos en el formulario (`patientName`, `patientAge`); se mandan al backend | `PatientFreeView.vue:47-48`, input `:543`, `setSessionInfo` `:321`; `frontend/src/services/emg.service.ts:60-62`; `backend/api/v1/monitoring/sensor.py:84-88` |
| Grabación CSV | Carpeta `storage/sessions/<nombre saneado>/` | `app/services/emg_service.py:120-124,550`; `app/services/csv_service.py:23-30` |
| Sugerencia del siguiente gesto | Lee esa misma carpeta por nombre | `PatientFreeView.vue:103`, `PatientSessionView.vue:153`; `app/routers/learning.py:9-16`; `app/services/llc_service.py:10-14` |
| Orden de captura | `created_by = str(user.id)` → **único vínculo con la cuenta** | `app/routers/orders.py:46`; `core/fastapi/dependencies/ownership.py:19-25`; el nombre libre va en `notes` (`PatientFreeView.vue:140`) |

Hechos verificados:

- `patientName` solo se llena por teclado: la única asignación en código es `patientName.value = ''` (`PatientFreeView.vue:252`); ninguna vista lo precarga con el usuario autenticado. `AppSidebar.vue:13-28` consulta `/users/me` solo para mostrar el nombre en la barra.
- `Patient` **no se consulta desde ninguna parte del entrenamiento**: fuera de factory, controlador, repositorio, modelo, schemas y `auth.py`, no hay ninguna referencia a `Patient` en `backend/app`, `backend/core` ni `backend/api` (`grep` negativo).
- `patients.user_id` se escribe (`auth.py:70`) pero **nunca se lee**: no existe consulta que recorra `User.patient_profile` (`models/user.py:56-58`, `lazy="raise"`).

Consecuencia: dos personas que escriban el mismo nombre comparten carpeta CSV; una misma persona que lo escriba distinto («Ana» / «ana López») genera historiales separados, aunque tenga una única cuenta y una única ficha.

Además, la pantalla de detalle de paciente **no lee la ficha**: `PatientsDetailsView.vue:12-37` define un paciente de ejemplo fijo («María González», `P-2341`), con estadísticas y sesiones inventadas, y no usa `useRoute` ni ningún servicio (`grep route|fetch|api` negativo). El `:id` de la ruta `/patients/:id` (`router/index.ts:63-67`) se ignora.

---

## 7. Campos de la ficha que nadie mantiene

`sessions_count`, `last_session`, `progress` (`models/patient.py:13-15`) se muestran en el panel del médico (`DashboardView.vue:151-156`; `PatientsPanelView.vue:160-165`) y se devuelven en la API (`schemas/responses/patients.py:10-12`), pero:

- Ningún código escribe estos campos tras la creación (`grep sessions_count|last_session|progress` en `*.py`: solo modelo, schemas y `seed_patients.py:15-20`).
- No hay endpoint `PUT/PATCH/DELETE` de pacientes (`patients.py:16,23` son los únicos).
- Por tanto, en un paciente creado por los caminos 1 o 2, el médico siempre ve `0 sesiones`, `—` y `0 %`. Los valores no nulos que se ven en una instalación provienen del seed (§3) y son de ejemplo.
- `age` se guarda una sola vez y no se actualiza (no hay fecha de nacimiento).

---

## 8. Discrepancias entre comentarios y comportamiento

| Dónde | Dice | La realidad |
|-------|------|-------------|
| `app/controllers/auth.py:51-56` | «This is the ONLY way a patient account is created, and it is also how the patient roster (`patients` table) is populated» | La tabla `patients` también se puebla por `POST /v1/patients/` y `seed_patients.py` (§2, §3). Es cierto solo para *cuentas* de paciente (`users.role='patient'`) |
| `app/models/user.py:30-32` | Cada paciente registrado genera su `Patient`; «the patient roster is built directly from user sign-up» | Existen fichas sin cuenta (`user_id = NULL`; `models/patient.py:17-19` lo admite en su propio comentario) |
| `app/schemas/requests/users.py:15-17` | La base de pacientes se genera del registro, «not entered by hand afterwards» | El médico sí puede darlos de alta a mano (§2) |
| `LoginView.vue:9-14` | El selector de rol «solo da forma al formulario» | Cierto; pero implica que no existe ninguna comprobación de coherencia entre el selector y el rol real (§1.8) |
| `LoginView.vue:203` | «Nombre completo *» (obligatorio) | Se acepta vacío y se sustituye por el prefijo del correo (`:62`) |
| `app/schemas/requests/users.py:57-58` | `seed_doctors.py` «reads this same shape» que `RegisterDoctorRequest` | El script no instancia ese schema ni aplica sus validadores (§4.8) |

---

## 9. Diagrama resumido del camino 1

```
LoginView.vue (mode=register, :16)
  └─ submit() :49  ── valida pwd/pwd2 :51, edad>0 :55, username=name||email-prefix :62
       └─ authService.register  auth.service.ts:165
            ├─ fetch POST /v1/users/         :166 ──────────────► users.py:34 register_user  (público)
            │                                                        └─ AuthController.register  auth.py:47  [@Transactional]
            │                                                             ├─ _create_user  auth.py:21
            │                                                             │    ├─ SELECT users by email     :25
            │                                                             │    ├─ SELECT users by username  :31
            │                                                             │    ├─ bcrypt hash               :36
            │                                                             │    └─ add(User role=patient)    :38
            │                                                             ├─ flush  → INSERT users (id,uuid)  :62
            │                                                             ├─ patient_code = P-{id:05d}-{rand}  :64
            │                                                             ├─ add(Patient user_id=id)  :65-72
            │                                                             ├─ flush → INSERT patients  :73
            │                                                             └─ commit (decorador)  transactional.py:48
            └─ authService.login  :176 ─ fetch POST /v1/users/login  :146 ─► auth.py:91 login
                                          └─ JWT {user_id, role}, exp=+24h  jwt.py:25-27
                                          └─ localStorage['emgt_access_token'] = access_token  auth.service.ts:156
  └─ router.push(redirect | '/')  LoginView.vue:67-68  ─► HomeView (módulos por rol)  HomeView.vue:77-79
```

---

## 10. Qué no se verificó

- Ejecución real del frontend (navegador): el flujo del lado cliente se siguió leyendo el código, no ejecutándolo.
- Comportamiento ante condiciones de carrera y ante `IntegrityError` (§1.7): marcado como *(Inferido)*.
- Despliegues reales (PostgreSQL vs. SQLite): los tests corrieron sobre SQLite; la diferencia `users.id BIGINT` vs `patients.user_id INTEGER` (`models/user.py:42`, `models/patient.py:20-22`, `core/server.py:93`) no se probó en Postgres.
- Si existen filas en una base de datos real que no provengan de estos tres caminos.
