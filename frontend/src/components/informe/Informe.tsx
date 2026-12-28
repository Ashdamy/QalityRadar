"use client";

import Link from "next/link";
import { useEffect, useLayoutEffect, useMemo, useRef, useState, type Ref } from "react";
import { AvisoDeCorrespondencia, CombinedPanel } from "@/components/CombinedPanel";
import { IndicadorDeSalud } from "@/components/DimensionesDetalle";
import { Flecha } from "@/components/Flecha";
import { MedicionNavegador } from "@/components/MedicionNavegador";
import { Detalle, TextoDeArreglo } from "@/components/informe/Detalle";
import { Hilera } from "@/components/informe/Hilera";
import { Nucleo, type Placa } from "@/components/informe/Nucleo";
import { Terreno } from "@/components/informe/Terreno";
import estilos from "@/components/informe/informe.module.css";
import { ApiError, downloadAnalysisReport, shareAnalysis, type Analysis, type AnalysisDimension, type Arreglo } from "@/lib/api";
import { COLOR_PROBLEMA, GRAVEDAD, unDecimal } from "@/lib/calificacion";
import { esIndicadorDeSalud, nombreCorto, splitDimensionName } from "@/lib/dimensiones";
import { esGrave, faltaEsencial, idsGraves, loQueSube, notasCon, puntosDe, simular } from "@/lib/simulacion";

const TIPO: Record<string, string> = {
  repository: "Repositorio",
  url: "Aplicación web",
  combined: "Código y producción",
};

const FOCO =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";
const BOTON_SECUNDARIO = `min-h-[46px] cursor-pointer rounded-[9px] border border-border px-5 text-[15px] font-semibold hover:border-muted disabled:cursor-default disabled:opacity-60 ${FOCO}`;
const BOTON_PRINCIPAL = `min-h-[46px] cursor-pointer rounded-[9px] bg-accent px-5 text-[15px] font-semibold text-onAccent hover:brightness-110 ${FOCO}`;
const BOTON_DISCRETO = `min-h-11 cursor-pointer rounded-[4px] text-[14.5px] text-muted underline decoration-border underline-offset-4 hover:text-text disabled:cursor-default disabled:opacity-60 ${FOCO}`;
const ANCHO = "mx-auto w-full max-w-[1200px] px-[18px] sm:px-7";

// De arriba abajo en el dibujo. Las que no estén aquí van después.
const ORDEN = ["security", "reliability", "maintainability", "functional_suitability", "portability"];

function orden(d: AnalysisDimension): number {
  const i = ORDEN.indexOf(splitDimensionName(d.name).base);
  return i === -1 ? ORDEN.length : i;
}

function fecha(iso: string): string {
  return new Date(iso).toLocaleDateString("es", { day: "numeric", month: "long", year: "numeric" });
}

