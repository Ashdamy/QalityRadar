import { expect, test, type Page } from "@playwright/test";
import { crearCuentaYEntrar as crearCuentaVerificadaYEntrar } from "./cuenta";

/**
 * Recorridos completos contra la aplicación real: navegador → frontend →
 * backend → worker → Postgres/Redis. Nada simulado.
 *
 * Alcance declarado: el flujo de URL se prueba entero porque solo necesita una
 * cuenta con contraseña. Los flujos de repositorio y combinado **no** se
 * automatizan aquí: ambos parten de repositorios traídos de GitHub, y eso
 * exige un token OAuth real que no se puede obtener sin intervención humana.
 * Fingir ese paso probaría el simulacro, no el sistema. De esos dos flujos se
 * comprueba lo que sí es honesto comprobar: que la pantalla existe, exige
 * sesión y pide lo que debe.
 */

// Una cuenta nueva por prueba. Compartirla haria que el segundo registro
// devolviera 409 y la pantalla se quedara en el formulario; ademas cada cuenta
// arranca con su limite de uso intacto.
//
// example.com y no example.test: los dominios reservados (.test, .local,
// .invalid) los rechaza el validador de email del backend.
const CONTRASENA = "contrasena-de-prueba-123";
let secuencia = 0;

function emailNuevo(): string {
  secuencia += 1;
  return `e2e-${Date.now()}-${secuencia}@example.com`;
}

// Página pública, estable y ligera. Se analiza una sola vez por ejecución.
const URL_OBJETIVO = "https://example.com";

async function crearCuentaYEntrar(page: Page) {
  await crearCuentaVerificadaYEntrar(page, emailNuevo(), CONTRASENA);
}

// Se visitan todas las rutas una vez antes de empezar. En desarrollo, la
// primera visita a cada una dispara su compilacion, y ese coste no tiene nada
// que ver con lo que se quiere medir.
test.beforeAll(async ({ browser }) => {
  const contexto = await browser.newContext();
  const pagina = await contexto.newPage();
  for (const ruta of ["/entrar", "/verificar-email", "/analyze", "/analyze/url", "/analyze/combined", "/repositories"]) {
    await pagina.goto(ruta).catch(() => {});
  }
  await contexto.close();
});

