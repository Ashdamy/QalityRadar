"use client";

import Link from "next/link";
import { useMemo, useState } from "react";
import { AvisoDeCobertura } from "@/components/AvisoDeCobertura";
import { CombinedPanel } from "@/components/CombinedPanel";
import { DimensionesDetalle, IndicadorDeSalud } from "@/components/DimensionesDetalle";
import { Flecha } from "@/components/Flecha";
import { MedicionNavegador } from "@/components/MedicionNavegador";
import { RadarChart } from "@/components/RadarChart";
import { SonarImport } from "@/components/SonarImport";
import { Arreglos } from "@/components/informe/Arreglos";
import { ApiError, downloadAnalysisReport, shareAnalysis, type Analysis } from "@/lib/api";
import { COLOR_VEREDICTO, NIVELES, nivelDe } from "@/lib/calificacion";
import { esIndicadorDeSalud, splitDimensionName } from "@/lib/dimensiones";
import { esGrave, idsGraves, simular, type Simulacion } from "@/lib/simulacion";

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

/** Qué problemas graves hay, y qué pasaría al resolverlos. */
function frase(analysis: Analysis, sinGraves: Simulacion): string {
  const arreglos = analysis.fixes ?? [];
  const graves = arreglos.filter(esGrave);
  if (graves.length === 0) {
    return arreglos.length === 0
      ? "No encontramos ningún problema en lo que medimos."
      : "No tiene problemas graves. Abajo está lo que puedes mejorar.";
  }
  const titulos = graves.slice(0, 2).map((a) => `«${a.title}»`);
  const inicio =
    graves.length === 1
      ? `Tiene un problema grave: ${titulos[0]}.`
      : graves.length === 2
        ? `Tiene dos problemas graves: ${titulos[0]} y ${titulos[1]}.`
        : `Tiene ${graves.length} problemas graves. Los primeros: ${titulos[0]} y ${titulos[1]}.`;

  const ahora = Math.round(analysis.overall_score ?? 0);
  const despues = Math.round(sinGraves.nota);
  if (!analysis.simulable || despues <= ahora) return inicio;
  const cambia = sinGraves.nivel !== analysis.verdict?.nivel;
  return `${inicio} Si ${graves.length === 1 ? "lo" : "los"} arreglas, sube a ${despues}${
    cambia ? ` y pasa a «${sinGraves.etiqueta}»` : ""
  }.`;
}

