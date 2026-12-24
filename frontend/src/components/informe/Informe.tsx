"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef, useState } from "react";
import { AvisoDeCorrespondencia, CombinedPanel } from "@/components/CombinedPanel";
import { Caracteristica, IndicadorDeSalud } from "@/components/DimensionesDetalle";
import { Flecha } from "@/components/Flecha";
import { MedicionNavegador } from "@/components/MedicionNavegador";
import { ListaDeArreglos, SinMirar } from "@/components/informe/Arreglos";
import { Nucleo } from "@/components/informe/Nucleo";
import estilos from "@/components/informe/informe.module.css";
import { ApiError, downloadAnalysisReport, shareAnalysis, type Analysis, type AnalysisDimension } from "@/lib/api";
import { COLOR_PROBLEMA } from "@/lib/calificacion";
import { dimensionLabel, esIndicadorDeSalud, nombreCorto, splitDimensionName } from "@/lib/dimensiones";
import { esGrave, faltaEsencial, idsGraves, notasCon, puntosDe, simular } from "@/lib/simulacion";

const TIPO: Record<string, string> = {
  repository: "Repositorio",
  url: "Aplicación web",
  combined: "Código y producción",
};

const FOCO =
  "focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";
const BOTON_SECUNDARIO = `min-h-[46px] cursor-pointer rounded-[9px] border border-border px-5 text-[15px] font-semibold hover:border-muted disabled:cursor-default disabled:opacity-60 ${FOCO}`;
const BOTON_DISCRETO = `min-h-11 cursor-pointer rounded-[4px] text-[14.5px] text-muted underline decoration-border underline-offset-4 hover:text-text disabled:cursor-default disabled:opacity-60 ${FOCO}`;
const ANCHO = "mx-auto w-full max-w-[1200px] px-[18px] sm:px-7";

// De arriba abajo en el dibujo. Las que no estén aquí van después.
const ORDEN = ["security", "reliability", "maintainability", "functional_suitability", "portability"];

function orden(d: AnalysisDimension): number {
  const i = ORDEN.indexOf(splitDimensionName(d.name).base);
  return i === -1 ? ORDEN.length : i;
}

// Lo que se puede decir de un repositorio cuando esa parte tiene todos los puntos.
const LOGRO: Record<string, string> = {
  Modularidad: "Los módulos están bien repartidos",
  Analizabilidad: "El código se lee con facilidad",
  Modificabilidad: "El código es fácil de cambiar",
  "Capacidad de prueba": "El código se puede probar con facilidad",
  "Pertinencia funcional": "La documentación explica qué hace y cómo se usa",
  "Completitud funcional": "No hay partes a medio terminar",
  "Gobernanza del proyecto": "Tiene licencia, guía para colaborar y documentación técnica",
  "Ausencia de fallos": "Tiene pruebas automáticas",
  "Tolerancia a fallos": "Está preparado para los errores",
  Recuperabilidad: "Deja registro de lo que pasa",
  Confidencialidad: "No hay contraseñas ni claves a la vista",
  Integridad: "No vimos fallos conocidos en el código ni en las dependencias",
  Instalabilidad: "Es fácil ponerlo en marcha",
  Adaptabilidad: "Se adapta a otros entornos sin tocar el código",
  "Automatización (CI/CD)": "Los cambios se comprueban solos",
};

function logros(dimensiones: AnalysisDimension[]): string[] {
  return dimensiones
    .flatMap((d) => (d.subcharacteristics ?? []).map((s) => ({ s, origen: splitDimensionName(d.name).origin })))
    .filter(({ s }) => s.measured && !!s.max && (s.earned ?? 0) >= s.max)
    .map(({ s, origen }) => (origen === "produccion" ? undefined : LOGRO[s.name]) ?? `${s.name}: todos los puntos`);
}

function fecha(iso: string): string {
  return new Date(iso).toLocaleDateString("es", { day: "numeric", month: "long", year: "numeric" });
}

