"use client";

import { useState, type KeyboardEvent, type ReactNode } from "react";
import { Degradados, hexagono, LLENA, Prisma, trazo, VACIA } from "@/components/informe/hexagonos";
import estilos from "@/components/informe/informe.module.css";
import type { AnalysisDimension, Arreglo, SinComprobar, Subcaracteristica } from "@/lib/api";
import { aspecto, aspectosAfectados, problemasDe } from "@/lib/aspectos";
import { nombreCorto, splitDimensionName } from "@/lib/dimensiones";

const LADO = 74;
const ENTRE_COLUMNAS = LADO * 1.5;
const ENTRE_FILAS = (LADO * Math.sqrt(3)) / 2;
const PRIMERA = 92;
const ALTURA = 66;
const MAX_LOGROS = 5;

// Solo los que dicen algo más que "lo medimos nosotros".
const ORIGEN: Partial<Record<NonNullable<Subcaracteristica["origin"]>, string>> = {
  sonarcloud: "Medido por SonarCloud.",
  lighthouse: "Medido con Lighthouse en un navegador real.",
  "axe-core": "Comprobado con axe-core en un navegador real.",
  estimado: "Es una estimación a partir de señales indirectas.",
};

interface Pieza {
  id: string;
  nombre: string;
  caracteristica: string;
  sub: Subcaracteristica;
  // De 0 a 1; nulo si no se mide.
  parte: number | null;
  // Lo que faltó por comprobar, si deja esta parte en el aire.
  faltan: SinComprobar[];
  // Los pines que hablan de esta parte, aunque no le quiten puntos.
  problemas: Arreglo[];
  x: number;
  y: number;
}

interface Columna {
  id: string;
  nombre: string;
  x: number;
  y: number;
}

function parteDe(s: Subcaracteristica): number | null {
  return s.measured && s.max ? Math.min(1, (s.earned ?? 0) / s.max) : null;
}

/** Todas: las que no son de la norma también cuentan para la nota. */
function piezasDe(d: AnalysisDimension): Subcaracteristica[] {
  return d.subcharacteristics ?? [];
}

/**
 * Una columna por característica, la más larga en el centro. En cada una, lo
 * más alto al fondo: así ninguna pieza tapa a otra.
 */
function repartir(caracteristicas: AnalysisDimension[], sinMirar: SinComprobar[], arreglos: Arreglo[]) {
  const largas = caracteristicas
    .filter((d) => piezasDe(d).length > 0)
    .sort((a, b) => piezasDe(b).length - piezasDe(a).length);
  const orden: AnalysisDimension[] = [];
  largas.forEach((d, i) => (i % 2 === 1 ? orden.push(d) : orden.unshift(d)));

  const piezas: Pieza[] = [];
  const columnas: Columna[] = [];
  orden.forEach((d, c) => {
    const { origin } = splitDimensionName(d.name);
    const subs = [...piezasDe(d)].sort((a, b) => (parteDe(b) ?? -1) - (parteDe(a) ?? -1));
    const x = PRIMERA + c * ENTRE_COLUMNAS;
    // En un panal, cada columna va media pieza más abajo que la de al lado.
    const desfase = (subs.length + c) % 2 === 0 ? 0.5 : 0;
    const arriba = (desfase - (subs.length - 1) / 2) * ENTRE_FILAS;
    subs.forEach((sub, i) =>
      piezas.push({
        id: `${d.name}/${sub.name}`,
        nombre: sub.name,
        caracteristica: nombreCorto(d.name),
        sub,
        parte: parteDe(sub),
        // Las comprobaciones que pueden faltar son las del código.
        faltan: origin === "produccion" ? [] : sinMirar.filter((f) => aspectosAfectados(f.id).includes(sub.name)),
        problemas: problemasDe(sub.name, d.name, arreglos),
        x,
        y: arriba + i * ENTRE_FILAS,
      }),
    );
    columnas.push({ id: d.name, nombre: nombreCorto(d.name), x, y: arriba + (subs.length - 1) * ENTRE_FILAS });
  });
  return { piezas, columnas };
}

