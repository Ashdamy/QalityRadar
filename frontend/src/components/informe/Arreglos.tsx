"use client";

import { useMemo, useState } from "react";
import { Flecha } from "@/components/Flecha";
import type { Analysis, Arreglo } from "@/lib/api";
import { SEVERIDAD } from "@/lib/calificacion";
import { dimensionLabel } from "@/lib/dimensiones";
import { puntosDe } from "@/lib/simulacion";

type Orden = "gravedad" | "puntos";

const ORDENES: { id: Orden; texto: string }[] = [
  { id: "gravedad", texto: "Por gravedad" },
  { id: "puntos", texto: "Por puntos" },
];

// Un proyecto con cientos de archivos afectados no debe convertir una fila en
// una página entera.
const MAX_LUGARES = 6;

const unDecimal = new Intl.NumberFormat("es", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

function conSigno(puntos: number): string {
  return `+${unDecimal.format(puntos)}`;
}

const BOTON =
  "min-h-11 cursor-pointer rounded-[8px] px-[14px] text-[14px] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

function Lista({ titulo, elementos, mono }: { titulo: string; elementos: string[]; mono?: boolean }) {
  if (elementos.length === 0) return null;
  const resto = elementos.length - MAX_LUGARES;
  return (
    <div>
      <h4 className="text-[13.5px] font-semibold">{titulo}</h4>
      <ul className={`mt-1 flex flex-col gap-1 text-[13.5px] text-muted ${mono ? "font-mono" : ""}`}>
        {elementos.slice(0, MAX_LUGARES).map((e, i) => (
          <li key={`${e}-${i}`} className="[overflow-wrap:anywhere]">
            {e}
          </li>
        ))}
        {resto > 0 && <li className="font-sans">y {resto} más</li>}
      </ul>
    </div>
  );
}

function Codigo({ codigo }: { codigo: string }) {
  const [copiado, setCopiado] = useState(false);
  return (
    <div className="flex flex-wrap items-center justify-between gap-[10px] rounded-[10px] border border-border bg-panel py-3 pl-4 pr-3">
      <code className="min-w-0 flex-[1_1_200px] whitespace-pre-wrap font-mono text-[13.5px] leading-[1.6] text-[#c9e9eb] [overflow-wrap:anywhere]">
        {codigo}
      </code>
      <button
        type="button"
        onClick={async () => {
          try {
            await navigator.clipboard.writeText(codigo);
            setCopiado(true);
            window.setTimeout(() => setCopiado(false), 2000);
          } catch {
            // Sin permiso para el portapapeles, el texto sigue ahí para
            // seleccionarlo: no se dice "Copiado" si no se ha copiado.
          }
        }}
        className={`${BOTON} border border-border font-medium hover:bg-surface2`}
      >
        {copiado ? "Copiado" : "Copiar"}
      </button>
    </div>
  );
}

function Fila({
  arreglo,
  puntos,
  simulable,
  abierto,
  onAbrir,
}: {
  arreglo: Arreglo;
  puntos: number;
  simulable: boolean;
  abierto: boolean;
  onAbrir: () => void;
}) {
  const severidad = SEVERIDAD[arreglo.severity];
  const idDetalle = `detalle-${arreglo.id}`;
  return (
    <li className="border-b border-border last:border-b-0">
      <button
        type="button"
        onClick={onAbrir}
        aria-expanded={abierto}
        aria-controls={abierto ? idDetalle : undefined}
        className="flex w-full cursor-pointer items-center gap-[14px] px-5 py-[14px] text-left hover:bg-surface2/50 focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent"
      >
        <span className="min-w-0 flex-1">
          <span className="block text-[15px] font-medium leading-[1.35] [overflow-wrap:anywhere]">
            {arreglo.title}
          </span>
          <span className="mt-[3px] block text-[13.5px] text-muted">
            <span className="font-semibold" style={{ color: severidad.color }}>
              {severidad.nombre}
            </span>{" "}
            · {dimensionLabel(arreglo.dimension)}
            {arreglo.requires && " · necesita HTTPS primero"}
          </span>
        </span>
        {simulable &&
          (puntos > 0.05 ? (
            <span className="shrink-0 text-[16px] font-semibold tabular-nums text-[#7fd99a]">
              {conSigno(puntos)}
              <span className="sr-only"> puntos</span>
            </span>
          ) : (
            <span className="shrink-0 text-[13.5px] text-muted">no suma</span>
          ))}
        <Flecha className={abierto ? "rotate-180" : ""} />
      </button>

      {abierto && (
        <div
          id={idDetalle}
          className="flex flex-col gap-[14px] px-5 pb-[22px] pt-[2px]"
        >
          <p className="max-w-[62ch] text-[15px] leading-[1.6] text-text/85 [overflow-wrap:anywhere]">
            {arreglo.description}
          </p>
          {arreglo.recommendation && (
            <p className="max-w-[62ch] text-[15px] leading-[1.6] text-text/85 [overflow-wrap:anywhere]">
              <strong className="font-semibold text-text">Qué hacer: </strong>
              {arreglo.recommendation}
            </p>
          )}
          {arreglo.code && <Codigo codigo={arreglo.code} />}
          {arreglo.caution && (
            <p className="max-w-[62ch] text-[14px] leading-[1.6] text-muted">
              <strong className="font-semibold text-[#f1c860]">Ojo: </strong>
              {arreglo.caution}
            </p>
          )}
          <Lista titulo="Casos" elementos={arreglo.items} />
          <Lista titulo="Dónde" elementos={arreglo.places} mono />
        </div>
      )}
    </li>
  );
}

/** Los puntos de lo leve no se notan mientras quede algo grave: se avisa. */
function avisoDeTope(arreglos: Arreglo[]): string {
  if (arreglos.some((a) => a.severity === "critical"))
    return " Mientras quede un problema crítico, la nota no pasa de 40.";
  if (arreglos.some((a) => a.severity === "high"))
    return " Mientras quede un problema alto, la nota no pasa de 70.";
  return "";
}

/**
 * Qué arreglar: una sola lista, con los puntos que suma cada cosa. Si los
 * puntos no se pueden calcular, queda la lista sin ellos.
 */
export function Arreglos({ analysis }: { analysis: Analysis }) {
  const arreglos = useMemo(() => analysis.fixes ?? [], [analysis.fixes]);
  const simulable = analysis.simulable ?? false;
  const [orden, setOrden] = useState<Orden>("gravedad");
  const [abierto, setAbierto] = useState<string | null>(arreglos[0]?.id ?? null);

  const puntos = useMemo(
    () => new Map(arreglos.map((a) => [a.id, puntosDe(analysis, a)])),
    [analysis, arreglos],
  );
  const lista =
    // El backend ya los manda por gravedad.
    orden === "gravedad"
      ? arreglos
      : [...arreglos].sort((a, b) => (puntos.get(b.id) ?? 0) - (puntos.get(a.id) ?? 0));

  if (arreglos.length === 0) {
    return (
      <section aria-labelledby="que-arreglar" className="mx-auto w-full max-w-[860px]">
        <h2 id="que-arreglar" className="text-[24px] font-semibold">
          Qué arreglar
        </h2>
        <p className="mt-1 text-[15px] text-muted">No encontramos ningún problema en lo que medimos.</p>
      </section>
    );
  }

  return (
    <section aria-labelledby="que-arreglar" className="mx-auto flex w-full max-w-[860px] flex-col gap-5">
      <div className="flex flex-wrap items-end justify-between gap-[14px]">
        <div className="flex-[1_1_300px]">
          <h2 id="que-arreglar" className="text-[24px] font-semibold">
            Qué arreglar
          </h2>
          <p className="mt-1 text-[15px] text-muted">
            {simulable
              ? `A la derecha, los puntos que suma cada arreglo.${avisoDeTope(arreglos)}`
              : "No se puede calcular cuánto suma cada arreglo en este análisis. Si lo repites, quizá sí."}
          </p>
        </div>
        {simulable && arreglos.length > 1 && (
          <div
            role="group"
            aria-label="Ordenar"
            className="flex gap-1 rounded-[10px] border border-border bg-panel p-1"
          >
            {ORDENES.map((o) => (
              <button
                key={o.id}
                type="button"
                aria-pressed={orden === o.id}
                onClick={() => setOrden(o.id)}
                className={`${BOTON} font-medium ${orden === o.id ? "bg-surface2 text-text" : "text-muted hover:text-text"}`}
              >
                {o.texto}
              </button>
            ))}
          </div>
        )}
      </div>

      <ul className="overflow-hidden rounded-[14px] border border-border bg-surface">
        {lista.map((a) => (
          <Fila
            key={a.id}
            arreglo={a}
            puntos={puntos.get(a.id) ?? 0}
            simulable={simulable}
            abierto={abierto === a.id}
            onAbrir={() => setAbierto(abierto === a.id ? null : a.id)}
          />
        ))}
      </ul>
    </section>
  );
}
