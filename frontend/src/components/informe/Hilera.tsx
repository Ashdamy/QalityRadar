"use client";

import { useEffect, useRef, useState } from "react";
import { Flecha } from "@/components/informe/Detalle";
import estilos from "@/components/informe/informe.module.css";
import { unDecimal } from "@/lib/calificacion";

export interface Clavo {
  id: string;
  titulo: string;
  // Nulo si es algo que no se pudo mirar: sale hueco.
  gravedad: string | null;
  color: string;
  puntos: number | null;
  hecho: boolean;
}

const SUELO = 96;

const CORRER =
  "absolute top-[34px] hidden h-11 w-11 cursor-pointer place-items-center rounded-full border border-border bg-panel text-text hover:border-muted min-[900px]:grid";

function Dibujo({ clavo, elegido }: { clavo: Clavo; elegido: boolean }) {
  const color = clavo.hecho ? "var(--accent)" : clavo.color;
  const cabeza = SUELO - (clavo.puntos === null ? 34 : Math.min(84, 20 + clavo.puntos * 13));
  return (
    <svg viewBox="0 0 60 112" aria-hidden="true">
      <ellipse cx="30" cy={SUELO} rx={elegido ? 22 : 14} ry={elegido ? 8 : 5} fill={color} opacity="0.25" />
      {clavo.hecho ? (
        <path d="M22 95l6 5 12-11" fill="none" stroke={color} strokeWidth="3" strokeLinecap="round" />
      ) : clavo.gravedad === null ? (
        <>
          <path d={`M30 ${SUELO}V${cabeza + 7}`} stroke={color} strokeWidth="2" strokeDasharray="3 4" />
          <circle cx="30" cy={cabeza} r="7" fill="none" stroke={color} strokeWidth="2" />
        </>
      ) : (
        <>
          <path d={`M30 ${SUELO}V${cabeza}`} stroke={color} strokeWidth="3.5" strokeLinecap="round" />
          <circle cx="30" cy={cabeza} r="8" fill={color} />
          <circle cx="27.5" cy={cabeza - 3} r="2.2" fill="#fff" opacity="0.75" />
        </>
      )}
    </svg>
  );
}

function descripcion({ gravedad, puntos, hecho }: Clavo): string {
  if (gravedad === null) return ", sin comprobar";
  if (hecho) return ", arreglado en la simulación";
  return `, ${gravedad.toLowerCase()}${puntos !== null && puntos > 0.05 ? `, suma ${unDecimal.format(puntos)}` : ""}`;
}

/** Todos los pines en fila, lo más grave primero: el índice del informe. */
export function Hilera({
  clavos,
  elegido,
  onElegir,
}: {
  clavos: Clavo[];
  elegido: string | null;
  onElegir: (id: string) => void;
}) {
  const fila = useRef<HTMLUListElement>(null);
  // Hacia dónde quedan pines fuera de la vista.
  const [quedan, setQuedan] = useState({ antes: false, despues: false });

  useEffect(() => {
    const lista = fila.current;
    if (!lista) return;
    const mirar = () => {
      const antes = lista.scrollLeft > 4;
      const despues = lista.scrollLeft + lista.clientWidth < lista.scrollWidth - 4;
      setQuedan((q) => (q.antes === antes && q.despues === despues ? q : { antes, despues }));
    };
    const observador = new ResizeObserver(mirar);
    observador.observe(lista);
    lista.addEventListener("scroll", mirar, { passive: true });
    return () => {
      observador.disconnect();
      lista.removeEventListener("scroll", mirar);
    };
  }, [clavos.length]);

  function correr(sentido: 1 | -1) {
    const lista = fila.current;
    const quieto = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    lista?.scrollBy({ left: sentido * lista.clientWidth * 0.7, behavior: quieto ? "auto" : "smooth" });
  }

  // Al pasar de uno a otro desde el panel, el suyo tiene que quedar a la vista.
  useEffect(() => {
    const lista = fila.current;
    const boton = lista?.querySelector<HTMLElement>("[aria-pressed=true]");
    if (!lista || !boton) return;
    const centro = boton.offsetLeft + boton.offsetWidth / 2 - lista.clientWidth / 2;
    lista.scrollTo({ left: centro });
  }, [elegido]);

  return (
    <div className="relative">
      <ul ref={fila} className={`${estilos.hilera} ${quedan.antes ? estilos.masAntes : ""} ${quedan.despues ? estilos.masDespues : ""}`}>
        {clavos.map((clavo) => (
          <li key={clavo.id}>
            <button type="button" aria-pressed={clavo.id === elegido} onClick={() => onElegir(clavo.id)}>
              <Dibujo clavo={clavo} elegido={clavo.id === elegido} />
              {clavo.titulo}
              <span className="sr-only">{descripcion(clavo)}</span>
            </button>
          </li>
        ))}
      </ul>
      {/* Solo para el ratón: con el dedo se arrastra y con el tabulador se llega a todos. */}
      {quedan.antes && (
        <button type="button" aria-hidden="true" tabIndex={-1} onClick={() => correr(-1)} className={`left-0 ${CORRER}`}>
          <Flecha atras />
        </button>
      )}
      {quedan.despues && (
        <button type="button" aria-hidden="true" tabIndex={-1} onClick={() => correr(1)} className={`right-0 ${CORRER}`}>
          <Flecha />
        </button>
      )}
    </div>
  );
}
