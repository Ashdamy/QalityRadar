"use client";

import { useEffect, useLayoutEffect, useRef, useState, type PointerEvent, type RefObject } from "react";
import { Degradados, hexagono, LLENA, Prisma, trazo, VACIA } from "@/components/informe/hexagonos";
import estilos from "@/components/informe/informe.module.css";
import { unDecimal } from "@/lib/calificacion";

export interface Pin {
  id: string;
  titulo: string;
  color: string;
  // Lo que sube la nota ahora. Nulo si no se puede calcular.
  puntos: number | null;
  // Lo que la subía al empezar: fija su sitio, para que no baile al simular.
  alEmpezar: number;
  // Arreglado en la simulación.
  hecho: boolean;
}

export interface Placa {
  id: string;
  nombre: string;
  // Nulo si no se midió: la placa sale vacía.
  nota: number | null;
  // La del análisis, sin simular: fija dónde se clavan los pines.
  notaInicial: number | null;
  pines: Pin[];
}

const CENTRO = 265;
const RADIO = 212;
const SEPARACION = 116;
const PRIMERA = 92;
// Lo que se adelanta la placa elegida.
const SALIDA = 26;
// Solo se ve la mitad de delante de cada placa: con más pines se taparían. El
// resto está en la hilera de debajo.
const ANGULOS = [92, 58, 124, 40, 140];

interface Sitio {
  x: number;
  pie: number;
  largo: number;
}

/** Los pines que caben en la placa, con el elegido siempre entre ellos. */
function clavados(placa: Placa, y: number, elegido: string | null): { pin: Pin; sitio: Sitio }[] {
  const orden = [...placa.pines].sort((a, b) => b.alEmpezar - a.alEmpezar);
  const caben = orden.slice(0, ANGULOS.length);
  const fuera = orden.slice(ANGULOS.length).find((p) => p.id === elegido);
  if (fuera) caben[ANGULOS.length - 1] = fuera;
  const lleno = RADIO * Math.sqrt((placa.notaInicial ?? 0) / 100);
  // En el hueco que queda entre lo lleno y el borde.
  const distancia = ((RADIO * 0.9 + Math.min(lleno, RADIO * 0.86)) / 2 + 4) * 0.97;
  return caben.map((pin, i) => {
    const angulo = ((caben.length === 1 ? 72 : ANGULOS[i]) * Math.PI) / 180;
    return {
      pin,
      sitio: {
        x: CENTRO + distancia * Math.cos(angulo),
        pie: y + distancia * 0.5 * Math.sin(angulo),
        largo: pin.puntos === null ? 22 : Math.min(46, 14 + pin.puntos * 5.5),
      },
    };
  });
}

/** Los radios del radar de la portada, sobre la parte llena. */
function radios(radio: number, y: number): string {
  const p = hexagono(CENTRO, y, radio);
  const linea = (i: number) =>
    `M${p[i].map((n) => n.toFixed(1)).join(" ")}L${p[i + 3].map((n) => n.toFixed(1)).join(" ")}`;
  return `${trazo(hexagono(CENTRO, y, radio * 0.66))}${linea(0)}${linea(1)}${linea(2)}`;
}

function Palo({ x, pie, largo, color, escala = 1 }: Sitio & { color: string; escala?: number }) {
  const cabeza = pie - largo;
  return (
    <>
      <line x1={x} x2={x} y1={pie} y2={cabeza} stroke={color} strokeWidth={2.5 * escala} strokeLinecap="round" />
      <circle cx={x} cy={cabeza} r={5.5 * escala} fill={color} />
      <circle cx={x - 1.7 * escala} cy={cabeza - 1.9 * escala} r={1.5 * escala} fill="#fff" opacity="0.75" />
    </>
  );
}

/** La señal que queda donde estaba un pin que se ha quitado. */
function Quitado({ x, pie, escala = 1 }: { x: number; pie: number; escala?: number }) {
  return (
    <>
      <ellipse
        cx={x}
        cy={pie}
        rx={12 * escala}
        ry={6 * escala}
        fill="oklch(0.2 0.03 210)"
        stroke="var(--accent)"
        strokeWidth={1.5 * escala}
      />
      <path
        d={`M${x - 5 * escala} ${pie - escala}l${4 * escala} ${3.5 * escala} ${7 * escala} ${-6.5 * escala}`}
        fill="none"
        stroke="var(--accent)"
        strokeWidth={2.4 * escala}
        strokeLinecap="round"
      />
    </>
  );
}

/**
 * El pin elegido, por delante de todo, y la línea que lo une con su texto. La
 * línea se mide sobre la pantalla porque el texto está fuera del dibujo.
 */
