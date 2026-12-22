import type { SinComprobar } from "@/lib/api";

const CAJA =
  "mt-4 rounded-[6px] border border-[oklch(0.80_0.14_85)] bg-bg px-3 py-2 text-[12.5px] leading-relaxed text-muted";
const TITULO = "text-[oklch(0.80_0.14_85)]";

/**
 * Aviso de que la calidad del código solo pudo analizarse en parte del
 * proyecto (un repositorio en Java, por ejemplo). Va antes de las notas: es
 * contexto para leerlas, no un hallazgo más perdido en la lista.
 */
export function AvisoDeCobertura({ texto }: { texto?: string | null }) {
  if (!texto) return null;
  return (
    <p role="note" className={CAJA}>
      <strong className={TITULO}>Atención.</strong> {texto}
    </p>
  );
}

/** Lo que no se pudo comprobar: que no salga nada no significa que esté bien. */
export function AvisoSinComprobar({ comprobaciones }: { comprobaciones?: SinComprobar[] }) {
  if (!comprobaciones?.length) return null;
  if (comprobaciones.length === 1) {
    return (
      <p role="note" className={CAJA}>
        <strong className={TITULO}>Atención.</strong> {comprobaciones[0].detail}
      </p>
    );
  }
  return (
    <div role="note" className={CAJA}>
      <strong className={TITULO}>Atención.</strong> Hay cosas que no pudimos comprobar:
      <ul className="mt-1 list-disc space-y-1 pl-5">
        {comprobaciones.map((c) => (
          <li key={c.id}>
            <strong className="font-semibold text-text">{c.label}.</strong> {c.detail}
          </li>
        ))}
      </ul>
    </div>
  );
}
