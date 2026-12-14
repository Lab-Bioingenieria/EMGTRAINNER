# Ciclo de vida de la sesión de usuario (reconocimiento 000)

Documento de solo lectura sobre el código de la rama `chore/mapa-sistema`. No se modificó nada del código.

**Convención de evidencia.** Cada afirmación lleva `archivo:línea` (rutas desde la raíz del repo; `frontend/src/…` y `backend/…`). Lo que es deducción y no se ejecutó se marca *(Inferido)*. Lo único ejecutado fue:

```
cd backend && TEST_POSTGRES_URL=sqlite+aiosqlite:///<tmp>.db ENVIRONMENT=test \
  python -m pytest tests/api/v1/users tests/core/fastapi/test_authentication_boundary.py \
  tests/core/security/test_jwt_handler.py tests/core/test_config_auth_boundary.py
→ 24 passed
```

Eso confirma, en el backend, login, `/me`, token expirado/malformado/sin `user_id` y la regla del secreto. **No** se ejecutó el frontend (no hay `node_modules` instalado), así que todo lo del cliente es lectura de código.

---

## 0. Resumen

1. **No existe «sesión» en el servidor.** La sesión es únicamente un JWT en `localStorage` (clave `emgt_access_token`, `frontend/src/services/auth.service.ts:4`). El backend no tiene tabla de sesiones, ni cookies, ni lista de revocación: modelos existentes `device, order, patient, recording, task, user` (`backend/app/models/`), `grep set_cookie|cookie` sin resultados en backend ni frontend, y el caché Redis está desactivado (`backend/core/server.py:120-122`). **Login no escribe nada en base de datos** (`backend/app/controllers/auth.py:91-105`, solo `SELECT`).
2. **Caminos que crean, validan o destruyen sesión** (§2–§11; el refresh de §12 no existe operativamente):

   | # | Camino | Crea | Valida | Destruye |
   |---|--------|:----:|:------:|:--------:|
   | 1 | Login + `redirect` + Home (pedido) | ✔ | | |
   | 2 | Registro + login automático | ✔ | | |
   | 3 | Guardas de ruta (`authGuard`, `roleGuard`) | | ✔ | ✔ (token expirado/malformado) |
   | 4 | Arranque en frío / recarga con token guardado | | ✔ | ✔ |
   | 5 | Validación por petición en el backend | | ✔ | |
   | 6 | Interceptores HTTP del cliente (401) | | | ✔ |
   | 7 | Expiración local del token | | | ✔ |
   | 8 | Logout explícito (sidebar) | | | ✔ |
   | 9 | «Ir a login» desde Home (no es logout) | (re-login) | | |
   | 10 | WebSockets | | ✔ | |
   | 11 | Otros usos de `GET /v1/users/me` | | ✔ | |

3. **La premisa «`GET /v1/users/me` (sidebar) → Home» no coincide con el código.** Home **no monta el sidebar**: `App.vue:14-18` renderiza `home-shell` sin `AppSidebar`; el sidebar (y por tanto `/me`) solo se monta en las demás rutas (`App.vue:19-24`). Home calcula sus módulos únicamente del claim `role` del JWT, sin llamar a `/me` (`HomeView.vue:9`, `:77-79`). Detalle en §2.5.
4. **Un 401 limpia el token solo si la petición pasó por `axios` (`api`) o por `authFetch`.** Las peticiones con `fetch` crudo (incluida `/me`) **no** lo hacen (§6).
5. **Hallazgos principales** (detalle en §14 y §15): el *refresh token* se emite pero nada lo usa (§12); el logout es solo del cliente, el token sigue válido hasta `exp` (§8); el claim `role` del cliente y el `role` de la BD son dos fuentes de verdad (§14, D7); `RequireRole` —que los comentarios del frontend presentan como la barrera «en cada petición»— solo se aplica a 2 endpoints (§5.3); nadie puede ser `is_admin`, así que `POST /v1/users/doctors` es inalcanzable por API (§15.2).

---

## 1. Piezas y dónde vive cada dato

### 1.1 Frontend

| Pieza | Archivo:línea | Función |
|-------|---------------|---------|
| Servicio de auth | `frontend/src/services/auth.service.ts` | Único dueño del token: `getToken` `:69`, `setToken` `:73`, `clearToken` `:77`, `isLoggedIn` `:85`, `getRole` `:94`, `handleUnauthorized` `:114`, `authHeaders` `:120`, `authFetch` `:126`, `login` `:145`, `register` `:165` |
| Decodificación sin verificar firma | `auth.service.ts:22-42` (`decodePayload`) | Base64url → JSON; devuelve `null` si no son 3 partes o no es JSON |
| Clasificación del token | `auth.service.ts:48-56` (`inspectToken`) | `valid` / `expired` / `malformed` |
| Lectura validada | `auth.service.ts:58-66` (`getValidStoredToken`) | Si no es `valid`, **borra** el token y devuelve `null` |
| Redirección a login | `frontend/src/lib/auth-redirect.ts:13-32` | `currentAppPath`, `isOnLoginRoute`, `redirectToLogin` |
| Guardas | `frontend/src/router/guards.ts:5` (`PUBLIC_ROUTES`), `:12-16` (`authGuard`), `:30-38` (`roleGuard`) | Registradas en `frontend/src/router/index.ts:87-91` |
| Cliente axios | `frontend/src/lib/api.ts:5-31` | Interceptor de request (`:12-18`) y de response (`:20-31`) |
| Layout por ruta | `frontend/src/App.vue:7-8`, `:13-24` | Login sin sidebar; Home sin sidebar; resto con `AppSidebar` |
| Vistas | `LoginView.vue`, `HomeView.vue`, `components/common/AppSidebar.vue` | Ver §2 |

**Estado global.** Ningún store de Pinia guarda token, usuario ni rol de autenticación: `grep -i "user|role|token|auth" frontend/src/stores/*.ts` solo encuentra `SessionRole` (`stores/session.ts:25`), que es el rol dentro de la sala de sesión en vivo, no el de la cuenta. **No hay cookies, `sessionStorage` ni IndexedDB** (`grep` vacío en `frontend/src`). El único `localStorage` relacionado con la cuenta es `emgt_access_token`; `lib/demo.ts:26-43` guarda otra bandera (modo demo) sin relación con la sesión.

### 1.2 Backend