function Elegido({
  pin,
  sitio,
  vuela,
  texto,
}: {
  pin: Pin;
  sitio: Sitio;
  vuela: boolean;
  texto: RefObject<HTMLElement | null>;
}) {
  const guia = useRef<SVGPathElement>(null);
  const x = sitio.x - SALIDA;
  const largo = sitio.largo * 1.45;
  const color = pin.hecho ? "var(--accent)" : pin.color;
  const altura = pin.hecho ? sitio.pie : sitio.pie - largo;
  const hasta = x - (pin.hecho ? 18 : 9);

  useLayoutEffect(() => {
    function trazarGuia() {
      const linea = guia.current;
      const matriz = linea?.ownerSVGElement?.getScreenCTM()?.inverse();
      if (!linea || !matriz || !texto.current) return;
      // En el móvil el texto sale en una hoja, debajo: no hay nada que unir.
      if (!window.matchMedia("(min-width: 900px)").matches) {
        linea.removeAttribute("d");
        return;
      }
      const caja = texto.current.getBoundingClientRect();
      // Sin contar lo que se mueve mientras entra.
      const entrada = new DOMMatrix(getComputedStyle(texto.current).transform).f;
      const desde = new DOMPoint(caja.right + 14, caja.top + caja.height / 2 - entrada).matrixTransform(matriz);
      linea.setAttribute("d", `M${desde.x} ${desde.y}H20V${altura}H${hasta}`);
    }
    trazarGuia();
    window.addEventListener("resize", trazarGuia);
    return () => window.removeEventListener("resize", trazarGuia);
  }, [altura, hasta, texto]);

  return (
    <g aria-hidden="true" pointerEvents="none">
      <path ref={guia} className={estilos.hilo} pathLength="1" fill="none" stroke={color} strokeWidth="1.5" />
      {pin.hecho ? (
        <Quitado x={x} pie={sitio.pie} escala={1.2} />
      ) : (
        <>
          <ellipse cx={x} cy={sitio.pie} rx="14" ry="7" fill={color} opacity="0.35" />
          <g className={estilos.crece}>
            <Palo x={x} pie={sitio.pie} largo={largo} color={color} escala={1.45} />
          </g>
        </>
      )}
      {vuela && (
        <g className={estilos.vuela}>
          <Palo x={x} pie={sitio.pie} largo={largo} color={pin.color} escala={1.45} />
        </g>
      )}
    </g>
  );
}

function problemas(n: number): string {
  return n === 0 ? "sin problemas a la vista" : n === 1 ? "1 problema" : `${n} problemas`;
}

/**
 * El hexágono de la portada, en volumen: una placa por característica. El área
 * llena es su nota, y cada pin, un problema: más alto cuanto más suma
 * arreglarlo. Tocar un pin enseña ese problema; tocar una placa, el más grave
 * de los suyos.
 */
