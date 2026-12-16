"use client";

import Link from "next/link";
import { useSyncExternalStore } from "react";
import { haySesion } from "@/lib/auth";

const sinAvisos = () => () => {};

const BOTON =
  "inline-flex min-h-[44px] items-center rounded-lg bg-accent px-4 font-semibold text-onAccent hover:bg-accentStrong";

/**
 * Los botones de acceso de la portada. El logo trae aquí también a quien ya
 * entró: pedirle que inicie sesión le haría pensar que se le ha cerrado.
 */
export function AccesoPortada() {
  // El servidor pinta siempre la versión sin sesión, que es la que ve Google.
  const dentro = useSyncExternalStore(sinAvisos, haySesion, () => false);

  if (dentro) {
    return (
      <Link href="/repositories" className={BOTON}>
        Ir a mis repositorios
      </Link>
    );
  }
  return (
    <>
      <Link href="/entrar" className="hidden px-3.5 py-2.5 text-text hover:text-accent sm:inline">
        Iniciar sesión
      </Link>
      <Link href="/entrar" className={BOTON}>
        Analizar gratis
      </Link>
    </>
  );
}
