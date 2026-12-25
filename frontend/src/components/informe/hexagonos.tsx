/** Las piezas del dibujo del informe: hexágonos vistos en perspectiva. */

type Punto = readonly [number, number];

export function hexagono(x: number, y: number, radio: number): Punto[] {
  return [0, 1, 2, 3, 4, 5].map((i) => {
    const a = (i * Math.PI) / 3;
    return [x + radio * Math.cos(a), y + radio * 0.5 * Math.sin(a)] as const;
  });
}

export function trazo(puntos: readonly Punto[]): string {
  return `M${puntos.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L")}Z`;
}

// Derecho, frontal e izquierdo: son los tres lados que se ven.
export const VACIA = ["oklch(0.18 0.01 240)", "oklch(0.25 0.016 225)", "oklch(0.2 0.012 230)"] as const;
export const LLENA = ["oklch(0.4 0.08 208)", "oklch(0.62 0.12 199)", "oklch(0.52 0.105 203)"] as const;

export function Prisma({
  x,
  y,
  radio,
  alto,
  cara,
  lados,
  borde,
  grosor = 1,
  claseDeLaCara,
}: {
  x: number;
  // Altura de la cara de arriba.
  y: number;
  radio: number;
  alto: number;
  cara: string;
  lados: readonly [string, string, string];
  borde?: string;
  grosor?: number;
  claseDeLaCara?: string;
}) {
  const arriba = hexagono(x, y, radio);
  const abajo = arriba.map(([a, b]) => [a, b + alto] as const);
  return (
    <>
      {lados.map((color, i) => (
        <path key={i} d={trazo([arriba[i], arriba[i + 1], abajo[i + 1], abajo[i]])} fill={color} />
      ))}
      <path className={claseDeLaCara} d={trazo(arriba)} fill={cara} stroke={borde} strokeWidth={grosor} />
    </>
  );
}

/** Los degradados. Cada dibujo lleva los suyos, con su prefijo. */
export function Degradados({ prefijo }: { prefijo: string }) {
  return (
    <>
      <linearGradient id={`${prefijo}-vacia`} x1="0" y1="0" x2="1" y2="1">
        <stop stopColor="oklch(0.29 0.018 225)" />
        <stop offset="1" stopColor="oklch(0.17 0.01 250)" />
      </linearGradient>
      <linearGradient id={`${prefijo}-llena`} x1="0" y1="0" x2="1" y2="1">
        <stop stopColor="oklch(0.9 0.09 190)" />
        <stop offset="0.5" stopColor="oklch(0.78 0.13 195)" />
        <stop offset="1" stopColor="oklch(0.6 0.12 203)" />
      </linearGradient>
    </>
  );
}
