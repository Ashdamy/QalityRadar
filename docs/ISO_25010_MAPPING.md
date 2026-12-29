# Mapeo a ISO/IEC 25010:2023

> El spec exige documentar cómo cada métrica se relaciona con la norma y aclarar que esto es una aproximación, no una certificación. Este documento cumple esa obligación.

## Advertencia previa, y va en serio

**ISO/IEC 25010 no define un algoritmo de puntuación.** La norma describe un *modelo de calidad*: un vocabulario de características y sub-características para razonar sobre la calidad de un producto software. No dice cuántos puntos vale un README, ni qué proporción de tests es aceptable.

Por tanto:

- Las rúbricas de este proyecto son **criterio nuestro**, no de la norma. Están todas en un solo archivo ([`backend/app/services/scoring_service.py`](../backend/app/services/scoring_service.py)) precisamente para que se puedan leer, discutir y ajustar.
- Una puntuación alta aquí **no acredita conformidad con ISO/IEC 25010**, ni sustituye una evaluación formal según ISO/IEC 25040.
- Medimos lo que se puede observar leyendo un repositorio. Muchas subcaracterísticas de la norma (eficiencia de desempeño, capacidad de interacción, compatibilidad) requieren ejecutar el software, y para eso está el modo de análisis de URL.

## Cubrimos 8 de las 9 características de ISO/IEC 25010:2023

El modelo es el de la **revisión de 2023**. Frente a la de 2011 tiene nueve características en vez de ocho: renombra dos, añade una y reorganiza algunas subcaracterísticas.

| Característica (2023) | Antes (2011) | ¿La cubrimos? | Dónde | Clave interna |
|---|---|---|---|---|
| Adecuación funcional | igual | ✅ Parcial | Repositorio | `functional_suitability` |
| Eficiencia de desempeño | igual | ✅ Parcial | URL | `performance` |
| Compatibilidad | igual | ✅ Parcial | URL | `compatibility` |
| **Capacidad de interacción** | Usabilidad | ✅ Parcial | URL | `usability` (+ `accessibility`) |
| Fiabilidad | igual | ✅ Parcial | Repositorio | `reliability` |
| Seguridad | igual | ✅ Parcial | Repositorio + URL | `security` |
| Mantenibilidad | igual | ✅ Parcial | Repositorio | `maintainability` |
| **Flexibilidad** | Portabilidad | ✅ Parcial | Repositorio | `portability` |
| **Protección** (*safety*) | — (nueva) | ❌ **Fuera a propósito** | — | — |

### Por qué las claves internas no se renombran

`usability` y `portability` siguen siendo las claves internas aunque la etiqueta sea "Capacidad de interacción" y "Flexibilidad". Se evaluó renombrarlas y **no compensa**:

- El nombre de cada dimensión está guardado como texto en cada análisis ya hecho (`dimensions.name`), en las comparaciones entre análisis y en los `raw_data`. Renombrar exige migrar todo el histórico; si la migración se quedara a medias, un proyecto compararía "portability" con "flexibility" y vería una dimensión desaparecer y otra aparecer de la nada.
- `usability` es además un valor del enum de Postgres `finding_type`, y quitar un valor de un enum en Postgres obliga a recrear el tipo.
- El modo combinado guarda las dimensiones como `codigo:portability`, `produccion:usability`.

Cambiar la etiqueta da al usuario exactamente lo mismo sin tocar un solo dato. Las etiquetas viven en un único sitio por lado: [`backend/app/services/iso25010.py`](../backend/app/services/iso25010.py) y [`frontend/src/lib/dimensiones.ts`](../frontend/src/lib/dimensiones.ts). Antes había tres copias en cada lado y se desfasaban entre sí.

### Accesibilidad en 2023

La norma de 2023 deja de tener una subcaracterística llamada "accesibilidad": lo cubre la **inclusividad** (y en parte la **asistencia al usuario**), dentro de la capacidad de interacción. El modo URL la sigue midiendo como eje propio, con la etiqueta "Accesibilidad (inclusividad)", porque se comprueba con pruebas distintas y tiene su propio peso.

### Protección (safety), fuera a propósito

**Protección (safety) queda fuera a propósito, porque exige evaluación humana del riesgo real del sistema y no se puede inferir leyendo código o HTML.**

Es la característica nueva de 2023: que el sistema no ponga en peligro a personas, bienes o el entorno (restricción operativa, identificación de riesgos, comportamiento a prueba de fallos, avisos de peligro, integración segura). Saber si un fallo de un programa puede herir a alguien depende de dónde se usa, no de cómo está escrito. Como no suma ni resta a la nota, por decisión de producto **no se muestra** en el radar, la lista, el informe compartido ni el PDF.

### La actividad del proyecto: aparte, fuera de la nota

