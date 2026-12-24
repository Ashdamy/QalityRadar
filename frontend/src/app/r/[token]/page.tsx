"use client";

import { use, useEffect, useState } from "react";
import Link from "next/link";
import { ApiError, getSharedReport, type Analysis } from "@/lib/api";
import { RadarMark } from "@/components/RadarMark";
import { Cargando } from "@/components/RadarCargando";
import { Informe } from "@/components/informe/Informe";

// Página pública: el mismo informe que ve su dueño, sin las acciones que solo
// tienen sentido con sesión (compartir, descargar, repetir).

export default function SharedReportPage({
  params,
}: {
  params: Promise<{ token: string }>;
}) {
  const { token } = use(params);
  const [analysis, setAnalysis] = useState<Analysis | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    getSharedReport(token)
      .then(setAnalysis)
      .catch((err: unknown) => {
        // El backend no distingue entre inexistente y caducado, a propósito.
        setError(
          err instanceof ApiError && err.status === 404
            ? "Este enlace no existe o ha caducado."
            : "No se pudo cargar el informe.",
        );
      });
  }, [token]);

  return (
    <main className="flex min-h-screen w-full flex-col bg-panel text-text">
      <div className="flex items-center justify-between border-b border-border px-5 py-4 sm:px-8">
        <Link
          href="/"
          className="flex items-center gap-[10px] rounded-[4px] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent"
        >
          <RadarMark size={20} />
          <span className="text-[14.5px] font-semibold">QalitiRadar</span>
        </Link>
        <span className="text-[13px] text-muted">Informe compartido</span>
      </div>

      {analysis ? (
        <Informe analysis={analysis} compartido />
      ) : (
        <div className="mx-auto flex w-full max-w-[1160px] flex-1 flex-col px-5 pb-[72px] pt-10 sm:px-6">
          {error && (
            <div className="mx-auto w-full max-w-[560px] rounded-[16px] border border-border bg-surface p-8 text-center">
              <p className="text-[15px]">{error}</p>
              <p className="mt-2 text-[14px] text-muted">Pide a quien te lo envió que genere uno nuevo.</p>
            </div>
          )}

          {!error && (
            <Cargando className="justify-center pt-16 text-[15px] text-muted">Cargando informe…</Cargando>
          )}
        </div>
      )}
    </main>
  );
}