| Pieza | Archivo:línea |
|-------|---------------|
| Emisión/decodificación JWT | `backend/core/security/jwt.py:24-30` (`encode`), `:32-41` (`decode`), `:43-53` (`decode_expired`) |
| Parámetros | `backend/core/config.py:25-27`: `SECRET_KEY="super-secret-key"`, `JWT_ALGORITHM="HS256"`, `JWT_EXPIRE_MINUTES=60*24` |
| Guardia de producción del secreto | `config.py:35-44` (rechaza el secreto por defecto fuera de development/test) |
| Hash de contraseña | `backend/core/security/password.py:4-16` (bcrypt) |
| Login / registro / refresh | `backend/app/controllers/auth.py:91-105`, `:47-75`, `:107-116` |
| Rutas | `backend/api/v1/users/users.py:34` (registro), `:52` (`/doctors`), `:72` (`/login`), `:82` (`/me`) |
| Middleware que identifica al usuario | `backend/core/fastapi/middlewares/authentication.py:13-40`, montado en `backend/core/server.py:109-113` |
| Dependencias que exigen sesión/rol | `backend/core/fastapi/dependencies/authentication.py:13-21`, `current_user.py:7-11`, `role.py:23-66`, `permissions.py:27-51`, `websocket_auth.py:29-48` |

---

## 2. Camino 1 — Login, `redirect` y Home por rol (el camino pedido)

Cadena: `/login?redirect=…` → `POST /v1/users/login` → token en `localStorage` → navegación → Home → (otras pantallas) `GET /v1/users/me`.

### 2.1 Entradas

| Entrada | Origen | Evidencia |
|---------|--------|-----------|
| `email`, `pwd` | Formulario | `LoginView.vue:18-19`; enviadas en `auth.service.ts:149` como `{ email, password }` |
| Parámetro `redirect` | Query de la ruta `/login` | Leído en `LoginView.vue:67` (`route.query.redirect`) |
| Token almacenado | `localStorage['emgt_access_token']` | Solo influye en el modo inicial del formulario: `LoginView.vue:16` |
| Selector «doctor/paciente» | `selectedRole` | `LoginView.vue:15`. **Solo da forma al formulario**: al elegir doctor fuerza `mode='login'` (`:30-33`); no se envía al backend |

### 2.2 Cómo se llega a `/login?redirect=…` (productores del parámetro)

Hay **dos productores distintos** (ver §14, ítem D2):

| Productor | Cuándo | Código | Valor de `redirect` |
|-----------|--------|--------|---------------------|
| `authGuard` | Navegación interna sin token válido a una ruta no pública | `guards.ts:13-15` → `{ name:'Login', query:{ redirect: to.fullPath } }` | `to.fullPath` (path+query+hash de la ruta destino, codificado por vue-router) |
| `redirectToLogin` | Cuando se detecta sesión perdida fuera del router (401) | `auth-redirect.ts:28-32` → `window.location.hash = '#/login?redirect=' + encodeURIComponent(currentAppPath())` | Ruta actual leída de `window.location.hash` (`auth-redirect.ts:13-17`) |

`redirectToLogin` es un *no-op* si ya se está en `/login` (`auth-redirect.ts:29`, `isOnLoginRoute` `:19-21`), lo que evita bucles cuando falla el propio login.

### 2.3 Orden de módulos, frontend → backend → frontend

**Frontend, antes de enviar**

1. `router.beforeEach` (`index.ts:87-91`) llama `authGuard(to)`; si no devuelve `true` retorna ese resultado y **no** evalúa `roleGuard` (`index.ts:88-90`).
2. `authGuard` (`guards.ts:12-16`): ruta pública (`Login`) → `true` (`:13`); si no, `authService.isLoggedIn()` (`:14`) → `getValidStoredToken()` (`auth.service.ts:58-66`) → sin token → redirección a Login con `redirect`.
3. Se vuelve a ejecutar `beforeEach` para `Login`: pública → `true`; `roleGuard` ve que `meta.role` no existe (`guards.ts:31-32`) → `true`.
4. `App.vue:13` renderiza solo `LoginView` (sin sidebar).
5. `LoginView.vue:16` fija `mode`: `'login'` si `isLoggedIn()` es verdadero, `'register'` si no. **`isLoggedIn()` tiene efecto secundario**: si el token guardado está expirado o malformado lo borra (`auth.service.ts:61-63`).
6. `submit()` (`LoginView.vue:49-74`): en modo login no hay validaciones locales (las de contraseñas iguales y edad `:51-58` aplican solo a registro); llama `authService.login(email, pwd)` (`:65`).
7. `authService.login` (`auth.service.ts:145-157`): `fetch('/v1/users/login', POST, JSON)` — **con `fetch` crudo, no con `api`**, así que su respuesta no pasa por el interceptor 401 (§6).

**Backend** (`POST /v1/users/login`), en el orden en que atraviesa la pila

1. Proxy de Vite `/v1` → `127.0.0.1:8000` (`frontend/vite.config.ts:17-21`) o nginx `/v1/` → `backend:8000` (`frontend/nginx.conf:13-17`). Nginx **no** proxia `/ws`, `/hand` ni `/learning`, solo `/v1/` *(observación de despliegue, ver §15.8)*.
2. Middlewares, en el orden de `core/server.py:101-116`: CORS (`:102-108`) → `AuthenticationMiddleware` (`:109-113`) → `SQLAlchemyMiddleware` (`:114`) → `ResponseLoggerMiddleware` (`:115`).
3. `AuthBackend.authenticate` (`middlewares/authentication.py:14-40`): sin cabecera `Authorization` devuelve `None` (`:17-19`) → petición anónima. El login no la necesita.
4. `SQLAlchemyMiddleware` abre el contexto de sesión de BD por petición (`middlewares/sqlalchemy.py:13-14`) y lo cierra en `finally` (`:20-22`).
5. Validación del cuerpo `LoginUserRequest`: `email: EmailStr`, `password: str` sin reglas (`schemas/requests/users.py:94-96`).
6. `login_user` → `AuthController.login` (`users.py:72-79` → `auth.py:91-105`):
   - `get_by_email` (`auth.py:92`, `repositories/user.py:31-47`): un `SELECT`.
   - Usuario inexistente → `BadRequestException("Invalid credentials")` (`auth.py:94-95`); contraseña errónea → mismo mensaje (`:97-98`). **Es un 400, no un 401** (`exceptions/base.py:14-17`), idéntico en ambos casos (no distingue «no existe» de «contraseña mal»).
   - `PasswordHandler.verify(user.password, password)` (`auth.py:97`, `password.py:15-16`): bcrypt.
   - Emite el `Token` (`auth.py:100-105`): ver §2.4.