El spec incluía "Actividad del proyecto" como sexta dimensión con un 15% de la nota global. **No es una característica de ISO/IEC 25010**: puntúa la frescura de los commits, que el repositorio tenga descripción y temas, y las **estrellas y forks**. Son señales de que un proyecto está vivo y tiene ojos encima, no de su calidad. Con ella dentro, un repositorio popular sacaba nota por ser popular.

Desde ahora:

- **Se sigue calculando** y se enseña como **"Indicador de salud del proyecto (no forma parte de ISO/IEC 25010)"**, fuera del radar, de la lista de características y de la nota global. En el PDF va con los datos del análisis, al final.
- **No pesa.** Se guarda como dimensión con peso 0, y los cinco pesos restantes se **renormalizan** sobre 0,85 para que sumen 1,0 conservando su proporción:

  | Característica | Peso del spec | Peso actual |
  |---|---|---|
  | Adecuación funcional | 15% | 17,6% |
  | Fiabilidad | 20% | 23,5% |
  | Seguridad | 20% | 23,5% |
  | Mantenibilidad | 20% | 23,5% |
  | Flexibilidad | 10% | 11,8% |

- **El modo combinado** pondera cada lado por cuántas características ISO mide. Antes el repositorio contaba seis y pesaba más que la URL; ahora son cinco y cinco, y pesan lo mismo.
- **El resumen de IA tampoco la menciona**: si no, "lo más sólido" de casi cualquier proyecto popular serían sus estrellas.

**Recalibración**, con análisis reales hechos con el motor actual (las métricas están en [`tests/fixtures/calibracion_2026_10.json`](../backend/tests/fixtures/calibracion_2026_10.json) y las notas fijadas en [`tests/test_salud_del_proyecto.py`](../backend/tests/test_salud_del_proyecto.py)):

| Proyecto | Con actividad | Sin actividad | Su actividad |
|---|---|---|---|
| axios/axios | 68,8 | **63,3** | 100 |
| pallets/flask | 64,0 | **57,6** | 100 |
| octocat/Hello-World (vacío) | 7,4 | **2,1** | 37 |

Bajan las tres, y es lo esperado: las tres tenían la actividad por encima de su media, y Hello-World, un repositorio sin código, sacaba 5 de sus 7 puntos por sus estrellas. La escala sigue discriminando: las referencias por encima de 55, el repositorio vacío por debajo de 5.

**Los análisis ya guardados** se recalculan con la fórmula nueva (migración `0023`, reversible), junto con las diferencias guardadas en las comparaciones. Sin eso, el primer análisis después del cambio "bajaría" respecto al anterior sin que el código hubiera cambiado: el aviso de caída de nota saltaría en falso y la gráfica de evolución tendría un escalón sin significado. Los **análisis combinados** ya guardados conservan su nota, porque su explicación de la discrepancia cita las notas en prosa y reescribirla sería inventarla.

---

## Desglose por subcaracterística

Cada dimensión se guarda con su desglose: cuántos puntos sacó en cada subcaracterística y de cuántos posibles. La suma del desglose es exactamente la nota de la dimensión. Se ve en el panel (pulsando cada dimensión), en el informe compartido y en el PDF.

Tres tipos de fila:

- **Subcaracterística medida**: puntos ganados / máximo.
- **Grupo que no es de la norma** (marcado "no es ISO"): suma puntos porque mide algo útil —la gobernanza del proyecto, el CI/CD—, pero ISO/IEC 25010 no lo recoge y no se le hace pasar por lo que no es.
- **Subcaracterística sin medir**: la norma la define y aquí no se comprueba. Se lista para que se vea el hueco, **sin puntos**: un 0 diría "se miró y está mal", y la verdad es "no se miró".

**Dónde se guarda:** en una columna JSONB propia, `dimensions.subcharacteristics` (migración `0022`), y no dentro de `raw_metrics`. `raw_metrics` es lo que midieron los analizadores, la *entrada* de la puntuación, y además se copia a `analyses.raw_data`, que lee la comprobación de correspondencia del modo combinado. El desglose es el *resultado*; mezclarlos haría que una clave calculada pudiera tomarse por una medida. Los análisis anteriores a la migración no tienen desglose y no se recalcula hacia atrás: sus métricas se puntuaron con rúbricas que pudieron cambiar, y un desglose que no cuadrase con la nota guardada sería peor que ninguno.

**El desglose no cambió ninguna nota.** Se comprobó puntuando 11.000 combinaciones aleatorias de métricas antes y después del cambio (cero diferencias) y se fija con los análisis reales de calibración en [`tests/test_subcaracteristicas.py`](../backend/tests/test_subcaracteristicas.py).

---

## Adecuación funcional (peso 17,6%)

*¿El producto hace lo que necesita, y se puede saber qué hace?*

