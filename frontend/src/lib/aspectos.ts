/**
 * Qué es cada subcaracterística, en una frase. Los nombres son los que manda el
 * backend (`scoring_service`); si llega uno que no está aquí, se enseña sin
 * explicación.
 */

import type { Arreglo } from "@/lib/api";
import { splitDimensionName } from "@/lib/dimensiones";

interface Aspecto {
  // Qué se mira.
  que: string;
  // Lo que se puede decir de un repositorio cuando tiene todos los puntos.
  logro?: string;
  // Por qué no se mide nunca.
  porque?: string;
}

const REVISION_HUMANA = "Exige que una persona revise cómo funciona.";
const EN_MARCHA = "Solo se sabe con el sistema funcionando.";
const CON_PERSONAS = "Solo se sabe viendo a personas usarla.";

const ASPECTOS: Record<string, Aspecto> = {
  Modularidad: {
    que: "Si el código está repartido en partes de tamaño razonable.",
    logro: "Los archivos y las funciones tienen un tamaño razonable",
  },
  Analizabilidad: {
    que: "Si el código se lee y se entiende con facilidad.",
    logro: "El código se lee con facilidad",
  },
  Modificabilidad: {
    que: "Si se puede cambiar una parte sin romper las demás.",
    logro: "Tiene las herramientas para cambiar el código con orden",
  },
  "Capacidad de prueba": {
    que: "Si el código está preparado para probarse.",
    logro: "Tiene muchas pruebas para su tamaño",
  },
  Reusabilidad: {
    que: "Si sus piezas sirven en otros proyectos.",
    porque: "No se deduce leyendo el código.",
  },
  "Pertinencia funcional": {
    que: "Si la documentación explica qué hace el proyecto y cómo se usa.",
    logro: "La documentación explica qué hace y cómo se usa",
  },
  "Completitud funcional": {
    que: "Si quedan funciones sin implementar o tareas pendientes en el código.",
    logro: "No hay funciones sin implementar",
  },
  "Gobernanza del proyecto": {
    que: "Si tiene licencia, guía para colaborar y documentación técnica.",
    logro: "Tiene licencia, guía para colaborar y documentación técnica",
  },
  "Corrección funcional": {
    que: "Si los resultados son los correctos.",
    porque: "Solo se sabe ejecutando el programa.",
  },
  "Ausencia de fallos": {
    que: "Si hay pruebas automáticas que avisen cuando algo se rompe.",
    logro: "Tiene pruebas automáticas",
  },
  "Tolerancia a fallos": {
    que: "Si el código está preparado para cuando algo sale mal.",
    logro: "Está preparado para los errores",
  },
  Recuperabilidad: {
    que: "Si deja registro de lo que pasa y se puede volver atrás.",
    logro: "Deja registro de lo que pasa",
  },
  Disponibilidad: { que: "Si está en pie cuando se necesita.", porque: EN_MARCHA },
  Confidencialidad: {
    que: "Si protege los datos y las claves.",
    logro: "No encontramos contraseñas ni claves a la vista",
  },
  Integridad: {
    que: "Si resiste que alguien cambie lo que no debe.",
    logro: "No vimos fallos conocidos en el código ni en las dependencias",
  },
  Autenticidad: { que: "Si comprueba que cada persona es quien dice ser.", porque: REVISION_HUMANA },
  Responsabilidad: { que: "Si se puede saber quién hizo cada cosa.", porque: REVISION_HUMANA },
  "No repudio": { que: "Si queda prueba de lo que hizo cada persona.", porque: REVISION_HUMANA },
  Resistencia: { que: "Si aguanta un ataque.", porque: EN_MARCHA },
  Instalabilidad: {
    que: "Si es fácil ponerlo en marcha desde cero.",
    logro: "Es fácil ponerlo en marcha",
  },
  Adaptabilidad: {
    que: "Si se puede llevar a otro entorno sin tocar el código.",
    logro: "Se adapta a otros entornos sin tocar el código",
  },
  "Automatización (CI/CD)": {
    que: "Si los cambios se comprueban solos.",
    logro: "Los cambios se comprueban solos",
  },
  Escalabilidad: { que: "Si aguanta más carga.", porque: EN_MARCHA },
  Reemplazabilidad: {
    que: "Si puede sustituir a otro programa parecido.",
    porque: "Depende de qué programa se quiera cambiar.",
  },
  "Comportamiento temporal": { que: "Cuánto tarda la página en responder y en dibujarse." },
  "Utilización de recursos": { que: "Cuánto pesa la página y si aprovecha la caché y la compresión." },
  Capacidad: { que: "Cuántas visitas aguanta a la vez.", porque: "Exige una prueba de carga." },
  "Perceptible (WCAG)": { que: "Si el contenido se puede ampliar y también se entiende sin ver la pantalla." },
  "Operable (WCAG)": { que: "Si se maneja con el teclado y los formularios y enlaces dicen para qué son." },
  "Estructura navegable (WCAG)": { que: "Si los encabezados y las zonas de la página están en orden." },
  "Sin violaciones graves (axe-core)": { que: "Si hay barreras de accesibilidad graves." },
  "Reglas superadas (axe-core)": { que: "Cuántas reglas de accesibilidad cumple." },
  Interoperabilidad: { que: "Si otros programas pueden leer bien la página." },
  "Adaptación a dispositivos": { que: "Si la página se ve bien en el móvil." },
  "Tecnología vigente": { que: "Si usa tecnología actual." },
  Coexistencia: { que: "Si convive con otros programas sin estorbarse.", porque: EN_MARCHA },
  "Reconocibilidad de la adecuación": { que: "Si se entiende enseguida de qué trata la página." },
  Autodescriptividad: { que: "Si la página se explica sola." },
  Aprendizaje: { que: "Si se aprende a usar pronto.", porque: CON_PERSONAS },
  Operabilidad: { que: "Si es cómoda de manejar.", porque: CON_PERSONAS },
  "Protección frente a errores del usuario": {
    que: "Si ayuda a no equivocarse y a corregirlo.",
    porque: CON_PERSONAS,
  },
  "Compromiso del usuario": { que: "Si invita a seguir usándola.", porque: CON_PERSONAS },
  "Asistencia al usuario": { que: "Si ayuda a quien lo necesita.", porque: CON_PERSONAS },
};

