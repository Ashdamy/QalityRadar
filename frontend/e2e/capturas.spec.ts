import { expect, test, type Page } from "@playwright/test";
import { mkdirSync } from "node:fs";
import { resolve } from "node:path";

/**
 * Genera las capturas del README recorriendo la aplicación de verdad.
 *
 * No son montajes: cada imagen sale de un navegador real contra el backend
 * real, así que si una pantalla se rompe, la captura lo enseña. Se ejecuta a
 * mano cuando la interfaz cambia.
 *
 * Todo menos la entrada necesita una cuenta con GitHub conectado, y ese paso
 * no se automatiza. Se entra una vez a mano y se guarda la sesión **fuera del
 * repositorio**, porque el archivo permite entrar en la cuenta:
 *
 *     npx playwright open --save-storage=RUTA/sesion.json http://localhost:3000/entrar
 *     E2E_SESION=RUTA/sesion.json E2E_REPOSITORIO=dueno/nombre \
 *       npx playwright test capturas
 *
 * En las imágenes salen los repositorios públicos de esa cuenta. Para la de
 * seguimiento hace falta tener alguno vigilado.
 */

const DESTINO = resolve(process.cwd(), "..", "docs", "screenshots");
const SESION = process.env.E2E_SESION;
const REPOSITORIO = process.env.E2E_REPOSITORIO;

async function guardar(page: Page, nombre: string) {
  mkdirSync(DESTINO, { recursive: true });
  // El indicador de desarrollo de Next se cuela en cada captura y no forma
  // parte del producto.
  await page
    .addStyleTag({
      content:
        "nextjs-portal, [data-nextjs-dev-tools-button], #next-logo { display: none !important; }",
    })
    .catch(() => {});
  await page.waitForTimeout(600); // deja asentar la página antes de disparar
  await page.screenshot({ path: resolve(DESTINO, `${nombre}.png`), fullPage: false });
}

// Al doble de resolución: el README las reduce y el texto tiene que leerse.
test.use({ viewport: { width: 1280, height: 860 }, deviceScaleFactor: 2 });

test("captura la entrada", async ({ page }) => {
  await page.goto("/entrar");
  await expect(page.getByRole("button", { name: "Crear cuenta" }).first()).toBeVisible();
  await guardar(page, "01-inicio-sesion");
});

test.describe("con GitHub conectado", () => {
  test.skip(!SESION || !REPOSITORIO, "faltan E2E_SESION y E2E_REPOSITORIO");
  test.use({ storageState: SESION });

  test("captura el recorrido de un repositorio", async ({ page }) => {
    // 1. La lista, que es lo primero que se ve al entrar
    await page.goto("/repositories");
    const repositorio = page.getByRole("button", { name: REPOSITORIO! });
    await expect(repositorio).toBeVisible({ timeout: 30_000 });
    await repositorio.click();
    await guardar(page, "02-repositorios");

    // 2. El informe
    await page.getByRole("button", { name: "Analizar seleccionado" }).click();
    await expect(page.getByRole("heading", { name: "Qué arreglar" })).toBeVisible({
      timeout: 150_000,
    });
    await guardar(page, "04-resultado-del-analisis");

    // Con una característica elegida: enseña de dónde sale su nota.
    await page.getByRole("button", { name: /^Seguridad/ }).click();
    await guardar(page, "04b-dimensiones");
    await page.getByRole("button", { name: /^Todo el informe/ }).click();

    // 3. El enlace público
    await page.getByRole("button", { name: "Compartir", exact: true }).click();
    const campo = page.getByLabel("Enlace público al informe");
    await expect(campo).toBeVisible({ timeout: 30_000 });
    await guardar(page, "05-compartir-informe");

    await page.goto(await campo.inputValue());
    await expect(page.getByText("Informe compartido")).toBeVisible({ timeout: 30_000 });
    await guardar(page, "06-informe-publico");
  });

  test("captura el seguimiento", async ({ page }) => {
    await page.goto("/monitors");
    // Sin esperar a la tarjeta, la captura sale con la pantalla a medio cargar.
    await expect(page.getByText("Proyectos vigilados")).toBeVisible({ timeout: 60_000 });
    await guardar(page, "07-seguimiento");
  });
});
