"use client";

import type { Combined } from "@/lib/api";
import { colorDeNota } from "@/lib/calificacion";

// Lo que aporta el modo combinado no es la nota media, sino la lectura de por
// qué el código y la producción no cuentan lo mismo. Este panel presenta esa
// comparación; la nota global, los arreglos y el detalle están en el informe.

function WarningIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      className="mt-[2px] shrink-0"
      aria-hidden="true"
    >
      <path
        d="M8 1.6 15 14H1L8 1.6Z"
        className="stroke-[oklch(0.80_0.14_85)]"
        strokeWidth={1.3}
        strokeLinejoin="round"
      />
      <path
        d="M8 6v3.4M8 11.8h.01"
        className="stroke-[oklch(0.80_0.14_85)]"
        strokeWidth={1.5}
        strokeLinecap="round"
      />
    </svg>
  );
}

/** Una de las dos notas de las que sale la global. */
function ScoreSide({ label, score, hint }: { label: string; score: number | null; hint: string }) {
  return (
    <div className="flex flex-1 flex-col items-center gap-1 px-3 py-5">
      <span className="text-[14px] font-medium">{label}</span>
      <span
        className="text-[34px] font-semibold leading-none tracking-[-0.02em] tabular-nums"
        style={{ color: colorDeNota(score) }}
      >
        {score === null ? "—" : Math.round(score)}
      </span>
      <span className="text-center text-[13px] leading-[1.4] text-muted">{hint}</span>
    </div>
  );
}

/**
 * Si los dos lados no son el mismo proyecto, todo lo demás se lee de otra
 * manera: este aviso va antes que nada.
 */
export function AvisoDeCorrespondencia({ combined }: { combined: Combined }) {
  const correspondencia = combined.correspondence;
  if (!correspondencia?.warning) return null;
  return (
    <div
      role="alert"
      className="flex items-start gap-[10px] rounded-[14px] border border-[oklch(0.80_0.14_85)] bg-[oklch(0.80_0.14_85/0.07)] p-[14px_16px]"
    >
      <WarningIcon />
      <div>
        <h3 className="mb-[4px] text-[15px] font-semibold text-[oklch(0.80_0.14_85)]">
          {correspondencia.kind === "no_deployment"
            ? "No hay aplicación desplegada en esa dirección"
            : "El repositorio y la dirección podrían no corresponder"}
        </h3>
        <p className="text-[14px] leading-[1.55] text-muted">{correspondencia.warning}</p>
        <ul className="mt-[8px] flex flex-col gap-[3px]">
          {correspondencia.reasons.map((motivo) => (
            <li key={motivo} className="text-[13.5px] leading-[1.5] text-muted">
              · {motivo}
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

export function CombinedPanel({ combined }: { combined: Combined }) {
  const delta = combined.delta;

  return (
    <div className="flex flex-col gap-4">
      {/* Comparación de las dos notas. */}
      <div className="rounded-[14px] border border-border bg-surface">
        <div className="flex items-stretch divide-x divide-border">
          <ScoreSide
            label="Código"
            score={combined.repository_score}
            hint="5 características del repositorio"
          />
          <ScoreSide
            label="Producción"
            score={combined.url_score}
            hint="5 características del despliegue"
          />
        </div>
        {delta !== null && (
          <div className="border-t border-border px-[16px] py-[10px] text-center text-[13.5px] text-muted">
            Diferencia de{" "}
            <span className="font-mono text-text">{Math.abs(Math.round(delta))}</span> puntos a
            favor {delta > 0 ? "del código" : "de producción"}
          </div>
        )}
      </div>

      {/* Explicación de la discrepancia, cuando la hay. */}
      {combined.explanation ? (
        <div className="rounded-[14px] border border-border bg-surface p-[18px_20px]">
          <h3 className="mb-[9px] text-[14px] font-semibold text-muted">
            Qué explica la diferencia
          </h3>
          <p className="text-[14.5px] leading-[1.65] text-text">{combined.explanation}</p>
          {combined.recommendations && (
            <p className="mt-[10px] border-t border-border pt-[10px] text-[14px] leading-[1.6] text-muted">
              {combined.recommendations}
            </p>
          )}
        </div>
      ) : (
        <p className="rounded-[14px] border border-border bg-surface p-[14px_18px] text-[14px] leading-[1.55] text-muted">
          {combined.repository_score === null || combined.url_score === null
            ? "No podemos comparar las dos partes porque falta una de las notas."
            : "El código y la producción puntúan de forma parecida: no hay una discrepancia significativa que explicar."}
        </p>
      )}
    </div>
  );
}