/** "https://example.com/" se lee mejor como "example.com". */
function direccionLegible(url: string): string {
  return url.replace(/^https?:\/\//, "").replace(/\/$/, "");
}

function recortar(texto: string): string {
  return texto.length > 120 ? `${texto.slice(0, 119).trimEnd()}…` : texto;
}

export function tituloDelInforme(analysis: Analysis): string {
  if (analysis.repository_full_name) return analysis.repository_full_name;
  return analysis.target_url ? direccionLegible(analysis.target_url) : "Informe de calidad";
}

/** Qué hay detrás de la nota, en una frase. */
function Frase({ analysis, resueltos }: { analysis: Analysis; resueltos: ReadonlySet<string> }) {
  const arreglos = analysis.fixes ?? [];
  const graves = arreglos.filter((a) => esGrave(a) && !resueltos.has(a.id)).length;
  const fuerte = "font-semibold text-text";

  if (resueltos.size > 0 && analysis.overall_score !== null) {
    return (
      <>
        Antes tenías un {Math.round(analysis.overall_score)}.{" "}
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
    resto = graves === 1 ? "Un problema grave frena el proyecto." : `${graves} problemas graves frenan el proyecto.`;
    const { nota } = simular(analysis, new Set(idsGraves(arreglos)));
    if (analysis.simulable && nota !== null && Math.round(nota) > Math.round(analysis.overall_score)) {
      resto += ` Si ${graves === 1 ? "lo" : "los"} resuelves, llegas a ${Math.round(nota)}.`;
    }
  }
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

function Acciones({ analysis, onRepetir }: { analysis: Analysis; onRepetir?: () => Promise<void> }) {
  const [ocupado, setOcupado] = useState<"compartir" | "pdf" | "repetir" | null>(null);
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
        {onRepetir && (
          <button
            type="button"
            disabled={ocupado !== null}
            onClick={() => hacer("repetir", onRepetir, "No se pudo iniciar el análisis.")}
            className={BOTON_DISCRETO}
          >
            {ocupado === "repetir" ? "Iniciando…" : "Volver a analizar"}
          </button>
        )}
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
  if (subs.length === 0) return `Se midió ${como}.`;
  return `Medimos ${subs.filter((s) => s.measured).length} de las ${subs.length} subcaracterísticas, ${como}.`;
}

/**
 * El informe de un análisis terminado. Arriba, la nota y el hexágono de la
 * portada en volumen, que filtra; debajo, qué arreglar, con un interruptor
 * para ver cuánto subiría la nota. Lo comparten la página propia y el enlace
 * público, que va sin acciones (`compartido`).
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
  const combinado = analysis.analysis_type === "combined";
  const [resueltos, setResueltos] = useState<ReadonlySet<string>>(new Set());
  const [filtro, setFiltro] = useState<string | null>(null);
  const [abierto, setAbierto] = useState<string | null>(null);
  // El combinado trae dos juegos de características: se enseña uno cada vez.
  const [lado, setLado] = useState<"codigo" | "produccion">("codigo");

  const sinNota = analysis.overall_score === null;
  // Sin nota no hay puntos que prometer.
  const puntos = useMemo(
    () =>
      analysis.simulable && analysis.overall_score !== null
        ? new Map(arreglos.map((a) => [a.id, puntosDe(analysis, a)]))
        : null,
    [analysis, arreglos],
  );
  const simulacion = useMemo(() => simular(analysis, resueltos), [analysis, resueltos]);
  const notas = useMemo(() => notasCon(analysis, resueltos), [analysis, resueltos]);
  const nota = Math.round(simulacion.nota ?? 0);
  const contador = useContador(nota);

  const caracteristicas = analysis.dimensions
    .filter((d) => !esIndicadorDeSalud(d.name))
    .sort((a, b) => orden(a) - orden(b));
  // Un arreglo puede subir varias características: sale en todas ellas.
  const deLaCaracteristica = (nombre: string) =>
    arreglos.filter((a) => a.dimension === nombre || (a.gains[nombre] ?? 0) > 0);
  const visibles = filtro ? deLaCaracteristica(filtro) : arreglos;
  const caracteristica = caracteristicas.find((d) => d.name === filtro);
  // Sin código no se midió nada, aunque llegue un 0; en el combinado, la web sí.
  const medida = (nombre: string) => !sinNota || splitDimensionName(nombre).origin === "produccion";

  const placas = caracteristicas
    .filter((d) => !combinado || splitDimensionName(d.name).origin === lado)
    .map((d) => ({
      id: d.name,
      nombre: nombreCorto(d.name),
      nota: medida(d.name) ? (notas.get(d.name) ?? d.score) : null,
      pines: deLaCaracteristica(d.name)
        .filter((a) => !resueltos.has(a.id))
        .map((a) => ({
          id: a.id,
          titulo: a.title,
          color: COLOR_PROBLEMA[a.severity],
          puntos: puntos ? (puntos.get(a.id) ?? 0) : null,
        })),
    }));

  // Lo que faltó por mirar se ve entero, salvo al filtrar por otra característica.
  const sinMirar = filtro ? [] : (analysis.unchecked ?? []);
  const bien = logros(caracteristicas);
  const detalles = [
    TIPO[analysis.analysis_type] ?? "Informe",
    analysis.created_at ? fecha(analysis.created_at) : null,
    combinado && analysis.target_url ? `desplegado en ${direccionLegible(analysis.target_url)}` : null,
  ].filter(Boolean);

  function filtrar(nombre: string) {
    setFiltro(filtro === nombre ? null : nombre);
    setAbierto(null);
  }

  function resolver(id: string) {
    const nuevos = new Set(resueltos);
    if (!nuevos.delete(id)) nuevos.add(id);
    setResueltos(nuevos);
  }

  return (
    <div className="flex flex-1 flex-col bg-panel">
      <section aria-label="Resultado" className={`border-b border-border ${estilos.hero}`}>
        <div
          className={`${ANCHO} grid items-center gap-x-[10px] gap-y-11 py-9 min-[900px]:min-h-[760px] min-[900px]:grid-cols-[minmax(0,400px)_minmax(0,1fr)]`}
        >
          <div className="flex flex-col items-start gap-6 min-[900px]:gap-[30px]">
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
            </div>

            <p className={estilos.nota}>
              <span aria-hidden="true">{sinNota ? "—" : contador}</span>
              <span className="sr-only">{sinNota ? "Sin nota" : `Nota: ${nota} de 100`}</span>
            </p>

            <p className="max-w-[33ch] text-[19px] leading-[1.5] text-text/85 [text-wrap:pretty]">
              <Frase analysis={analysis} resueltos={resueltos} />
            </p>

            <div className="flex flex-wrap gap-3">
              {arreglos.length > 0 && (
                <a
                  href="#que-arreglar"
                  className={`inline-flex min-h-[46px] items-center rounded-[9px] bg-accent px-5 text-[15px] font-semibold text-onAccent hover:brightness-110 ${FOCO}`}
                >
                  Ver qué arreglar
                </a>
              )}
              {resueltos.size > 0 && (
                <button type="button" onClick={() => setResueltos(new Set())} className={BOTON_SECUNDARIO}>
                  Quitar simulación
                </button>
              )}
            </div>

            {!compartido && (
              <div className="-mt-3 flex w-full flex-col gap-3">
                <Acciones analysis={analysis} onRepetir={onRepetir} />
              </div>
            )}
          </div>

          <div>
            {combinado && (
              <div role="group" aria-label="Qué lado se enseña" className="mb-4 flex justify-center gap-2">
                {(["codigo", "produccion"] as const).map((l) => (
                  <button
                    key={l}
                    type="button"
                    aria-pressed={lado === l}
                    onClick={() => {
                      setLado(l);
                      setFiltro(null);
                    }}
                    className={`min-h-11 cursor-pointer rounded-[9px] border px-4 text-[14.5px] font-semibold ${FOCO} ${
                      lado === l ? "border-accent text-text" : "border-border text-muted hover:text-text"
                    }`}
                  >
                    {l === "codigo" ? "En el código" : "En producción"}
                  </button>
                ))}
              </div>
            )}
            {placas.length > 0 && <Nucleo key={lado} placas={placas} elegida={filtro} onElegir={filtrar} />}
          </div>
        </div>
      </section>

      {analysis.combined?.correspondence?.warning && (
        <div className={`${ANCHO} pt-10`}>
          <AvisoDeCorrespondencia combined={analysis.combined} />
        </div>
      )}

      <section
        aria-labelledby="que-arreglar"
        className={`${ANCHO} grid items-start gap-x-16 gap-y-[30px] pb-10 pt-[52px] min-[900px]:grid-cols-[300px_minmax(0,1fr)] min-[900px]:pt-[76px]`}
      >
        <div className="contents min-[900px]:sticky min-[900px]:top-7 min-[900px]:grid min-[900px]:gap-[18px]">
          <h2
            id="que-arreglar"
            className="scroll-mt-10 text-[28px] font-semibold leading-[1.15] tracking-[-0.025em] min-[900px]:text-[34px]"
          >
            {filtro ? dimensionLabel(filtro) : "Qué arreglar"}
          </h2>
          {!sinNota && (
            // En el móvil se queda arriba: al simular, la nota del principio no se ve.
            <p
              aria-hidden="true"
              className="sticky top-0 z-[3] -mb-5 -mt-[14px] flex items-baseline gap-[10px] border-b border-border bg-panel py-[10px] text-muted min-[900px]:static min-[900px]:m-0 min-[900px]:border-0 min-[900px]:p-0"
            >
              <span className="text-[36px] font-semibold leading-none tracking-[-0.05em] text-accent tabular-nums min-[900px]:text-[58px]">
                {contador}
              </span>
              <span>{resueltos.size > 0 ? `antes ${Math.round(analysis.overall_score ?? 0)}` : "de 100"}</span>
              {filtro && <span>en la nota global</span>}
            </p>
          )}
          {arreglos.length > 0 && (
            <p className="leading-[1.55] text-muted">
              {sinNota
                ? "Como no hay nota, no calculamos cuánto sumaría cada arreglo."
                : puntos
                  ? "Activa un arreglo y mira cuánto sube la nota. Es una simulación: tu proyecto no cambia."
                  : "No se puede calcular cuánto suma cada arreglo en este análisis. Si lo repites, quizá sí."}
            </p>
          )}
          {puntos && resueltos.size === 0 && arreglos.some(esGrave) && (
            <p className="text-[14.5px] leading-[1.55] text-muted">
              {arreglos.some((a) => a.severity === "critical")
                ? "Mientras quede un problema crítico, la nota no pasa de 40."
                : "Mientras quede un problema grave, la nota no pasa de 70."}
            </p>
          )}
          {filtro && (
            <div>
              <button
                type="button"
                onClick={() => filtrar(filtro)}
                className={`min-h-11 cursor-pointer rounded-[9px] border border-border px-4 text-[14px] font-semibold hover:border-muted ${FOCO}`}
              >
                Ver todo
              </button>
            </div>
          )}
          <p role="status" className="sr-only">
            {resueltos.size > 0 && `Nota simulada: ${nota} de 100. ${simulacion.etiqueta}.`}
          </p>
        </div>

        <div className="min-w-0">
          <ul className="border-t border-border">
            <ListaDeArreglos
              arreglos={visibles}
              puntos={puntos}
              resueltos={resueltos}
              abierto={abierto}
              onAbrir={(id) => setAbierto(abierto === id ? null : id)}
              onResolver={resolver}
            />
            {visibles.length === 0 && (
              <li className="border-b border-border py-6 text-[16px] leading-[1.55]">
                {faltaEsencial(analysis)
                  ? "No vimos problemas en lo que medimos, pero faltan comprobaciones importantes: no significa que esté todo bien."
                  : sinNota
                    ? "No hay arreglos que proponer, pero tampoco pudimos puntuar el proyecto."
                    : "No encontramos ningún problema en lo que medimos."}
              </li>
            )}
            {sinMirar.map((c) => (
              <SinMirar key={c.id} titulo={`Sin comprobar: ${c.label.toLowerCase()}`} texto={c.detail} />
            ))}
            {!filtro && analysis.coverage_notice && (
              <SinMirar titulo="Solo miramos una parte del código" texto={analysis.coverage_notice} />
            )}
          </ul>
          {caracteristica && medida(caracteristica.name) && (
            <div className="mt-9">
              <Caracteristica dimension={caracteristica} />
            </div>
          )}
        </div>
      </section>

      {bien.length > 0 && (
        <section aria-labelledby="ya-esta-bien" className="border-t border-border">
          <div className={`${ANCHO} grid gap-x-16 gap-y-7 py-[52px] min-[900px]:grid-cols-[300px_minmax(0,1fr)]`}>
            <h2 id="ya-esta-bien" className="text-[26px] font-semibold leading-[1.2] tracking-[-0.025em]">
              Lo que ya está bien
            </h2>
            <ul className="grid gap-x-10 gap-y-[18px] sm:grid-cols-2">
              {bien.map((texto) => (
                <li key={texto} className="flex gap-3 leading-[1.5]">
                  <svg
                    width="18"
                    height="18"
                    viewBox="0 0 18 18"
                    fill="none"
                    strokeWidth="2"
                    aria-hidden="true"
                    className="mt-[3px] shrink-0 stroke-good"
                  >
                    <path d="M3 9.5l4 4L15 5" />
                  </svg>
                  {texto}
                </li>
              ))}
            </ul>
          </div>
        </section>
      )}

      <section aria-labelledby="sobre-el-analisis" className="border-t border-border">
        <div className={`${ANCHO} grid gap-x-16 gap-y-7 pb-20 pt-[52px] min-[900px]:grid-cols-[300px_minmax(0,1fr)]`}>
          <h2 id="sobre-el-analisis" className="text-[26px] font-semibold leading-[1.2] tracking-[-0.025em]">
            Sobre este análisis
          </h2>
          <div className="flex min-w-0 flex-col gap-6 text-[15.5px] leading-[1.6] text-text/85">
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
            {analysis.previous && (
              <p>
                El análisis anterior, del {fecha(analysis.previous.created_at)},{" "}
                {analysis.previous.score === null
                  ? "no tiene nota."
                  : `sacó ${Math.round(analysis.previous.score)}${
                      analysis.previous.comparable === false
                        ? ", pero no se comprobó lo mismo: las notas no se pueden comparar."
                        : "."
                    }`}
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
            )}
            {analysis.summary_text && (
              <details className="group rounded-[10px] border border-border">
                <summary
                  className={`flex min-h-[54px] cursor-pointer list-none items-center justify-between gap-3 rounded-[10px] px-5 py-3 font-medium text-text [&::-webkit-details-marker]:hidden ${FOCO}`}
                >
                  <span>
                    Resumen ejecutivo{" "}
                    <span className="text-[14px] font-normal text-muted">
                      {analysis.summary_source === "modelo" ? "generado con IA" : "generado automáticamente"}
                    </span>
                  </span>
                  <Flecha className="group-open:rotate-180" />
                </summary>
                <p className="max-w-[75ch] whitespace-pre-line px-5 pb-5">{analysis.summary_text}</p>
              </details>
            )}
            {analysis.combined && (
              <section aria-labelledby="codigo-y-produccion" className="flex flex-col gap-4">
                <h3 id="codigo-y-produccion" className="text-[18px] font-semibold text-text">
                  Código frente a producción
                </h3>
                <CombinedPanel combined={analysis.combined} />
              </section>
            )}
            <MedicionNavegador analysis={analysis} onAnalysisChange={onAnalysisChange} />
            <IndicadorDeSalud dimensions={analysis.dimensions} />
            <p className="text-[14px] text-muted">
              {cobertura(analysis)}
              {!sinNota &&
                analysis.confidence_level !== null &&
                ` La confianza de la medición es del ${analysis.confidence_level.toFixed(0)} %.`}{" "}
              {sinNota ? "La evaluación" : "La nota"} se basa en ISO/IEC 25010:2023, pero no es una certificación
              oficial.
              {analysis.commit_message && (
                <>
                  {" "}
                  Último cambio analizado:{" "}
                  <span className="[overflow-wrap:anywhere]">«{recortar(analysis.commit_message.split("\n")[0])}»</span>.
                </>
              )}
            </p>
          </div>
        </div>
      </section>
    </div>
  );
}