function estado(p: Pieza): { texto: string; clase: string } {
  if (p.parte === null) return { texto: "No lo medimos", clase: "text-muted" };
  if (p.parte === 1 && p.problemas.length > 0) return { texto: "Lo tienes, con algo que mirar", clase: "text-[#f1c860]" };
  if (p.parte === 1) return { texto: "Lo tienes", clase: "text-good" };
  if (p.parte === 0) return { texto: "Lo miramos y falta", clase: "text-bad" };
  return { texto: "Lo tienes a medias", clase: "text-accent" };
}

/** Con todos los puntos y sin nada que lo ponga en duda. */
function entera(p: Pieza): boolean {
  return p.parte === 1 && p.faltan.length === 0 && p.problemas.length === 0;
}

function Visto({ className }: { className: string }) {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 18 18"
      fill="none"
      strokeWidth="2"
      aria-hidden="true"
      className={`shrink-0 stroke-good ${className}`}
    >
      <path d="M3 9.5l4 4L15 5" />
    </svg>
  );
}

/** Lo que lleva encima una parte que cuenta para la nota y no es de la norma. */
const FUERA_DE_LA_NORMA = { fill: "none", stroke: "oklch(0.2 0.05 210 / 0.75)", strokeWidth: 1.6 };
const FUERA_Y_VACIA = { ...FUERA_DE_LA_NORMA, stroke: "oklch(0.62 0.04 210)" };

function Muestra({
  relleno,
  borde,
  grosor = 1.2,
  puntos,
  dentro,
}: Record<"relleno" | "borde", string> & { grosor?: number; puntos?: boolean; dentro?: boolean }) {
  return (
    <svg width="26" height="15" viewBox="0 0 26 15" aria-hidden="true" className="shrink-0">
      <path
        d={trazo(hexagono(13, 7.5, 12))}
        fill={relleno}
        stroke={borde}
        strokeWidth={grosor}
        strokeDasharray={puntos ? "2.5 2.5" : undefined}
      />
      {dentro && <path d={trazo(hexagono(13, 7.5, 6.5))} {...FUERA_DE_LA_NORMA} strokeWidth={1.2} />}
    </svg>
  );
}

/**
 * Qué parte de la norma se ha mirado: una pieza por aspecto, más alta cuanto
 * mejor está. Las que no se miden se ven igual, como un hueco. Sin desglose
 * (los análisis antiguos) no hay nada que dibujar.
 */
