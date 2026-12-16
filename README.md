# QalitiRadar

**Mide la calidad de tu software con ISO/IEC 25010:2023: el código, la aplicación desplegada o ambos, y por qué no puntúan igual.**

[![Pruebas](https://github.com/Ashdamy/QalityRadar/actions/workflows/pruebas.yml/badge.svg?branch=main)](https://github.com/Ashdamy/QalityRadar/actions/workflows/pruebas.yml)
[![Auditoría de dependencias](https://github.com/Ashdamy/QalityRadar/actions/workflows/dependencias.yml/badge.svg?branch=main)](https://github.com/Ashdamy/QalityRadar/actions/workflows/dependencias.yml)
[![Licencia MIT](https://img.shields.io/badge/licencia-MIT-3cc9d0)](LICENSE)
![Python 3.11+](https://img.shields.io/badge/python-3.11%2B-3776ab)
![Next.js 16](https://img.shields.io/badge/Next.js-16-000000)
![ISO/IEC 25010:2023](https://img.shields.io/badge/ISO%2FIEC-25010%3A2023-5fd4da)

Escáner de calidad de software basado en **ISO/IEC 25010:2023**. Analiza el código de un repositorio de GitHub, una aplicación ya desplegada, o ambos a la vez, y devuelve una puntuación por característica —con su desglose por subcaracterística—, hallazgos, riesgos y un plan de mejora priorizado.

![Resultado de un análisis](docs/screenshots/04-resultado-del-analisis.png)

> **In English:** QalitiRadar is an open-source software quality scanner built on the ISO/IEC 25010:2023 quality model. It analyzes a public GitHub repository, a deployed web application, or both, and returns a score per quality characteristic, findings with concrete fixes, and a prioritized improvement plan. In combined mode it explains *why* the code and the production site score differently, for example when the hosting platform adds security headers the repository itself lacks. Untrusted code is never executed: analysis is static and runs in an isolated, network-less container. The interface and documentation are in Spanish.

### Lo que lo hace distinto

- **Código frente a producción.** No se limita a un lado: compara el repositorio con lo que de verdad llega a los usuarios y explica la diferencia.
- **Los puntos se ganan.** Cada característica parte de cero y solo sube con evidencia; un hallazgo grave pone techo a la nota.
- **Hallazgos accionables.** Cada uno dice por qué importa y cómo arreglarlo, y el plan de mejora los ordena por lo que ganarías.
- **Seguro con código ajeno.** Nunca ejecuta lo que analiza; el aislamiento está verificado con pruebas reales contra Docker.
- **Honesto con sus límites.** Lo que no mide lo dice, y la confianza del resultado baja en consecuencia.

---

## Qué hace

| Modo | Qué analiza | Características ISO |
|---|---|---|
| **Repositorio** | El código fuente de un repositorio público de GitHub | 5, más un indicador de salud aparte |
| **URL** | Una aplicación ya desplegada, sin acceso al código | 5 |
| **Combinado** | Ambos, y explica **por qué no puntúan igual** | 10 |

> **La aplicación se centra en los repositorios.** Los modos URL y combinado siguen en el código y en la API, y sus informes ya hechos se pueden abrir, pero la interfaz no los ofrece por ahora.

Entre los dos modos se cubren **8 de las 9** características de la norma. La que falta, **protección** (*safety*), queda fuera a propósito: exige evaluación humana del riesgo real del sistema y no se puede inferir leyendo código o HTML.

El modo combinado es el que más información da. Cuando el código y la producción cuentan historias distintas, esa diferencia es accionable:

- **Código malo, producción buena** → la plataforma de despliegue te está regalando HTTPS, compresión y cabeceras. Esa ventaja no es tuya: desaparece si cambias de proveedor.
- **Código bueno, producción mala** → el proyecto está bien hecho pero mal desplegado, y esa calidad no le llega a quien usa la aplicación.

Además: histórico y comparación entre análisis, exportación a PDF, enlaces públicos temporales para compartir un informe, avisos cuando la calidad empeora, y **seguimiento continuo** de proyectos enganchados.

## La puntuación es exigente a propósito

**Los puntos se ganan, no se regalan.** Cada dimensión parte de cero y solo sube con evidencia real. Un repositorio vacío no puntúa alto por no tener problemas detectados: puntúa bajo porque no demuestra nada.

Además hay techos por gravedad: un hallazgo **crítico** limita la nota a 40 y uno **alto** la limita a 70, por buena que sea el resto del análisis. Un secreto filtrado no se compensa con buena documentación.

Ser exigente no es lo mismo que ser injusto. La escala se contrasta contra proyectos de calidad conocida, con análisis reales fijados en las pruebas de calibración:

| Proyecto | Nota |
|---|---|
| axios/axios | 63 |
| pallets/flask | 58 |
| octocat/Hello-World (repositorio de ejemplo, vacío) | 2 |

Hasta octubre de 2026 eran 68, 64 y 7: la **actividad del proyecto** (estrellas, forks, frescura) pesaba un 15% de la nota, y no es calidad según ISO/IEC 25010. Ahora se enseña aparte, como indicador de salud, y no entra en la nota.

> Las puntuaciones son una aproximación al modelo ISO/IEC 25010:2023. **No constituyen una certificación oficial.** El mapeo completo, con sus límites declarados, está en [`docs/ISO_25010_MAPPING.md`](docs/ISO_25010_MAPPING.md).

---

## Cómo se usa

### 1. Entrar

Con email y contraseña, o conectando tu cuenta de GitHub.

![Pantalla de inicio de sesión](docs/screenshots/01-inicio-sesion.png)

### 2. Elegir un repositorio

Al entrar se ve directamente la lista de tus repositorios públicos. Si entraste con correo, ahí mismo se conecta GitHub.

### 3. Lanzar el análisis

Elige uno y pulsa **Analizar seleccionado**. El menú de arriba lleva a tus análisis y al seguimiento.

### 4. Leer el resultado

Puntuación global, radar por dimensiones, resumen generado y la lista de hallazgos ordenada por gravedad.

![Resultado del análisis](docs/screenshots/04-resultado-del-analisis.png)

El radar y el desglose por dimensión enseñan dónde está el problema, no solo cuánto duele:

![Dimensiones del análisis](docs/screenshots/04b-dimensiones.png)

### 5. Compartir el informe

Genera un enlace público y temporal. Quien lo reciba no necesita cuenta.

![Crear un enlace para compartir](docs/screenshots/05-compartir-informe.png)

El enlace caduca a los 7 días (30 como máximo) y se puede revocar en cualquier momento.

![Informe público](docs/screenshots/06-informe-publico.png)

### 6. Dejar un proyecto vigilado

Engancha un repositorio y se reanaliza solo cuando subes código. Recibes un aviso con cómo evolucionó.

![Pantalla de seguimiento](docs/screenshots/07-seguimiento.png)

Comprobar si algo cambió cuesta **una llamada a la API de GitHub y no descarga tu código**; el análisis completo solo se lanza cuando de verdad hay un commit nuevo. Sin esa distinción, vigilar tres proyectos serían decenas de análisis diarios inútiles.

---

## Puesta en marcha

### Requisitos

- Docker y Docker Compose
- Python 3.11 o superior
- Node.js 24 (npm 11): el `package-lock.json` está escrito con npm 11 y `npm ci` falla con npm 10

### 1. Servicios de datos

```bash
docker compose up -d postgres redis
```

PostgreSQL queda en el puerto **5433** del host, no en el 5432, para no chocar con una instalación nativa.

### 2. Configuración

```bash
cp backend/.env.example backend/.env
```

Rellena `backend/.env`:

| Variable | Cómo obtenerla |
|---|---|
| `JWT_SECRET` | Cualquier cadena larga y aleatoria |
| `ENCRYPTION_KEY` | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` |
| `GITHUB_CLIENT_ID` / `GITHUB_CLIENT_SECRET` | Crea una OAuth App en GitHub con callback `http://localhost:3000/auth/github/callback` |
| `HUGGINGFACE_API_KEY` | Opcional. Sin ella los resúmenes se generan con plantilla en vez de con IA |

Ejecutando fuera de Docker, apunta a `localhost`:

```
DATABASE_URL=postgresql+psycopg://qalitiradar:qalitiradar_dev@localhost:5433/qalitiradar
REDIS_URL=redis://localhost:6379/0
```

### 3. Backend

```bash
cd backend
pip install -r requirements.txt   # versiones exactas y con hash, las mismas que audita la CI
alembic upgrade head
uvicorn app.main:app --reload --port 8000
```

### 4. Worker

En otra terminal. **Corre en el host, no en un contenedor**, para poder lanzar los contenedores de análisis sin montar el socket de Docker dentro de otro contenedor — que es una vía clásica de escalada a root.

```bash
cd backend
celery -A app.worker.celery_app worker --loglevel=info --pool=solo
```

Y el planificador, para el seguimiento continuo y la purga:

```bash
celery -A app.worker.celery_app beat --loglevel=info
```

> En Windows tienen que ser dos procesos: la opción `-B` del worker no está soportada.

### 5. Imagen del sandbox

```bash
docker build -t qaliti/analyzer:latest ./analyzer
```

### 6. Frontend

```bash
cd frontend
npm ci
npm run dev
```

Abre **http://localhost:3000**.

---

## Cómo está construido

```
Navegador ──▶ Next.js ──▶ FastAPI ──▶ PostgreSQL
                             │
                             ▼
                        Redis (cola)
                             │
                             ▼
                      Worker de Celery ──▶ Contenedor de análisis
                                             (aislado, sin red)
```

**Backend:** Python 3.11, FastAPI, SQLAlchemy 2.0, Alembic, PostgreSQL 16, Celery, Redis
**Frontend:** Next.js 16 (App Router), React 19, TypeScript, Tailwind CSS 4
**Análisis:** Gitleaks en sandbox, OSV.dev para vulnerabilidades de dependencias
**Informes:** ReportLab · **Resúmenes:** Hugging Face (con plantilla de respaldo)

### Seguridad

El código ajeno **nunca se ejecuta**. El análisis es estático y corre dentro de un contenedor efímero:

```
--network=none --read-only --cap-drop=ALL --security-opt=no-new-privileges
--memory=512m --cpus=0.5 --pids-limit=100 --user 65534:65534
```

El aislamiento está **verificado con pruebas reales contra Docker**, no solo declarado: un contenedor que intenta salir a internet falla, y uno que intenta escribir en el repositorio montado es rechazado.

Al analizar una URL se resuelve el DNS y se valida la IP **en cada salto de redirección**, no solo en la dirección inicial, para que una redirección no pueda apuntar a la red interna.

### Control sobre cada análisis

Desde **Ver todos tus análisis** se llega a todo lo que has analizado, incluidos los de dirección, que antes no colgaban de ninguna pantalla. Desde ahí se puede **cancelar** uno en marcha —devuelve el hueco de cuota al momento— y **reintentar** uno que no terminó bien, reutilizando el mismo identificador para que los enlaces que ya repartiste sigan valiendo. Los primeros tres reintentos no gastan cuota: si falló por un corte de red, no tiene por qué pagarlo quien lo pidió.

Al lanzar un análisis de repositorio se puede indicar **rama**, y si el commit no ha cambiado desde el último análisis reciente se devuelve ese en vez de repetirlo. Pasadas 24 horas se vuelve a analizar aunque el commit sea el mismo: el código no cambió, pero las vulnerabilidades conocidas de sus dependencias sí pueden haberlo hecho.

### Insignia para tu README

Desde la pantalla de repositorios, el botón **Insignia** genera el markdown listo para pegar:

```markdown
[![Calidad](https://tu-dominio/api/badge/<token>.svg)](https://tu-dominio)
```

Muestra la nota del último análisis y se actualiza sola. No caduca —una insignia que se apaga deja una imagen rota en tu portada— y se apaga cuando quieras. Solo publica la cifra: ni el nombre del repositorio ni los hallazgos.

El inventario completo de defensas —y, con la misma franqueza, lo que **no** está cubierto— está en [`docs/SECURITY.md`](docs/SECURITY.md).

---

## Pruebas

```bash
cd backend && pytest              # más de mil pruebas
cd frontend && npx playwright test # recorridos end-to-end
```

GitHub las ejecuta solas en cada pull request ([`pruebas.yml`](.github/workflows/pruebas.yml)), junto con el lint, los tipos y la compilación del frontend. Corren en Linux y con Docker, así que allí también se ejecutan las que en Windows se saltan: las de enlaces simbólicos y las del aislamiento.

Las end-to-end usan un navegador real contra la aplicación en marcha. Requieren los servicios levantados, una base de datos cuyo nombre acabe en `_test` y que el backend envíe el correo a Mailpit (`SMTP_HOST=localhost`, `SMTP_PORT=1025`, `SMTP_STARTTLS=false`): leen de ahí el enlace de verificación.

---

## Documentación

| Documento | Contenido |
|---|---|
| [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) | Componentes, flujos y riesgos de seguridad |
| [`docs/DATA_MODEL.md`](docs/DATA_MODEL.md) | Esquema completo: tablas, relaciones e índices |
| [`docs/ISO_25010_MAPPING.md`](docs/ISO_25010_MAPPING.md) | Qué señal alimenta cada característica del estándar |
| [`docs/SECURITY.md`](docs/SECURITY.md) | Todas las defensas del sistema, y lo que **no** está cubierto |
| [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md) | Cómo ponerlo en internet, y qué cerrar antes de abrirlo |
| [`docs/ROADMAP.md`](docs/ROADMAP.md) | Plan por semanas con criterios de salida |
| [`RESUME.md`](RESUME.md) | Bitácora del desarrollo y decisiones tomadas |

---

## Límites conocidos

Se declaran porque afectan a cómo hay que leer los resultados:

- **Solo repositorios públicos.** Los privados quedan fuera del alcance actual.
- **Se analiza una sola página** en el modo URL, la que se indique — no el sitio entero.
- **El modo URL es análisis estático por defecto**: lee el HTML y las cabeceras HTTP. Con `NAVEGADOR_REAL=true` y la imagen `navegador/` construida, además abre la página en un navegador aislado y mide las Core Web Vitals con Lighthouse y la accesibilidad con axe-core; esa medición llega unos segundos después del resultado estático. Ver [`docs/ISO_25010_MAPPING.md`](docs/ISO_25010_MAPPING.md).
- **Sin la medición en navegador, las comprobaciones de accesibilidad son estáticas** sobre el HTML y no sustituyen a una auditoría con axe-core.
- **La calidad del código solo se analiza en Python, JavaScript y TypeScript.** En otros lenguajes la mantenibilidad sale de una parte del código; cuando lo analizado baja del 70%, el resultado lo avisa y la confianza baja.
- **La actividad del proyecto no forma parte de ISO/IEC 25010** y por eso no entra en la nota: se enseña aparte, como indicador de salud.
- **La referencia por lenguaje es simulada**, y así se rotula en pantalla, hasta que haya datos reales.

---

## Estado

Los tres modos de análisis funcionan de principio a fin. Queda el despliegue en producción.

Las defensas que hacen falta para abrirlo al público están implementadas: verificación del correo, recuperación de contraseña, tope global de análisis simultáneos, límite de registros por IP, longitud mínima de contraseña, revocación real de sesión y `noindex` en los informes compartidos. Los detalles y qué ajustar según la máquina están en [`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md).

Antes de abrirlo hay que rellenar los datos de la empresa en la política de privacidad y los términos, y conectar un servidor de correo de producción.

## Contribuir

Las contribuciones son bienvenidas, y no hace falta escribir código para ayudar:

- **Prueba un análisis y cuéntalo.** Si una nota te parece injusta, abre un [issue](https://github.com/Ashdamy/QalityRadar/issues) con el repositorio o la URL que analizaste: así se calibra la escala.
- **Propón una señal nueva** para una característica que hoy no se mide. [`docs/ISO_25010_MAPPING.md`](docs/ISO_25010_MAPPING.md) indica cuáles faltan.
- **Código:** crea una rama desde `main`, añade pruebas para lo que cambies y comprueba que `pytest` pasa antes de abrir el pull request.

Si el proyecto te resulta útil, una ⭐ ayuda a que otros lo encuentren.

## Licencia

[MIT](LICENSE). Puedes usarlo, modificarlo y distribuirlo libremente, citando la autoría.