| Subcaracterística (2023) | Qué observamos | Puntos |
|---|---|---|
| **Pertinencia funcional** (60) | Existe README | 8 |
| | Extensión del README (por tramos) | hasta 14 |
| | Incluye instrucciones de instalación | 12 |
| | Incluye sección de uso | 10 |
| | Incluye ejemplos de código | 8 |
| | Hay ejemplos o un manual en `docs/` | 8 |
| **Completitud funcional** (18) | Sin funciones declaradas y no implementadas | 10 |
| | Pocas marcas TODO/FIXME por archivo | hasta 8 |
| **Gobernanza del proyecto** (22) · *no es ISO* | LICENSE | 10 |
| | CONTRIBUTING | 4 |
| | CHANGELOG | 3 |
| | Documentación de arquitectura | 3 |
| | Documentación de API (OpenAPI/Swagger) | 2 |
| **Corrección funcional** | — | *sin medir* |

La completitud solo puntúa si de verdad se escaneó código. La **corrección funcional** (que el software haga lo correcto) no se puede verificar sin ejecutarlo; los tests son una prueba indirecta y se puntúan en fiabilidad.

## Fiabilidad (peso 23,5%)

*¿Se comporta como debe, durante el tiempo que debe, y se recupera de los fallos?*

| Subcaracterística (2023) | Qué observamos | Puntos |
|---|---|---|
| **Ausencia de fallos** (55) · *la "madurez" de 2011* | Existen tests que comprueban algo | 12 |
| | Proporción de tests frente a código (por tramos) | hasta 21 |
| | Hay tests de integración | 12 |
| | Hay tests end-to-end | 10 |
| **Tolerancia a fallos** (30) | Proporción de archivos con manejo de errores | hasta 14 |
| | Pocos bloques descartan errores en silencio (por tramos) | hasta 8 |
| | Ninguna captura de excepción sin tipo | 4 |
| | Se usan timeouts | 2 |
| | Se usan reintentos | 2 |
| **Recuperabilidad** (15) | Proporción de archivos con logging | hasta 10 |
| | Hay migraciones de base de datos (cambios reversibles) | 5 |
| **Disponibilidad** | — | *sin medir* |

La **disponibilidad** solo se puede medir sobre un sistema en ejecución.

## Mantenibilidad (peso 23,5%)

*¿Se puede entender, modificar y probar sin romperlo?*

| Subcaracterística (2023) | Qué observamos | Puntos |
|---|---|---|
| **Modularidad** (38) | Media de líneas por archivo (por tramos) | hasta 12 |
| | Proporción de archivos de más de 600 líneas | hasta 10 |
| | Media de líneas por función | hasta 8 |
| | Estructura real de carpetas (solo con 10 archivos o más) | 8 |
| **Analizabilidad** (30) | Proporción de comentarios | hasta 11 |
| | Proporción de funciones documentadas | hasta 9 |
| | Proporción de código con anidamiento profundo | hasta 10 |
| **Modificabilidad** (32) | Configuración de linter o formateador (¹) | 10 |
| | `.gitignore` | 5 |
| | Manifiesto de dependencias (¹) | 5 |
| | Proporción de anotaciones de tipo | hasta 8 |
| | Sin archivos duplicados | 4 |
| **Reusabilidad** | — | *sin medir* |
| **Capacidad de prueba** (25) | Archivos de prueba por cada archivo de código (por tramos) | hasta 25 |

Medir la reusabilidad exigiría un grafo de dependencias entre módulos. La capacidad de prueba es una estimación: cuenta las pruebas que hay, no lo que cubren. Un archivo de pruebas solo cuenta si comprueba algo o tiene una prueba que ejecuta algo (`pruebas.py`): ni los vacíos, ni los de apoyo, ni los que solo nombran una palabra como `check` suman, tampoco en fiabilidad. No se ejecuta nada, así que no se sabe si la prueba es buena. Los máximos se reparten para que sumen 100.

### Con métricas de SonarCloud

En un análisis de repositorio terminado, la API (`POST /api/analyses/{id}/sonar`) acepta la clave de un proyecto **público** de SonarCloud. El informe web no lo ofrece. QalitiRadar no ejecuta nada: lee de `https://sonarcloud.io/api/measures/component` lo que SonarCloud ya calculó (cobertura, duplicación, deuda técnica y su calificación A–E, complejidad cognitiva y líneas de código). Se guardan en el análisis con la fecha de importación (migración 0024) y la mantenibilidad se repuntúa:

| Subcaracterística | Origen | Fórmula | Puntos |
|---|---|---|---|
| **Modularidad** | QalitiRadar | La misma de arriba (SonarCloud no la da) | 38 |
| **Analizabilidad** | SonarCloud | Complejidad cognitiva por cada 1.000 líneas: ≤ 60 → 30, ≤ 100 → 22, ≤ 150 → 14, ≤ 250 → 6, más → 0 | 30 |
| **Modificabilidad** | SonarCloud | Calificación de deuda técnica A → 20, B → 15, C → 10, D → 5, E → 0; más duplicación ≤ 3 % → 12, ≤ 5 % → 8, ≤ 10 % → 4, más → 0 | 32 |
| **Capacidad de prueba** | SonarCloud | Cobertura ≥ 80 % → 25, ≥ 60 % → 18, ≥ 40 % → 12, ≥ 20 % → 6, menos → 0 | 25 |

- Cada grupo usa SonarCloud **solo si están todas sus métricas** (analizabilidad: complejidad y líneas; modificabilidad: calificación y duplicación). Si falta alguna, ese grupo sigue con la estimación de arriba y se marca *Estimado*.
- La **cobertura** de SonarCloud sustituye a la estimación de la capacidad de prueba. Los cuatro grupos se reescalan para que el máximo siga siendo 100.
- La complejidad se pasa a densidad porque el total crece con el tamaño del proyecto. Los tramos son decisión de QalitiRadar, no de SonarCloud: en cuatro proyectos públicos de 11.000–18.000 líneas la densidad iba de 60 a 354.
- La deuda técnica (`sqale_index`) se enseña en días y horas (SonarCloud cuenta días de 8 horas); puntúa su calificación, no el total, que también depende del tamaño.
- La nota global se recalcula con los mismos pesos y el mismo techo por hallazgos graves. Las métricas propias se conservan: volver a importar sustituye lo importado, no lo medido.
- Cada subcaracterística lleva su origen: **SonarCloud**, **QalitiRadar** (medido aquí), **Estimado** (aproximación por señales indirectas) o **Sin medir**.
- Solo en análisis de repositorio (no en los de URL ni combinados) y solo en los puntuados con la versión actual del método: repuntuar una parte de uno antiguo mezclaría dos fórmulas.

(¹) En la raíz, o dentro de cada parte (`backend/`, `apps/web/`…) si entre todas alcanzan al menos a la mitad de los archivos de código. No cuenta lo que hay más adentro, en ejemplos, en paquetes instalados o en carpetas de copias (`static/`, `third_party/`…): suele ser la configuración de una librería ajena. Límite conocido: una librería copiada en otra carpeta de primer o segundo nivel (`lib/editor/`, `js/editor/`) sí cuenta si ella sola llega a la mitad del código.

**Cobertura de lenguajes.** El análisis de la calidad del código (funciones, comentarios, anidamiento, tipos, duplicación) solo entiende **Python, JavaScript y TypeScript**; el de estructura (tamaño de archivos, carpetas, linter) ve todos. En un repositorio en Java, Go, Ruby o Rust, buena parte de la mantenibilidad sale entonces de una porción pequeña del código. No se amplía el soporte, pero se hace visible:

- Se cuenta qué proporción de los archivos de código fuente se pudo analizar (sin contar dependencias instaladas como `node_modules`).
- Si es **menor del 70%**, aparece un hallazgo informativo **"Cobertura parcial de lenguajes"** con los lenguajes que quedaron fuera y cuántos archivos tienen, y un aviso junto a la nota en el resultado y en el informe compartido, y en la portada del PDF.
- La **confianza baja** en proporción a lo que no se supo leer (ver *Confianza y comprobaciones pendientes*).

## Seguridad (peso 23,5%)

*¿Protege la información y resiste el uso indebido?*

| Subcaracterística (2023) | Qué observamos | Puntos |
|---|---|---|
| **Confidencialidad** (50) | Sin archivos de credenciales versionados (críticos si alguna clave parece real, por su nombre o por su valor) | 14 |
| | Sin credenciales escritas en el código | 10 |
| | `.gitignore` protege los `.env` | 6 |
| | Gitleaks no encuentra secretos (solo si llegó a ejecutarse) | 20 |
| **Integridad** (50) | Sin fallos de seguridad en el código, buscados con Semgrep: ninguno → 24, solo sospechas → 12, alguno confirmado → 0 | 24 |
| | Dependencias fijadas con lockfile, o sin dependencias | 8 |
| | Ninguna dependencia de producción con vulnerabilidad media o alta en OSV (solo si se consultó), o sin dependencias | 18 |
| **No repudio**, **Responsabilidad**, **Autenticidad** | — | *sin medir* |
| **Resistencia** (nueva en 2023) | — | *sin medir* en el repositorio |