/** "https://example.com/" se lee mejor como "example.com". */
function direccionLegible(url: string): string {
  return url.replace(/^https?:\/\//, "").replace(/\/$/, "");
}

/** Por debajo de esto el redondeo enseñaría "+0,0". */
function suma(puntos: number | undefined): puntos is number {
  return (puntos ?? 0) > 0.05;
}

/** Algo de la hilera: un arreglo o algo que no se pudo mirar. */
interface Asunto {
  id: string;
  titulo: string;
  // Nulo si no se pudo mirar: entonces solo hay texto.
  arreglo: Arreglo | null;
  texto: string;
  // Grave, o algo sin mirar que deja la nota en el aire.
  importante: boolean;
}

function asuntosDe(analysis: Analysis): Asunto[] {
  const faltan = (analysis.unchecked ?? []).map((c) => ({
    id: `sin-mirar:${c.id}`,
    titulo: `Sin comprobar: ${c.label.toLowerCase()}`,
    arreglo: null,
    texto: c.detail,
    importante: c.essential,
  }));
  if (analysis.coverage_notice) {
    faltan.push({
      id: "sin-mirar:cobertura",
      titulo: "Solo miramos una parte del código",
      arreglo: null,
      texto: analysis.coverage_notice,
      importante: true,
    });
  }
  const problemas = (analysis.fixes ?? []).map((a) => ({
    id: a.id,
    titulo: a.title,
    arreglo: a,
    texto: "",
    importante: esGrave(a),
  }));
  const todos = [...problemas, ...faltan];
  // Lo que no se miró puede ser grave: no se deja para el final.
  return [...todos.filter((a) => a.importante), ...todos.filter((a) => !a.importante)];
}

/** Por qué la nota no pasa de ahí aunque se arreglen otras cosas. */
function tope(pendientes: Arreglo[]): string | null {
  if (pendientes.some((a) => a.severity === "critical")) {
    return "Mientras quede un problema crítico, la nota no pasa de 40.";
  }
  if (pendientes.some((a) => a.severity === "high")) {
    return "Mientras quede un problema grave, la nota no pasa de 70.";
  }
  return null;
}

function recortar(texto: string): string {
  return texto.length > 120 ? `${texto.slice(0, 119).trimEnd()}…` : texto;
}

export function tituloDelInforme(analysis: Analysis): string {
  if (analysis.repository_full_name) return analysis.repository_full_name;
  return analysis.target_url ? direccionLegible(analysis.target_url) : "Informe de calidad";
}

/** Qué hay detrás de la nota, en una frase. */
function Frase({
  analysis,
  resueltos,
  nota,
}: {
  analysis: Analysis;
  resueltos: ReadonlySet<string>;
  // La de la simulación.
  nota: number;
}) {
  const arreglos = analysis.fixes ?? [];
  const graves = arreglos.filter((a) => esGrave(a) && !resueltos.has(a.id)).length;
  const fuerte = "font-semibold text-text";

  if (resueltos.size > 0 && analysis.overall_score !== null) {
    return (
      <>
        Hoy tienes un {Math.round(analysis.overall_score)}. Con{" "}
        {resueltos.size === 1 ? "ese arreglo" : `esos ${resueltos.size} arreglos`}{" "}
        {nota > Math.round(analysis.overall_score) ? (
          <>
            llegas a <strong className={fuerte}>{nota}</strong>.
          </>
        ) : (
          "la nota no cambia."
        )}{" "}
        {graves === 0 ? (
          <strong className={fuerte}>No queda nada grave.</strong>
        ) : (
          <>
            {graves === 1 ? "Queda " : "Quedan "}
            <strong className={fuerte}>{graves === 1 ? "1 problema grave" : `${graves} problemas graves`}</strong> por
            resolver.
          </>
        )}
      </>
    );
  }

  let resto: string;
  if (analysis.overall_score === null) {
    resto =
      analysis.analysis_type === "url"
        ? "No pudimos medir lo suficiente, así que no ponemos nota."
        : "No hay código que podamos leer, así que no ponemos nota.";
    if (arreglos.some((a) => a.severity === "critical")) resto = `Tiene un problema crítico. ${resto}`;
  } else if (graves === 0) {
    resto = faltaEsencial(analysis)
      ? "No vimos problemas graves, pero quedan comprobaciones importantes sin hacer."
      : arreglos.length === 0
        ? "No encontramos ningún problema en lo que medimos."
        : "No tiene problemas graves.";
  } else {
    // Un problema puede reunir varios hallazgos, y el veredicto cuenta estos.
    const hallazgos = arreglos.filter((a) => esGrave(a) && !resueltos.has(a.id)).reduce((n, a) => n + a.serious_count, 0);
    const cuantos = hallazgos > graves ? ` (${hallazgos} hallazgos)` : "";
    resto =
      graves === 1 ? `Un problema grave${cuantos} frena el proyecto.` : `${graves} problemas graves${cuantos} frenan el proyecto.`;
    const { nota: sinGraves } = simular(analysis, new Set(idsGraves(arreglos)));
    if (analysis.simulable && sinGraves !== null && Math.round(sinGraves) > Math.round(analysis.overall_score)) {
      resto += ` Si ${graves === 1 ? "lo" : "los"} resuelves, llegas a ${Math.round(sinGraves)}.`;
    }
  }
  if (arreglos.length > 0) resto += " Toca un pin para ver qué pasa y cómo se arregla.";
  return (
    <>
      {analysis.verdict && (
        <strong className={fuerte}>
          {analysis.verdict.etiqueta}
          {analysis.verdict.provisional && ", provisional"}.{" "}
        </strong>
      )}
      {resto}
    </>
  );
}

const MAX_AVISOS = 3;

/** Lo que no se pudo mirar, junto a la nota: sin ello la nota dice menos. */
function SinMirar({ asuntos, onAbrir }: { asuntos: Asunto[]; onAbrir: (id: string) => void }) {
  const faltan = asuntos.filter((a) => a.arreglo === null);
  if (faltan.length === 0) return null;
  const resto = faltan.length - MAX_AVISOS;
  return (
    <ul className="-mt-1 flex flex-col text-[15.5px] leading-[1.4]">
      {faltan.slice(0, MAX_AVISOS).map((a) => (
        <li key={a.id}>
          <button
            type="button"
            onClick={() => onAbrir(a.id)}
            className={`flex min-h-11 cursor-pointer items-center gap-3 rounded-[4px] text-left text-[#f1c860] underline decoration-[#f1c860]/40 underline-offset-4 hover:decoration-[#f1c860] ${FOCO}`}
          >
            {/* El mismo pin hueco de la hilera. */}
            <svg width="12" height="24" viewBox="0 0 12 24" fill="none" stroke="currentColor" strokeWidth="1.8" aria-hidden="true" className="shrink-0">
              <circle cx="6" cy="6" r="4.6" />
              <path d="M6 11v12" strokeDasharray="3 3" />
            </svg>
            {a.titulo}
          </button>
        </li>
      ))}
      {resto > 0 && <li className="pl-6 text-muted">y {resto} más, en la hilera de abajo</li>}
    </ul>
  );
}

/** Cómo está frente al análisis anterior. */
function FrenteAlAnterior({ analysis }: { analysis: Analysis }) {
  const anterior = analysis.previous;
  if (!anterior) return null;
  const dia = fecha(anterior.created_at);
  let texto: string;
  if (anterior.score === null || analysis.overall_score === null) {
    texto = `No se puede comparar con el análisis del ${dia}: falta una de las notas.`;
  } else if (anterior.comparable === false) {
    texto = `No se puede comparar con el análisis del ${dia}: no se comprobó lo mismo.`;
  } else {
    const cambio = Math.round(analysis.overall_score) - Math.round(anterior.score);
    const cuanto = `${Math.abs(cambio)} ${Math.abs(cambio) === 1 ? "punto" : "puntos"}`;
    texto = cambio === 0 ? `Igual que el ${dia}.` : `${cuanto} ${cambio > 0 ? "más" : "menos"} que el ${dia}.`;
  }
  return (
    <p className="text-[14.5px] leading-[1.5] text-muted">
      {texto}
      {analysis.repository_id && analysis.analysis_type === "repository" && (
        <>
          {" "}
          <Link
            href={`/repositories/${analysis.repository_id}/history`}
            className={`rounded-[4px] text-accent underline underline-offset-2 ${FOCO}`}
          >
            Ver el histórico
          </Link>
        </>
      )}
    </p>
  );
}

/** El número va contando hasta la nota nueva en vez de saltar. */
function useContador(valor: number): number {
  const [visto, setVisto] = useState(valor);
  const actual = useRef(valor);
  useEffect(() => {
    const desde = actual.current;
    if (desde === valor) return;
    const quieto = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const inicio = performance.now();
    let cuadro = requestAnimationFrame(function paso(ahora) {
      const t = quieto ? 1 : Math.min(1, (ahora - inicio) / 600);
      actual.current = desde + (valor - desde) * (1 - (1 - t) ** 3);
      setVisto(actual.current);
      if (t < 1) cuadro = requestAnimationFrame(paso);
    });
    return () => cancelAnimationFrame(cuadro);
  }, [valor]);
  return Math.round(visto);
}

function Acciones({ analysis }: { analysis: Analysis }) {
  const [ocupado, setOcupado] = useState<"compartir" | "pdf" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [enlace, setEnlace] = useState<{ url: string; caduca: string } | null>(null);
  const [copiado, setCopiado] = useState(false);

  async function hacer(cual: NonNullable<typeof ocupado>, accion: () => Promise<void>, fallo: string) {
    if (ocupado) return;
    setOcupado(cual);
    setError(null);
    try {
      await accion();
    } catch (err) {
      setError(err instanceof ApiError ? err.message : fallo);
    } finally {
      setOcupado(null);
    }
  }

  async function compartir() {
    const nuevo = await shareAnalysis(analysis.id);
    setEnlace({ url: `${window.location.origin}/r/${nuevo.token}`, caduca: fecha(nuevo.expires_at) });
  }

  return (
    <>
      <div className="flex flex-wrap gap-x-5">
        <button
          type="button"
          disabled={ocupado !== null}
          onClick={() => hacer("compartir", compartir, "No se pudo crear el enlace.")}
          className={BOTON_DISCRETO}
        >
          {ocupado === "compartir" ? "Creando…" : "Compartir"}
        </button>
        <button
          type="button"
          disabled={ocupado !== null}
          onClick={() => hacer("pdf", () => downloadAnalysisReport(analysis.id), "No se pudo generar el PDF.")}
          className={BOTON_DISCRETO}
        >
          {ocupado === "pdf" ? "Generando…" : "Descargar PDF"}
        </button>
      </div>

      {error && (
        <p role="alert" className="w-full text-[14px] text-[#f58c78]">
          {error}
        </p>
      )}

      {enlace && (
        <div className="w-full rounded-[10px] border border-[#1f4a4d] bg-[#13282a] p-4">
          <div className="flex items-center gap-3">
            <input
              readOnly
              value={enlace.url}
              onFocus={(e) => e.currentTarget.select()}
              aria-label="Enlace público al informe"
              className="min-w-0 flex-1 rounded-[4px] bg-transparent font-mono text-[13.5px] focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
            />
            <button
              type="button"
              onClick={async () => {
                try {
                  await navigator.clipboard.writeText(enlace.url);
                  setCopiado(true);
                  window.setTimeout(() => setCopiado(false), 2000);
                } catch {
                  // Sin permiso para copiar, el enlace queda a la vista.
                }
              }}
              className={BOTON_SECUNDARIO}
            >
              {copiado ? "Copiado" : "Copiar"}
            </button>
          </div>
          <p className="mt-2 text-[13.5px] leading-[1.5] text-text/80">
            Cualquiera con el enlace puede ver este informe, sin necesidad de cuenta. Caduca el{" "}
            {enlace.caduca}.
          </p>
        </div>
      )}
    </>
  );
}

function VolverAAnalizar({ onRepetir }: { onRepetir: () => Promise<void> }) {
  const [iniciando, setIniciando] = useState(false);
  const [error, setError] = useState<string | null>(null);
  return (
    <div className="flex flex-col items-start gap-2">
      <button
        type="button"
        disabled={iniciando}
        onClick={async () => {
          setIniciando(true);
          setError(null);
          try {
            await onRepetir();
          } catch (err) {
            setError(err instanceof ApiError ? err.message : "No se pudo iniciar el análisis.");
          } finally {
            setIniciando(false);
          }
        }}
        className={`text-text ${BOTON_SECUNDARIO}`}
      >
        {iniciando ? "Iniciando…" : "Volver a analizar"}
      </button>
      {error && (
        <p role="alert" className="text-[14px] text-[#f58c78]">
          {error}
        </p>
      )}
    </div>
  );
}

/** Qué parte de la norma se ha medido y cómo: lo que la nota no cubre. */
function cobertura(analysis: Analysis): string {
  const subs = analysis.dimensions
    .filter((d) => !esIndicadorDeSalud(d.name))
    .flatMap((d) => d.subcharacteristics ?? [])
    .filter((s) => s.iso);
  const web =
    analysis.browser?.status === "ok"
      ? "leyendo el HTML y las cabeceras, y abriendo la página en un navegador real"
      : "leyendo el HTML y las cabeceras, sin abrir la página en un navegador";
  const como =
    analysis.analysis_type === "repository"
      ? "leyendo el código, sin ejecutarlo"
      : analysis.analysis_type === "url"
        ? web
        : `leyendo el código sin ejecutarlo y, en producción, ${web}`;
  if (subs.length === 0 || analysis.overall_score === null) return `Se midió ${como}.`;
  return `Medimos ${subs.filter((s) => s.measured).length} de las ${subs.length} subcaracterísticas, ${como}.`;
}

/** Lo que dice el panel según lo que se haya tocado. */
function Panel({
  analysis,
  asunto,
  placa,
  posicion,
  puntos,
  cuenta,
  resueltos,
  pendientes,
  siguiente,
  nota,
  contador,
  refRotulo,
  refTitulo,
  onAbrir,
  onMover,
  onCerrar,
  onResolver,
}: {
  analysis: Analysis;
  asunto: Asunto | undefined;
  // La placa, si se tocó una que no tiene problemas.
  placa: Placa | undefined;
  posicion: { actual: number; total: number };
  // Lo que sube cada uno ahora mismo.
  puntos: ReadonlyMap<string, number> | null;
  // Si quitarlo sirve de algo, aunque sea junto con otros.
  cuenta: (a: Arreglo) => boolean;
  resueltos: ReadonlySet<string>;
  pendientes: Arreglo[];
  siguiente: Arreglo | undefined;
  nota: number;
  contador: number;
  refRotulo: Ref<HTMLParagraphElement>;
  refTitulo: Ref<HTMLHeadingElement>;
  onAbrir: (id: string) => void;
  onMover: (paso: 1 | -1) => void;
  onCerrar: () => void;
  onResolver: (id: string) => void;
}) {
  const sinNota = analysis.overall_score === null;
  const comun = {
    nota: sinNota ? null : contador,
    refRotulo,
    refTitulo,
    onMover,
    onCerrar,
  };
  if (asunto?.arreglo) {
    const a = asunto.arreglo;
    const suyos = puntos?.get(a.id);
    const hecho = resueltos.has(a.id);
    const sinEste = new Set(resueltos);
    sinEste.delete(a.id);
    const topado = hecho && nota === Math.round(simular(analysis, sinEste).nota ?? 0) ? tope(pendientes) : null;
    return (
      <Detalle
        key={a.id}
        {...comun}
        rotulo={`${hecho ? "Arreglado" : GRAVEDAD[a.severity]} en ${nombreCorto(a.dimension).toLowerCase()}`}
        color={hecho ? "var(--accent)" : COLOR_PROBLEMA[a.severity]}
        titulo={a.title}
        posicion={posicion}
        acciones={
          hecho || cuenta(a) ? (
            <>
              <button
                type="button"
                onClick={() => onResolver(a.id)}
                className={hecho ? BOTON_SECUNDARIO : BOTON_PRINCIPAL}
              >
                {hecho ? "Volver a ponerlo" : `Quitar este pin${suma(suyos) ? `: +${unDecimal.format(suyos)}` : ""}`}
              </button>
              {hecho && siguiente && (
                <button type="button" onClick={() => onAbrir(siguiente.id)} className={BOTON_PRINCIPAL}>
                  Seguir
                </button>
              )}
            </>
          ) : null
        }
      >
        <TextoDeArreglo arreglo={a} />
        {!suma(suyos) && !hecho && !a.requires && (
          <p className="text-[14.5px] text-muted">
            {puntos
              ? cuenta(a) && tope(pendientes)
                ? `Quitar solo este no sube la nota. ${tope(pendientes)}`
                : "Arreglarlo no suma puntos a la nota."
              : sinNota
                ? "Como no hay nota, no calculamos cuánto sumaría."
                : "No se puede calcular cuánto suma en este análisis. Si lo repites, quizá sí."}
          </p>
        )}
        {topado && <p className="text-[14.5px] text-muted">{topado}</p>}
      </Detalle>
    );
  }
  if (asunto) {
    return (
      <Detalle
        key={asunto.id}
        {...comun}
        rotulo="No se pudo mirar"
        color="var(--text-muted)"
        titulo={asunto.titulo}
        posicion={posicion}
        acciones={null}
      >
        <p>{asunto.texto}</p>
      </Detalle>
    );
  }
  if (!placa) return null;
  return (
    <Detalle
      key={placa.id}
      {...comun}
      rotulo={placa.nota === null ? "Sin medir" : `${Math.round(placa.nota)} de 100`}
      color="var(--accent)"
      titulo={placa.nombre}
      posicion={null}
      acciones={null}
    >
      <p>
        {placa.nota === null
          ? "No pudimos medir esta parte."
          : faltaEsencial(analysis)
            ? "No vimos problemas aquí, pero faltan comprobaciones importantes: no significa que esté todo bien."
            : placa.nota >= 99.5
              ? "Tiene todos los puntos."
              : "No encontramos problemas concretos que arreglar. Abajo se ve qué le falta para el 100."}
      </p>
    </Detalle>
  );
}

type Elegido = { que: "asunto" | "placa"; id: string };

/**
 * El informe de un análisis terminado. Arriba, la nota y el hexágono de la
 * portada en volumen: al tocar un pin sale ese problema, y al quitarlo se ve
 * cuánto subiría la nota. Debajo, todos los pines en fila y qué parte de la
 * norma se ha mirado. Lo comparten la página propia y el enlace público, que
 * va sin acciones (`compartido`).
 */
export function Informe({
  analysis,
  compartido = false,
  onAnalysisChange,
  onRepetir,
}: {
  analysis: Analysis;
  compartido?: boolean;
  onAnalysisChange?: (analysis: Analysis) => void;
  onRepetir?: () => Promise<void>;
}) {
  const arreglos = useMemo(() => analysis.fixes ?? [], [analysis.fixes]);
  const asuntos = useMemo(() => asuntosDe(analysis), [analysis]);
  const combinado = analysis.analysis_type === "combined";
  const [resueltos, setResueltos] = useState<ReadonlySet<string>>(new Set());
  const [elegido, setElegido] = useState<Elegido | null>(null);
  // El último pin quitado, para que salga volando una sola vez.
  const [reciente, setReciente] = useState<string | null>(null);
  // El combinado trae dos juegos de características: se enseña uno cada vez.
  const [lado, setLado] = useState<"codigo" | "produccion">("codigo");

  const heroe = useRef<HTMLElement>(null);
  const nucleo = useRef<HTMLDivElement>(null);
  const hilera = useRef<HTMLElement>(null);
  const cifra = useRef<HTMLParagraphElement>(null);
  const rotulo = useRef<HTMLParagraphElement>(null);
  const titulo = useRef<HTMLHeadingElement>(null);
  const principal = useRef<HTMLButtonElement>(null);
  // Dónde estaba la cifra antes de abrir o cerrar, y a dónde devolver el foco.
  const cifraAntes = useRef<DOMRect | null>(null);
  const vuelta = useRef<HTMLElement | SVGElement | null>(null);

  const sinNota = analysis.overall_score === null;
  // Sin nota no hay puntos que prometer.
  const puntos = useMemo(
    () =>
      analysis.simulable && analysis.overall_score !== null
        ? new Map(arreglos.map((a) => [a.id, loQueSube(analysis, a, resueltos)]))
        : null,
    [analysis, arreglos, resueltos],
  );
  const alEmpezar = useMemo(
    () => new Map(arreglos.map((a) => [a.id, loQueSube(analysis, a, new Set())])),
    [analysis, arreglos],
  );
  // Con dos graves, quitar uno no sube nada y aun así hay que quitarlo.
  const cuenta = (a: Arreglo) => puntos !== null && (suma(puntos.get(a.id)) || suma(puntosDe(analysis, a)) || esGrave(a));
  const simulacion = useMemo(() => simular(analysis, resueltos), [analysis, resueltos]);
  const notas = useMemo(() => notasCon(analysis, resueltos), [analysis, resueltos]);
  const nota = Math.round(simulacion.nota ?? 0);
  const contador = useContador(nota);

  const caracteristicas = useMemo(
    () => analysis.dimensions.filter((d) => !esIndicadorDeSalud(d.name)).sort((a, b) => orden(a) - orden(b)),
    [analysis.dimensions],
  );
  const deEsteLado = caracteristicas.filter((d) => !combinado || splitDimensionName(d.name).origin === lado);
  // Sin código no se midió nada, aunque llegue un 0; en el combinado, la web sí.
  const medida = (nombre: string) => !sinNota || splitDimensionName(nombre).origin === "produccion";

  // Cada pin va en una sola placa: la suya o, si no está, la primera que mejora.
  const placaDe = (a: Arreglo) =>
    [a.dimension, ...Object.keys(a.gains)].find((n) => caracteristicas.some((d) => d.name === n)) ?? null;
  const placas = deEsteLado.map((d) => ({
    id: d.name,
    nombre: nombreCorto(d.name),
    nota: medida(d.name) ? (notas.get(d.name) ?? d.score) : null,
    notaInicial: medida(d.name) ? d.score : null,
    pines: arreglos
      .filter((a) => placaDe(a) === d.name)
      .map((a) => ({
        id: a.id,
        titulo: a.title,
        color: COLOR_PROBLEMA[a.severity],
        puntos: puntos ? (puntos.get(a.id) ?? 0) : null,
        alEmpezar: alEmpezar.get(a.id) ?? 0,
        hecho: resueltos.has(a.id),
      })),
  }));

  const pendientes = arreglos.filter((a) => !resueltos.has(a.id));
  // Los que no suman no se pueden quitar: seguir por ellos no llevaría a nada.
  const siguiente = pendientes.find(cuenta) ?? (resueltos.size === 0 ? pendientes[0] : undefined);
  const posicion = elegido?.que === "asunto" ? asuntos.findIndex((a) => a.id === elegido.id) : -1;
  const asunto = asuntos[posicion];
  const placaElegida =
    elegido?.que === "placa" ? elegido.id : asunto?.arreglo ? placaDe(asunto.arreglo) : null;

  const detalles = [
    TIPO[analysis.analysis_type] ?? "Informe",
    analysis.created_at ? fecha(analysis.created_at) : null,
    combinado && analysis.target_url ? `desplegado en ${direccionLegible(analysis.target_url)}` : null,
  ].filter(Boolean);

  function cambiar(nuevo: Elegido | null) {
    cifraAntes.current = cifra.current?.getBoundingClientRect() ?? null;
    const activo = document.activeElement;
    if (!elegido) vuelta.current = activo instanceof HTMLElement || activo instanceof SVGElement ? activo : null;
    setReciente(null);
    setElegido(nuevo);
  }

  function abrir(id: string) {
    const arreglo = arreglos.find((a) => a.id === id);
    const placa = arreglo && placaDe(arreglo);
    const origen = placa ? splitDimensionName(placa).origin : null;
    if (origen === "codigo" || origen === "produccion") setLado(origen);
    cambiar({ que: "asunto", id });
  }

  function abrirPlaca(id: string) {
    const suyos = placas.find((p) => p.id === id)?.pines ?? [];
    const primero = suyos.find((p) => !p.hecho) ?? suyos[0];
    if (primero) abrir(primero.id);
    else cambiar({ que: "placa", id });
  }

  function mover(paso: 1 | -1) {
    if (posicion !== -1) abrir(asuntos[(posicion + paso + asuntos.length) % asuntos.length].id);
  }

  function resolver(id: string) {
    const nuevos = new Set(resueltos);
    const estaba = nuevos.delete(id);
    if (!estaba) nuevos.add(id);
    setResueltos(nuevos);
    setReciente(estaba ? null : id);
  }

  // La cifra viaja de un tamaño a otro en vez de saltar.
  useLayoutEffect(() => {
    const antes = cifraAntes.current;
    const ahora = cifra.current?.getBoundingClientRect();
    cifraAntes.current = null;
    if (!antes?.height || !ahora || window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    if (Math.abs(antes.height - ahora.height) < 2 && Math.abs(antes.top - ahora.top) < 2) return;
    cifra.current?.animate(
      [
        {
          transform: `translate(${antes.left - ahora.left}px, ${antes.top - ahora.top}px) scale(${antes.height / ahora.height})`,
        },
        { transform: "none" },
      ],
      { duration: 480, easing: "cubic-bezier(0.16, 1, 0.3, 1)" },
    );
  }, [elegido]);

  // Al abrir, el foco va al título y el Núcleo queda a la vista; al cerrar,
  // vuelve a donde estaba.
  useEffect(() => {
    if (!elegido) {
      if (vuelta.current?.isConnected) vuelta.current.focus({ preventScroll: true });
      vuelta.current = null;
      return;
    }
    titulo.current?.focus({ preventScroll: true });
    const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth";
    if (!window.matchMedia("(min-width: 900px)").matches) {
      nucleo.current?.scrollIntoView({ behavior, block: "start" });
    } else if ((heroe.current?.getBoundingClientRect().top ?? 0) < -60) {
      heroe.current?.scrollIntoView({ behavior, block: "start" });
    }
  }, [elegido]);

  const alTeclear = useRef<(e: globalThis.KeyboardEvent) => void>(() => {});
  useEffect(() => {
    alTeclear.current = (e) => {
      if (!elegido || e.defaultPrevented || e.altKey || e.ctrlKey || e.metaKey || e.shiftKey) return;
      const foco = document.activeElement;
      const nuestro = foco === document.body || heroe.current?.contains(foco) || hilera.current?.contains(foco);
      if (!nuestro || foco instanceof HTMLInputElement) return;
      if (e.key === "Escape") cambiar(null);
      else if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
        e.preventDefault();
        mover(e.key === "ArrowRight" ? 1 : -1);
      }
    };
  });
  useEffect(() => {
    const oir = (e: globalThis.KeyboardEvent) => alTeclear.current(e);
    window.addEventListener("keydown", oir);
    return () => window.removeEventListener("keydown", oir);
  }, []);

  const selectorDeLado = (dondeEsta: string) =>
    combinado && (
      <div role="group" aria-label={`Qué lado se enseña ${dondeEsta}`} className="flex flex-wrap gap-2">
        {(["codigo", "produccion"] as const).map((l) => (
          <button
            key={l}
            type="button"
            aria-pressed={lado === l}
            onClick={() => {
              setLado(l);
              if (elegido) cambiar(null);
            }}
            className={`min-h-11 cursor-pointer rounded-[9px] border px-4 text-[14.5px] font-semibold ${FOCO} ${
              lado === l ? "border-accent text-text" : "border-border text-muted hover:text-text"
            }`}
          >
            {l === "codigo" ? "En el código" : "En producción"}
          </button>
        ))}
      </div>
    );

  const abierto = elegido !== null;
  const ladoDelCodigo = analysis.analysis_type === "repository" || (combinado && lado === "codigo");
  const hayMas =
    (analysis.verdict?.motivos.length ?? 0) > 0 ||
    !!analysis.summary_text ||
    !!analysis.commit_message ||
    analysis.dimensions.some((d) => esIndicadorDeSalud(d.name));

  return (
    <div className="flex flex-1 flex-col bg-panel">
      <section
        ref={heroe}
        aria-label="Resultado"
        className={`border-b border-border ${estilos.hero} ${abierto ? estilos.abierto : ""}`}
      >
        <div
          className={`${ANCHO} grid items-center gap-x-[10px] gap-y-6 py-9 min-[900px]:min-h-[760px] min-[900px]:grid-cols-[minmax(0,400px)_minmax(0,1fr)]`}
        >
          <div
            className={`flex min-w-0 flex-col items-start gap-6 ${abierto ? "min-[900px]:gap-5" : "min-[900px]:gap-[30px]"}`}
          >
            <div>
              <h1 className="text-[19px] font-semibold leading-[1.35] [overflow-wrap:anywhere]">
                {tituloDelInforme(analysis)}
              </h1>
              <p className="text-[14.5px] leading-[1.5] text-muted [overflow-wrap:anywhere]">
                {detalles.join(", ")}
                {analysis.commit_hash && (
                  <>
                    , versión <span className="font-mono">{analysis.commit_hash.slice(0, 8)}</span>
                  </>
                )}
              </p>
              <FrenteAlAnterior analysis={analysis} />
            </div>

            <p ref={cifra} className={`origin-top-left ${estilos.nota}`}>
              <span aria-hidden="true">{sinNota ? "—" : contador}</span>
              <span className="sr-only">{sinNota ? "Sin nota" : `Nota: ${nota} de 100`}</span>
            </p>

            {/* En el móvil sigue aquí, detrás de la hoja: así nada se mueve. */}
            <div className={`flex w-full flex-col items-start gap-6 min-[900px]:gap-[30px] ${abierto ? "min-[900px]:hidden" : ""}`}>
              <p className="max-w-[33ch] text-[19px] leading-[1.5] text-text/85 [text-wrap:pretty]">
                <Frase analysis={analysis} resueltos={resueltos} nota={nota} />
              </p>
              <SinMirar asuntos={asuntos} onAbrir={abrir} />

              {(siguiente || resueltos.size > 0) && (
                <div className="flex flex-wrap gap-3">
                  {siguiente && (
                    <button
                      ref={principal}
                      type="button"
                      onClick={() => abrir(siguiente.id)}
                      className={BOTON_PRINCIPAL}
                    >
                      {resueltos.size > 0
                        ? "Seguir arreglando"
                        : esGrave(siguiente)
                          ? "Empezar por lo más grave"
                          : "Ver qué arreglar"}
                    </button>
                  )}
                  {resueltos.size > 0 && (
                    <button
                      type="button"
                      onClick={() => {
                        setResueltos(new Set());
                        // Este botón desaparece: el foco no debe perderse con él.
                        principal.current?.focus();
                      }}
                      className={BOTON_SECUNDARIO}
                    >
                      Volver a hoy
                    </button>
                  )}
                </div>
              )}

              {!compartido && (
                <div className="-mt-3 flex w-full flex-col gap-3">
                  <Acciones analysis={analysis} />
                </div>
              )}
            </div>

            {abierto && (
              <Panel
                analysis={analysis}
                asunto={asunto}
                placa={placas.find((p) => p.id === placaElegida)}
                posicion={{ actual: posicion + 1, total: asuntos.length }}
                puntos={puntos}
                cuenta={cuenta}
                resueltos={resueltos}
                pendientes={pendientes}
                siguiente={siguiente}
                nota={nota}
                contador={contador}
                refRotulo={rotulo}
                refTitulo={titulo}
                onAbrir={abrir}
                onMover={mover}
                onCerrar={() => cambiar(null)}
                onResolver={resolver}
              />
            )}
            <p role="status" className="sr-only">
              {resueltos.size > 0 && `Nota simulada: ${nota} de 100. ${simulacion.etiqueta}.`}
            </p>
          </div>

          {/* Arriba, y no centrado: con un problema largo no debe moverse. */}
          <div className="flex min-w-0 flex-col justify-center gap-4 self-start min-[900px]:min-h-[688px]">
            {selectorDeLado("en el dibujo")}
            <div ref={nucleo} className="scroll-mt-2">
              {placas.length > 0 && (
                <Nucleo
                  key={lado}
                  placas={placas}
                  placaElegida={placaElegida}
                  pinElegido={asunto?.arreglo ? asunto.id : null}
                  llamativo={resueltos.size === 0 && !abierto ? (siguiente?.id ?? null) : null}
                  reciente={reciente}
                  texto={rotulo}
                  onPin={abrir}
                  onPlaca={abrirPlaca}
                />
              )}
            </div>
          </div>
        </div>
      </section>

      {asuntos.length > 0 && (
        <section ref={hilera} aria-labelledby="todos-los-problemas" className={`${ANCHO} py-[52px] min-[900px]:py-16`}>
          <h2 id="todos-los-problemas" className="sr-only">
            {arreglos.length > 0 ? "Todos los problemas" : "Lo que no se pudo mirar"}
          </h2>
          <Hilera
            clavos={asuntos.map(({ id, titulo: nombre, arreglo }) => ({
              id,
              titulo: nombre,
              gravedad: arreglo ? GRAVEDAD[arreglo.severity] : null,
              color: arreglo ? COLOR_PROBLEMA[arreglo.severity] : "var(--text-muted)",
              puntos: arreglo && puntos ? (puntos.get(arreglo.id) ?? 0) : null,
              hecho: resueltos.has(id),
            }))}
            elegido={asunto?.id ?? null}
            onElegir={abrir}
          />
          {puntos && arreglos.length > 0 && (
            <p className="mt-8 max-w-[75ch] text-[14.5px] leading-[1.55] text-muted">
              Cuanto más alto el pin, más sube la nota al quitarlo ahora. Es una simulación: tu proyecto no cambia.{" "}
              {tope(pendientes)}
            </p>
          )}
        </section>
      )}

      {analysis.combined?.correspondence?.warning && (
        <div className={`${ANCHO} pb-14`}>
          <AvisoDeCorrespondencia combined={analysis.combined} />
        </div>
      )}

      <section aria-label="Qué se ha mirado" className="flex-1 border-t border-border bg-[oklch(0.115_0.006_260)]">
        <div className={`${ANCHO} pb-20 pt-[60px] min-[900px]:pt-[92px]`}>
          {deEsteLado.some((d) => medida(d.name)) && (
            <Terreno
              key={lado}
              caracteristicas={deEsteLado.filter((d) => medida(d.name))}
              sinMirar={analysis.unchecked ?? []}
              arreglos={ladoDelCodigo ? arreglos : []}
              delCodigo={ladoDelCodigo}
              donde={combinado ? (lado === "codigo" ? "en el código" : "en producción") : undefined}
              selector={selectorDeLado("en los aspectos")}
            />
          )}

          {analysis.combined && (
            <section aria-labelledby="codigo-y-produccion" className="mt-14 flex flex-col gap-4">
              <h2 id="codigo-y-produccion" className="text-[24px] font-semibold tracking-[-0.02em]">
                Código frente a producción
              </h2>
              <CombinedPanel combined={analysis.combined} />
            </section>
          )}
          {analysis.browser && (
            <div className="mt-14">
              <MedicionNavegador analysis={analysis} onAnalysisChange={onAnalysisChange} />
            </div>
          )}

          {hayMas && (
            <details className="group mt-14 border-t border-border">
              <summary
                className={`flex min-h-[64px] cursor-pointer list-none items-center justify-between gap-3 text-[16px] font-semibold [&::-webkit-details-marker]:hidden ${FOCO}`}
              >
                Más sobre este análisis
                <Flecha className="group-open:rotate-180" />
              </summary>
              <div className="flex max-w-[75ch] flex-col gap-7 pb-9 pt-2 text-[15.5px] leading-[1.6] text-text/85">
                {analysis.verdict && analysis.verdict.motivos.length > 0 && (
                  <div>
                    <h3 className="font-semibold text-text">Por qué «{analysis.verdict.etiqueta.toLowerCase()}»</h3>
                    <ul className="mt-1 list-disc space-y-1 pl-5">
                      {analysis.verdict.motivos.map((m) => (
                        <li key={m}>{m}</li>
                      ))}
                    </ul>
                  </div>
                )}
                {analysis.summary_text && (
                  <div>
                    <h3 className="font-semibold text-text">
                      Resumen{" "}
                      <span className="text-[14px] font-normal text-muted">
                        {analysis.summary_source === "modelo" ? "generado con IA" : "generado automáticamente"}
                      </span>
                    </h3>
                    <p className="mt-1 whitespace-pre-line">{analysis.summary_text}</p>
                  </div>
                )}
                {analysis.commit_message && (
                  <p>
                    Último cambio analizado:{" "}
                    <span className="[overflow-wrap:anywhere]">
                      «{recortar(analysis.commit_message.split("\n")[0])}»
                    </span>
                  </p>
                )}
                <IndicadorDeSalud dimensions={analysis.dimensions} />
              </div>
            </details>
          )}

          <div
            className={`flex flex-wrap items-center justify-between gap-x-12 gap-y-5 border-t border-border pt-[26px] text-[15px] leading-[1.55] text-muted ${hayMas ? "" : "mt-14"}`}
          >
            <p className="max-w-[74ch]">
              {cobertura(analysis)}
              {!sinNota &&
                analysis.confidence_level !== null &&
                ` La confianza de la medición es del ${analysis.confidence_level.toFixed(0)} %.`}{" "}
              {sinNota ? "La evaluación" : "La nota"} se basa en ISO/IEC 25010:2023, pero no es una certificación
              oficial.
            </p>
            {onRepetir && <VolverAAnalizar onRepetir={onRepetir} />}
          </div>
        </div>
      </section>
    </div>
  );
}