export function Terreno({
  caracteristicas,
  sinMirar,
  arreglos,
  delCodigo,
  donde,
  selector,
}: {
  caracteristicas: AnalysisDimension[];
  sinMirar: SinComprobar[];
  arreglos: Arreglo[];
  // Si son de un repositorio: los logros están escritos para el código.
  delCodigo: boolean;
  // "en el código" o "en producción", cuando el análisis tiene los dos.
  donde?: string;
  selector?: ReactNode;
}) {
  const [elegida, setElegida] = useState<string | null>(null);
  const { piezas, columnas } = repartir(caracteristicas, sinMirar, arreglos);
  if (piezas.length === 0) return null;

  const pieza = piezas.find((p) => p.id === elegida);
  const norma = piezas.filter((p) => p.sub.iso);
  const logros = piezas
    .filter(entera)
    .map((p) => (delCodigo && aspecto(p.nombre)?.logro) || `${p.nombre}: todos los puntos`);
  const provisionales = piezas.some((p) => p.parte !== null && p.faltan.length > 0);

  const alturaDe = (p: Pieza) => (p.parte === null ? 0 : 5 + p.parte * ALTURA);
  const techo = Math.min(...piezas.map((p) => p.y - alturaDe(p))) - LADO / 2 - 16;
  const suelo = Math.max(...columnas.map((c) => c.y)) + LADO / 2 + 44;
  const ancho = PRIMERA * 2 + (columnas.length - 1) * ENTRE_COLUMNAS;

  // Con las flechas se pasa de una a otra: no son veinte paradas del tabulador.
  function mover(e: KeyboardEvent<SVGGElement>, i: number) {
    const paso = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1 }[e.key];
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      setElegida(elegida === piezas[i].id ? null : piezas[i].id);
    } else if (paso) {
      e.preventDefault();
      const otra = (i + paso + piezas.length) % piezas.length;
      setElegida(piezas[otra].id);
      e.currentTarget.ownerSVGElement?.querySelector<SVGGElement>(`[data-pieza="${otra}"]`)?.focus();
    } else if (e.key === "Escape") {
      setElegida(null);
    }
  }

  return (
    <>
      <div className={estilos.terreno}>
        <div className={estilos.leyenda}>
          <h2 className="text-[32px] font-semibold leading-[1.06] tracking-[-0.035em] [text-wrap:balance] min-[900px]:text-[44px]">
            {norma.length > 0
              ? `Miramos ${norma.filter((p) => p.sub.measured).length} de los ${norma.length} aspectos de la norma${donde ? ` ${donde}` : ""}`
              : "Qué miramos"}
          </h2>
          {selector}
          <div aria-live="polite" className={estilos.ficha}>
            {pieza ? (
              <>
                <p className={`text-[15px] font-semibold ${estado(pieza).clase}`}>
                  {estado(pieza).texto}, en {pieza.caracteristica.toLowerCase()}
                </p>
                <h3 className="text-text text-[24px] font-semibold leading-[1.2] tracking-[-0.02em]">{pieza.nombre}</h3>
                <p>{aspecto(pieza.nombre)?.que}</p>
                {pieza.parte === null ? (
                  <p>{aspecto(pieza.nombre)?.porque ?? "En este proyecto no había nada que medir."}</p>
                ) : (
                  <p className="text-[52px] font-semibold leading-none tracking-[-0.05em] text-text tabular-nums">
                    {Math.round(pieza.parte * 100)}
                    <span className="text-[19px] font-medium tracking-normal text-muted"> de 100</span>
                  </p>
                )}
                {pieza.parte !== null &&
                  pieza.faltan.map((f) => (
                    <p key={f.id}>
                      <strong className="font-semibold text-[#f1c860]">Provisional.</strong> {f.detail}
                    </p>
                  ))}
                {pieza.problemas.length > 0 && (
                  <div>
                    <p>Lo que vimos:</p>
                    <ul className="mt-1 list-disc space-y-1 pl-5">
                      {pieza.problemas.map((a) => (
                        <li key={a.id}>{a.title}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {pieza.sub.origin && ORIGEN[pieza.sub.origin] && (
                  <p className="text-[15px] text-muted">{ORIGEN[pieza.sub.origin]}</p>
                )}
                {!pieza.sub.iso && (
                  <p className="text-[15px] text-muted">Cuenta para la nota, pero no es una parte de ISO/IEC 25010.</p>
                )}
                <button
                  type="button"
                  onClick={() => setElegida(null)}
                  className="min-h-11 w-fit cursor-pointer rounded-[4px] text-[15.5px] font-medium text-accent focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                >
                  Ver el resumen
                </button>
              </>
            ) : (
              <>
                <p>
                  Cuanto más alta la pieza, mejor está. Toca una para saber qué es.
                  {logros.length > 0 && " Esto ya lo tienes entero:"}
                </p>
                {logros.length > 0 && (
                  <ul className="grid gap-3 text-text">
                    {logros.slice(0, MAX_LOGROS).map((texto) => (
                      <li key={texto} className="flex gap-3">
                        <Visto className="mt-[5px]" />
                        {texto}
                      </li>
                    ))}
                    {logros.length > MAX_LOGROS && (
                      <li className="pl-[30px] text-muted">y {logros.length - MAX_LOGROS} más, con el visto en el dibujo</li>
                    )}
                  </ul>
                )}
              </>
            )}
          </div>
        </div>

        <svg
          viewBox={`0 ${techo} ${ancho} ${suelo - techo}`}
          role="group"
          aria-label="Los aspectos de la norma"
          className={`${estilos.campo} ${pieza ? estilos.conElegida : ""}`}
          style={{ maxWidth: ancho * 1.15 }}
        >
          <defs>
            <Degradados prefijo="terreno" />
          </defs>
          {piezas
            .map((p, i) => ({ p, i }))
            .sort((a, b) => a.p.y - b.p.y)
            .map(({ p, i }, turno) => {
              const alto = alturaDe(p);
              return (
                <g
                  key={p.id}
                  data-pieza={i}
                  role="button"
                  tabIndex={p.id === (pieza?.id ?? piezas[0].id) ? 0 : -1}
                  aria-pressed={p === pieza}
                  aria-label={`${p.nombre}: ${p.parte === null ? "no se mide" : `${Math.round(p.parte * 100)} de 100`}`}
                  className={estilos.pieza}
                  onClick={() => setElegida(p === pieza ? null : p.id)}
                  onKeyDown={(e) => mover(e, i)}
                >
                  <g className={estilos.sube} style={{ animationDelay: `${turno * 28}ms` }}>
                    {p.parte === null ? (
                      <path
                        className={estilos.cara}
                        d={trazo(hexagono(p.x, p.y, LADO * 0.9))}
                        fill="oklch(0.14 0.006 260)"
                        stroke="oklch(0.42 0.01 260)"
                        strokeWidth="1.3"
                        strokeDasharray="4 5"
                      />
                    ) : (
                      <Prisma
                        x={p.x}
                        y={p.y - alto}
                        radio={LADO * 0.95}
                        alto={alto}
                        cara={p.parte > 0 ? "url(#terreno-llena)" : "url(#terreno-vacia)"}
                        lados={p.parte > 0 ? LLENA : VACIA}
                        borde={
                          p.faltan.length > 0
                            ? "oklch(0.82 0.15 78)"
                            : p.parte > 0
                              ? "oklch(1 0 0 / 0.35)"
                              : "oklch(0.48 0.03 215)"
                        }
                        grosor={p.faltan.length > 0 ? 3 : 1}
                        claseDeLaCara={estilos.cara}
                      />
                    )}
                    {!p.sub.iso && (
                      <path
                        d={trazo(hexagono(p.x, p.y - alto, LADO * 0.58))}
                        {...(p.parte ? FUERA_DE_LA_NORMA : FUERA_Y_VACIA)}
                      />
                    )}
                    {entera(p) && (
                      <path
                        d={`M${p.x - 9} ${p.y - alto}l6 5.5 12-11`}
                        fill="none"
                        stroke="oklch(0.17 0.03 210)"
                        strokeWidth="3.2"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      />
                    )}
                  </g>
                </g>
              );
            })}
          {columnas.map((c) => (
            <text key={c.id} aria-hidden="true" x={c.x} y={c.y + LADO / 2 + 24} textAnchor="middle">
              {c.nombre}
            </text>
          ))}
        </svg>
      </div>

      <ul className="mt-11 flex flex-wrap gap-x-6 gap-y-[10px] text-[14.5px] text-muted [&>li]:flex [&>li]:items-center [&>li]:gap-[9px]">
        <li>
          <Muestra relleno="url(#terreno-llena)" borde="none" />
          Lo tienes, en más o en menos
        </li>
        {piezas.some((p) => p.parte === 0) && (
          <li>
            <Muestra relleno="url(#terreno-vacia)" borde="oklch(0.48 0.03 215)" />
            Lo miramos y falta
          </li>
        )}
        {piezas.some((p) => !p.sub.iso) && norma.length > 0 && (
          <li>
            <Muestra relleno="url(#terreno-llena)" borde="none" dentro />
            Cuenta para la nota, pero no es de la norma
          </li>
        )}
        {provisionales && (
          <li>
            <Muestra relleno="url(#terreno-llena)" borde="oklch(0.82 0.15 78)" grosor={2} />
            Provisional: faltó una comprobación
          </li>
        )}
        {piezas.some((p) => p.parte === null) && (
          <li>
            <Muestra relleno="none" borde="oklch(0.55 0.01 260)" puntos />
            {delCodigo ? "No se puede saber leyendo el código" : "No se puede saber mirando la página"}
          </li>
        )}
      </ul>
    </>
  );
}