export function Nucleo({
  placas,
  placaElegida,
  pinElegido,
  llamativo,
  reciente,
  texto,
  onPin,
  onPlaca,
}: {
  placas: Placa[];
  placaElegida: string | null;
  pinElegido: string | null;
  // El pin que late al entrar, para que se vea que se tocan.
  llamativo: string | null;
  // El que se acaba de quitar: sale volando.
  reciente: string | null;
  // El rótulo del panel al que llega la línea.
  texto: RefObject<HTMLElement | null>;
  onPin: (id: string) => void;
  onPlaca: (id: string) => void;
}) {
  const [senalada, setSenalada] = useState<string | null>(null);
  const [aviso, setAviso] = useState<{ pin: Pin; x: number; y: number } | null>(null);
  const alturas = placas.map((_, i) => PRIMERA + i * SEPARACION);
  const alto = (alturas.at(-1) ?? PRIMERA) + 128;
  const puesto = placas.findIndex((p) => p.id === placaElegida);
  const enPlacas = placas.map((placa, i) => clavados(placa, alturas[i], pinElegido));
  const elegido = pinElegido === null ? undefined : enPlacas[puesto]?.find(({ pin }) => pin.id === pinElegido);

  // El aviso está fijo en la pantalla: al desplazarla se quedaría en el aire.
  useEffect(() => {
    if (!aviso) return;
    const quitar = () => setAviso(null);
    window.addEventListener("scroll", quitar, { passive: true });
    return () => window.removeEventListener("scroll", quitar);
  }, [aviso]);

  const eventos = (id: string) => ({
    onClick: () => onPlaca(id),
    onPointerEnter: () => setSenalada(id),
    onPointerLeave: () => setSenalada(null),
  });

  function avisar(e: PointerEvent<SVGGElement>, pin: Pin) {
    if (e.pointerType !== "mouse" || pin.id === pinElegido) return;
    const caja = e.currentTarget.getBoundingClientRect();
    setAviso({ pin, x: caja.left + caja.width / 2, y: caja.top - 2 });
  }

  return (
    <>
      <svg
        className={estilos.pila}
        viewBox={`20 -20 690 ${alto}`}
        role="group"
        aria-label="Las características y sus problemas"
      >
        <defs>
          <Degradados prefijo="nucleo" />
          <linearGradient id="nucleo-filo" x1="0" y1="0" x2="1" y2="1">
            <stop stopColor="#fff" stopOpacity="0.95" />
            <stop offset="0.6" stopColor="#fff" stopOpacity="0.1" />
          </linearGradient>
          <filter id="nucleo-sombra" x="-20%" y="-40%" width="140%" height="180%">
            <feGaussianBlur stdDeviation="16" />
          </filter>
        </defs>

        {/* De abajo arriba, para que cada placa tape a la que tiene debajo. Los
            pines no se anuncian aquí: la hilera de debajo los trae ordenados. */}
        <g aria-hidden="true">
          {placas
            .map((placa, i) => {
              const y = alturas[i];
              const radio = RADIO * Math.sqrt((placa.nota ?? 0) / 100);
              const activa = i === puesto;
              return (
                <g
                  key={placa.id}
                  data-placa={placa.id}
                  className={[
                    estilos.placa,
                    activa ? estilos.fuera : "",
                    puesto !== -1 && !activa ? estilos.apagada : "",
                    i < puesto ? estilos.encima : "",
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
                        x={CENTRO}
                        y={y}
                        radio={RADIO}
                        alto={13}
                        cara="url(#nucleo-vacia)"
                        lados={VACIA}
                        borde="oklch(0.48 0.03 215)"
                      />
                      {radio > 0 && (
                        <>
                          <Prisma
                            x={CENTRO}
                            y={y - 15}
                            radio={radio}
                            alto={15}
                            cara="url(#nucleo-llena)"
                            lados={LLENA}
                          />
                          <path
                            d={trazo(hexagono(CENTRO, y - 15, Math.max(0, radio - 1)))}
                            fill="none"
                            stroke="url(#nucleo-filo)"
                            strokeWidth="1.6"
                          />
                          <path d={radios(radio, y - 15)} fill="none" stroke="oklch(0.2 0.05 210 / 0.22)" />
                        </>
                      )}
                      {enPlacas[i].map(({ pin, sitio }) => (
                        <g
                          key={pin.id}
                          data-pin={pin.id}
                          className={`${estilos.pin} ${pin.id === pinElegido ? estilos.oculto : ""}`}
                          onClick={(e) => {
                            e.stopPropagation();
                            setAviso(null);
                            onPin(pin.id);
                          }}
                          onPointerEnter={(e) => avisar(e, pin)}
                          onPointerLeave={() => setAviso(null)}
                        >
                          {/* Más grande que el dibujo, para acertar con el dedo. */}
                          <rect
                            x={sitio.x - 32}
                            y={sitio.pie - sitio.largo - 22}
                            width="64"
                            height={sitio.largo + 38}
                            fill="transparent"
                          />
                          {pin.hecho ? (
                            <Quitado x={sitio.x} pie={sitio.pie} />
                          ) : (
                            <>
                              <ellipse cx={sitio.x} cy={sitio.pie} rx="9" ry="4.5" fill={pin.color} opacity="0.28" />
                              {pin.id === llamativo && (
                                <ellipse
                                  className={estilos.late}
                                  cx={sitio.x}
                                  cy={sitio.pie}
                                  rx="9"
                                  ry="4.5"
                                  fill="none"
                                  stroke={pin.color}
                                />
                              )}
                              <g className={estilos.palo}>
                                <Palo {...sitio} color={pin.color} />
                              </g>
                            </>
                          )}
                        </g>
                      ))}
                    </g>
                  </g>
                </g>
              );
            })
            .reverse()}
          <path
            className={estilos.haz}
            style={{ "--fin": `${alto - 160}px` } as React.CSSProperties}
            d={trazo(hexagono(CENTRO, 60, RADIO + 16))}
            fill="oklch(0.78 0.13 195 / 0.07)"
            stroke="var(--accent)"
            strokeWidth="1.5"
          />
        </g>

        {placas.map((placa, i) => {
          const y = alturas[i];
          const x = CENTRO + RADIO;
          const activa = i === puesto;
          const nota = placa.nota === null ? "sin medir" : `${Math.round(placa.nota)} de 100`;
          return (
            <g
              key={placa.id}
              role="button"
              tabIndex={0}
              aria-pressed={activa}
              aria-label={`${placa.nombre}: ${nota}, ${problemas(placa.pines.filter((p) => !p.hecho).length)}`}
              className={[
                estilos.etiqueta,
                activa ? estilos.activa : "",
                puesto !== -1 && !activa ? estilos.apagada : "",
                senalada === placa.id ? estilos.senalada : "",
              ].join(" ")}
              onFocus={() => setSenalada(placa.id)}
              onBlur={() => setSenalada(null)}
              onKeyDown={(e) => {
                if (e.key !== "Enter" && e.key !== " ") return;
                e.preventDefault();
                onPlaca(placa.id);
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

        {elegido && (
          <Elegido
            // Otra pieza al cambiar de pin o al quitarlo: la línea se vuelve a trazar.
            key={`${elegido.pin.id}-${elegido.pin.hecho}`}
            {...elegido}
            vuela={elegido.pin.hecho && reciente === elegido.pin.id}
            texto={texto}
          />
        )}
      </svg>
      {aviso && (
        <div aria-hidden="true" className={estilos.aviso} style={{ left: aviso.x, top: aviso.y }}>
          {aviso.pin.titulo}
          {aviso.pin.hecho ? (
            <span> arreglado</span>
          ) : (
            aviso.pin.puntos !== null && aviso.pin.puntos > 0.05 && <span> +{unDecimal.format(aviso.pin.puntos)}</span>
          )}
        </div>
      )}
    </>
  );
}