function Escala({ nota }: { nota: number }) {
  const actual = nivelDe(nota);
  return (
    <div>
      <div className="relative flex h-[10px] gap-[3px]" aria-hidden="true">
        {NIVELES.map((n) => (
          <span
            key={n.nombre}
            className="first:rounded-l-full"
            style={{
              width: `${n.hasta - n.desde}%`,
              background: n.color,
              borderRadius: n.hasta === 100 ? "0 99px 99px 0" : undefined,
            }}
          />
        ))}
        <span
          className="absolute -top-[6px] h-[22px] w-[10px] -translate-x-1/2 rounded-full border-2 border-surface bg-text"
          style={{ left: `${nota}%` }}
        />
      </div>
      <div className="mt-[10px] flex gap-[3px] text-[12.5px] text-muted">
        {NIVELES.map((n) => (
          <span
            key={n.nombre}
            className={n.nombre === actual.nombre ? "font-semibold" : ""}
            style={{
              width: `${n.hasta - n.desde}%`,
              color: n.nombre === actual.nombre ? n.color : undefined,
            }}
          >
            {n.nombre}
          </span>
        ))}
      </div>
    </div>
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

/**
 * El informe de un análisis terminado: la nota y qué significa, qué arreglar y
 * cuánto suma, y de dónde sale. Lo comparten la página propia y el enlace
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
  const sinGraves = useMemo(
    () => simular(analysis, new Set(idsGraves(analysis.fixes ?? []))),
    [analysis],
  );

  const nota = analysis.overall_score ?? 0;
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

  return (
    <div className="flex flex-col gap-14">
      <section aria-label="Resultado" className="flex flex-col gap-6">
        <div className="flex flex-wrap items-end justify-between gap-[18px]">
          <div className="min-w-0">
            <h1 className="text-[28px] font-semibold leading-[1.2] tracking-[-0.015em] [overflow-wrap:anywhere] sm:text-[34px]">
              {tituloDelInforme(analysis)}
            </h1>
            <p className="mt-1 text-[14px] text-muted [overflow-wrap:anywhere]">{detalles.join(" · ")}</p>
            {analysis.commit_hash && (
              <p className="mt-1 font-mono text-[12.5px] text-muted [overflow-wrap:anywhere]">
                {analysis.commit_hash.slice(0, 8)}
                {analysis.commit_message && ` · ${analysis.commit_message.split("\n")[0]}`}
              </p>
            )}
          </div>
          {!compartido && <Acciones analysis={analysis} onRepetir={onRepetir} />}
        </div>

        <div className="flex flex-wrap items-center gap-x-11 gap-y-7 rounded-[16px] border border-border bg-surface p-6 sm:p-8">
          <div className="flex items-baseline gap-2">
            <span className="text-[84px] font-semibold leading-[0.95] tracking-[-0.04em] tabular-nums sm:text-[104px]">
              {Math.round(nota)}
            </span>
            <span className="text-[18px] text-muted">de 100</span>
          </div>
          <div className="flex min-w-0 flex-[1_1_280px] flex-col gap-[22px]">
            <div>
              {veredicto && (
                <div className="flex flex-wrap items-center gap-3">
                  <h2 className="text-[22px] font-semibold" style={{ color: COLOR_VEREDICTO[veredicto.nivel] }}>
                    {veredicto.etiqueta}
                  </h2>
                  {veredicto.provisional && (
                    <span className="rounded-[4px] border border-border px-2 py-[1px] text-[13px] text-muted">
                      provisional
                    </span>
                  )}
                </div>
              )}
              <p className="mt-[6px] max-w-[600px] text-[16px] leading-[1.55] text-text/85">
                {frase(analysis, sinGraves)}
              </p>
              {veredicto && (
                <details className="group mt-2">
                  <summary className="inline-flex min-h-8 cursor-pointer list-none items-center gap-2 rounded-[4px] text-[14px] text-muted hover:text-text focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent [&::-webkit-details-marker]:hidden">
                    Por qué este veredicto
                    <Flecha className="group-open:rotate-180" />
                  </summary>
                  <ul className="mt-1 list-disc space-y-1 pl-5 text-[14px] leading-[1.55] text-muted">
                    {veredicto.motivos.map((m) => (
                      <li key={m}>{m}</li>
                    ))}
                  </ul>
                </details>
              )}
            </div>
            <Escala nota={nota} />
          </div>
        </div>

        {analysis.previous && (
          <p className="text-[14px] text-muted">
            El análisis anterior, del {fecha(analysis.previous.created_at)}, sacó{" "}
            {Math.round(analysis.previous.score)}.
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

        <AvisoDeCobertura texto={analysis.coverage_notice} />

        {analysis.summary_text && (
          <details className="group rounded-[14px] border border-border bg-surface">
            <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-[14px] px-5 py-3 text-[15px] font-medium focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent [&::-webkit-details-marker]:hidden">
              <span>
                Resumen ejecutivo{" "}
                <span className="text-[13px] font-normal text-muted">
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
      </section>

      {analysis.combined && (
        <section aria-labelledby="codigo-y-produccion" className="flex flex-col gap-5">
          <h2 id="codigo-y-produccion" className="text-[24px] font-semibold">
            Código frente a producción
          </h2>
          <CombinedPanel combined={analysis.combined} />
        </section>
      )}

      <Arreglos analysis={analysis} />

      <section aria-labelledby="de-donde-sale" className="flex flex-col gap-6">
        <h2 id="de-donde-sale" className="text-[24px] font-semibold">
          De dónde sale la nota
        </h2>
        {grupos.map(({ titulo, origen }) => {
          const suyas = analysis.dimensions.filter(
            (d) => splitDimensionName(d.name).origin === origen && !esIndicadorDeSalud(d.name),
          );
          if (suyas.length === 0) return null;
          // Dentro de su grupo, cada característica va sin el origen delante.
          const sinOrigen = suyas.map((d) => ({ ...d, name: splitDimensionName(d.name).base }));
          return (
            <div key={origen ?? "unico"} className="flex flex-col gap-4">
              {titulo && <h3 className="text-[18px] font-semibold">{titulo}</h3>}
              <div className="grid items-center gap-x-12 gap-y-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,3fr)]">
                <div className="flex justify-center">
                  <RadarChart dimensions={sinOrigen} />
                </div>
                <DimensionesDetalle
                  dimensions={sinOrigen}
                  extra={
                    analysis.analysis_type === "repository" && (onAnalysisChange || analysis.sonar)
                      ? { maintainability: <SonarImport analysis={analysis} onImported={onAnalysisChange} /> }
                      : {}
                  }
                />
              </div>
            </div>
          );
        })}

        <IndicadorDeSalud dimensions={analysis.dimensions} />
        <MedicionNavegador analysis={analysis} onAnalysisChange={onAnalysisChange} />

        <p className="border-t border-border pt-[18px] text-[14px] leading-[1.6] text-muted">
          {cobertura(analysis)}
          {analysis.confidence_level !== null &&
            ` La confianza de la medición es del ${analysis.confidence_level.toFixed(0)} %.`}{" "}
          La nota se basa en ISO/IEC 25010:2023, pero no es una certificación oficial.
        </p>
      </section>
    </div>
  );
}
