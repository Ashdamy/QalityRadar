"use client";

import Link from "next/link";
import { useMemo, useRef, useState, useSyncExternalStore } from "react";
import { AvisoDeCobertura, AvisoSinComprobar } from "@/components/AvisoDeCobertura";
import { AvisoDeCorrespondencia, CombinedPanel } from "@/components/CombinedPanel";
import { Caracteristica, IndicadorDeSalud } from "@/components/DimensionesDetalle";
import { Flecha } from "@/components/Flecha";
import { MedicionNavegador } from "@/components/MedicionNavegador";
import { DetalleDeArreglo, ListaDeArreglos } from "@/components/informe/Arreglos";
import { ApiError, downloadAnalysisReport, shareAnalysis, type Analysis, type Arreglo } from "@/lib/api";
import { COLOR_VEREDICTO, colorDeNota } from "@/lib/calificacion";
import { dimensionLabel, esIndicadorDeSalud, splitDimensionName } from "@/lib/dimensiones";
import {
  esGrave,
  faltaEsencial,
  idsGraves,
  puntosDe,
  simular,
  type Simulacion,
} from "@/lib/simulacion";

const TIPO: Record<string, string> = {
  repository: "Repositorio",
  url: "Aplicación web",
  combined: "Código y producción",
};

const BOTON_SECUNDARIO =
  "min-h-11 cursor-pointer rounded-[8px] border border-border px-4 text-[14.5px] font-medium hover:bg-surface2 disabled:cursor-default disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

function fecha(iso: string): string {
  return new Date(iso).toLocaleDateString("es", { day: "numeric", month: "long", year: "numeric" });
}

