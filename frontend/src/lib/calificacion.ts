/**
 * La escala de las notas, en un solo sitio.
 *
 * Cada pantalla tenía sus propios cortes (80/50 en unas, 80/60/40 en otras) y
 * la misma nota cambiaba de color según dónde se mirara. Estos son los del
 * veredicto: por debajo de 40 es "No apto" y a partir de 60 puede ser "Apto".
 */

import type { AnalysisFinding } from "@/lib/api";

export const NIVELES = [
  { desde: 0, hasta: 40, nombre: "Crítico", color: "#f58c78" },
  { desde: 40, hasta: 60, nombre: "Mejorable", color: "#f1c860" },
  { desde: 60, hasta: 80, nombre: "Bueno", color: "#7fd99a" },
  { desde: 80, hasta: 100, nombre: "Excelente", color: "#4fbf77" },
] as const;

export function nivelDe(nota: number): (typeof NIVELES)[number] {
  return [...NIVELES].reverse().find((n) => nota >= n.desde) ?? NIVELES[0];
}

/** Color de una nota; gris si no la hay. */
export function colorDeNota(nota: number | null): string {
  return nota === null ? "var(--text-muted)" : nivelDe(nota).color;
}

/** Los colores de los problemas en el informe: pines y puntos de la lista. */
export const COLOR_PROBLEMA: Record<AnalysisFinding["severity"], string> = {
  critical: "oklch(0.69 0.2 25)",
  high: "oklch(0.69 0.2 25)",
  medium: "oklch(0.82 0.15 78)",
  low: "oklch(0.72 0.06 250)",
  info: "oklch(0.72 0.06 250)",
};

export const SEVERIDAD: Record<AnalysisFinding["severity"], { gravedad: string; color: string }> = {
  critical: { gravedad: "Crítica", color: "#f58c78" },
  high: { gravedad: "Alta", color: "#f58c78" },
  medium: { gravedad: "Media", color: "#f1c860" },
  low: { gravedad: "Baja", color: "#a9b8d3" },
  info: { gravedad: "Informativa", color: "#a9b8d3" },
};

/** La gravedad de un problema, para decirla delante de dónde está. */
export const GRAVEDAD: Record<AnalysisFinding["severity"], string> = {
  critical: "Crítico",
  high: "Grave",
  medium: "Medio",
  low: "Leve",
  info: "Informativo",
};

export const unDecimal = new Intl.NumberFormat("es", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
