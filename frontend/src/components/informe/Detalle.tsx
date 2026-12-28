"use client";

import { useState, type ReactNode, type Ref } from "react";
import estilos from "@/components/informe/informe.module.css";
import type { Arreglo, Caso } from "@/lib/api";

// Un proyecto con cientos de archivos afectados no debe convertir el detalle
// en una página entera.
const MAX_LUGARES = 5;

const FOCO =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";
const FLECHA = `grid h-11 w-11 cursor-pointer place-items-center rounded-[9px] text-text hover:bg-surface ${FOCO}`;

function Sitios({ elementos }: { elementos: string[] }) {
  const resto = elementos.length - MAX_LUGARES;
  return (
    <ul className="mt-1 flex flex-col gap-1 font-mono text-[14px]">
      {elementos.slice(0, MAX_LUGARES).map((e) => (
        <li key={e} className="[overflow-wrap:anywhere]">
          {e}
        </li>
      ))}
      {resto > 0 && <li className="font-sans">y {resto} más</li>}
    </ul>
  );
}

function Codigo({ codigo }: { codigo: string }) {
  const [copiado, setCopiado] = useState(false);
  return (
    <div className="flex flex-col items-start gap-[10px]">
      <code className="block w-full whitespace-pre-wrap rounded-[10px] bg-surface p-4 font-mono text-[14px] leading-[1.6] text-[#c9e9eb] [overflow-wrap:anywhere]">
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
        className={`min-h-11 cursor-pointer rounded-[9px] border border-border px-4 text-[14.5px] font-semibold text-text hover:border-muted ${FOCO}`}
      >
        {copiado ? "Copiado" : "Copiar código"}
      </button>
    </div>
  );
}

function Casos({ casos }: { casos: Caso[] }) {
  const [todos, setTodos] = useState(false);
  if (casos.length === 0) return null;
  return (
    <div className="flex flex-col items-start">
      <h3 className="font-semibold text-text">Casos</h3>
      <ul className="mt-1 flex w-full flex-col gap-3 text-[14.5px] [overflow-wrap:anywhere]">
        {(todos ? casos : casos.slice(0, MAX_LUGARES)).map((c, i) => (
          <li key={i}>
            <p className="font-medium text-text">{c.title}</p>
            {c.description && <p>{c.description}</p>}
            {c.recommendation && (
              <p>
                <strong className="font-semibold text-text">Cómo se arregla.</strong> {c.recommendation}
              </p>
            )}
            <Sitios elementos={c.places} />
          </li>
        ))}
      </ul>
      {!todos && casos.length > MAX_LUGARES && (
        <button
          type="button"
          onClick={() => setTodos(true)}
          className={`mt-2 min-h-11 cursor-pointer rounded-[9px] border border-border px-4 text-[14.5px] font-semibold text-text hover:border-muted ${FOCO}`}
        >
          Ver los {casos.length} casos
        </button>
      )}
    </div>
  );
}

/** Qué pasa y cómo se arregla. */
export function TextoDeArreglo({ arreglo }: { arreglo: Arreglo }) {
  return (
    <>
      <p className="[overflow-wrap:anywhere]">{arreglo.description}</p>
      {arreglo.recommendation && (
        <p className="[overflow-wrap:anywhere]">
          <strong className="font-semibold text-text">Cómo se arregla.</strong> {arreglo.recommendation}
        </p>
      )}
      {arreglo.code && <Codigo codigo={arreglo.code} />}
      {arreglo.requires && <p>Antes hay que servir la página por HTTPS: sin eso, este arreglo no suma.</p>}
      {arreglo.caution && (
        <p>
          <strong className="font-semibold text-[#f1c860]">Ojo:</strong> {arreglo.caution}
        </p>
      )}
      <Casos key={arreglo.id} casos={arreglo.items} />
      {arreglo.places.length > 0 && (
        <div>
          <h3 className="font-semibold text-text">Dónde</h3>
          <Sitios elementos={arreglo.places} />
        </div>
      )}
    </>
  );
}

export function Flecha({ atras }: { atras?: boolean }) {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 20 20"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={atras ? "M12.5 4.5L7 10l5.5 5.5" : "M7.5 4.5L13 10l-5.5 5.5"} />
    </svg>
  );
}

/**
 * El panel de lo que se ha tocado en el Núcleo. En el escritorio ocupa el sitio
 * de la frase, bajo la nota; en el móvil sube desde abajo, con el Núcleo a la
 * vista. Con `key` por asunto: cada uno empieza arriba y con su animación.
 */
export function Detalle({
  rotulo,
  color,
  titulo,
  nota,
  posicion,
  refRotulo,
  refTitulo,
  acciones,
  onMover,
  onCerrar,
  children,
}: {
  rotulo: string;
  color: string;
  titulo: string;
  // La nota global, que en el móvil queda fuera de la vista. Nula si no hay.
  nota: number | null;
  // Nula si no es uno de la hilera: entonces no se pasa de uno a otro.
  posicion: { actual: number; total: number } | null;
  refRotulo: Ref<HTMLParagraphElement>;
  refTitulo: Ref<HTMLHeadingElement>;
  acciones: ReactNode;
  onMover: (paso: 1 | -1) => void;
  onCerrar: () => void;
  children: ReactNode;
}) {
  return (
    <section aria-labelledby="asunto" className={estilos.panel}>
      <p ref={refRotulo} className="w-fit text-[15px] font-semibold" style={{ color }}>
        {rotulo}
      </p>
      <h2
        id="asunto"
        ref={refTitulo}
        tabIndex={-1}
        className="text-[24px] font-semibold leading-[1.15] tracking-[-0.025em] outline-none [overflow-wrap:anywhere] [text-wrap:balance] min-[900px]:text-[30px]"
      >
        {titulo}
      </h2>
      <div className="flex w-full flex-col gap-3 text-[16px] leading-[1.55] text-text/85">{children}</div>
      {acciones && <div className={estilos.acciones}>{acciones}</div>}
      <div className={`${estilos.mover} text-[15px] text-muted`}>
        {posicion && (
          <>
            <button type="button" aria-label="Anterior" onClick={() => onMover(-1)} className={`-ml-[14px] ${FLECHA}`}>
              <Flecha atras />
            </button>
            <span className="tabular-nums">
              {posicion.actual} de {posicion.total}
            </span>
            <button type="button" aria-label="Siguiente" onClick={() => onMover(1)} className={FLECHA}>
              <Flecha />
            </button>
          </>
        )}
        {nota !== null && (
          <span aria-hidden="true" className="ml-3 tabular-nums min-[900px]:hidden">
            Nota <strong className="font-semibold text-accent">{nota}</strong>
          </span>
        )}
        <button
          type="button"
          onClick={onCerrar}
          className={`-mr-3 ml-auto min-h-11 cursor-pointer rounded-[9px] px-3 font-medium text-text hover:bg-surface ${FOCO}`}
        >
          <span className="min-[900px]:hidden">Cerrar</span>
          <span className="max-[899px]:hidden">{nota === null ? "Volver" : "Volver a la nota"}</span>
        </button>
      </div>
    </section>
  );
}