Lo que un escáner no llega a ejecutar no acredita nada: si Gitleaks falla o la consulta a OSV no responde, esos puntos no se dan. La versión de cada dependencia se toma del fichero de bloqueo (npm, Yarn, pnpm, Bun, Poetry, uv, PDM y Pipenv), en cualquier carpeta; si no se conoce la de al menos la mitad, tampoco se dan. Las herramientas de desarrollo vulnerables se avisan, pero no restan. La **resistencia** sí se mide en el modo URL, sobre la aplicación desplegada.

**Fallos en el código.** Las reglas son propias (`analyzer/reglas`): Python, JavaScript y TypeScript, PHP, Java y Go. Un fallo está **confirmado** cuando se siguió el dato desde la petición hasta el punto peligroso, dentro de un mismo archivo. Los de inyección SQL, ejecución de comandos o de código y deserialización son **críticos**; los demás confirmados, **altos**. Todo lo que no se pudo seguir es una sospecha: avisa, pero no limita la nota. Las redirecciones abiertas son siempre una sospecha, porque suelen llevar una validación propia que no se reconoce. Las pruebas no cuentan; lo confirmado en ejemplos o documentación se avisa sin quitar nota. Las carpetas `vendor`, `dist` y `build` solo se miran si tienen código que pueda atender peticiones, y de `vendor` se omiten los paquetes que instalaron Go o Composer, según su propia lista. El informe dice cuántos son: tampoco se buscan vulnerabilidades en ellos, porque no leemos `go.mod` ni `composer.lock`.

*Limitaciones declaradas:* no se siguen datos entre archivos, y una validación escrita a mano antes del punto peligroso no se reconoce. Un archivo de más de 1 MB no se analiza: el informe lo dice, da solo la mitad de esos puntos y el veredicto queda provisional. Si Semgrep no llega a ejecutarse se puntúa buscando `eval` y SQL concatenado en el texto (12 puntos cada uno), el informe lo dice, el veredicto queda provisional y esa nota no se compara con una que sí lo tuvo.

## Flexibilidad (antes portabilidad, peso 11,8%)

*¿Se puede llevar a otro entorno y crecer?*

| Subcaracterística (2023) | Qué observamos | Puntos |
|---|---|---|
| **Instalabilidad** (50) | Definición de contenedor (Dockerfile) | 25 |
| | Lockfile de dependencias, o sin dependencias | 25 |
| **Adaptabilidad** (30) | Configuración leída del entorno | 12 |
| | Hay un `.env.example`, en la raíz, o en una de las partes si nombra variables que el código usa | 8 |
| | Sin rutas absolutas de una máquina concreta | 6 |
| | Infraestructura como código (solo suma a quien la tiene) | 4 |
| | En una librería, el CI prueba varias versiones o sistemas | 12 |
| **Automatización (CI/CD)** (20) · *no es ISO* | Hay integración continua | 8 |
| | El CI ejecuta las pruebas | 7 |
| | El CI ejecuta el linter | 3 |
| | Hay una etapa de despliegue | 2 |
| **Escalabilidad** (nueva en 2023) | — | *sin medir* |
| **Reemplazabilidad** | — | *sin medir* |

La **escalabilidad** solo se puede observar con el sistema bajo carga; la **reemplazabilidad**, analizando el acoplamiento a proveedores concretos.

---

## Referencia por lenguaje (benchmark), simulada

`GET /api/repositories/{id}/benchmark` compara las notas del último análisis de repositorio completado con una referencia según su lenguaje principal (el que detecta el analizador de estructura). Se ve en la página de evolución del repositorio y bajo el resultado de cada análisis.

**Los valores de referencia son simulados.** La tabla `benchmark_data` tiene nueve valores de ejemplo (mantenibilidad, seguridad y fiabilidad para Python, JavaScript y TypeScript), sembrados en la migración `0009` con `is_simulated = true`. No son medias de proyectos reales: para calcularlas hacen falta muchos más análisis. Por eso:

- La API devuelve `is_simulated` en cada respuesta, y mientras sea verdadero el frontend muestra **"Referencia simulada, no son datos reales"** junto al título, no en letra pequeña.
- Si no hay análisis, no se detectó lenguaje o el lenguaje no tiene referencia, la API responde **204** y el frontend no muestra nada: mejor nada que comparar contra una referencia que no existe.
- Solo se comparan las dimensiones que tienen referencia; el resto no aparece.

Cuando haya datos reales basta con cargarlos con `is_simulated = false`: la etiqueta desaparece sola.

## Riesgos críticos que bloquean puntuaciones altas

El spec pide que *"los riesgos críticos bloqueen puntuaciones altas"*. Implementado así:

| Gravedad máxima encontrada | Techo de la nota global |
|---|---|
| Crítica | 40/100, repartido: la nota se multiplica por 0,4 |
| Alta | 70/100 |
| Media o inferior | Sin techo |

