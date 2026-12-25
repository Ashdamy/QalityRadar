/**
 * La escala de las notas, en un solo sitio.
 *
 * Cada pantalla tenía sus propios cortes (80/50 en unas, 80/60/40 en otras) y
 * la misma nota cambiaba de color según dónde se mirara. Estos son los del
 * veredicto: por debajo de 40 es "No apto" y a partir de 60 puede ser "Apto".
 */

import type { AnalysisFinding, Veredicto } from "@/lib/api";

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

export const COLOR_VEREDICTO: Record<Veredicto["nivel"], string> = {
  apto: "#7fd99a",
  apto_condicionado: "#f1c860",
  no_apto: "#f58c78",
  no_evaluable: "#a9b8d3",
};

export const SEVERIDAD: Record<AnalysisFinding["severity"], { gravedad: string; color: string }> = {
  critical: { gravedad: "Crítica", color: "#f58c78" },
  high: { gravedad: "Alta", color: "#f58c78" },
  medium: { gravedad: "Media", color: "#f1c860" },
  low: { gravedad: "Baja", color: "#a9b8d3" },
  info: { gravedad: "Informativa", color: "#a9b8d3" },
};
