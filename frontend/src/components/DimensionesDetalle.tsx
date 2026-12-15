import type { AnalysisDimension, Subcaracteristica } from "@/lib/api";
import { colorDeNota } from "@/lib/calificacion";
import { dimensionLabel, esIndicadorDeSalud } from "@/lib/dimensiones";

// De dónde sale cada parte de la nota: SonarCloud o estimado en
// mantenibilidad; Lighthouse o axe-core donde puede venir del navegador real.
const ORIGEN: Record<NonNullable<Subcaracteristica["origin"]>, { texto: string; ayuda: string }> = {
  sonarcloud: { texto: "SonarCloud", ayuda: "Medido por SonarCloud e importado" },
  lighthouse: { texto: "Lighthouse", ayuda: "Medido con Lighthouse en un navegador real" },
  "axe-core": { texto: "axe-core", ayuda: "Comprobado con axe-core en un navegador real" },
  qalitiradar: { texto: "QalitiRadar", ayuda: "Medido por el análisis estático de QalitiRadar" },
  estimado: { texto: "Estimado", ayuda: "Estimado por QalitiRadar a partir de señales indirectas" },
  sin_medir: { texto: "Sin medir", ayuda: "La norma lo define, pero aquí no se mide" },
};

function Desglose({ subs }: { subs: Subcaracteristica[] }) {
  return (
    <ul className="mt-2 flex flex-col gap-[10px] text-[14px] text-text/80">
      {subs.map((s) => {
        const parte = s.measured && s.max ? ((s.earned ?? 0) / s.max) * 100 : null;
        return (
          <li key={s.name} className="flex items-center gap-3">
            <span className="min-w-0 flex-1 leading-[1.35]">
              <span className="inline-block first-letter:uppercase">{s.name}</span>
              {!s.iso && (
                <span
                  className="ml-2 whitespace-nowrap rounded-[4px] border border-border px-[5px] text-[11.5px]"
                  title="Suma puntos, pero no es una subcaracterística de ISO/IEC 25010"
                >
                  no es ISO
                </span>
              )}
              {s.origin && (
                <span
                  className={`ml-2 whitespace-nowrap rounded-[4px] border px-[5px] text-[11.5px] ${
                    ["sonarcloud", "lighthouse", "axe-core"].includes(s.origin)
                      ? "border-accent text-accent"
                      : "border-border"
                  }`}
                  title={ORIGEN[s.origin].ayuda}
                >
                  {ORIGEN[s.origin].texto}
                </span>
              )}
            </span>
            {parte !== null && (
              <span className="h-[6px] w-[80px] shrink-0 overflow-hidden rounded-full bg-border" aria-hidden="true">
                <span
                  className="block h-full"
                  style={{ width: `${Math.min(100, parte)}%`, background: colorDeNota(parte) }}
                />
              </span>
            )}
            <span className="min-w-[58px] shrink-0 text-right tabular-nums">
              {s.measured ? `${s.earned} de ${s.max}` : s.origin ? "—" : "sin medir"}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/**
 * De dónde sale la nota de una característica: su desglose por
 * subcaracterística. Los análisis antiguos no lo traen y enseñan solo la nota.
 */
export function Caracteristica({ dimension }: { dimension: AnalysisDimension }) {
  const subs = dimension.subcharacteristics ?? [];
  return (
    <section aria-label="De dónde sale la nota">
      <h3 className="text-[15px] font-semibold">
        {dimensionLabel(dimension.name)}: {Math.round(dimension.score)} de 100
      </h3>
      {subs.length > 0 && <Desglose subs={subs} />}
    </section>
  );
}

/**
 * Indicadores que se calculan pero no son ISO ni entran en la nota (hoy, la
 * actividad del proyecto). Van aparte del radar y de la lista para que nadie
 * los tome por calidad.
 */
export function IndicadorDeSalud({ dimensions }: { dimensions: AnalysisDimension[] }) {
  const salud = dimensions.filter((d) => esIndicadorDeSalud(d.name));
  if (salud.length === 0) return null;

  return (
    <section
      aria-labelledby="indicador-de-salud"
      className="rounded-[14px] border border-dashed border-border bg-bg p-5"
    >
      <h3 id="indicador-de-salud" className="text-[15px] font-semibold">
        Indicador de salud del proyecto
      </h3>
      <p className="mb-3 mt-1 text-[13px] text-muted">
        No forma parte de ISO/IEC 25010 ni de la nota global: dice si el proyecto está vivo (frescura,
        cuidado e interés de terceros), no si es de calidad.
      </p>
      {salud.map((d) => (
        <div key={d.name}>
          <div className="flex items-center justify-between text-[13px]">
            <span>{dimensionLabel(d.name)}</span>
            <span className="font-mono">{d.score.toFixed(0)}/100</span>
          </div>
          {d.subcharacteristics?.length ? <Desglose subs={d.subcharacteristics} /> : null}
        </div>
      ))}
    </section>
  );
}