Con un corte seco en 40, todos los proyectos inseguros sacaban la misma nota y arreglar algo no se notaba. En los análisis de URL el techo sigue siendo un corte.

Una credencial es **crítica** si Gitleaks reconoce su formato (una clave de AWS, una clave privada) y **alta** si solo lo parece. Los nombres hechos de palabras (`0018_remove_ping_body`) no cuentan.

Un proyecto con credenciales expuestas no puede sacar buena nota por muy bien documentado que esté. Tampoco uno que permita ejecutar comandos desde un formulario.

## Cómo se combina todo

```
nota_dimensión   = suma de puntos ganados en su rúbrica (0-100)
nota_global      = Σ(peso_i × nota_i) / Σ(pesos de las características ISO medidas)
nota_global      = nota_global × 0,4 si hay un hallazgo crítico; min(nota_global, 70) si hay uno alto
```

La normalización sobre las características **realmente medidas** evita penalizar a un proyecto por lo que este análisis todavía no cubre. Queda fuera del denominador el **indicador de salud** (no es ISO); la protección ni siquiera se evalúa. Cuando entren los analizadores restantes, el denominador crecerá.

## Principio de diseño: los puntos se ganan

Cada dimensión parte de **cero**. Nunca se acredita calidad que no se haya comprobado:

- Una dimensión que se analizó y no aportó evidencia puntúa 0, no 100: un repositorio sin código no tiene mantenibilidad que acreditar.
- Lo que **no se mide** no puntúa ni 0 ni 100: se **excluye** de la nota y se marca "sin medir". Así se tratan las subcaracterísticas que la norma define y aquí no se comprueban. La diferencia con el punto anterior es que ahí sí se miró.
- La *ausencia* de un problema solo suma si de verdad se escanearon archivos. "No tiene credenciales expuestas" sin haber leído ningún archivo no es un mérito, es desconocimiento.

- Lo que **no aplica** al proyecto, o no se sabe medir en su lenguaje, tampoco cuenta: sale de la suma y la característica se reparte entre los demás criterios. A una **librería** (algo que otros instalan) no se le pide contenedor, `.env.example`, lockfile, migraciones, registro ni pruebas end-to-end. Si hay duda de que lo sea, se trata como aplicación (`tipo_de_proyecto.py`): un `pyproject.toml` de paquete no basta si el proyecto monta una web o tiene en la raíz un guion que se ejecuta.
- Las dependencias declaradas en un formato que no sabemos leer (`go.mod`, `pom.xml`, `Cargo.toml`…) no restan. No declararlas, sí.

Esto corrige el modelo original, que restaba penalizaciones desde 100 y por tanto premiaba la ausencia de evidencia: un repositorio con un solo archivo y sin nada más sacaba 87/100.

## Versión del método y calibración

Cada análisis guarda con qué versión de las rúbricas se puntuó (`METODO` en `scoring_service.py`). Dos notas de versiones distintas no se comparan.

Las rúbricas se contrastan con 36 proyectos públicos (`backend/tests/calibracion`). La banda esperada de cada uno la puso otro modelo sin conocer la fórmula. Con el método 3, la nota cae dentro de la banda en 16 de 36 (igual que con el 2; con el 1 eran 8) y la correlación de orden es 0,88. El método 4 no cambia la fórmula, solo lee más archivos y encuentra más dependencias: de los 36, solo varía lo medido en uno (la plantilla de FastAPI). El método 5 tampoco la cambia: reconoce la configuración que está dentro de `backend/` o `frontend/`, y de los 36 varía lo medido en dos (`healthchecks` y `Vulnerable-Flask-App`). Los ajustes se hicieron mirando esos mismos proyectos, así que no es una validación independiente.

Donde más se desvía: proyectos pequeños o abandonados salen mejor de lo esperado, porque el abandono solo pone techo, y dos aplicaciones inseguras (`dvpwa` y `govwa`) se escapan porque su fallo cruza de un archivo a otro.

## Veredicto de conformidad

Encima de la nota, cada análisis terminado (repositorio, URL o combinado) lleva un veredicto. No se guarda en la base: se calcula al leer el análisis (`app/services/veredicto.py`), así que cambiar las reglas no exige migrar nada.

| Nivel | Condición |
|---|---|
| **No apto** | nota global < 40, o al menos un hallazgo **crítico** |
| **Apto condicionado** | nota entre 40 y 59, o al menos un hallazgo **grave** |
| **Apto** | nota ≥ 60 y ningún hallazgo grave ni crítico |
| **No evaluable** | el análisis terminó sin nota: no hay código en los lenguajes que se reconocen, y no hay ningún hallazgo crítico |

Si se cumplen varias condiciones gana la más grave. El veredicto se marca **provisional** cuando la confianza es menor del 50 % o el análisis lleva el aviso de *Cobertura parcial de lenguajes*: con tanto sin mirar, no se puede afirmar con la misma seguridad.