7. Respuesta `200 { access_token, refresh_token }` (`schemas/extras/token.py:4-6`). **Sin `Set-Cookie`.**

**Frontend, después**

1. Si `!res.ok`: lee `err.message` o cae a `'Credenciales incorrectas'` (`auth.service.ts:151-154`). El backend responde `{error_code, message}` (`server.py:47-52`), así que el mensaje real es `"Invalid credentials"`.
2. Si OK: `authService.setToken(data.access_token)` (`auth.service.ts:156` → `:73-75`) → **única escritura persistente**. El `refresh_token` se descarta (§12).
3. Cálculo del destino (§2.6): `router.push(...)` (`LoginView.vue:67-68`).
4. `beforeEach` corre otra vez: `authGuard` → `isLoggedIn()` → `inspectToken` → `valid` → `true`; luego `roleGuard` (§2.6).
5. `App.vue` decide el layout (`:13-24`): si el destino es Home → `home-shell` sin sidebar; si es otra → con `AppSidebar` (§2.5).

### 2.4 Cómo se obtiene el identificador de sesión (emisión del token)

| Dato | Valor | Evidencia |
|------|-------|-----------|
| Algoritmo / clave | HS256 / `SECRET_KEY` | `config.py:25-26`, `jwt.py:20-21`, `:28-30` |
| Claims del *access token* | `user_id` (id numérico de `users.id`), `role` (`"doctor"` o `"patient"`, copia de `users.role` en el momento del login), `exp` | `auth.py:101-103`; `exp` añadido en `jwt.py:26-27` |
| `exp` | `datetime.utcnow() + 1440 min` (24 h), fijo, sin renovación | `jwt.py:26`, `config.py:27` |
| Claims del *refresh token* | solo `sub="refresh_token"` y `exp` (misma duración, 24 h); **sin `user_id`** | `auth.py:104`, `jwt.py:26-27` |
| Identificador de usuario que usa el servidor | `payload["user_id"]` → `CurrentUser(id=…)` | `middlewares/authentication.py:33`, `:40`; `schemas/extras/current_user.py:5-10` |
| No hay `jti`, `iat`, `sub` en el access token | — | `auth.py:101-103` |

El «identificador de sesión» es, por tanto, el propio JWT firmado; no hay id de sesión en servidor.

### 2.5 Módulos visibles en Home y en el sidebar, y `GET /v1/users/me`

**Cómo se obtiene el rol en el cliente.** `authService.getRole()` (`auth.service.ts:94-100`): token válido → `decodePayload` → `payload.role`; devuelve `'doctor'` o `'patient'` y, para cualquier otro valor o ausencia, `null` (`:98-99`). **Sin verificar firma** (`:21`). No consulta `/me`.

**Home** (`HomeView.vue`):

- `role = computed(() => authService.getRole())` (`:9`).
- Tabla `allModules` con `roles: [...]` por módulo (`:14-75`).
- **Función de filtrado** (`:77-79`): `allModules.filter(m => !role.value || m.roles.includes(role.value))`.
- Se renderiza con `v-for="m in modules"` y `router.push(m.path)` al hacer clic (`:149-153`).
- Tarjeta secundaria «Almacenamiento»: `v-if="role !== 'patient'"` (`:178`).

| Rol del token | Módulos que muestra Home | Tarjeta Almacenamiento |
|---------------|--------------------------|:----------------------:|
| `doctor` | AI Model Console (`/ai-console`), Sesión Doctor (`/doctor`), Panel de Pacientes (`/dashboard`) — `HomeView.vue:15-44` | sí |
| `patient` | Sesión con Doctor (`/patient`), Entrenamiento Libre (`/patient/free`), Espejo en Tiempo Real (`/patient/mirror`) — `:45-74` | no |
| `null` (claim ausente/desconocido) | **Los 6** (por el `!role.value ||` de `:78`) | sí (`:178`) |

**Sidebar** (`AppSidebar.vue`):

- `role` igual que Home (`:11`).
- Listas `allMain` (`:33-37`: ai, dashboard, storage — todas `doctor`) y `allSession` (`:39-44`: doctor y test → `doctor`; patient y patientfree → `patient`).
- Filtros idénticos en forma a Home (`:46-47`), incluida la rama `!role.value ||` (todo visible si rol `null`).
- La sección «Workspace» solo se muestra si `main.length` (`:78`), de modo que un paciente no la ve.

**`GET /v1/users/me` desde el sidebar** (`AppSidebar.vue:13-28`), en orden:

1. `onMounted` se ejecuta **cada vez que el sidebar se monta**, es decir, al entrar a cualquier ruta que no sea Login ni Home (`App.vue:19-24`) — y de nuevo tras volver desde Login/Home, porque `App.vue` desmonta el sidebar en esas dos rutas.
2. Lee el token **crudo**: `authService.getToken()` (`:14`, `auth.service.ts:69-71`), sin la validación de `getValidStoredToken`.
3. `fetch('/v1/users/me', { Authorization: 'Bearer …' })` (`:17-19`) — `fetch` crudo.
4. Backend: `AuthBackend` identifica al usuario (`middlewares/authentication.py:14-40`) → dependencia `AuthenticationRequired` (`users.py:82`, `authentication.py:19-21`) → `get_current_user` (`current_user.py:7-11`) → `UserController.get_by_id(request.user.id)` (`BaseController.get_by_id`, `core/controller/base.py:20-37`): un `SELECT` por id; si no existe → 404 (`base.py:32-36`). Responde `UserResponse` = `email, username, uuid, role` (`schemas/responses/users.py:4-12`).
5. El cliente **solo usa `username`**: `if (data.username) username.value = data.username` (`:20-25`) y lo pinta como subtítulo del botón «Cerrar sesión» (`:142`). **`role` y `email` de `/me` se ignoran.**
6. Cualquier fallo (401, 404, red) se traga: `catch(e) {}` (`:26`) y `if (res.ok)` (`:20`). El nombre se queda en `'Usuario'` (`:10`).

### 2.6 Validación de `redirect` y decisión del destino

**No existe una función de «destino por rol».** El destino se decide en dos pasos independientes:

1. **Sanear `redirect`** — `LoginView.vue:67-68`:

   ```ts
   const redirect = route.query.redirect
   router.push(typeof redirect === 'string' && redirect !== '/login' ? redirect : '/')
   ```

   Es toda la validación: (a) que sea `string` (descarta arrays de `?redirect=a&redirect=b` y `undefined`) y (b) que no sea exactamente `'/login'`. **No** comprueba que empiece por `/`, que corresponda a una ruta existente, ni que el rol pueda acceder. Consecuencias:
   - `router.push` solo navega dentro de la SPA (historial de hash, `index.ts:83`), por lo que un valor como `https://externo` no saca al usuario del origen *(Inferido; no ejecutado)*.
   - Una cadena vacía `redirect=` pasa la condición (`'' !== '/login'`) y se hace `router.push('')` *(Inferido: no se probó el comportamiento de vue-router)*.
   - `redirect=/login?x=1` pasa (≠ `'/login'` exacto) y deja al usuario en la pantalla de login aunque ya esté autenticado.
   - No hay ruta comodín (`grep pathMatch` sin resultados en `index.ts`), por lo que un `redirect` a una ruta inexistente deja una vista vacía *(Inferido)*.
2. **Control de rol sobre ese destino** — `roleGuard` (`guards.ts:30-38`): si la ruta destino tiene `meta.role` y `authService.getRole() !== meta.role` → `{ name: 'Home' }` (`:34-37`). Home no tiene `meta.role` (`index.ts:15-19`).

Resultado: **el destino por rol es «`redirect` si el rol lo permite; si no, Home; sin `redirect`, `/`»**. Ambos roles aterrizan por defecto en Home; la «interfaz por rol» está en el contenido de Home (§2.5). Un token con `role=null` falla `roleGuard` para cualquier ruta con `meta.role` (`guards.ts:34-37`: `null !== 'doctor'`), aunque Home le muestre todos los módulos.

Rutas con `meta.role` (`index.ts`): doctor → `/ai-console` `:20-25`, `/dashboard` `:26-31`, `/doctor` `:32-37`, `/patients` `:56-61`, `/patients/:id` `:62-67`, `/storage` `:68-73`, `/test` `:74-79`; patient → `/patient` `:38-43`, `/patient/free` `:44-49`, `/patient/mirror` `:50-55`.

### 2.7 Qué se graba y en qué orden (login exitoso)

| Orden | Dónde | Qué | Evidencia |
|:-----:|-------|-----|-----------|
| 1 | Backend, tablas | **Nada** (solo `SELECT` en `users`) | `auth.py:92`, `repositories/user.py:41-47` |
| 2 | `localStorage` | `emgt_access_token = <access_token>` | `auth.service.ts:156`, `:73-75` |
| 3 | Estado global (Pinia) | Nada | §1.1 |
| 4 | Cookies | Nada | §1.1 |
| 5 | Descartado | `refresh_token` (queda solo en la respuesta HTTP) | `auth.service.ts:155-156` |

### 2.8 Estados de la sesión tras el login

Ver la tabla completa en §13. Tras un login exitoso: **autenticada** con rol `doctor`/`patient` (o `null`). Tras un fallo: sigue **anónima**; no se escribe nada (`auth.service.ts:151-154` lanza antes de `setToken`).

---

## 3. Camino 2 — Registro seguido de login automático

Cadena: `/login` (modo registro) → `POST /v1/users/` → `POST /v1/users/login` → token → navegación. El alta de `Patient` y los detalles del formulario están en `specs/000-reconocimiento/flujo-paciente.md` §1; aquí solo lo relativo a la sesión.

1. **Entradas**: `email, pwd, pwd2, name, age` (`LoginView.vue:17-21`) y `redirect` de la query (igual que §2.1). Un visitante sin token aterriza **directamente en modo registro** (`LoginView.vue:16`).
2. **Cálculo del `username`**: `name.value.trim() || email.value.split('@')[0]` (`LoginView.vue:62`).
3. `authService.register(email, pwd, username, Number(age))` (`LoginView.vue:63`) → `fetch POST /v1/users/` con `{ email, password, username, age }` (`auth.service.ts:166-170`). No lleva `role`: el backend no lo admite (`schemas/requests/users.py:8-23`).
4. **Backend**: `register_user` (`users.py:34-49`) → validación Pydantic (contraseña 8-64 con dígito, mayúscula y minúscula; `username` 3-64 con juego de caracteres restringido; `age` 1-120; `requests/users.py:20-51`) → `AuthController.register` (`auth.py:47-75`) bajo `@Transactional(REQUIRED)`:
   1. `_create_user` (`auth.py:21-45`): `SELECT` por email (`:25`), `SELECT` por username (`:31`), hash bcrypt (`:36`), `repository.create` → `session.add` (`core/repository/base.py:20-31`) con `role=patient` (`auth.py:57-59`).
   2. `flush` para obtener `user.id` (`auth.py:62`), crea `Patient` con `user_id` (`:64-73`), `flush`.
   3. Tras volver la función, `session.commit()` (`core/database/transactional.py:46-49`); ante excepción, `rollback` (`:38-40`).
   4. Respuesta `201 UserResponse` (sin token).
5. **Login automático**: `await authService.login(email, password)` (`auth.service.ts:175-176`), idéntico a §2.3 (backend sin escritura; `setToken` en `localStorage`).
6. Navegación con la misma lógica de `redirect` (§2.6) (`LoginView.vue:67-68`).

**Qué se graba y en qué orden**: (1) `users` ← fila; (2) `patients` ← fila; (3) `COMMIT`; (4) `localStorage['emgt_access_token']`. Si el paso 4 falla, los datos de 1-3 ya están confirmados.

**Fallos parciales** (todo por lectura de código):
- Registro OK y login falla (red, etc.): la cuenta existe pero no hay token; el error que ve el usuario es el del login (`'Credenciales incorrectas'` por defecto, `auth.service.ts:154`), el formulario sigue en modo registro, y reintentar produce `400 "User already exists with this email"` (`auth.py:27-28`), mostrado vía `err.message` (`auth.service.ts:167-170`).
- Validación 422 de FastAPI (contraseña débil, `username` corto o con caracteres no permitidos —p. ej. un correo cuya parte local tenga `+`—): no hay `exception_handler` para `RequestValidationError` (`server.py:47-52` solo maneja `CustomException`); el cuerpo es el estándar `{detail:[…]}`, sin `message`, por lo que el cliente muestra el genérico `'Error al registrar usuario'` *(Inferido: comportamiento por defecto de FastAPI)*. El medidor de fuerza del formulario es solo visual (`LoginView.vue:35-42`).

---

## 4. Camino 3 — Guardas de ruta (navegación dentro de la SPA)

Se ejecutan en **cada** navegación (`router.beforeEach`, `index.ts:87-91`):

