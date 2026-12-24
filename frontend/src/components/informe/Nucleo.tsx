"use client";

import { useState } from "react";
import estilos from "@/components/informe/informe.module.css";

export interface Pin {
  id: string;
  titulo: string;
  color: string;
  // Nulo si no se puede calcular cuánto suma.
  puntos: number | null;
}

export interface Placa {
  id: string;
  nombre: string;
  // Nulo si no se midió: la placa sale vacía.
  nota: number | null;
  pines: Pin[];
}

const CENTRO = 265;
const RADIO = 212;
const SEPARACION = 116;
const PRIMERA = 92;
// Solo se ve la mitad de delante de cada placa: más pines se taparían.
const ANGULOS = [92, 58, 124, 41, 139, 75, 108];

type Punto = readonly [number, number];

function hexagono(radio: number, y: number): Punto[] {
  return [0, 1, 2, 3, 4, 5].map((i) => {
    const a = (i * Math.PI) / 3;
    return [CENTRO + radio * Math.cos(a), y + radio * 0.5 * Math.sin(a)] as const;
  });
}

function trazo(puntos: readonly Punto[]): string {
  return `M${puntos.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join("L")}Z`;
}

/** Los radios del radar de la portada, sobre la parte llena. */
function radios(radio: number, y: number): string {
  const p = hexagono(radio, y);
  const linea = (i: number) =>
    `M${p[i].map((n) => n.toFixed(1)).join(" ")}L${p[i + 3].map((n) => n.toFixed(1)).join(" ")}`;
  return `${trazo(hexagono(radio * 0.66, y))}${linea(0)}${linea(1)}${linea(2)}`;
}

function Prisma({
  radio,
  y,
  alto,
  cara,
  lados,
  borde,
}: {
  radio: number;
  y: number;
  alto: number;
  cara: string;
  // Derecho, frontal e izquierdo: son los tres que se ven.
  lados: readonly [string, string, string];
  borde?: string;
}) {
  const arriba = hexagono(radio, y);
  const abajo = arriba.map(([x, z]) => [x, z + alto] as const);
  return (
    <>
      {lados.map((color, i) => (
        <path key={i} d={trazo([arriba[i], arriba[i + 1], abajo[i + 1], abajo[i]])} fill={color} />
      ))}
      <path d={trazo(arriba)} fill={cara} stroke={borde} />
    </>
  );
}

const VACIA = ["oklch(0.18 0.01 240)", "oklch(0.25 0.016 225)", "oklch(0.2 0.012 230)"] as const;
const LLENA = ["oklch(0.4 0.08 208)", "oklch(0.62 0.12 199)", "oklch(0.52 0.105 203)"] as const;

function Pines({ pines, radio, y }: { pines: Pin[]; radio: number; y: number }) {
  const orden = [...pines].sort((a, b) => (b.puntos ?? 0) - (a.puntos ?? 0)).slice(0, ANGULOS.length);
  return orden.map((pin, i) => {
    const angulo = ((orden.length === 1 ? 72 : ANGULOS[i]) * Math.PI) / 180;
    // Clavado en el hueco que queda entre lo lleno y el borde.
    const distancia = ((RADIO * 0.9 + Math.min(radio, RADIO * 0.86)) / 2 + 4) * 0.97;
    const x = CENTRO + distancia * Math.cos(angulo);
    const pie = y + distancia * 0.5 * Math.sin(angulo);
    const cabeza = pie - (pin.puntos === null ? 22 : Math.min(46, 14 + pin.puntos * 5.5));
    return (
      <g key={pin.id}>
        <title>{pin.titulo}</title>
        <ellipse cx={x} cy={pie} rx="9" ry="4.5" fill={pin.color} opacity="0.28" />
        <line x1={x} x2={x} y1={pie} y2={cabeza} stroke={pin.color} strokeWidth="2.5" strokeLinecap="round" />
        <circle cx={x} cy={cabeza} r="5.5" fill={pin.color} />
        <circle cx={x - 1.6} cy={cabeza - 1.8} r="1.5" fill="#fff" opacity="0.75" />
      </g>
    );
  });
}

function problemas(n: number): string {
  return n === 0 ? "sin problemas a la vista" : n === 1 ? "1 problema" : `${n} problemas`;
}

/**
 * El hexágono de la portada, en volumen: una placa por característica. El área
 * llena es su nota, y cada pin, un problema: más alto cuanto más suma
 * arreglarlo. Tocar una placa filtra el informe.
 */
