import { expect, test, type Page } from "@playwright/test";
import { crearCuentaYEntrar as crearCuentaVerificadaYEntrar, lanzarAnalisisDeUrl } from "./cuenta";

/**
 * Recorridos completos contra la aplicación real: navegador → frontend →
 * backend → worker → Postgres/Redis. Nada simulado.
 *
 * Alcance declarado: el flujo de URL se prueba entero porque solo necesita una
 * cuenta con contraseña; la interfaz ya no lo ofrece, así que se lanza por la
 * API y se recorre su informe, que es el mismo de los repositorios. El análisis
 * de repositorios **no** se automatiza aquí: parte de repositorios traídos de
 * GitHub, y eso exige un token OAuth real que no se puede obtener sin
 * intervención humana. Fingir ese paso probaría el simulacro, no el sistema.
 * De ese flujo se comprueba lo que sí es honesto comprobar: que la pantalla
 * existe, exige sesión y ofrece conectar GitHub.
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
  for (const ruta of ["/entrar", "/verificar-email", "/repositories", "/analyses", "/monitors"]) {
    await pagina.goto(ruta).catch(() => {});
  }
  await contexto.close();
});

test.describe("Flujo de URL, de principio a fin", () => {
  test("registro, análisis, resultado, compartir y enlace público", async ({ page }) => {
    await crearCuentaYEntrar(page);

    // -- Lanzar el análisis ------------------------------------------------
    await page.goto(`/analyses/${await lanzarAnalisisDeUrl(page, URL_OBJETIVO)}`);

    // El análisis es real: se descarga la página y se puntúan cinco
    // dimensiones, así que puede tardar.
    await expect(page).toHaveURL(/\/analyses\/[0-9a-f-]+$/, { timeout: 30_000 });
    await expect(page.getByText(/^Nota: \d+ de 100$/)).toBeAttached({ timeout: 150_000 });

    // -- El resultado tiene contenido real ---------------------------------
    await expect(page.getByRole("heading", { name: "example.com" })).toBeVisible();
    await expect(page.getByRole("heading", { name: /^Miramos \d+ de los \d+ aspectos/ })).toBeVisible();
    await expect(page.getByText(/La confianza de la medición es del/)).toBeVisible();
    // Un informe de web se sigue viendo, pero no se puede pedir otro.
    await expect(page.getByRole("button", { name: "Volver a analizar" })).toHaveCount(0);

    // -- Al tocar un pin sale su problema, y Escape lo cierra --------------
    const panel = page.locator("section[aria-labelledby=asunto]");
    await page.locator("[data-pin]").first().click();
    await expect(panel.getByText("Cómo se arregla.")).toBeVisible();
    await expect(page.locator("#asunto")).toBeFocused();
    await page.keyboard.press("Escape");
    await expect(panel).toHaveCount(0);

    // -- Quitar un pin simula la nota, y se puede deshacer -----------------
    await page.getByRole("button", { name: /^(Empezar por lo más grave|Ver qué arreglar)$/ }).click();
    await panel.getByRole("button", { name: /^Quitar este pin: / }).click();
    await expect(page.getByText(/^Nota simulada: \d+ de 100/)).toBeAttached();
    await panel.getByRole("button", { name: "Volver a la nota" }).click();
    await page.getByRole("button", { name: "Volver a hoy" }).click();
    await expect(page.getByText(/^Nota simulada: /)).toHaveCount(0);

    // -- Las placas y la norma, también con el teclado ---------------------
    const seguridad = page.getByRole("button", { name: /^Seguridad: / });
    await seguridad.focus();
    await page.keyboard.press("Enter");
    await expect(panel).toBeVisible();
    await expect(seguridad).toHaveAttribute("aria-pressed", "true");
    await page.keyboard.press("Escape");
    await expect(seguridad).toBeFocused();
    await page.getByRole("button", { name: /^Confidencialidad: / }).press("Enter");
    await expect(page.getByRole("heading", { name: "Confidencialidad" })).toBeVisible();

    // -- En el móvil nada se sale por los lados ----------------------------
    const escritorio = page.viewportSize()!;
    await page.setViewportSize({ width: 390, height: 844 });
    expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(390);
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
    await expect(paginaAnonima.getByText(/^Nota: \d+ de 100$/)).toBeAttached();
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
    for (const ruta of ["/analyze", "/analyze/url", "/repositories", "/analyses", "/monitors"]) {
      await page.goto(ruta);
      await expect(page).toHaveURL("http://localhost:3000/entrar", { timeout: 15_000 });
    }
  });

  test("al entrar se ven los repositorios, y el menú lleva a lo demás", async ({ page }) => {
    await crearCuentaYEntrar(page);
    // Una cuenta con correo todavía no tiene GitHub conectado.
    await expect(page.getByRole("button", { name: "Conectar GitHub" })).toBeVisible({ timeout: 30_000 });

    const menu = page.getByRole("navigation", { name: "Principal" });
    for (const [nombre, ruta] of [
      ["Mis análisis", "/analyses"],
      ["Seguimiento", "/monitors"],
      ["Repositorios", "/repositories"],
    ]) {
      await menu.getByRole("link", { name: nombre }).click();
      await expect(page).toHaveURL(new RegExp(`${ruta}$`), { timeout: 30_000 });
      await expect(menu.getByRole("link", { name: nombre })).toHaveAttribute("aria-current", "page");
    }
  });

  test("el logo lleva a la portada, que reconoce la sesión", async ({ page }) => {
    await crearCuentaYEntrar(page);
    await page.getByRole("link", { name: "QalitiRadar" }).click();
    await expect(page).toHaveURL("http://localhost:3000/", { timeout: 30_000 });
    await expect(page.getByRole("link", { name: "Iniciar sesión" })).toHaveCount(0);
    await page.getByRole("link", { name: "Ir a mis repositorios" }).click();
    await expect(page).toHaveURL(/\/repositories$/, { timeout: 30_000 });
  });

  test("las direcciones de los modos retirados llevan a los repositorios", async ({ page }) => {
    await crearCuentaYEntrar(page);
    for (const ruta of ["/analyze", "/analyze/url", "/analyze/combined"]) {
      await page.goto(ruta);
      await expect(page).toHaveURL(/\/repositories$/, { timeout: 30_000 });
    }
  });
});