/** "https://example.com/" se lee mejor como "example.com". */
function direccionLegible(url: string): string {
  return url.replace(/^https?:\/\//, "").replace(/\/$/, "");
}

export function tituloDelInforme(analysis: Analysis): string {
  if (analysis.repository_full_name) return analysis.repository_full_name;
  return analysis.target_url ? direccionLegible(analysis.target_url) : "Informe de calidad";
}

/** Qué hay detrás de la nota, en una frase. */
function frase(analysis: Analysis, sinGraves: Simulacion): string {
  const arreglos = analysis.fixes ?? [];
  const graves = arreglos.filter(esGrave).length;
  const tiene = graves === 1 ? "Tiene un problema grave." : `Tiene ${graves} problemas graves.`;
  if (analysis.overall_score === null) {
    const motivo =
      analysis.analysis_type === "url"
        ? "No pudimos medir lo suficiente, así que no ponemos nota."
        : "No hay código que podamos leer, así que no ponemos nota.";
    return arreglos.some((a) => a.severity === "critical") ? `Tiene un problema crítico. ${motivo}` : motivo;
  }
  if (graves === 0) {
    if (faltaEsencial(analysis)) {
      return "No vimos problemas graves, pero quedan comprobaciones importantes sin hacer.";
    }
    return arreglos.length === 0
      ? "No encontramos ningún problema en lo que medimos."
      : "No tiene problemas graves.";
  }
  const ahora = Math.round(analysis.overall_score);
  const despues = sinGraves.nota === null ? ahora : Math.round(sinGraves.nota);
  if (!analysis.simulable || despues <= ahora) return tiene;
  const cambia = sinGraves.nivel !== analysis.verdict?.nivel;
  return `Sin ${graves === 1 ? "el problema grave" : `los ${graves} problemas graves`} serían ${despues} puntos${
    cambia ? ` y «${sinGraves.etiqueta}»` : ""
  }.`;
}

/** Los puntos de lo leve no se notan mientras quede algo grave: se avisa. */
function avisoDeTope(arreglos: Arreglo[]): string {
  if (arreglos.some((a) => a.severity === "critical"))
    return " Mientras quede un problema crítico, la nota no pasa de 40.";
  if (arreglos.some((a) => a.severity === "high"))
    return " Mientras quede un problema alto, la nota no pasa de 70.";
  return "";
}

// A partir de aquí cabe el panel de detalle junto a la lista; por debajo, cada
// arreglo se despliega bajo su fila. El ancho se repite en la rejilla de abajo,
// en rem como los de Tailwind: mezclar unidades desordena sus reglas.
const CON_PANEL = "(min-width: 72.5rem)";

function vigilarPanel(avisar: () => void) {
  const consulta = window.matchMedia(CON_PANEL);
  consulta.addEventListener("change", avisar);
  return () => consulta.removeEventListener("change", avisar);
}

function useHayPanel(): boolean {
  return useSyncExternalStore(
    vigilarPanel,
    () => window.matchMedia(CON_PANEL).matches,
    () => true,
  );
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
      <div className="flex flex-wrap gap-[10px]">
        <button
          type="button"
          disabled={ocupado !== null}
          onClick={() => hacer("compartir", compartir, "No se pudo crear el enlace.")}
          className={BOTON_SECUNDARIO}
        >
          {ocupado === "compartir" ? "Creando…" : "Compartir"}
        </button>
        <button
          type="button"
          disabled={ocupado !== null}
          onClick={() => hacer("pdf", () => downloadAnalysisReport(analysis.id), "No se pudo generar el PDF.")}
          className={BOTON_SECUNDARIO}
        >
          {ocupado === "pdf" ? "Generando…" : "Descargar PDF"}
        </button>
        {onRepetir && (
          <button
            type="button"
            disabled={ocupado !== null}
            onClick={() => hacer("repetir", onRepetir, "No se pudo iniciar el análisis.")}
            className="min-h-11 cursor-pointer rounded-[8px] bg-accent px-[18px] text-[14.5px] font-semibold text-onAccent hover:brightness-110 disabled:cursor-default disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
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

/** Una fila del menú: todo el informe o una característica con su nota. */
function Filtro({
  nombre,
  problemas,
  nota,
  incompleto = false,
  activo,
  onElegir,
}: {
  nombre: string;
  problemas: number;
  nota?: number;
  // Faltan comprobaciones: "Sin problemas" a secas diría más de lo que se sabe.
  incompleto?: boolean;
  activo: boolean;
  onElegir: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={activo}
      onClick={onElegir}
      className={`flex min-h-[50px] w-full cursor-pointer items-center gap-3 rounded-[10px] px-3 py-2 text-left leading-[1.35] focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-accent ${
        activo ? "bg-surface2" : "hover:bg-surface"
      }`}
    >
      <span className="min-w-0 flex-1">
        <span className="block text-[15px] font-medium">{nombre}</span>
        <span className="block text-[13px] text-text/70">
          {problemas === 0
            ? incompleto
              ? "Sin problemas a la vista"
              : "Sin problemas"
            : problemas === 1
              ? "1 problema"
              : `${problemas} problemas`}
        </span>
      </span>
      {nota !== undefined && (
        <span className="text-[20px] font-semibold tabular-nums" style={{ color: colorDeNota(nota) }}>
          {Math.round(nota)}
        </span>
      )}
    </button>
  );
}

/**
 * El informe de un análisis terminado, como una mesa de trabajo: a la
 * izquierda la nota y las características, que filtran; en el centro qué
 * arreglar, y a la derecha cómo. Lo comparten la página propia y el enlace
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
  const hayPanel = useHayPanel();
  const arreglos = useMemo(() => analysis.fixes ?? [], [analysis.fixes]);
  const [filtro, setFiltro] = useState<string | null>(null);
  const [elegido, setElegido] = useState<string | null>(arreglos[0]?.id ?? null);
  const lista = useRef<HTMLElement>(null);

  const sinGraves = useMemo(() => simular(analysis, new Set(idsGraves(arreglos))), [analysis, arreglos]);
  const sinNota = analysis.overall_score === null;
  const incompleto = faltaEsencial(analysis);
  // Sin nota no hay puntos que prometer.
  const puntos = useMemo(
    () =>
      analysis.simulable && analysis.overall_score !== null
        ? new Map(arreglos.map((a) => [a.id, puntosDe(analysis, a)]))
        : null,
    [analysis, arreglos],
  );

  // Un arreglo puede subir varias características: sale en todas ellas.
  const deLaCaracteristica = (nombre: string) =>
    arreglos.filter((a) => a.dimension === nombre || (a.gains[nombre] ?? 0) > 0);
  const visibles = filtro ? deLaCaracteristica(filtro) : arreglos;
  // Con panel siempre hay uno a la vista; sin él, se pueden cerrar todos.
  const actual = visibles.find((a) => a.id === elegido) ?? (hayPanel ? visibles[0] : undefined);
  const posicion = actual ? visibles.indexOf(actual) : -1;

  const caracteristicas = analysis.dimensions
    .filter((d) => !esIndicadorDeSalud(d.name))
    .sort((a, b) => a.score - b.score);
  const caracteristica = caracteristicas.find((d) => d.name === (filtro ?? actual?.dimension));

  function filtrar(nombre: string | null) {
    setFiltro(nombre);
    setElegido((nombre ? deLaCaracteristica(nombre) : arreglos)[0]?.id ?? null);
    // En una sola columna, la lista queda muy por debajo del menú.
    if (window.matchMedia("(width < 64rem)").matches) lista.current?.scrollIntoView();
  }

  function mover(pasos: number) {
    const siguiente = visibles[(posicion + pasos + visibles.length) % visibles.length];
    setElegido(siguiente.id);
    document.getElementById(`arreglo-${siguiente.id}`)?.scrollIntoView({ block: "nearest" });
  }

  const veredicto = analysis.verdict;
  const detalles = [
    TIPO[analysis.analysis_type] ?? "Informe",
    analysis.created_at ? `analizado el ${fecha(analysis.created_at)}` : null,
    analysis.analysis_type === "combined" && analysis.target_url
      ? `desplegado en ${direccionLegible(analysis.target_url)}`
      : null,
  ].filter(Boolean);

  // El combinado trae dos juegos de características: uno por lado.
  const grupos =
    analysis.analysis_type === "combined"
      ? [
          { titulo: "En el código", origen: "codigo" },
          { titulo: "En producción", origen: "produccion" },
        ]
      : [{ titulo: null, origen: null }];

  const detalle = actual && (
    <DetalleDeArreglo
      arreglo={actual}
      puntos={puntos ? (puntos.get(actual.id) ?? 0) : null}
      conTitulo={hayPanel}
    />
  );
  // Sin código no se midió: un "0 de 100" contradiría al "No evaluable".
  const medida = !sinNota || splitDimensionName(caracteristica?.name ?? "").origin === "produccion";
  const desglose = caracteristica && medida && <Caracteristica dimension={caracteristica} />;

  return (
    <div className="flex flex-1 flex-col lg:grid lg:grid-cols-[290px_minmax(0,1fr)] min-[72.5rem]:grid-cols-[290px_minmax(0,1fr)_400px] min-[100rem]:grid-cols-[320px_minmax(0,1fr)_500px]">
      <div className="bg-panel">
        <section
          aria-label="Resultado"
          className="flex flex-col gap-6 px-5 py-[26px] sm:px-6"
        >
          <div>
            <h1 className="text-[20px] font-semibold leading-[1.3] [overflow-wrap:anywhere]">
              {tituloDelInforme(analysis)}
            </h1>
            <p className="mt-[2px] text-[13.5px] leading-[1.5] text-text/70 [overflow-wrap:anywhere]">
              {detalles.join(", ")}
            </p>
            {analysis.commit_hash && (
              <p className="mt-1 text-[13px] leading-[1.45] text-text/70 [overflow-wrap:anywhere]">
                <span className="font-mono">{analysis.commit_hash.slice(0, 8)}</span>
                {analysis.commit_message && ` ${analysis.commit_message.split("\n")[0]}`}
              </p>
            )}
          </div>

          <div>
            <div
              className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-[14px] px-5 py-[18px] text-[#17160f]"
              style={{ background: veredicto ? COLOR_VEREDICTO[veredicto.nivel] : colorDeNota(analysis.overall_score) }}
            >
              <p className="flex items-baseline gap-2">
                <span className="text-[68px] font-bold leading-none tracking-[-0.04em] tabular-nums">
                  {analysis.overall_score === null ? (
                    <>
                      <span aria-hidden="true">—</span>
                      <span className="sr-only">Sin nota</span>
                    </>
                  ) : (
                    Math.round(analysis.overall_score)
                  )}
                </span>
                {!sinNota && <span className="text-[15px] font-medium">de 100</span>}
              </p>
              {veredicto && (
                <h2 className="text-[19px] font-bold leading-[1.25]">
                  {veredicto.etiqueta}
                  {veredicto.provisional && <span className="text-[14px] font-medium"> (provisional)</span>}
                </h2>
              )}
              <p className="basis-full pt-1 text-[14.5px] leading-[1.45]">{frase(analysis, sinGraves)}</p>
            </div>

            {veredicto && veredicto.motivos.length > 0 && (
              <details className="group mt-2">
                <summary className="flex min-h-9 cursor-pointer list-none items-center gap-2 rounded-[4px] text-[14px] text-text/80 hover:text-text focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent [&::-webkit-details-marker]:hidden">
                  Por qué este veredicto
                  <Flecha className="group-open:rotate-180" />
                </summary>
                <ul className="mt-1 list-disc space-y-1 pl-5 text-[14px] leading-[1.5] text-text/80">
                  {veredicto.motivos.map((m) => (
                    <li key={m}>{m}</li>
                  ))}
                </ul>
              </details>
            )}
            {analysis.previous && (
              <p className="mt-1 text-[14px] leading-[1.5] text-text/80">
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
                      className="text-accent underline underline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent"
                    >
                      Ver el histórico
                    </Link>
                  </>
                )}
              </p>
            )}
          </div>

          <div role="group" aria-label="Filtrar por característica" className="flex flex-col gap-[2px]">
            <Filtro
              nombre="Todo el informe"
              problemas={arreglos.length}
              incompleto={incompleto}
              activo={filtro === null}
              onElegir={() => filtrar(null)}
            />
            {grupos.map(({ titulo, origen }) => (
              <div key={origen ?? "unico"} className="flex flex-col gap-[2px]">
                {titulo && <h2 className="px-3 pb-1 pt-4 text-[14px] font-semibold text-text/80">{titulo}</h2>}
                {caracteristicas
                  .filter((d) => splitDimensionName(d.name).origin === origen)
                  .map((d) => (
                    <Filtro
                      key={d.name}
                      // Sin el origen: en el combinado ya lo dice el título.
                      nombre={dimensionLabel(splitDimensionName(d.name).base)}
                      problemas={deLaCaracteristica(d.name).length}
                      // Sin código no se midió nada; en el combinado, la web sí.
                      nota={sinNota && origen !== "produccion" ? undefined : d.score}
                      incompleto={incompleto}
                      activo={filtro === d.name}
                      onElegir={() => filtrar(d.name)}
                    />
                  ))}
              </div>
            ))}
          </div>
        </section>
      </div>

      <section
        ref={lista}
        aria-labelledby="que-arreglar"
        className="flex min-w-0 flex-col gap-[22px] px-5 pb-12 pt-[26px] sm:px-6"
      >
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 id="que-arreglar" className="text-[22px] font-semibold">
            {filtro ? dimensionLabel(filtro) : "Qué arreglar"}
          </h2>
          {!compartido && <Acciones analysis={analysis} onRepetir={onRepetir} />}
        </div>

        {analysis.combined && <AvisoDeCorrespondencia combined={analysis.combined} />}
        <AvisoDeCobertura texto={analysis.coverage_notice} />
        <AvisoSinComprobar comprobaciones={analysis.unchecked} />

        {visibles.length > 0 ? (
          <>
            <p className="-mt-2 text-[14px] leading-[1.5] text-text/70">
              {sinNota
                ? "Como no hay nota, no calculamos cuánto sumaría cada arreglo."
                : puntos
                  ? `El número es lo que sube la nota con cada arreglo.${avisoDeTope(arreglos)}`
                  : "No se puede calcular cuánto suma cada arreglo en este análisis. Si lo repites, quizá sí."}
            </p>
            <ListaDeArreglos
              arreglos={visibles}
              puntos={puntos}
              elegido={actual?.id ?? null}
              onElegir={(id) => setElegido(!hayPanel && id === actual?.id ? null : id)}
              desplegable={!hayPanel}
              detalle={detalle}
            />
          </>
        ) : (
          <p className="rounded-[10px] bg-surface p-4 text-[15px] leading-[1.55]">
            {incompleto
              ? "No vimos problemas en lo que medimos, pero faltan comprobaciones importantes: no significa que esté todo bien."
              : sinNota
                ? "No hay arreglos que proponer, pero tampoco pudimos puntuar el proyecto."
                : "No encontramos ningún problema en lo que medimos."}
          </p>
        )}

        {!hayPanel && filtro && desglose && <div className="rounded-[14px] bg-surface p-5">{desglose}</div>}

        {filtro === null && (
          <div className="mt-4 flex flex-col gap-5 border-t border-border pt-7">
            {analysis.summary_text && (
              <details className="group rounded-[14px] bg-surface">
                <summary className="flex min-h-[54px] cursor-pointer list-none items-center justify-between gap-3 rounded-[14px] px-5 py-3 text-[15.5px] font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent [&::-webkit-details-marker]:hidden">
                  <span>
                    Resumen ejecutivo{" "}
                    <span className="text-[13.5px] font-normal text-text/70">
                      {analysis.summary_source === "modelo" ? "generado con IA" : "generado automáticamente"}
                    </span>
                  </span>
                  <Flecha className="group-open:rotate-180" />
                </summary>
                <p className="max-w-[75ch] whitespace-pre-line px-5 pb-5 text-[15px] leading-[1.65] text-text/85">
                  {analysis.summary_text}
                </p>
              </details>
            )}
            {analysis.combined && (
              <section aria-labelledby="codigo-y-produccion" className="flex flex-col gap-4">
                <h2 id="codigo-y-produccion" className="text-[20px] font-semibold">
                  Código frente a producción
                </h2>
                <CombinedPanel combined={analysis.combined} />
              </section>
            )}
            <MedicionNavegador analysis={analysis} onAnalysisChange={onAnalysisChange} />
            <IndicadorDeSalud dimensions={analysis.dimensions} />
            <p className="text-[13.5px] leading-[1.6] text-text/70">
              {cobertura(analysis)}
              {!sinNota &&
                analysis.confidence_level !== null &&
                ` La confianza de la medición es del ${analysis.confidence_level.toFixed(0)} %.`}{" "}
              {sinNota ? "La evaluación" : "La nota"} se basa en ISO/IEC 25010:2023, pero no es una
              certificación oficial.
            </p>
          </div>
        )}
      </section>

      {hayPanel && (
        <div className="bg-surface">
          <aside
            aria-label="Detalle"
            className="sticky top-0 flex max-h-screen flex-col gap-5 overflow-y-auto px-7 py-[26px]"
          >
            {actual && visibles.length > 1 && (
              <div className="flex items-center justify-between gap-3">
                <p aria-live="polite" className="text-[14px] text-text/70">
                  {posicion + 1} de {visibles.length}
                  <span className="sr-only">: {actual.title}</span>
                </p>
                <div className="flex gap-2">
                  <button type="button" onClick={() => mover(-1)} className={BOTON_SECUNDARIO}>
                    Anterior
                  </button>
                  <button type="button" onClick={() => mover(1)} className={BOTON_SECUNDARIO}>
                    Siguiente
                  </button>
                </div>
              </div>
            )}
            {detalle}
            {desglose && <div className={actual ? "border-t border-border pt-5" : ""}>{desglose}</div>}
          </aside>
        </div>
      )}
    </div>
  );
}
