# Cómo contribuir

Para poner el proyecto en marcha, sigue [Puesta en marcha](README.md#puesta-en-marcha). Aquí está lo que hace falta para que un cambio entre.

## El camino de un cambio

1. Crea una rama desde `main`: `feat/…` para algo nuevo, `fix/…` para un arreglo, `docs/…` para documentación.
2. Haz el cambio con una prueba que falle sin él.
3. Pasa las comprobaciones de abajo.
4. Abre el pull request y cuenta qué cambia para quien usa la aplicación y cómo lo comprobaste.
5. Si lo nota quien usa la aplicación, añade una línea en [`CHANGELOG.md`](CHANGELOG.md).

A `main` solo se llega por pull request y con la CI en verde.

## Comprobaciones

```bash
# Backend: necesita PostgreSQL y Redis, y una base cuyo nombre acabe en _test
cd backend
pip install -r requirements.in
pip install -r requirements-dev.txt
ruff check .
pytest

# Frontend
cd frontend
npm run lint
npm run build
npx tsc --noEmit
npx playwright test flujos   # recorridos con navegador, con la aplicación en marcha
```

## Costumbres del código

- Los comentarios dicen **por qué**, no qué. En el backend van en español sin tildes; los textos que ve el usuario, con ellas.
- El código que se analiza lo escribe un desconocido: **nunca se ejecuta**, y se lee con las funciones de `app/analyzers/base.py`, que no se salen del repositorio.
- Un error que se captura se registra. Si se calla a propósito, un comentario explica el motivo.
- Una dependencia nueva del backend se escribe en `requirements.in`, y `requirements.txt` se regenera con los hashes.

## Si tocas la puntuación

La nota tiene que valer lo mismo para todos los proyectos, incluido este. Antes de cambiar una rúbrica o lo que mide un analizador:

- Lee [`docs/ISO_25010_MAPPING.md`](docs/ISO_25010_MAPPING.md) y actualízalo.
- Comprueba qué notas se mueven en los 36 proyectos de `backend/tests/calibracion`.
- Sube `METODO` en `scoring_service.py`, para que no se comparen notas hechas con reglas distintas.

## Fallos de seguridad

No cuentes los detalles en un issue público. Abre uno que diga solo que encontraste un fallo, y te diremos por dónde enviarlos. Lo que ya está cubierto y lo que no, en [`docs/SECURITY.md`](docs/SECURITY.md).