export function aspecto(nombre: string): Aspecto | undefined {
  return ASPECTOS[nombre];
}

// En qué parte de la nota se queda el hueco si no se hizo una comprobación.
// Son los `id` de `comprobaciones.py`.
const DEJA_EN_EL_AIRE: Record<string, string[]> = {
  structure: ["Modularidad"],
  code_quality: ["Analizabilidad", "Modificabilidad", "Capacidad de prueba"],
  documentation: ["Pertinencia funcional"],
  completeness: ["Completitud funcional"],
  tests: ["Ausencia de fallos"],
  error_handling: ["Tolerancia a fallos", "Recuperabilidad"],
  security_basics: ["Confidencialidad"],
  secrets_scan: ["Confidencialidad"],
  code_patterns: ["Integridad"],
  dependencies: ["Integridad"],
  third_party_code: ["Integridad"],
  unreadable_code: ["Analizabilidad", "Modificabilidad", "Tolerancia a fallos"],
  portability: ["Instalabilidad", "Adaptabilidad"],
};

export function aspectosAfectados(comprobacion: string): string[] {
  return DEJA_EN_EL_AIRE[comprobacion.replace("codigo:", "")] ?? [];
}

// De qué parte habla cada problema del código, sume o no puntos. Son los `id`
// de las reglas de `arreglos.py`.
const HABLA_DE: Record<string, string[]> = {
  secretos: ["Confidencialidad"],
  "secretos-de-prueba": ["Confidencialidad"],
  "archivos-de-credenciales": ["Confidencialidad"],
  credenciales: ["Confidencialidad"],
  "gitignore-env": ["Confidencialidad"],
  "fallos-de-codigo": ["Integridad"],
  "posibles-fallos": ["Integridad"],
  eval: ["Integridad"],
  sql: ["Integridad"],
  vulnerabilidades: ["Integridad"],
  "vulnerabilidades-de-desarrollo": ["Integridad"],
  "sin-fijar": ["Integridad"],
  lockfile: ["Integridad", "Instalabilidad"],
  "sin-tests": ["Ausencia de fallos", "Capacidad de prueba"],
  "pocos-tests": ["Ausencia de fallos", "Capacidad de prueba"],
  "errores-en-silencio": ["Tolerancia a fallos"],
  "except-sin-tipo": ["Tolerancia a fallos"],
  "sin-manejo-de-errores": ["Tolerancia a fallos"],
  "sin-registro": ["Recuperabilidad"],
  "cobertura-parcial": ["Analizabilidad", "Modificabilidad"],
  "funciones-largas": ["Modularidad"],
  "archivo-grande": ["Modularidad"],
  "media-de-archivos": ["Modularidad"],
  anidamiento: ["Analizabilidad"],
  comentarios: ["Analizabilidad"],
  duplicados: ["Modificabilidad"],
  gitignore: ["Modificabilidad"],
  linter: ["Modificabilidad"],
  "rutas-absolutas": ["Adaptabilidad"],
  contenedor: ["Instalabilidad"],
  "sin-ci": ["Automatización (CI/CD)"],
  "ci-sin-tests": ["Automatización (CI/CD)"],
  "sin-readme": ["Pertinencia funcional"],
  "readme-breve": ["Pertinencia funcional"],
  licencia: ["Gobernanza del proyecto"],
  pendientes: ["Completitud funcional"],
  "sin-implementar": ["Completitud funcional"],
};

/**
 * Los problemas que hablan de una parte, para no felicitar por algo que un pin
 * desmiente. De uno que no esté en la lista no se sabe: en el código se cuenta
 * en todas las partes de su característica.
 */
export function problemasDe(parte: string, caracteristica: string, arreglos: Arreglo[]): Arreglo[] {
  return arreglos.filter((a) => {
    const partes = HABLA_DE[a.id.replace("codigo:", "")];
    if (partes) return partes.includes(parte);
    return a.dimension === caracteristica && splitDimensionName(a.id).origin !== "produccion";
  });
}