| Guarda | Código | Entrada | Decisión | Efecto |
|--------|--------|---------|----------|--------|
| `authGuard` | `guards.ts:12-16` | `to.name`, token validado | Pública → pasa; con token válido → pasa; si no → `{name:'Login', query:{redirect: to.fullPath}}` | Puede **borrar** el token si está expirado/malformado (`auth.service.ts:61-63`) |
| `roleGuard` | `guards.ts:30-38` | `to.meta.role`, `getRole()` | Sin `meta.role` → pasa; igual → pasa; distinto → `{name:'Home'}` | Sin escritura |

- La ruta pública es solo `Login` (`guards.ts:5`). **No hay «guarda de invitado»**: un usuario ya autenticado puede abrir `/login` (`guards.ts:13` devuelve `true` antes de mirar el token); por eso `LoginView.vue:16` contempla el modo `'login'` cuando hay sesión.
- `roleGuard` no redirige a Login si el rol es `null`: manda a Home (`guards.ts:37`), que a su vez muestra todos los módulos (§2.5).
- El propio comentario de `guards.ts:18-29` declara que es una guarda de UX y que la barrera real es `RequireRole`; ver §5.3 para la cobertura real de esa afirmación.

---

## 5. Camino 4 y 5 — Validación continua

### 5.1 Arranque en frío / recarga con token guardado

No hay código de «rehidratación»: el estado vive en `localStorage` y se relee de forma perezosa. Al cargar `main.ts` (`main.ts:11-13` monta router y app) la primera navegación dispara `beforeEach` → `authGuard` → `getValidStoredToken` (`auth.service.ts:58-66`). Resultado: token válido → se entra a la ruta (con rol del claim); token ausente/expirado/malformado → se borra (si existe) y se va a Login con `redirect`. **No se consulta al servidor** en ese momento: un token falso pero con forma válida y `exp` futuro pasa las guardas (`auth.service.ts:21` lo reconoce: «client-side UX only») hasta que la primera llamada API devuelva 401.

### 5.2 Validación por petición en el backend

Dos capas, en este orden:

1. **Identificación (middleware, nunca rechaza)** — `AuthBackend.authenticate` (`middlewares/authentication.py:14-40`): requiere `Authorization: Bearer <token>` con exactamente 2 partes (`:21-26`), `JWTHandler.decode` (`:32`, `jwt.py:32-41`, comprueba firma y `exp`); cualquier fallo (`JWTDecodeError`, `JWTExpiredError`) → `None` = anónimo (`:34-35`); sin `user_id` → anónimo (`:37-38`); si no, `CurrentUser(id=user_id)` (`:40`). **No consulta la BD.** `on_auth_error` (`server.py:23-33`) nunca se alcanza porque `AuthBackend` no lanza `AuthenticationError` *(Inferido)*.
2. **Exigencia (dependencia por router/endpoint)** — `AuthenticationRequired` (`authentication.py:13-21`): sin `token` Bearer o con `request.user.is_authenticated` falso → `401 {"error_code":401,"message":"Authentication required"}` (`authentication.py:7-10`, handler `server.py:47-52`). El mismo 401 sirve para ausente, malformado, firmado mal o expirado.

### 5.3 Quién exige qué (mapa de guardas del backend)

| Nivel | Dónde |
|-------|-------|
| Solo `AuthenticationRequired` | `sensor_router` (`api/v1/monitoring/sensor.py:8`), `storage_router` (`storage/router.py:11`), `tasks` (`tasks/__init__.py:11`), `microcontrollers` (`health_micro.py:9`), `hand` (`app/routers/hand.py:21`), `hand_mirror` (`:12`), `safety` (`:17`), `orders` (`:20`), `GET /v1/users/` y `/me` (`users.py:23`, `:82`) |
| `RequireDoctor` | Solo `GET /v1/patients/` y `POST /v1/patients/` (`api/v1/patients/patients.py:16`, `:23`) |
| `RequireAdmin` | Solo `POST /v1/users/doctors` (`users.py:52-54`) |
| `RequirePatient` | **Definido (`role.py:65`) y sin ningún uso** (`grep Require` en `api app core`) |
| `Permissions` (ACL) | `GET /v1/users/` y tareas (`users.py:26`, `tasks/tasks.py:19`, `:45`) |
| Sin autenticación | `POST /v1/users/`, `POST /v1/users/login`, `/v1/monitoring/health` (`health.py` sin dependencia), `/v1/devices` (`devices.py:12-15`), `/learning/*` (`learning.py:4-7`), WebSocket `/ws/live-session` (`live_session.py:23-37`, hace `accept()` sin token) |

`RequireRole` (`role.py:36-48`) **sí** consulta la BD (`get_by_id`, `:45`) y compara el rol **de la fila** (`user.role != self.role.value and not user.is_admin`, `:46`), no el claim del JWT.

---

## 6. Camino 6 — Interceptores HTTP y manejo de 401/403

Hay **cuatro estilos de petición** con comportamientos distintos ante 401:

| Estilo | Dónde se usa | Adjunta token | Maneja 401 |
|--------|--------------|---------------|-----------|
| `axios` instancia `api` | `services/emg.service.ts`, `health.service.ts`, `patient.service.ts` (`import api from "@/lib/api"`) | Interceptor request: `authHeaders()` → `Authorization` (`api.ts:12-18`) — token **validado** | Sí: `if (error.response?.status === 401) authService.handleUnauthorized()` (`api.ts:26-28`) |
| `authService.authFetch` | `hand-mirror.service.ts`, `safety.service.ts`, `lib/download.ts:10`, `PatientFreeView.vue:102` | `authHeaders()` (`auth.service.ts:126-131`) — validado | Sí: `if (response.status === 401) handleUnauthorized()` (`:138-140`), comentario «Mirror the axios interceptor» (`:136`) |
| `fetch` crudo con Bearer manual | `AppSidebar.vue:17-19` (`/me`), `DashboardView.vue:16-18` (`/patients/`) | Token **crudo** `getToken()` (`:14`, `:13`) | **No**; errores tragados (`catch(e){}`) |
| `fetch` sin token | `login`/`register` (`auth.service.ts:146`, `:166`); `PatientSessionView.vue:153` (`/v1/learning/next-gesture/…`) | No | No (para login/register es intencional; el comentario `api.ts:24-25` sobre bucles de login describe un riesgo que no aplica porque el login no usa axios) |

**Qué hace un 401** (axios o `authFetch`): `handleUnauthorized()` (`auth.service.ts:114-117`) → `clearToken()` (`localStorage.removeItem`) → `redirectToLogin()` (§2.2) → `window.location.hash = '#/login?redirect=…'` → vue-router reacciona al cambio de hash → `beforeEach` → Login es pública → se muestra Login. `console.error("API Error:", …)` se registra antes (`api.ts:23`).

