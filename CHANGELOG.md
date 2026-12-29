# Cambios

Lo que cambia para quien usa QalitiRadar, por fecha de entrada en `main`. El proyecto todavía no publica versiones numeradas. El detalle técnico está en los pull requests.

Cuando cambia cómo se puntúa, sube el **método**. Dos notas de métodos distintos no se comparan.

## Pendiente de fusionar

- **Método 5.** El linter, el manifiesto de dependencias y el `.env.example` también cuentan si están dentro de `backend/` o `frontend/`, y no solo en la raíz.
- **Método 4.** El informe dice qué archivos no se pudieron leer y entiende la sintaxis moderna de Python.
- Los fallos internos que antes se callaban quedan en el registro del servidor. Entre ellos, que un seguimiento falle o se apague solo.
- El frontend ya no tiene dependencias con vulnerabilidades conocidas.

## 28 de diciembre de 2026

- El informe en PDF estrena el diseño del Núcleo.
- Menos falsas alarmas y varios atajos menos para subir la nota sin mejorar el proyecto.

## 25 de diciembre de 2026

- Informe nuevo: el Núcleo, con la información al pulsar cada pin, y el terreno.
- Análisis de fallos de seguridad en el código con Semgrep.
- Se puntúa solo lo que aplica a cada proyecto, y el informe dice lo que no se pudo comprobar.

## 16 y 17 de diciembre de 2026

- Se revisan las vulnerabilidades de las versiones instaladas, no solo de las declaradas.
- Los proyectos sin dependencias dejan de perder puntos por no tenerlas.
- Las pruebas corren solas en cada pull request.

## Octubre de 2026

- Modelo de calidad ISO/IEC 25010:2023, con desglose por subcaracterística y veredicto de conformidad.
- Medición de páginas en un navegador real aislado (Lighthouse y axe-core).
- Métricas importadas de SonarCloud.
- Verificación del correo, recuperación de la contraseña y página de cuenta.

## Agosto y septiembre de 2026

- Primera versión: análisis de repositorios, de páginas y combinado, histórico, comparación, PDF, enlaces compartidos, insignia y seguimiento.
