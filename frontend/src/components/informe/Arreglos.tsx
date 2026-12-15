"use client";

import { useState, type ReactNode } from "react";
import type { Arreglo } from "@/lib/api";
import { SEVERIDAD } from "@/lib/calificacion";
import { dimensionLabel } from "@/lib/dimensiones";
import { esGrave } from "@/lib/simulacion";

// Un proyecto con cientos de archivos afectados no debe convertir el detalle
// en una página entera.
const MAX_LUGARES = 6;

const unDecimal = new Intl.NumberFormat("es", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

const GRUPOS: { titulo: string; color: string; incluye: (a: Arreglo) => boolean }[] = [
  { titulo: "Graves, para empezar", color: SEVERIDAD.high.color, incluye: esGrave },
  { titulo: "Medios", color: SEVERIDAD.medium.color, incluye: (a) => a.severity === "medium" },
  {
    titulo: "Leves, cuando puedas",
    color: SEVERIDAD.low.color,
    incluye: (a) => a.severity === "low" || a.severity === "info",
  },
];

/** Por debajo de esto el redondeo enseñaría "+0,0". */
function suma(puntos: number): boolean {
  return puntos > 0.05;
}

function Puntos({ puntos }: { puntos: number }) {
  if (!suma(puntos)) return <span className="shrink-0 text-[13.5px] text-muted">no suma</span>;
  return (
    <span className="min-w-[42px] shrink-0 text-right font-semibold tabular-nums text-[#7fd99a]">
      +{unDecimal.format(puntos)}
      <span className="sr-only"> puntos</span>
    </span>
  );
}

/**
 * Los arreglos, agrupados por gravedad. Con `desplegable`, el elegido enseña su
 * detalle (`detalle`) bajo la fila; sin él, el detalle va en un panel aparte.
 */
export function ListaDeArreglos({
  arreglos,
  puntos,
  elegido,
  onElegir,
  desplegable,
  detalle,
}: {
  arreglos: Arreglo[];
  // Nulo si no se pueden calcular.
  puntos: Map<string, number> | null;
  elegido: string | null;
  onElegir: (id: string) => void;
  desplegable: boolean;
  detalle?: ReactNode;
}) {
  return (
    <>
      {GRUPOS.map((g) => {
        const suyos = arreglos.filter(g.incluye);
        if (suyos.length === 0) return null;
        return (
          <div key={g.titulo}>
            <h3 className="mb-2 text-[14.5px] font-semibold" style={{ color: g.color }}>
              {g.titulo}
            </h3>
            <ul className="flex flex-col gap-[6px]">
              {suyos.map((a) => {
                const activo = a.id === elegido;
                return (
                  <li
                    key={a.id}
                    id={`arreglo-${a.id}`}
                    className={`scroll-my-4 rounded-[10px] ${
                      activo ? "bg-accentDim/50 shadow-[inset_0_0_0_1.5px_var(--accent)]" : "bg-surface"
                    }`}
                  >
                    <button
                      type="button"
                      onClick={() => onElegir(a.id)}
                      {...(desplegable ? { "aria-expanded": activo } : { "aria-current": activo })}
                      className={`flex min-h-[54px] w-full cursor-pointer items-center gap-[14px] rounded-[10px] px-4 py-2 text-left text-[15.5px] leading-[1.35] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent ${
                        activo ? "" : "hover:bg-surface2"
                      }`}
                    >
                      <span className="flex min-w-0 flex-1 flex-wrap items-baseline justify-between gap-x-4">
                        <span className="font-medium [overflow-wrap:anywhere]">{a.title}</span>
                        <span className="text-[14px] text-text/70">{dimensionLabel(a.dimension)}</span>
                      </span>
                      {puntos && <Puntos puntos={puntos.get(a.id) ?? 0} />}
                    </button>
                    {activo && desplegable && (
                      <div className="flex flex-col gap-4 px-4 pb-[18px] pt-1">{detalle}</div>
                    )}
                  </li>
                );
              })}
            </ul>
          </div>
        );
      })}
    </>
  );
}

function Lugares({ titulo, elementos, mono }: { titulo: string; elementos: string[]; mono?: boolean }) {
  if (elementos.length === 0) return null;
  const resto = elementos.length - MAX_LUGARES;
  return (
    <div>
      <h3 className="text-[15px] font-semibold">{titulo}</h3>
      <ul className={`mt-1 flex flex-col gap-1 text-[13.5px] text-text/80 ${mono ? "font-mono" : ""}`}>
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
    <div className="mt-2 flex flex-col gap-[10px]">
      <code className="block whitespace-pre-wrap rounded-[10px] bg-panel p-4 font-mono text-[14px] leading-[1.6] text-[#c9e9eb] [overflow-wrap:anywhere]">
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
        className="min-h-11 cursor-pointer rounded-[8px] bg-accent px-4 text-[14.5px] font-semibold text-onAccent hover:brightness-110 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        {copiado ? "Copiado" : "Copiar código"}
      </button>
    </div>
  );
}

/** Qué pasa, por qué importa y cómo se arregla. */
export function DetalleDeArreglo({
  arreglo,
  puntos,
  conTitulo,
}: {
  arreglo: Arreglo;
  // Nulo si no se pueden calcular.
  puntos: number | null;
  // Desplegado en la lista, el título y los puntos ya los lleva la fila.
  conTitulo: boolean;
}) {
  const severidad = SEVERIDAD[arreglo.severity];
  return (
    <>
      {conTitulo && (
        <>
          <h2 className="text-[24px] font-semibold leading-[1.25] tracking-[-0.01em] [overflow-wrap:anywhere]">
            {arreglo.title}
          </h2>
          <dl className="flex gap-[10px]">
            <div className="flex-1 rounded-[10px] bg-surface2 px-[14px] py-3">
              <dt className="text-[13px] text-text/75">Gravedad</dt>
              <dd className="text-[17px] font-semibold" style={{ color: severidad.color }}>
                {severidad.gravedad}
              </dd>
            </div>
            {puntos !== null && (
              <div className="flex-1 rounded-[10px] bg-surface2 px-[14px] py-3">
                <dt className="text-[13px] text-text/75">Al arreglarlo</dt>
                <dd className={`text-[17px] font-semibold ${suma(puntos) ? "text-[#7fd99a]" : ""}`}>
                  {suma(puntos) ? `+${unDecimal.format(puntos)} puntos` : "No suma"}
                </dd>
              </div>
            )}
          </dl>
        </>
      )}

      <div>
        <h3 className="text-[15px] font-semibold">Por qué importa</h3>
        <p className="mt-1 text-[15.5px] leading-[1.6] text-text/85 [overflow-wrap:anywhere]">
          {arreglo.description}
        </p>
      </div>

      {(arreglo.recommendation || arreglo.code) && (
        <div>
          <h3 className="text-[15px] font-semibold">Cómo se arregla</h3>
          {arreglo.recommendation && (
            <p className="mt-1 text-[15.5px] leading-[1.6] text-text/85 [overflow-wrap:anywhere]">
              {arreglo.recommendation}
            </p>
          )}
          {/* `key`: al pasar a otro arreglo, el botón no sigue en "Copiado". */}
          {arreglo.code && <Codigo key={arreglo.id} codigo={arreglo.code} />}
          {arreglo.requires && (
            <p className="mt-2 text-[14px] leading-[1.6] text-text/80">
              Antes hay que servir la página por HTTPS: sin eso, este arreglo no suma.
            </p>
          )}
          {arreglo.caution && (
            <p className="mt-2 text-[14px] leading-[1.6] text-text/80">
              <strong className="font-semibold text-[#f1c860]">Ojo: </strong>
              {arreglo.caution}
            </p>
          )}
        </div>
      )}

      <Lugares titulo="Casos" elementos={arreglo.items} />
      <Lugares titulo="Dónde" elementos={arreglo.places} mono />
    </>
  );
}