**403: no hay manejo en el cliente.** `grep 403|Forbidden` en `frontend/src` solo encuentra un comentario (`auth.service.ts:17`). Un 403 (`RequireRole`, ACL, ownership) llega al código llamador como un error cualquiera; no limpia sesión ni redirige. **404 tampoco**: un usuario borrado produce 404 en `/me` y `RequireRole` (`base.py:32-36`), y el cliente no cierra sesión *(no existe endpoint de borrado de usuarios: `grep delete` en `api/` y controladores)*.

---

## 7. Camino 7 — Expiración del token

**Cliente** (`auth.service.ts:48-56`, `inspectToken`):
1. `decodePayload` falla → `malformed`.
2. `exp` ausente o `null` → **`valid`** (`:52`; el servidor decide).
3. `exp` no numérico/no finito → `malformed` (`:53`).
4. `exp + 5 <= Date.now()/1000` → `expired` (`:55`, holgura `EXPIRY_LEEWAY_SECONDS = 5`, `:7`).
5. Si el resultado no es `valid`, `getValidStoredToken` borra el token (`:61-63`).

Se evalúa **solo cuando algo lo invoca**: cada navegación (`authGuard`), cada request de `api` (interceptor `api.ts:13`), cada `authFetch`, `getRole()`, `isLoggedIn()`, y al construir la URL de un WebSocket (`lib/websocket.ts:8`). **No hay temporizador**: una pestaña quieta con el token vencido no hace nada hasta la siguiente acción. `AppSidebar` y `DashboardView` leen el token crudo (`getToken`) y por tanto enviarían un token vencido al servidor, que responde 401 (sin efecto en el cliente, §6).

**Servidor**: `jwt.decode` lanza `JWTExpiredError` (`jwt.py:38-39`), que `AuthBackend` convierte en anónimo (`authentication.py:34-35`) → `AuthenticationRequired` responde 401 (§5.2). Probado: `test_protected_dependency_rejects_expired_bearer_token` (`tests/core/fastapi/test_authentication_boundary.py:85`).

---

## 8. Camino 8 — Logout explícito

**Único punto de logout:** botón «Cerrar sesión» del sidebar (`AppSidebar.vue:133-144`) → `logout()` (`:54-57`):

```ts
authService.clearToken()   // localStorage.removeItem('emgt_access_token')
router.push('/login')
```

- **Entradas:** ninguna (usa el token almacenado).
- **Qué se graba:** solo se borra la clave de `localStorage` (`auth.service.ts:77-79`). **No hay llamada al backend** (no existe endpoint `logout`: `grep logout` en `backend/` sin resultados) y **no se pasa `redirect`**.
- **Consecuencia en el servidor:** el JWT sigue siendo válido hasta su `exp` (24 h); no hay `jti` ni lista de revocación (`jwt.py:24-30`; `grep revoke|blacklist` vacío).
- **No limpia nada más:** no resetea stores de Pinia, no cierra WebSockets del módulo `stores/session.ts` (`closeLink`, `:222-235`, no se invoca desde `logout`) *(Inferido: el estado en memoria persiste hasta recargar la página porque la navegación es SPA)*.
- **Efecto visual:** tras `clearToken()`, `isLoggedIn()` es falso, así que `LoginView.vue:16` abre **en modo «registro»** (no en «login»).
- **Home no tiene logout** (`HomeView.vue` no contiene `logout`/`clearToken`). Para cerrar sesión hay que entrar a una pantalla con sidebar.

---

## 9. Camino 9 — «Ir a login» desde Home (no es logout)

`HomeView.vue:185`: la tarjeta «Consentimiento y privacidad» hace `router.push('/login')`. **No borra el token.** Como `/login` es pública y no hay guarda de invitado (§4), el usuario ve el formulario en modo `'login'` (`LoginView.vue:16`, porque `isLoggedIn()` es verdadero). Al enviar, `authService.login` sobrescribe `emgt_access_token` (`auth.service.ts:156`): es de facto un «cambiar de cuenta» sin cerrar sesión antes. Si el usuario no envía el formulario y navega a otra ruta, sigue autenticado.

---

## 10. Camino 10 — WebSockets (validan, no crean)

| Socket | Cliente | Servidor | Token |
|--------|---------|----------|-------|
| `/v1/monitoring/sensor/ws/emg-stream` | `lib/websocket.ts:4-14` (`buildAuthenticatedWebSocketUrl`), usado en `DoctorEMGChart.vue:9`, `PatientMirrorView.vue:569`, `TestView.vue:37` | `authenticate_websocket` (`sensor.py:24`) | Va en la query `?token=` (`websocket.ts:10`) |
| `/ws/emg` | — (no encontré uso en el frontend: `grep "/ws/emg"` solo en backend) | `websocket.py:7-10` | `authenticate_websocket` |
| `/ws/live-session` | `stores/session.ts:53-58`, `:158` | `live_session.py:23-37` | **No lleva token** y el servidor hace `accept()` sin autenticar |

`authenticate_websocket` (`websocket_auth.py:29-48`): extrae el token de `Authorization` (`:19-24`, duplicado del parseo de `AuthBackend`; ver §14 D4) o de `?token=` (`:26`); sin token, firma inválida, expirado o sin `user_id` → `close(1008)` (`:33`, `:40`, `:45`); si es válido, `accept()` (`:47`).

Particularidades:
- La URL con token se construye **al evaluar** `buildAuthenticatedWebSocketUrl`: en `TestView.vue:37` se evalúa una vez al definir `WS_URL` (token congelado en ese momento); en `DoctorEMGChart.vue:9` y `PatientMirrorView.vue:569` se pasa como función y se reevalúa en cada reconexión (`EmgSerialPlotter.vue:102-104`, `:119-126`).
- El cierre `1008` **no dispara** `handleUnauthorized`: `EmgSerialPlotter.vue:166` solo reprograma la reconexión (`:119-126`). Un token expirado produce reconexiones con backoff; el siguiente `authHeaders()` borra el token localmente al evaluarse la URL (`websocket.ts:8` → `auth.service.ts:61-63`), pero no redirige a Login por sí mismo *(Inferido: no hay otro consumidor en ese bucle)*.
- El servidor valida solo al conectar; una conexión abierta sobrevive a la expiración (el bucle de `websocket.py:12-22` no revalida) *(Inferido)*.

---

## 11. Camino 11 — Otros usos de `GET /v1/users/me`

