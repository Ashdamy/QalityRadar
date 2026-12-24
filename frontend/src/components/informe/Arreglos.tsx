"use client";

import { useState } from "react";
import type { Arreglo } from "@/lib/api";
import { COLOR_PROBLEMA, SEVERIDAD } from "@/lib/calificacion";
import { dimensionLabel } from "@/lib/dimensiones";

// Un proyecto con cientos de archivos afectados no debe convertir el detalle
// en una página entera.
const MAX_LUGARES = 6;

const unDecimal = new Intl.NumberFormat("es", { minimumFractionDigits: 1, maximumFractionDigits: 1 });

/** Por debajo de esto el redondeo enseñaría "+0,0". */
function suma(puntos: number): boolean {
  return puntos > 0.05;
}

function Interruptor({ activo, nombre, onCambiar }: { activo: boolean; nombre: string; onCambiar: () => void }) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={activo}
      aria-label={`Simular arreglo: ${nombre}`}
      onClick={onCambiar}
      className={`relative h-7 w-12 shrink-0 cursor-pointer rounded-full transition-colors after:absolute after:left-[3px] after:top-[3px] after:h-[22px] after:w-[22px] after:rounded-full after:transition-transform before:absolute before:-inset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent motion-reduce:transition-none motion-reduce:after:transition-none ${
        activo ? "bg-accent after:translate-x-5 after:bg-onAccent" : "bg-surface2 after:bg-text"
      }`}
    />
  );
}

/** Los arreglos, lo más grave primero. Cada uno se abre bajo su fila. */
export function ListaDeArreglos({
  arreglos,
  puntos,
  resueltos,
  abierto,
  onAbrir,
  onResolver,
}: {
  arreglos: Arreglo[];
  // Nulo si no se pueden calcular: entonces tampoco se simula.
  puntos: Map<string, number> | null;
  resueltos: ReadonlySet<string>;
  abierto: string | null;
  onAbrir: (id: string) => void;
  onResolver: (id: string) => void;
}) {
  return arreglos.map((a) => {
    const hecho = resueltos.has(a.id);
    const suyos = puntos?.get(a.id) ?? 0;
    const desplegado = a.id === abierto;
    return (
      <li key={a.id} className="border-b border-border">
        <div className="flex items-center gap-[14px] sm:gap-[22px]">
          <button
            type="button"
            aria-expanded={desplegado}
            onClick={() => onAbrir(a.id)}
            className={`flex min-h-[78px] min-w-0 flex-1 cursor-pointer items-center gap-4 rounded-[4px] py-3 pl-1 text-left hover:text-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent ${
              hecho ? "text-muted" : ""
            }`}
          >
            <Marca color={hecho ? "var(--accent)" : COLOR_PROBLEMA[a.severity]} />
            <span className="min-w-0">
              <span className="block text-[17.5px] font-medium leading-[1.3] [overflow-wrap:anywhere]">{a.title}</span>
              <span className="mt-[3px] block text-[14px] leading-[1.4] text-muted">
                Gravedad {SEVERIDAD[a.severity].gravedad.toLowerCase()} en{" "}
                {dimensionLabel(a.dimension).toLowerCase()}
              </span>
            </span>
          </button>
          {puntos &&
            (suma(suyos) ? (
              <>
                <span
                  className={`text-[20px] font-medium tracking-[-0.02em] tabular-nums ${hecho ? "text-accent" : ""}`}
                >
                  +{unDecimal.format(suyos)}
                  <span className="sr-only"> puntos</span>
                </span>
                <Interruptor activo={hecho} nombre={a.title} onCambiar={() => onResolver(a.id)} />
              </>
            ) : (
              <span className="shrink-0 text-[14px] text-muted">No suma</span>
            ))}
        </div>
        {desplegado && (
          <div className="grid gap-x-9 gap-y-4 pb-7 pl-[30px] pt-[2px] md:grid-cols-2">
            <DetalleDeArreglo arreglo={a} />
          </div>
        )}
      </li>
    );
  });
}

function Marca({ color }: { color: string }) {
  return (
    <span
      aria-hidden="true"
      className="h-[9px] w-[9px] shrink-0 rounded-full"
      style={{ background: color, boxShadow: `0 0 0 4px color-mix(in oklch, ${color} 18%, transparent)` }}
    />
  );
}

/** Algo que no se pudo mirar: una fila más, con el punto hueco. */
export function SinMirar({ titulo, texto }: { titulo: string; texto: string }) {
  return (
    <li className="flex min-h-[78px] items-center gap-4 border-b border-border py-3 pl-1">
      <span aria-hidden="true" className="h-[9px] w-[9px] shrink-0 rounded-full border-[1.5px] border-muted" />
      <span className="min-w-0">
        <span className="block text-[17.5px] font-medium leading-[1.3]">{titulo}</span>
        <span className="mt-[3px] block max-w-[70ch] text-[14px] leading-[1.45] text-muted">{texto}</span>
      </span>
    </li>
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
      <code className="block whitespace-pre-wrap rounded-[10px] bg-surface p-4 font-mono text-[14px] leading-[1.6] text-[#c9e9eb] [overflow-wrap:anywhere]">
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

/** Por qué importa y cómo se arregla. */
function DetalleDeArreglo({ arreglo }: { arreglo: Arreglo }) {
  return (
    <>
      <div>
        <h3 className="text-[15px] font-semibold">Por qué importa</h3>
        <p className="mt-1 text-[15.5px] leading-[1.55] text-text/85 [overflow-wrap:anywhere]">
          {arreglo.description}
        </p>
      </div>

      {(arreglo.recommendation || arreglo.code) && (
        <div>
          <h3 className="text-[15px] font-semibold">Cómo se arregla</h3>
          {arreglo.recommendation && (
            <p className="mt-1 text-[15.5px] leading-[1.55] text-text/85 [overflow-wrap:anywhere]">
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
