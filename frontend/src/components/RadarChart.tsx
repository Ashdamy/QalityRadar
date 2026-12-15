"use client";

import type { AnalysisDimension } from "@/lib/api";
import {
  AXIS_LABELS,
  REPOSITORY_ORDER,
  URL_ORDER,
  dimensionLabel,
  splitDimensionName,
} from "@/lib/dimensiones";

/** Elige el orden de ejes según las dimensiones que traiga el análisis. */
export function axisOrderFor(names: string[]): string[] {
  const presentes = new Set(names);

  // El combinado trae las once dimensiones con origen: se dibujan primero las
  // del código y después las de producción, cada grupo en su orden habitual.
  const conOrigen = names.filter((n) => splitDimensionName(n).origin !== null);
  if (conOrigen.length > 0) {
    return [
      ...REPOSITORY_ORDER.map((n) => `codigo:${n}`),
      ...URL_ORDER.map((n) => `produccion:${n}`),
    ].filter((n) => presentes.has(n));
  }

  const coincidenciasUrl = URL_ORDER.filter((n) => presentes.has(n)).length;
  const coincidenciasRepo = REPOSITORY_ORDER.filter((n) => presentes.has(n)).length;
  const orden = coincidenciasUrl > coincidenciasRepo ? URL_ORDER : REPOSITORY_ORDER;
  // Solo se dibujan los ejes que el análisis realmente trae.
  return orden.filter((n) => presentes.has(n));
}

const SIZE = 320;
const CENTER = SIZE / 2;
const RADIUS = 110;
const RINGS = [0.25, 0.5, 0.75, 1];

function axisPoint(index: number, fraction: number, total: number) {
  // Se empieza arriba (-90°) y se reparten los ejes en circunferencia.
  const angle = (-90 + (360 / total) * index) * (Math.PI / 180);
  return {
    x: CENTER + Math.cos(angle) * RADIUS * fraction,
    y: CENTER + Math.sin(angle) * RADIUS * fraction,
  };
}

/**
 * Polígono de las notas. Un eje sin nota no aporta vértice: pasa con el
 * análisis anterior que se superpone, si le falta alguna dimensión. Ponerlo en
 * el centro diría "0" donde la verdad es "no había dato".
 */
function polygon(axes: string[], scores: Map<string, number>): string {
  return axes
    .map((name, i) => ({ name, i }))
    .filter(({ name }) => scores.has(name))
    .map(({ name, i }) => {
      const score = scores.get(name) ?? 0;
      const p = axisPoint(i, Math.max(0, Math.min(100, score)) / 100, axes.length);
      return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
    })
    .join(" ");
}

function ringPolygon(axes: string[], fraction: number): string {
  return axes
    .map((_, i) => {
      const p = axisPoint(i, fraction, axes.length);
      return `${p.x.toFixed(1)},${p.y.toFixed(1)}`;
    })
    .join(" ");
}

export function RadarChart({
  dimensions,
  previous,
}: {
  dimensions: AnalysisDimension[];
  previous?: AnalysisDimension[];
}) {
  const axes = axisOrderFor(dimensions.map((d) => d.name));
  const current = new Map(dimensions.map((d) => [d.name, d.score]));
  const before = previous ? new Map(previous.map((d) => [d.name, d.score])) : null;

  // Un radar necesita al menos tres ejes para formar un polígono.
  if (axes.length < 3) return null;

  return (
    <svg
      width={SIZE}
      // Los márgenes dejan sitio a los nombres de los ejes laterales.
      viewBox={`-60 10 ${SIZE + 120} ${SIZE - 30}`}
      role="img"
      aria-label="Gráfico radar de las características ISO/IEC 25010:2023"
      className="h-auto w-full max-w-[480px]"
    >
      {RINGS.map((r) => (
        <polygon
          key={r}
          points={ringPolygon(axes, r)}
          fill="none"
          className="stroke-border"
          strokeWidth={1}
          opacity={0.35 + r * 0.35}
        />
      ))}

      {axes.map((_, i) => {
        const p = axisPoint(i, 1, axes.length);
        return (
          <line
            key={i}
            x1={CENTER}
            y1={CENTER}
            x2={p.x}
            y2={p.y}
            className="stroke-border"
            strokeWidth={1}
          />
        );
      })}

      {/* El análisis anterior se superpone en línea discontinua para que el
          cambio se vea sin abrir la comparación. */}
      {before && (
        <polygon
          points={polygon(axes, before)}
          fill="none"
          className="stroke-faint"
          strokeWidth={1.4}
          strokeDasharray="4 3"
          opacity={0.8}
        />
      )}

      <polygon
        points={polygon(axes, current)}
        className="fill-accent stroke-accent"
        fillOpacity={0.16}
        strokeWidth={2}
      />

      {axes.map((name, i) => {
        const score = current.get(name) ?? 0;
        const p = axisPoint(i, Math.max(0, Math.min(100, score)) / 100, axes.length);
        return <circle key={name} cx={p.x} cy={p.y} r={3.5} className="fill-accent" />;
      })}

      {axes.map((name, i) => {
        const p = axisPoint(i, 1.16, axes.length);
        return (
          <text
            key={name}
            x={p.x}
            y={p.y}
            // Los laterales crecen hacia fuera para no pisar el dibujo.
            textAnchor={Math.abs(p.x - CENTER) < RADIUS ? "middle" : p.x > CENTER ? "start" : "end"}
            dominantBaseline="middle"
            fontSize={11}
            className="fill-muted"
          >
            {dimensionLabel(name, AXIS_LABELS)}
          </text>
        );
      })}
    </svg>
  );
}