Búsqueda: `grep "users/me|/me"` en `frontend/src` y `backend/`.

| Uso | Evidencia |
|-----|-----------|
| Único consumidor real: `AppSidebar.vue:17` | §2.5 |
| Endpoint | `users.py:82-86` |
| Tests | `tests/api/v1/users/test_users.py:136-146` (`test_get_me`) |
| Otros consumidores en frontend | **Ninguno** |

`/me` no se usa para decidir rol, ni para validar sesión, ni para rehidratar estado: es solo el nombre en el sidebar.

---

## 12. Camino 12 — Refresh de token (búsqueda negativa)

**No existe un refresh operativo.** Buscado: `grep refresh` en `backend/{api,app,core}` y `frontend/src`.

- `AuthController.refresh_token` existe (`auth.py:107-116`) pero **ninguna ruta lo llama** (`users.py` solo define `/`, `/doctors`, `/login`, `/me`).
- El frontend descarta `refresh_token` (`auth.service.ts:155-156` solo lee `access_token`) y no hay un interceptor que reintente tras un 401.
- Si se invocara: usa `JWTHandler.decode` (rechaza un access token expirado, `auth.py:108`), por lo que no puede renovar un token ya vencido; `decode_expired` (`jwt.py:43-53`) está definido y **no se llama desde ningún sitio** salvo pruebas. Además emitiría un access token con **solo `user_id`**, sin `role` (`auth.py:114`), perdiendo el claim del que depende la UI.
- El refresh token emitido tiene la misma vida (24 h) que el access y claims idénticos para todos los usuarios (`sub="refresh_token"`, `auth.py:104`).

En términos prácticos: la duración de la sesión es **24 h fijas desde el login** y luego hay que volver a iniciar sesión.

---

## 13. Estados de la sesión y quién los cambia

| Estado | Cómo se reconoce | Quién entra a él | Quién sale de él |
|--------|------------------|------------------|------------------|
| **Anónima** | Sin clave `emgt_access_token` | Estado inicial; `clearToken` (logout `AppSidebar.vue:55`, 401 `auth.service.ts:115`, limpieza `:62`) | `login`/`register` → `setToken` (`:156`) |
| **Autenticada, rol `doctor`** | Token válido con `role=doctor` | `login` de un usuario `role='doctor'` (`auth.py:102`) — cuentas creadas por `seed_doctors.py:55-62` | Expiración, 401, logout |
| **Autenticada, rol `patient`** | Token válido con `role=patient` | `login`/auto-login de paciente (`auth.py:57-59`) | ídem |
| **Autenticada, rol desconocido (`null`)** | Token válido sin `role` o con valor distinto (p. ej. emitido por `refresh_token`) | Token sin claim `role` | ídem. UI: Home y sidebar muestran todo (§2.5); `roleGuard` bloquea toda ruta con `meta.role` |
| **Expirada** | `exp + 5 s <= ahora` (cliente) o `JWTExpiredError` (servidor) | Paso del tiempo (24 h) | El cliente la convierte en *anónima* al siguiente acceso (`auth.service.ts:61-63`); el servidor responde 401 |
| **Inválida / malformada** | No son 3 segmentos, no es JSON, `exp` no numérico (cliente); firma incorrecta (servidor) | Manipulación del `localStorage` | Cliente: borrada a *anónima*. Servidor: 401 |
| **Válida local pero rechazada por el servidor** | Token con forma correcta y `exp` futuro pero firma falsa | Manipulación | El primer 401 por `api`/`authFetch` la borra (`api.ts:26-28`); por `fetch` crudo no (§6) |
| **Cuenta eliminada/degradada con token vivo** | Token válido, usuario ya no existe o cambió de rol | *(Inferido)* administración manual de BD | `/me` y `RequireRole` → 404/403; rutas con solo `AuthenticationRequired` siguen funcionando (`authentication.py:13-21` no consulta la BD) |

No existe estado «bloqueada/deshabilitada» (la tabla `users` no tiene `is_active`: `models/user.py:42-51`).

---

## 14. Puntos donde dos caminos hacen «lo mismo» con código distinto

| ID | Qué se duplica | Variante A | Variante B (y C…) | Diferencia relevante |
|----|----------------|------------|--------------------|----------------------|
| **D1** | **Rol → qué módulos ve el usuario** | Home: `allModules` + filtro (`HomeView.vue:14-79`) | Sidebar: `allMain`/`allSession` + filtros (`AppSidebar.vue:33-47`); rutas: `meta.role` (`index.ts:20-79`); backend: `RequireRole` (`role.py:36-48`) | Cuatro tablas independientes. Home lista Espejo (`/patient/mirror`) y el sidebar **no**; el sidebar lista `/test` y Home **no**; Home añade la tarjeta Almacenamiento con `role !== 'patient'` (`:178`) mientras que el filtro usa `!role.value ||` (`:78`): ambos «fallan abierto» con `role=null`, el router «falla cerrado» (`guards.ts:34-37`) |
| **D2** | **Construir `?redirect=`** | `authGuard` → objeto de query con `to.fullPath` (`guards.ts:15`) | `redirectToLogin` → cadena de hash con `encodeURIComponent(currentAppPath())` (`auth-redirect.ts:28-32`) | Mismo propósito, dos codificaciones. El cliente que lo consume es único: `LoginView.vue:67-68` |
| **D3** | **Destino «seguro» tras un rechazo** | `roleGuard` → `Home` (`guards.ts:37`) | Logout → `'/login'` (`AppSidebar.vue:56`); botón de Home → `'/login'` (`HomeView.vue:185`); `LoginView` sin `redirect` → `'/'` (`:68`) | Cuatro destinos fijos distintos; solo uno conserva el origen |
| **D4** | **Parseo del token Bearer** | HTTP: `AuthBackend` (`middlewares/authentication.py:21-29`: `split(" ")`, `scheme.lower()=="bearer"`) | WebSocket: `_extract_token` (`websocket_auth.py:18-26`: `split(" ")`, `len==2`, `lower()=="bearer"`, más fallback `?token=`) | Misma lógica, copiada; el WS acepta además query param |
| **D5** | **Decodificar JWT y sacar `user_id` → `CurrentUser`** | `AuthBackend` (`authentication.py:31-40`) | `authenticate_websocket` (`websocket_auth.py:36-48`) | Duplicado literal salvo que HTTP devuelve anónimo y WS cierra el socket |
| **D6** | **Recuperar al usuario con `get_by_id(request.user.id)`** | `get_current_user` (`current_user.py:11`) | `RequireRole.__call__` (`role.py:45`), `AdminRequired.__call__` (`:58`), `get_user_principals` (`permissions.py:37`) | Cuatro consultas separadas por petición si se combinan |
| **D7** | **Fuente del rol** | Cliente: claim `role` del JWT (`auth.service.ts:98-99`) | Servidor: columna `users.role` (`role.py:46`); y `/me` devuelve `role` (`schemas/responses/users.py:10`) pero el cliente lo ignora (`AppSidebar.vue:20-25`) | Si el rol cambia en BD con token vivo, la UI sigue mostrando la interfaz del claim hasta nuevo login |
| **D8** | **Leer el token** | `getValidStoredToken()` vía `authHeaders/isLoggedIn/getRole` (`auth.service.ts:58-66`) | `getToken()` crudo en `AppSidebar.vue:14` y `DashboardView.vue:13` | El crudo envía tokens expirados y no los limpia |
| **D9** | **Hacer una petición autenticada** | `axios` `api` (`api.ts`) | `authFetch` (`auth.service.ts:126-143`); `fetch` + Bearer manual (`AppSidebar.vue:17`, `DashboardView.vue:16`) | Solo las dos primeras manejan 401 (§6) |
| **D10** | **Manejo de 401** | Interceptor `api.ts:26-28` | `authFetch` `auth.service.ts:138-140` (comentario explícito: «Mirror the axios interceptor») | Dos copias que deben mantenerse sincronizadas a mano; ambas delegan en `handleUnauthorized` |
| **D11** | **Claims al emitir un token** | `login`: `{user_id, role}` (`auth.py:101-103`) | `refresh_token`: `{user_id}` (`auth.py:114`) | El refresh (no usado) pierde `role` |
| **D12** | **Validadores de contraseña/usuario** | `RegisterUserRequest` (`requests/users.py:25-51`) | `RegisterDoctorRequest` (`:65-91`) | Código idéntico copiado; el frontend no replica estas reglas (medidor solo visual) |