test.describe("Flujo de URL, de principio a fin", () => {
  test("registro, análisis, resultado, compartir y enlace público", async ({ page }) => {
    await crearCuentaYEntrar(page);

    // -- Elegir modo -------------------------------------------------------
    await expect(page.getByRole("heading", { name: "¿Qué quieres analizar?" })).toBeVisible();
    await page.getByRole("button", { name: /Analizar URL/ }).click();
    await expect(page).toHaveURL(/\/analyze\/url/);

    // -- Lanzar el análisis ------------------------------------------------
    await page.locator("#url").fill(URL_OBJETIVO);
    await page.getByRole("button", { name: "Analizar", exact: true }).click();

    // El análisis es real: se descarga la página y se puntúan cinco
    // dimensiones, así que puede tardar.
    await expect(page).toHaveURL(/\/analyses\/[0-9a-f-]+$/, { timeout: 30_000 });
    await expect(page.getByRole("heading", { name: "Qué arreglar" })).toBeVisible({
      timeout: 150_000,
    });

    // -- El resultado tiene contenido real ---------------------------------
    await expect(page.getByRole("heading", { name: "example.com" })).toBeVisible();
    await expect(page.getByText("de 100", { exact: true })).toBeVisible();
    await expect(page.getByRole("region", { name: "De dónde sale la nota" })).toBeVisible();
    await expect(page.getByText(/La confianza de la medición es del/)).toBeVisible();

    // -- Al elegir un arreglo, su detalle sale al lado ---------------------
    const detalle = page.getByRole("complementary", { name: "Detalle" });
    const segundo = page.locator("li button[aria-current]").nth(1);
    await segundo.click();
    await expect(segundo).toHaveAttribute("aria-current", "true");
    await expect(detalle.getByText(/^2 de \d+/)).toBeVisible();

    // -- Cada característica filtra la lista -------------------------------
    await page.getByRole("button", { name: /^Seguridad/ }).click();
    await expect(page.getByRole("heading", { name: "Seguridad", exact: true })).toBeVisible();
    await page.getByRole("button", { name: /^Todo el informe/ }).click();

    // -- En el móvil, el detalle se abre y se cierra bajo su fila ----------
    const escritorio = page.viewportSize()!;
    await page.setViewportSize({ width: 390, height: 844 });
    const primero = page.locator("li button[aria-expanded]").first();
    await expect(primero).toHaveAttribute("aria-expanded", "true");
    await primero.click();
    await expect(primero).toHaveAttribute("aria-expanded", "false");
    await page.setViewportSize(escritorio);

    // -- Compartir ---------------------------------------------------------
    await page.getByRole("button", { name: "Compartir", exact: true }).click();
    const campoEnlace = page.getByLabel("Enlace público al informe");
    await expect(campoEnlace).toBeVisible({ timeout: 20_000 });

    const enlace = await campoEnlace.inputValue();
    expect(enlace).toContain("/r/");
    await expect(page.getByText(/Cualquiera con el enlace/)).toBeVisible();

    // -- El enlace funciona SIN sesión -------------------------------------
    // Contexto nuevo y limpio: sin él, las cookies de la sesión actual harían
    // pasar la prueba aunque el endpoint exigiera autenticación.
    const anonimo = await page.context().browser()!.newContext();
    const paginaAnonima = await anonimo.newPage();
    await paginaAnonima.goto(enlace);
    await expect(paginaAnonima.getByText("Informe compartido")).toBeVisible({
      timeout: 30_000,
    });
    await expect(paginaAnonima.getByText("de 100", { exact: true })).toBeVisible();
    await expect(paginaAnonima.getByRole("button", { name: "Compartir", exact: true })).toHaveCount(0);
    await anonimo.close();
  });

  test("la sesión no queda al alcance de JavaScript", async ({ page }) => {
    // Estaba en localStorage: bastaba un XSS —un comentario, una dependencia
    // comprometida— para llevarse 30 días de sesión de cualquier usuario.
    await crearCuentaYEntrar(page);

    const alcanceDeJavaScript = await page.evaluate(() => ({
      almacen: Object.entries(localStorage),
      cookies: document.cookie,
    }));

    expect(alcanceDeJavaScript.almacen).toEqual([]);
    // Las de verdad son httpOnly y no aparecen aquí; la marca de sesión sí,
    // porque no es una credencial: no lleva ningún token.
    expect(alcanceDeJavaScript.cookies).toContain("qr_sesion=1");
    expect(alcanceDeJavaScript.cookies).not.toContain("qr_access");
    expect(alcanceDeJavaScript.cookies).not.toContain("qr_refresh");
  });

  test("un enlace inventado no revela nada", async ({ page }) => {
    await page.goto("/r/este-token-no-existe");
    await expect(page.getByText(/no existe o ha caducado/)).toBeVisible({ timeout: 30_000 });
  });
});

test.describe("Puertas de acceso", () => {
  test("las pantallas con sesión redirigen si no la hay", async ({ page }) => {
    for (const ruta of ["/analyze", "/analyze/url", "/analyze/combined", "/repositories"]) {
      await page.goto(ruta);
      await expect(page).toHaveURL("http://localhost:3000/entrar", { timeout: 15_000 });
    }
  });

  test("el modo combinado pide repositorio y dirección", async ({ page }) => {
    await crearCuentaYEntrar(page);
    await page.goto("/analyze/combined");

    await expect(
      page.getByRole("heading", { name: /Compara tu repositorio con su despliegue/ }),
    ).toBeVisible();
    await expect(page.locator("#repositorio")).toBeVisible();
    await expect(page.locator("#url")).toBeVisible();

    // Sin los dos campos rellenos no se puede lanzar nada.
    await expect(page.getByRole("button", { name: /Analizar ambos/ })).toBeDisabled();
  });

  test("los tres modos se ofrecen desde la pantalla de inicio", async ({ page }) => {
    await crearCuentaYEntrar(page);
    for (const modo of ["Analizar repositorio", "Analizar URL", "Analizar ambos"]) {
      await expect(page.getByRole("heading", { name: modo })).toBeVisible();
    }
  });
});
