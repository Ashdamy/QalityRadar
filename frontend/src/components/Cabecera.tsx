"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { NotificationBell } from "@/components/NotificationBell";
import { RadarMark } from "@/components/RadarMark";
import { endSession } from "@/lib/auth";

const SECCIONES = [
  { href: "/repositories", nombre: "Repositorios" },
  { href: "/analyses", nombre: "Mis análisis" },
  { href: "/monitors", nombre: "Seguimiento" },
];

const FOCO =
  "rounded-[4px] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-accent";

/** La cabecera de todas las pantallas con sesión, con el menú principal. */
export function Cabecera() {
  const router = useRouter();
  const ruta = usePathname();

  async function cerrarSesion() {
    await endSession();
    router.push("/");
  }

  return (
    // En el móvil, el menú baja a una segunda fila.
    <header className="flex flex-wrap items-center justify-between gap-x-7 border-b border-border px-5 pt-2 sm:px-8 md:flex-nowrap md:py-2">
      <Link href="/" className={`flex min-h-11 items-center gap-[10px] ${FOCO}`}>
        <RadarMark size={20} />
        <span className="text-[14.5px] font-semibold">QalitiRadar</span>
      </Link>

      <nav
        aria-label="Principal"
        className="order-last flex w-full gap-6 text-[14px] font-medium md:order-none md:w-auto md:flex-1"
      >
        {SECCIONES.map(({ href, nombre }) => {
          const actual = ruta === href || ruta.startsWith(`${href}/`);
          return (
            <Link
              key={href}
              href={href}
              aria-current={actual ? "page" : undefined}
              className={`flex min-h-11 items-center whitespace-nowrap border-b-2 ${FOCO} ${
                actual ? "border-accent text-text" : "border-transparent text-muted hover:text-text"
              }`}
            >
              {nombre}
            </Link>
          );
        })}
      </nav>

      <div className="flex items-center gap-[14px] text-[13px] text-muted">
        <NotificationBell />
        <Link href="/cuenta" className={`flex min-h-11 items-center hover:text-text ${FOCO}`}>
          Mi cuenta
        </Link>
        <button
          type="button"
          onClick={cerrarSesion}
          className={`min-h-11 cursor-pointer hover:text-text ${FOCO}`}
        >
          Cerrar sesión
        </button>
      </div>
    </header>
  );
}