---

## 15. Observaciones y riesgos (hechos, no cambios)

1. **`RequireRole` no es la barrera «en cada petición»** que dicen `guards.ts:19-29` y `auth.service.ts:10-17`: solo protege `/v1/patients/` (GET/POST) y el alta de doctores (§5.3). Un token de paciente con `Authorization` superaría `AuthenticationRequired` en `storage`, `sensor`, `hand`, `orders`, `tasks`… *(Inferido a partir de §5.3; no se ejecutó una petición cruzada)*.
2. **`is_admin` nunca se asigna a `True`** en el código: solo `models/user.py:47` (`default=False`) y lecturas en `role.py`/`permissions.py` (`grep is_admin` en `backend`). `seed_doctors.py:55-62` tampoco lo fija. Por lo tanto `POST /v1/users/doctors` (`users.py:52-54`) es inalcanzable salvo edición manual de BD, y las cuentas de doctor se crean solo con `python seed_doctors.py`.
3. **Sin revocación ni renovación:** token de 24 h fijos (`config.py:27`); logout solo cliente; refresh muerto (§12).
4. **Cuenta eliminada o cambiada con token vivo** (§13): rutas con solo `AuthenticationRequired` no consultan la BD (`authentication.py:19-21`).
5. **WebSocket `/ws/live-session` sin autenticación** (`live_session.py:23-37`) y el cliente no envía token (`stores/session.ts:53-58`). `/learning/*` y `/v1/devices` tampoco exigen sesión (`learning.py:4-7`, `devices.py:12-15`).
6. **El token viaja en la URL** de los WebSockets (`websocket.ts:10`), con el riesgo habitual de aparecer en logs de proxy.
7. **`PatientSessionView.vue:153`** llama a `/v1/learning/next-gesture/…` sin token, mientras `LEARNING_BASE_URL` documenta que el router está fuera de `/v1` (`constants.ts:26-27`); probablemente 404 *(Inferido: no se ejecutó)*.
8. **Nginx** (`frontend/nginx.conf:13-17`) solo proxia `/v1/`; `/ws/live-session`, `/hand/*` y `/learning/*` solo están en el proxy de Vite (`vite.config.ts:22-36`), así que fuera del servidor de desarrollo *(Inferido)* esas rutas no llegarían al backend con el nginx del repo.
9. El `get_by_id` del backend interpola la función incorporada `id` en el mensaje 404 (`base.py:34`: `{id}` en vez de `{id_}`), por lo que el texto del error muestra `<built-in function id>` *(Inferido por lectura; no ejecutado)*.
10. **Tras logout el formulario abre en modo «registro»** (`LoginView.vue:16`) y Home no ofrece logout (§8, §9).

---

## 16. Búsquedas negativas (qué se buscó y no existe)

| Pregunta | Búsqueda | Resultado |
|----------|----------|-----------|
| ¿Cookies de sesión? | `set_cookie|cookie` en `backend`; `document.cookie` en `frontend/src` | Ninguna (solo `allow_credentials=True` en CORS, `server.py:106`, sin efecto práctico) |
| ¿Sesión en tabla/Redis? | modelos en `backend/app/models/`; `Cache.init` | No; caché desactivado (`server.py:120-122`) |
| ¿Endpoint de logout/revocación? | `logout|revoke|blacklist` en `backend` | Ninguno |
| ¿Endpoint/uso de refresh? | `refresh` en `api app core` y `frontend/src` | Solo el método muerto `auth.py:107-116` |
| ¿Renovación deslizante del token? | `JWTHandler.encode` | Solo en login y en el refresh muerto |
| ¿Estado de auth en Pinia? | `stores/*.ts` | No |
| ¿Guarda de invitado (redirigir al logueado fuera de `/login`)? | `guards.ts`, `index.ts` | No existe |
| ¿Manejo de 403 en el cliente? | `403|Forbidden` en `frontend/src` | No |
| ¿Verificación de firma en el cliente? | `auth.service.ts:21` | No, deliberado |
| ¿Cierre de sesión por inactividad / temporizador de expiración? | `setTimeout|setInterval` ligado a token | No (solo reconexión de WS) |
| ¿Otros usos de `/me`? | `users/me` en `frontend/src` | Solo `AppSidebar.vue:17` |
| ¿Cambio de contraseña, recuperación, verificación de correo? | `password` en `api/` y `controllers/` | No hay rutas |
| ¿Ruta comodín / 404 en el router? | `index.ts` | No |
| ¿Quién puede ser admin? | `is_admin` en `backend` | Nadie; ver §15.2 |