Cada veredicto lista sus motivos en frases cortas ("Hay 1 hallazgo grave en Seguridad") y lleva siempre el texto fijo: *Indicador interno basado en ISO/IEC 25010. No constituye una certificación oficial.* Aparece en la interfaz, en el informe compartido y en la portada del PDF, que deja los motivos completos para la última página.

### Confianza y comprobaciones pendientes

La confianza de un repositorio dice qué parte de la nota descansa en algo que de verdad se comprobó. Cada comprobación pesa lo que pesa su característica; las que leen el código (calidad y manejo de errores) cuentan solo por la parte en Python, JavaScript o TypeScript (`app/services/comprobaciones.py`).

Buscar secretos y consultar las vulnerabilidades de las dependencias son **esenciales**. Si una no se hizo (también si el repositorio no fija ninguna versión o usa un gestor que no sabemos leer), el informe y el PDF lo dicen, la confianza no pasa del 60 %, y el veredicto nunca es *Apto*: se queda en *Apto condicionado (provisional)*. Dos análisis en los que no se comprobó lo mismo no comparan sus notas, y un secreto que hoy no se buscó no sale como resuelto.

Un archivo de Python que no se puede leer (con un error de sintaxis o de una versión que no entendemos) se nombra en el informe y baja la confianza por la parte del código que supone, porque sus problemas no se ven. Si pasa del 10 % de las líneas, el veredicto tampoco puede ser *Apto*. No cuentan las pruebas ni los ejemplos. Un problema de ese archivo no sale como resuelto mientras no se pueda volver a leer.

Se calcula al leer, así que también se aplica al veredicto de los análisis antiguos. La nota ya guardada no cambia. Un límite: si en un análisis antiguo Gitleaks se cayó a mitad, quedó guardado como «sin secretos» y no se distingue; hay que repetirlo.


---

# Análisis de URL (Modo 2)

Cinco dimensiones con los pesos del spec. **84 señales medidas** sobre el HTML
y las cabeceras HTTP, sin ejecutar un navegador.

## Eficiencia de desempeño — 25%

| Subcaracterística (2023) | Qué observamos | Puntos |
|---|---|---|
| **Comportamiento temporal** | Tiempo de respuesta del servidor, por tramos | 34 |
| **Utilización de recursos** | Compresión, `Cache-Control`, `ETag`, redirecciones | 28 |
| | Scripts y hojas de estilo que bloquean el dibujado, dominios de terceros, peso del HTML | 31 |
| | Imágenes sin carga diferida y sin dimensiones declaradas | 7 |
| **Capacidad** | — | *sin medir* |

*Limitación declarada:* sin la medición en navegador, se mide la respuesta del servidor y cómo está construida la página, **no el renderizado**. La **capacidad** (cuánta carga aguanta) exige pruebas de carga.

