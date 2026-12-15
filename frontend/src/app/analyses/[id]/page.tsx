"use client";

import Link from "next/link";
import { use, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import {
  ApiError,
  analyzeCombined,
  analyzeUrl,
  cancelAnalysis,
  getAnalysis,
  retryAnalysis,
  startRepositoryAnalysis,
  type Analysis,
} from "@/lib/api";
import { clearToken, haySesion } from "@/lib/auth";
import { NotificationBell } from "@/components/NotificationBell";
import { PrimaryButton } from "@/components/PrimaryButton";
import { Cargando, RadarCargando } from "@/components/RadarCargando";
import { RadarMark } from "@/components/RadarMark";
import { Informe, tituloDelInforme } from "@/components/informe/Informe";

const EN_MARCHA: ReadonlySet<Analysis["status"]> = new Set(["pending", "cloning", "running", "scoring"]);

const INTERVALO_MS = 2000;
// Pasados unos cinco minutos se pregunta menos y se avisa de que va lento.
const CONSULTAS_SEGUIDAS = 150;
const INTERVALO_LENTO_MS = 10_000;
// Cortes de red seguidos que se toleran sin molestar a quien espera.
const FALLOS_TOLERADOS = 4;

const PASOS: { estado: Analysis["status"]; texto: string }[] = [
  { estado: "pending", texto: "En cola" },
  { estado: "cloning", texto: "Copiando el repositorio" },
  { estado: "running", texto: "Analizando" },
  { estado: "scoring", texto: "Calculando la nota" },
];

const FALLO: Partial<Record<Analysis["status"], { titulo: string; texto: string }>> = {
  failed: { titulo: "El análisis falló", texto: "Algo salió mal durante el análisis." },
  timeout: {
    titulo: "El análisis tardó demasiado",
    texto: "Se cortó al llegar al tiempo máximo. A veces basta con volver a intentarlo.",
  },
  cancelled: { titulo: "Análisis cancelado", texto: "Puedes volver a lanzarlo cuando quieras." },
};

const ENLACE_CABECERA =
  "rounded-[4px] hover:text-text focus:outline-none focus-visible:ring-[3px] focus-visible:ring-accentDim";

function Progreso({
  analysis,
  lento,
  ocupado,
  onCancelar,
}: {
  analysis: Analysis;
  lento: boolean;
  ocupado: boolean;
  onCancelar: () => void;
}) {
  const pasos = PASOS.filter((p) => p.estado !== "cloning" || analysis.analysis_type !== "url");
  const actual = pasos.findIndex((p) => p.estado === analysis.status);
  return (
    <section className="mx-auto w-full max-w-[560px] rounded-[16px] border border-border bg-surface p-6 sm:p-8">
      <h1 className="text-[24px] font-semibold tracking-[-0.01em] [overflow-wrap:anywhere]">
        Analizando {tituloDelInforme(analysis)}
      </h1>
      <p className="mt-1 text-[15px] leading-[1.55] text-muted">
        {lento
          ? "Está tardando más de lo normal. Puedes esperar o volver más tarde."
          : "Puede tardar un par de minutos."}{" "}
        Si cierras esta página, lo encontrarás en «Tus análisis».
      </p>
      <p role="status" className="sr-only">
        {pasos[actual]?.texto}
      </p>
      <ol className="mt-6 flex flex-col gap-3">
        {pasos.map((p, i) => (
          <li
            key={p.estado}
            aria-current={i === actual ? "step" : undefined}
            className={`flex items-center gap-3 text-[15px] ${i === actual ? "font-medium" : "text-muted"}`}
          >
            <span className="flex h-[22px] w-[22px] shrink-0 items-center justify-center">
              {i === actual ? (
                <RadarCargando size={22} />
              ) : i < actual ? (
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
                  <path d="M3 8.5l3.2 3.2L13 5" className="stroke-accent" strokeWidth="2" strokeLinecap="round" />
                </svg>
              ) : (
                <span className="h-2 w-2 rounded-full bg-border" />
              )}
            </span>
            <span>
              {p.texto}
              {i < actual && <span className="sr-only">, hecho</span>}
            </span>
          </li>
        ))}
      </ol>
      <button
        type="button"
        disabled={ocupado}
        onClick={onCancelar}
        className="mt-7 min-h-11 cursor-pointer rounded-[8px] border border-border px-4 text-[14.5px] font-medium hover:bg-surface2 disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
      >
        Cancelar el análisis
      </button>
    </section>
  );
}

export default function AnalysisPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [accionError, setAccionError] = useState<string | null>(null);
  const [lento, setLento] = useState(false);
  const [ocupado, setOcupado] = useState(false);
  // Cambia al reintentar o cancelar, para volver a preguntar desde el principio.
  const [vuelta, setVuelta] = useState(0);

  useEffect(() => {
    if (!haySesion()) {
      router.replace("/entrar");
      return;
    }
    let vivo = true;
    let espera: number | undefined;
    let consultas = 0;
    let fallos = 0;

    async function consultar() {
      try {
        const actual = await getAnalysis(id);
        if (!vivo) return;
        setAnalysis(actual);
        fallos = 0;
        if (!EN_MARCHA.has(actual.status)) return;
      } catch (err) {
        if (!vivo) return;
        if (err instanceof ApiError && err.status === 401) {
          clearToken();
          router.replace("/entrar");
          return;
        }
        // 422: lo que hay en la dirección ni siquiera tiene forma de identificador.
        if (err instanceof ApiError && (err.status === 404 || err.status === 422)) {
          setError("Este análisis no existe o no es tuyo.");
          return;
        }
        fallos += 1;
        if (fallos > FALLOS_TOLERADOS) {
          setError("No se pudo cargar el análisis. Comprueba tu conexión y recarga la página.");
          return;
        }
      }
      consultas += 1;
      const despacio = consultas >= CONSULTAS_SEGUIDAS;
      if (despacio) setLento(true);
      espera = window.setTimeout(consultar, despacio ? INTERVALO_LENTO_MS : INTERVALO_MS);
    }

    void consultar();
    return () => {
      vivo = false;
      window.clearTimeout(espera);
    };
  }, [id, vuelta, router]);

  useEffect(() => {
    if (analysis) document.title = `${tituloDelInforme(analysis)} · QalitiRadar`;
  }, [analysis]);

  async function actuar(accion: (id: string) => Promise<unknown>) {
    if (ocupado) return;
    setOcupado(true);
    setAccionError(null);
    try {
      await accion(id);
      setLento(false);
    } catch (err) {
      setAccionError(err instanceof ApiError ? err.message : "No se pudo completar la acción.");
    } finally {
      setOcupado(false);
      setVuelta((v) => v + 1);
    }
  }

  async function repetir(anterior: Analysis) {
    const { repository_id: repositorio, target_url: url } = anterior;
    const nuevo =
      repositorio && url
        ? await analyzeCombined(repositorio, url)
        : repositorio
          ? await startRepositoryAnalysis(repositorio)
          : await analyzeUrl(url ?? "");
    router.push(`/analyses/${nuevo.analysis_id}`);
  }

  const fallo = analysis ? FALLO[analysis.status] : undefined;

  return (
    <main className="flex min-h-screen w-full flex-col bg-bg text-text">
      <div className="flex flex-wrap items-center justify-between gap-x-5 gap-y-2 border-b border-border px-5 py-4 sm:px-8">
        <Link
          href="/analyze"
          className="flex items-center gap-[10px] rounded-[4px] focus:outline-none focus-visible:ring-[3px] focus-visible:ring-accentDim"
        >
          <RadarMark size={20} />
          <span className="text-[14.5px] font-semibold">QalitiRadar</span>
        </Link>
        <div className="flex items-center gap-[14px] text-[13px] text-muted">
          <NotificationBell />
          <Link href="/analyses" className={ENLACE_CABECERA}>
            Tus análisis
          </Link>
          <Link href="/cuenta" className={ENLACE_CABECERA}>
            Mi cuenta
          </Link>
        </div>
      </div>

      {!error && analysis?.status === "completed" ? (
        <Informe
          // Cada informe empieza de cero, aunque se llegue desde otro.
          key={analysis.id}
          analysis={analysis}
          onAnalysisChange={setAnalysis}
          onRepetir={analysis.repository_id || analysis.target_url ? () => repetir(analysis) : undefined}
        />
      ) : (
        <div className="mx-auto flex w-full max-w-[1160px] flex-1 flex-col px-5 pb-[72px] pt-10 sm:px-6">
          {accionError && (
            <p role="alert" className="mb-5 text-center text-[14px] text-[#f58c78]">
              {accionError}
            </p>
          )}

          {error ? (
            <div className="mx-auto w-full max-w-[560px] rounded-[16px] border border-border bg-surface p-8 text-center">
              <p role="alert" className="text-[15px]">
                {error}
              </p>
              <Link href="/analyses" className="mt-3 inline-block text-[15px] text-accent underline underline-offset-2">
                Ir a tus análisis
              </Link>
            </div>
          ) : !analysis ? (
            <Cargando className="justify-center pt-16 text-[15px] text-muted">Cargando el análisis…</Cargando>
          ) : fallo ? (
            <section className="mx-auto w-full max-w-[560px] rounded-[16px] border border-border bg-surface p-6 sm:p-8">
              <h1 className="text-[24px] font-semibold tracking-[-0.01em]">{fallo.titulo}</h1>
              <p className="mt-1 text-[14px] text-muted [overflow-wrap:anywhere]">{tituloDelInforme(analysis)}</p>
              <p className="mt-4 text-[15px] leading-[1.6] text-text/85 [overflow-wrap:anywhere]">
                {analysis.error_message || fallo.texto}
              </p>
              <PrimaryButton
                type="button"
                disabled={ocupado}
                onClick={() => actuar(retryAnalysis)}
                className="mt-6"
                style={{ padding: "11px 20px" }}
              >
                {ocupado ? "Reintentando…" : "Reintentar"}
              </PrimaryButton>
            </section>
          ) : (
            <Progreso
              analysis={analysis}
              lento={lento}
              ocupado={ocupado}
              onCancelar={() => actuar(cancelAnalysis)}
            />
          )}
        </div>
      )}
    </main>
  );
}
