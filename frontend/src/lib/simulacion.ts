/**
 * Qué nota saldría si se hicieran unos arreglos.
 *
 * Los puntos de cada arreglo vienen del backend, que los calcula con la misma
 * rúbrica que puntúa. Aquí solo se suman, se ponderan y se aplican los mismos
 * topes por gravedad que en `scoring_service`.
 */

import type { Analysis, Arreglo, Veredicto } from "@/lib/api";
import { splitDimensionName } from "@/lib/dimensiones";

// Con un problema sin resolver de esta gravedad, la nota no pasa de aquí.
const TOPE: Partial<Record<Arreglo["severity"], number>> = { critical: 40, high: 70 };

export function esGrave(arreglo: Arreglo): boolean {
  return arreglo.severity === "critical" || arreglo.severity === "high";
}

function origen(nombre: string): string {
  return splitDimensionName(nombre).origin ?? "";
}

function topeDe(pendientes: Arreglo[]): number {
  return Math.min(100, ...pendientes.map((a) => TOPE[a.severity] ?? 100));
}

/**
 * El techo de cada lado. En el código, un crítico reparte la nota de 0 a 40 en
 * vez de cortarla; en una URL sí la corta. Igual que en el backend.
 */
function limitar(puntos: number, pendientes: Arreglo[], esCodigo: boolean, parte: number): number {
  const tope = topeDe(pendientes);
  if (esCodigo && pendientes.some((a) => a.severity === "critical")) return (puntos * tope) / 100;
  return Math.min(puntos, tope * parte);
}

/**
 * Cuánto pesa cada característica en la nota global. En el modo combinado el
 * código y la producción valen la mitad cada uno.
 */
function pesos(analysis: Analysis): Map<string, number> {
  const total = new Map<string, number>();
  for (const d of analysis.dimensions) {
    if (d.weight > 0) total.set(origen(d.name), (total.get(origen(d.name)) ?? 0) + d.weight);
  }
  return new Map(
    analysis.dimensions
      .filter((d) => d.weight > 0)
      .map((d) => [d.name, d.weight / (total.get(origen(d.name)) ?? 1) / total.size]),
  );
}

/**
 * Lo que sube la nota al quitar un arreglo, con los demás como estén. Cuenta
 * los topes: arreglar algo pequeño no la mueve si queda un problema grave.
 */
export function loQueSube(analysis: Analysis, arreglo: Arreglo, resueltos: ReadonlySet<string>): number {
  const sin = new Set(resueltos);
  sin.delete(arreglo.id);
  const con = new Set(sin).add(arreglo.id);
  return Math.max(0, (simular(analysis, con).nota ?? 0) - (simular(analysis, sin).nota ?? 0));
}

/** Puntos que un arreglo suma a la nota global, antes de aplicar topes. */
export function puntosDe(analysis: Analysis, arreglo: Arreglo): number {
  const peso = pesos(analysis);
  return Object.entries(arreglo.gains).reduce((s, [d, puntos]) => s + puntos * (peso.get(d) ?? 0), 0);
}

/** Si faltó una comprobación sin la que no se puede dar "apto". */
export function faltaEsencial(analysis: Analysis): boolean {
  return (analysis.unchecked ?? []).some((c) => c.essential);
}

export interface Simulacion {
  // Nula si el análisis no tiene nota: no se inventa.
  nota: number | null;
  nivel: Veredicto["nivel"];
  etiqueta: string;
}

const ETIQUETAS: Record<Veredicto["nivel"], string> = {
  apto: "Apto",
  apto_condicionado: "Apto condicionado",
  no_apto: "No apto",
  no_evaluable: "No evaluable",
};

/** La nota de cada característica con esos arreglos hechos. */
export function notasCon(analysis: Analysis, resueltos: ReadonlySet<string>): Map<string, number> {
  const notas = new Map(analysis.dimensions.map((d) => [d.name, d.score]));
  for (const a of analysis.fixes ?? []) {
    if (!resueltos.has(a.id) || (a.requires && !resueltos.has(a.requires))) continue;
    for (const [nombre, puntos] of Object.entries(a.gains)) {
      notas.set(nombre, Math.min(100, (notas.get(nombre) ?? 0) + puntos));
    }
  }
  return notas;
}

export function simular(analysis: Analysis, resueltos: ReadonlySet<string>): Simulacion {
  const arreglos = analysis.fixes ?? [];
  const hechos = arreglos.filter((a) => resueltos.has(a.id));
  const pendientes = arreglos.filter((a) => !resueltos.has(a.id));
  const criticos = pendientes.some((a) => a.severity === "critical");

  const original = analysis.overall_score;
  if (original === null) {
    const nivel = criticos ? "no_apto" : "no_evaluable";
    return { nota: null, nivel, etiqueta: ETIQUETAS[nivel] };
  }

  const notas = notasCon(analysis, resueltos);
  let nota: number = original;
  if (hechos.length > 0) {
    // Cada lado del combinado se limita primero por sus propios problemas.
    const peso = pesos(analysis);
    const lados = new Map<string, number>();
    for (const [nombre, w] of peso) {
      lados.set(origen(nombre), (lados.get(origen(nombre)) ?? 0) + (notas.get(nombre) ?? 0) * w);
    }
    const limitada = [...lados].reduce((s, [lado, v]) => {
      const suyos = pendientes.filter((a) => origen(a.dimension) === lado);
      const esCodigo = lado === "codigo" || analysis.analysis_type === "repository";
      return s + limitar(v, suyos, esCodigo, 1 / lados.size);
    }, 0);
    // Resolver algo nunca baja la nota: el redondeo de los pesos guardados no
    // debe verse como una pérdida.
    nota = Math.max(original, Math.min(limitada, topeDe(pendientes)));
  }

  const altos = pendientes.some((a) => a.severity === "high");
  const nivel =
    nota < 40 || criticos
      ? "no_apto"
      : nota < 60 || altos || faltaEsencial(analysis)
        ? "apto_condicionado"
        : "apto";
  return { nota, nivel, etiqueta: ETIQUETAS[nivel] };
}

/** Los graves y lo que necesiten para contar (sin HTTPS, lo demás no suma). */
export function idsGraves(arreglos: Arreglo[]): string[] {
  const ids = new Set<string>();
  for (const a of arreglos.filter(esGrave)) {
    ids.add(a.id);
    if (a.requires) ids.add(a.requires);
  }
  return [...ids];
}