**Con la medición en navegador real** (ver [más abajo](#medición-en-navegador-real-lighthouse--axe-core)), el **comportamiento temporal** deja de ser el tiempo de respuesta del servidor y pasa a ser las Core Web Vitals medidas con Lighthouse, con los umbrales de Google:

| Métrica | Bueno | Mejorable | Malo | Puntos (bueno / mejorable / malo) |
|---|---|---|---|---|
| **LCP** (carga del contenido principal) | ≤ 2,5 s | ≤ 4 s | > 4 s | 16 / 8 / 0 |
| **TBT** (tiempo bloqueado del hilo principal) | ≤ 200 ms | ≤ 600 ms | > 600 ms | 10 / 5 / 0 |
| **CLS** (saltos de diseño) | ≤ 0,1 | ≤ 0,25 | > 0,25 | 8 / 4 / 0 |

La **utilización de recursos** sigue saliendo del análisis estático (el navegador no la sustituye) y se marca *QalitiRadar*; el comportamiento temporal medido, *Lighthouse*.

## Seguridad — 25%

| Subcaracterística (2023) | Qué observamos | Puntos |
|---|---|---|
| **Confidencialidad** | HTTPS, HSTS (duración y subdominios) | 26 |
| | Cookies: `HttpOnly`, `Secure`, `SameSite` (sin cookies, puntuación completa) | 14 |
| **Integridad** | CSP: presencia, modo informe, `unsafe-inline`, `unsafe-eval`, directivas clave | 25 |
| | Contenido mixto, integridad de scripts externos (SRI) | 9 |
| **Resistencia** | `X-Frame-Options`/`frame-ancestors`, `nosniff`, `Referrer-Policy` | 15 |
| | `Permissions-Policy`, COOP/CORP, CORS restrictivo | 8 |
| | Formularios que envían por HTTP, filtración de versión del servidor | 3 |
| **No repudio**, **Responsabilidad**, **Autenticidad** | — | *sin medir* |

Sin HTTPS la nota se queda en 5: todo lo demás depende del canal cifrado.

## Capacidad de interacción (antes usabilidad) — 20%

| Subcaracterística (2023) | Qué observamos | Puntos |
|---|---|---|
| **Reconocibilidad de la adecuación** | Título y su longitud, meta descripción, favicon, Open Graph, canonical | 58 |
| **Autodescriptividad** | Región `main`, HTML semántico, navegación, `theme-color` | 42 |
| **Aprendizaje**, **Operabilidad**, **Protección frente a errores del usuario**, **Compromiso del usuario**, **Asistencia al usuario** | — | *sin medir* |

*Limitación declarada:* la operabilidad real requiere interacción; aquí solo se juzga cómo se presenta e identifica la página. La **inclusividad**, la otra subcaracterística de 2023 que sí se comprueba, tiene su propio eje: accesibilidad.

## Accesibilidad (inclusividad) — 15%

En 2023 la accesibilidad se cubre con la **inclusividad**, dentro de la capacidad de interacción. Se comprueba siguiendo los principios de WCAG, que dan nombre a sus tres partes (ninguna es una subcaracterística ISO por sí sola, por eso van marcadas "no es ISO" en el desglose):

| Parte (WCAG) | Qué observamos | Puntos |
|---|---|---|
| **Perceptible** | Idioma declarado, **zoom no bloqueado**, texto alternativo, tablas con cabeceras, sin reproducción automática | 40 |
| **Operable** | Etiquetas de formulario, sin `tabindex` positivo, títulos de iframe, texto de enlace descriptivo | 28 |
| **Estructura navegable** | `h1` (y solo uno), jerarquía sin saltos, HTML semántico, `main`, ids únicos | 32 |

*Limitación declarada:* son comprobaciones estáticas del HTML. **No sustituyen a axe-core**: el contraste de color efectivo y el árbol de accesibilidad final solo se pueden evaluar con renderizado real.

**Con la medición en navegador real**, toda la dimensión sale de **axe-core** sobre la página ya renderizada, y sustituye a las comprobaciones estáticas:

| Parte | Qué cuenta | Puntos |
|---|---|---|
| **Sin violaciones graves** | Ninguna crítica: 35. Ninguna seria: 25 (1 o 2 serias: 12) | 60 |
| **Reglas superadas** | Proporción de reglas de axe que pasan: ≥ 97 % → 40, ≥ 93 % → 30, ≥ 85 % → 20, ≥ 70 % → 10 | 40 |

Cada violación se convierte además en un hallazgo, con esta severidad: **crítica → alta**, **seria → media**, **moderada y menor → informativas**. Una crítica de axe es un problema serio para quien no puede ver una imagen sin texto alternativo, pero no es comparable a un secreto expuesto: como hallazgo crítico bajaría la nota global a 40 y dejaría el veredicto en "No apto" por una sola regla. Como alta, el techo es 70.

## Medición en navegador real (Lighthouse + axe-core)

Va **en dos tiempos**: el análisis estático se entrega en cuanto termina y el usuario ya puede leerlo; la medición en navegador se anexa después, cuando acaba su tarea (unos 20–60 s). Mientras, la interfaz muestra *"Midiendo en navegador…"*. Al llegar se repuntúan eficiencia de desempeño y accesibilidad, se añaden los hallazgos de axe y se recalcula la nota global.

Si la medición falla (tiempo agotado, contenedor caído, la dirección pasó a apuntar a una IP interna), **el análisis no se rompe**: se queda con la puntuación estática y se avisa al usuario. El resumen en prosa del análisis se escribe con la parte estática y no se regenera al llegar la medición.

Está **apagada por defecto** (`NAVEGADOR_REAL=false`): necesita la imagen `navegador/` construida y su red creada. Solo se mide en análisis de URL, no en los combinados. Cómo se aísla: [`SECURITY.md`](SECURITY.md#el-navegador-aislado).

## Compatibilidad — 15%

| Subcaracterística (2023) | Qué observamos | Puntos |
|---|---|---|
| **Interoperabilidad** | `<!DOCTYPE html>`, codificación declarada, idioma del contenido | 40 |
| **Adaptación a dispositivos** · *no es ISO aquí* | Etiqueta viewport, imágenes responsivas (`srcset`/`picture`) | 46 |
| **Tecnología vigente** · *no es ISO* | Sin etiquetas HTML obsoletas, manifiesto web | 14 |
| **Coexistencia** | — | *sin medir* |

En 2023 la adaptación a entornos distintos es parte de la **flexibilidad**, no de la compatibilidad; se mantiene en este eje por cómo se mide (sobre la página desplegada), pero se marca para no confundirla.