export function Nucleo({
  placas,
  elegida,
  onElegir,
}: {
  placas: Placa[];
  elegida: string | null;
  onElegir: (id: string) => void;
}) {
  const [senalada, setSenalada] = useState<string | null>(null);
  const alturas = placas.map((_, i) => PRIMERA + i * SEPARACION);
  const alto = (alturas.at(-1) ?? PRIMERA) + 128;
  const eventos = (id: string) => ({
    onClick: () => onElegir(id),
    onPointerEnter: () => setSenalada(id),
    onPointerLeave: () => setSenalada(null),
  });

  return (
    <svg
      className={estilos.pila}
      viewBox={`20 -20 690 ${alto}`}
      role="group"
      aria-label="Filtrar por característica"
    >
      <defs>
        <linearGradient id="nucleo-vacia" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="oklch(0.29 0.018 225)" />
          <stop offset="1" stopColor="oklch(0.17 0.01 250)" />
        </linearGradient>
        <linearGradient id="nucleo-llena" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="oklch(0.9 0.09 190)" />
          <stop offset="0.5" stopColor="oklch(0.78 0.13 195)" />
          <stop offset="1" stopColor="oklch(0.6 0.12 203)" />
        </linearGradient>
        <linearGradient id="nucleo-filo" x1="0" y1="0" x2="1" y2="1">
          <stop stopColor="#fff" stopOpacity="0.95" />
          <stop offset="0.6" stopColor="#fff" stopOpacity="0.1" />
        </linearGradient>
        <filter id="nucleo-sombra" x="-20%" y="-40%" width="140%" height="180%">
          <feGaussianBlur stdDeviation="16" />
        </filter>
      </defs>

      {/* De abajo arriba, para que cada placa tape a la que tiene debajo. */}
      <g aria-hidden="true">
        {placas
          .map((placa, i) => {
            const y = alturas[i];
            const radio = RADIO * Math.sqrt((placa.nota ?? 0) / 100);
            const activa = elegida === placa.id;
            return (
              <g
                key={placa.id}
                data-placa={placa.id}
                className={[
                  estilos.placa,
                  activa || senalada === placa.id ? estilos.fuera : "",
                  elegida !== null && !activa ? estilos.apagada : "",
                  senalada === placa.id ? estilos.senalada : "",
                ].join(" ")}
                {...eventos(placa.id)}
              >
                <g className={estilos.cae} style={{ animationDelay: `${(placas.length - 1 - i) * 0.11}s` }}>
                  <g className={estilos.cuerpo}>
                    <ellipse
                      cx={CENTRO}
                      cy={y + 44}
                      rx={RADIO * 0.9}
                      ry={RADIO * 0.42}
                      opacity="0.5"
                      filter="url(#nucleo-sombra)"
                    />
                    <Prisma
                      radio={RADIO}
                      y={y}
                      alto={13}
                      cara="url(#nucleo-vacia)"
                      lados={VACIA}
                      borde="oklch(0.48 0.03 215)"
                    />
                    {radio > 0 && (
                      <>
                        <Prisma radio={radio} y={y - 15} alto={15} cara="url(#nucleo-llena)" lados={LLENA} />
                        <path
                          d={trazo(hexagono(Math.max(0, radio - 1), y - 15))}
                          fill="none"
                          stroke="url(#nucleo-filo)"
                          strokeWidth="1.6"
                        />
                        <path d={radios(radio, y - 15)} fill="none" stroke="oklch(0.2 0.05 210 / 0.22)" />
                      </>
                    )}
                    <Pines pines={placa.pines} radio={radio} y={y} />
                  </g>
                </g>
              </g>
            );
          })
          .reverse()}
        <path
          className={estilos.haz}
          style={{ "--fin": `${alto - 160}px` } as React.CSSProperties}
          d={trazo(hexagono(RADIO + 16, 60))}
          fill="oklch(0.78 0.13 195 / 0.07)"
          stroke="var(--accent)"
          strokeWidth="1.5"
        />
      </g>

      {placas.map((placa, i) => {
        const y = alturas[i];
        const x = CENTRO + RADIO;
        const activa = elegida === placa.id;
        const nota = placa.nota === null ? "sin medir" : `${Math.round(placa.nota)} de 100`;
        return (
          <g
            key={placa.id}
            role="button"
            tabIndex={0}
            aria-pressed={activa}
            aria-label={`${placa.nombre}: ${nota}, ${problemas(placa.pines.length)}`}
            className={[
              estilos.etiqueta,
              activa ? estilos.activa : "",
              elegida !== null && !activa ? estilos.apagada : "",
              senalada === placa.id ? estilos.senalada : "",
            ].join(" ")}
            onFocus={() => setSenalada(placa.id)}
            onBlur={() => setSenalada(null)}
            onKeyDown={(e) => {
              if (e.key !== "Enter" && e.key !== " ") return;
              e.preventDefault();
              onElegir(placa.id);
            }}
            {...eventos(placa.id)}
          >
            <rect className={estilos.zona} x={x + 8} y={y - 34} width="222" height="70" rx="6" />
            <path className={estilos.guia} d={`M${x + 14} ${y}H${x + 58}`} />
            <circle className={estilos.guia} cx={x + 14} cy={y} r="2.5" />
            <text className={estilos.puntos} x={x + 70} y={y + 2}>
              {placa.nota === null ? "—" : Math.round(placa.nota)}
            </text>
            <text className={estilos.nombre} x={x + 70} y={y + 24}>
              {placa.nombre}
            </text>
          </g>
        );
      })}
    </svg>
  );
}
