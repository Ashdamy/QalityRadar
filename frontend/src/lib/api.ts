/**
 * Typed API client for the QalitiRadar backend.
 *
 * Infrastructure only: this file exposes typed request helpers for the
 * endpoints documented for the backend. It intentionally contains no UI,
 * routing, or state-management logic.
 */

import { haySesion } from "@/lib/auth";

const API_BASE_URL =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export interface RegisterResponse {
  id: string;
  email: string;
}

export interface TokenResponse {
  // Ausentes cuando la sesión viaja en cookies, que es siempre desde aquí.
  // El servidor los pone en cookies httpOnly; el navegador no los ve.
  access_token?: string | null;
  token_type: "bearer";
  refresh_token?: string | null;
}

export interface Repository {
  id: string;
  name: string;
  full_name: string;
  is_private: boolean;
  last_analyzed_at: string | null;
}

export interface GithubAuthorizationUrlResponse {
  authorization_url: string;
}

/**
 * Error thrown for any non-2xx response from the backend. Carries the HTTP
 * status code and, when the backend provided one, its `detail` message.
 */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function parseErrorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as { detail?: unknown };
    if (typeof body?.detail === "string" && body.detail.length > 0) {
      return body.detail;
    }
  } catch {
    // Response body was not JSON (or was empty) — fall back below.
  }
  return `Request failed with status ${response.status}`;
}

/**
 * Renueva la sesión. El token de refresco viaja en una cookie httpOnly, así
 * que aquí no hay nada que mandar ni que guardar: el servidor lee la cookie,
 * rota los tokens y devuelve cookies nuevas.
 *
 * A propósito no devuelve tokens: si lo hiciera, un XSS podría llamar a este
 * endpoint —el navegador adjunta la cookie por él— y leerlos de la respuesta,
 * y las cookies httpOnly no habrían servido de nada.
 *
 * Devuelve si la sesión sigue viva; si no, quien llame debe tratar el 401
 * como sesión terminada.
 */
async function renovarAcceso(): Promise<boolean> {
  if (!haySesion()) return false;

  const response = await fetch(`${API_BASE_URL}/api/auth/refresh`, {
    method: "POST",
    credentials: "include",
  });
  return response.ok;
}

/**
 * Varias peticiones en vuelo al caducar el token pedirían cada una su
 * renovación. Se comparte la misma promesa para que solo salga una.
 */
let renovacionEnCurso: Promise<boolean> | null = null;

function renovarAccesoUnaVez(): Promise<boolean> {
  if (!renovacionEnCurso) {
    renovacionEnCurso = renovarAcceso().finally(() => {
      renovacionEnCurso = null;
    });
  }
  return renovacionEnCurso;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  reintentar = true,
): Promise<T> {
  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    // Sin esto el navegador no manda las cookies de sesión: la API vive en
    // otro origen y `fetch` las omite por defecto.
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...options.headers,
    },
  });

  // El token de acceso dura poco a propósito. Antes de dar la sesión por
  // terminada se intenta renovarlo una vez, en silencio.
  if (response.status === 401 && reintentar && haySesion()) {
    if (await renovarAccesoUnaVez()) {
      return request<T>(path, options, false);
    }
  }

  if (!response.ok) {
    throw new ApiError(response.status, await parseErrorMessage(response));
  }

  // 204 no trae cuerpo, y `response.json()` sobre uno vacío lanza.
  if (response.status === 204) return undefined as T;

  return (await response.json()) as T;
}

export function register(
  email: string,
  password: string,
): Promise<RegisterResponse> {
  // Solo se llama con la casilla marcada: el formulario no deja enviar sin
  // ella, y el backend rechaza el registro si falta.
  return request<RegisterResponse>("/api/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password, accept_privacy: true }),
  });
}

export function login(email: string, password: string): Promise<TokenResponse> {
  return request<TokenResponse>("/api/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });
}

export function verifyEmail(token: string): Promise<{ email: string }> {
  return request<{ email: string }>("/api/auth/verify-email", {
    method: "POST",
    body: JSON.stringify({ token }),
  });
}

export function forgotPassword(email: string): Promise<{ detail: string }> {
  return request<{ detail: string }>("/api/auth/password/forgot", {
    method: "POST",
    body: JSON.stringify({ email }),
  });
}

export function resetPassword(token: string, password: string): Promise<void> {
  return request<void>("/api/auth/password/reset", {
    method: "POST",
    body: JSON.stringify({ token, password }),
  });
}

export function getGithubAuthorizationUrl(): Promise<GithubAuthorizationUrlResponse> {
  return request<GithubAuthorizationUrlResponse>("/api/auth/github/login");
}

export function completeGithubCallback(
  code: string,
  state: string | null,
): Promise<TokenResponse> {
  // El `state` viaja tal cual llegó de GitHub: el backend comprueba que sea
  // uno que él emitió, y así la vuelta queda atada a la ida.
  const query = new URLSearchParams({ code });
  if (state) query.set("state", state);
  return request<TokenResponse>(`/api/auth/github/callback?${query}`);
}

export function listRepositories(): Promise<Repository[]> {
  return request<Repository[]>("/api/repositories");
}

export interface AnalysisFinding {
  type: string;
  severity: "critical" | "high" | "medium" | "low" | "info";
  title: string;
  description: string;
  file_path: string | null;
  url: string | null;
  recommendation: string | null;
}

export interface Subcaracteristica {
  name: string;
  // Nulos cuando no se mide: "sin medir", nunca 0.
  earned: number | null;
  max: number | null;
  measured: boolean;
  // false en los grupos que suman puntos pero no son de la norma.
  iso: boolean;
  // De dónde sale el dato: en mantenibilidad (SonarCloud, estimado…) y donde
  // puede venir del navegador real (Lighthouse, axe-core); ausente en el resto.
  origin?: "sonarcloud" | "qalitiradar" | "estimado" | "sin_medir" | "lighthouse" | "axe-core" | null;
}

export interface ViolacionAxe {
  id: string;
  impact: "critical" | "serious" | "moderate" | "minor";
  nodes: number;
  help: string;
}

/** Medición en navegador real; llega después del análisis estático. */
export interface MedicionNavegador {
  status: "pending" | "ok" | "failed";
  reason: string | null;
  measured_at: string | null;
  lcp_ms: number | null;
  tbt_ms: number | null;
  cls: number | null;
  ratings: Partial<Record<"lcp_ms" | "tbt_ms" | "cls", "bueno" | "mejorable" | "malo">>;
  axe_violations: ViolacionAxe[];
  axe_passes: number | null;
}

export interface AnalysisDimension {
  name: string;
  score: number;
  weight: number;
  // Nulo en los análisis anteriores al desglose.
  subcharacteristics?: Subcaracteristica[] | null;
}

export interface Correspondence {
  kind: "ok" | "no_deployment" | "possible_mismatch";
  looks_related: boolean;
  confidence: string;
  reasons: string[];
  warning: string | null;
}

export interface PlanItem {
  severity: AnalysisFinding["severity"];
  origin: "codigo" | "produccion" | "discrepancia";
  title: string;
  detail: string | null;
}

/** Datos que solo existen en el modo combinado (código frente a producción). */
export interface Combined {
  repository_score: number | null;
  url_score: number | null;
  delta: number | null;
  explanation: string | null;
  recommendations: string | null;
  improvement_plan: PlanItem[];
  correspondence: Correspondence | null;
}

/** Algo que arreglar, con los puntos que suma según la rúbrica del backend. */
export interface Caso {
  title: string;
  // Nulas si valen las del arreglo.
  description: string | null;
  recommendation: string | null;
  places: string[];
}

export interface Arreglo {
  id: string;
  severity: AnalysisFinding["severity"];
  title: string;
  description: string;
  recommendation: string | null;
  // Lo que hay que escribir, cuando vale para cualquiera.
  code: string | null;
  caution: string | null;
  dimension: string;
  // Puntos de 0 a 100 por característica, sin ponderar.
  gains: Record<string, number>;
  // Arreglo sin el cual este no suma.
  requires: string | null;
  // Los casos, si reúne varios: cada uno lleva sus sitios.
  items: Caso[];
  places: string[];
  // Cuántos hallazgos graves o críticos hay detrás.
  serious_count: number;
}

export interface Analysis {
  id: string;
  status:
    | "pending"
    | "cloning"
    | "running"
    | "scoring"
    | "completed"
    | "failed"
    | "timeout"
    | "cancelled";
  overall_score: number | null;
  confidence_level: number | null;
  commit_hash: string | null;
  commit_message: string | null;
  error_message: string | null;
  summary_text: string | null;
  summary_source: string | null;
  analysis_type: string;
  // Ausente en los análisis de URL, que no parten de un repositorio.
  repository_full_name: string | null;
  dimensions: AnalysisDimension[];
  findings: AnalysisFinding[];
  combined: Combined | null;
  // Si la calidad del código solo pudo analizarse en parte del proyecto.
  coverage_notice?: string | null;
  // Comprobaciones que no se hicieron; vacío si todo fue bien.
  unchecked?: SinComprobar[];
  // Nulo mientras el análisis no haya terminado bien.
  verdict?: Veredicto | null;
  // Solo en análisis de URL con la medición en navegador activada.
  browser?: MedicionNavegador | null;
  fixes?: Arreglo[];
  // false si no se puede recalcular la nota: se listan los arreglos sin puntos.
  simulable?: boolean;
  created_at?: string | null;
  target_url?: string | null;
  // Solo para quien es dueño del análisis; nulos en un informe compartido.
  repository_id?: string | null;
  // comparable es false si no se comprobó lo mismo en los dos.
  previous?: { score: number | null; created_at: string; comparable?: boolean } | null;
}

export interface SinComprobar {
  // En el combinado, los del repositorio llevan el prefijo "codigo:".
  id: string;
  label: string;
  // Sin ella nunca se puede dar "apto".
  essential: boolean;
  detail: string;
}

export interface Veredicto {
  // "no_evaluable": terminó, pero sin nada que puntuar (no hay nota).
  nivel: "apto" | "apto_condicionado" | "no_apto" | "no_evaluable";
  etiqueta: string;
  provisional: boolean;
  motivos: string[];
  // Texto fijo: indicador interno, no certificación oficial.
  aviso: string;
}

export function startRepositoryAnalysis(repositoryId: string,
): Promise<{ analysis_id: string }> {
  return request<{ analysis_id: string }>(`/api/repositories/${repositoryId}/analyze`, {
    method: "POST",
  });
}

export function getAnalysis(analysisId: string): Promise<Analysis> {
  return request<Analysis>(`/api/analyses/${analysisId}`);
}

export interface TimelineEntry {
  id: string;
  status: string;
  overall_score: number | null;
  commit_hash: string | null;
  commit_message: string | null;
  created_at: string;
  delta: number | null;
  // false si no se comprobó lo mismo que en el último análisis.
  comparable?: boolean;
}

export interface Progress {
  total_analyses: number;
  current_score: number | null;
  best_score: number | null;
  best_score_at: string | null;
  first_score: number | null;
  total_delta: number | null;
  days_tracked: number | null;
}

export interface Change {
  dimension: string;
  previous_score: number | null;
  current_score: number | null;
  delta: number;
  description: string;
  severity: string | null;
}

export interface Comparison {
  id: string;
  analysis_1_id: string;
  analysis_2_id: string;
  previous_score: number | null;
  current_score: number | null;
  // Nulo si falta una nota o si no se comprobó lo mismo en los dos.
  score_delta: number | null;
  trend: "mejorando" | "empeorando" | "estable" | "sin_nota" | "no_comparable";
  summary_text: string | null;
  summary_source: string | null;
  improvements: Change[];
  regressions: Change[];
}

export function getTimeline(repositoryId: string): Promise<TimelineEntry[]> {
  return request<TimelineEntry[]>(`/api/repositories/${repositoryId}/timeline`);
}

export interface Benchmark {
  language: string;
  // Mientras sea true hay que decir que NO son datos reales.
  is_simulated: boolean;
  source: string;
  items: { dimension: string; label: string; score: number; reference: number; delta: number }[];
}

/** Referencia por lenguaje. `undefined` (204) si no hay análisis o referencia. */
export function getBenchmark(repositoryId: string): Promise<Benchmark | undefined> {
  return request<Benchmark | undefined>(`/api/repositories/${repositoryId}/benchmark`);
}

export function getProgress(repositoryId: string): Promise<Progress> {
  return request<Progress>(`/api/repositories/${repositoryId}/progress`);
}

export function getComparison(analysisId: string,
  otherId: string,
): Promise<Comparison> {
  return request<Comparison>(`/api/analyses/${analysisId}/comparison/${otherId}`);
}

/**
 * Descarga el informe en PDF. Se usa fetch + blob en vez de un enlace directo
 * porque un <a href> no permite reintentar la renovación si la sesión caducó.
 */
export async function downloadAnalysisReport(analysisId: string): Promise<void> {
  const pedir = () =>
    fetch(`${API_BASE_URL}/api/analyses/${analysisId}/report.pdf`, {
      credentials: "include",
    });

  let response = await pedir();
  if (response.status === 401 && (await renovarAccesoUnaVez())) {
    response = await pedir();
  }
  if (!response.ok) {
    throw new ApiError(response.status, await parseErrorMessage(response));
  }

  const blob = await response.blob();
  const nombre =
    response.headers.get("content-disposition")?.match(/filename="([^"]+)"/)?.[1] ??
    "informe-qalitiradar.pdf";

  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = nombre;
  document.body.appendChild(link);
  link.click();
  link.remove();
  // Se libera el objeto para no retener el PDF en memoria.
  URL.revokeObjectURL(url);
}

export function analyzeUrl(url: string,
  name?: string,
): Promise<{ analysis_id: string }> {
  return request<{ analysis_id: string }>("/api/apps/analyze", {
    method: "POST",
    body: JSON.stringify({ url, name }),
  });
}

export function analyzeCombined(repositoryId: string,
  url: string,
): Promise<{ analysis_id: string }> {
  return request<{ analysis_id: string }>("/api/apps/analyze-combined", {
    method: "POST",
    body: JSON.stringify({ repository_id: repositoryId, url }),
  });
}

// --- Control del analisis --------------------------------------------------

export interface AnalysisListItem {
  id: string;
  analysis_type: "repository" | "url" | "combined";
  status: string;
  target: string;
  overall_score: number | null;
  created_at: string;
}

/** Los análisis de quien pregunta, del más reciente al más antiguo. */
export function listAnalyses(limit = 20): Promise<AnalysisListItem[]> {
  return request<AnalysisListItem[]>(`/api/analyses?limit=${limit}`);
}

/** Cancela uno en marcha y devuelve el hueco de cuota. */
export async function cancelAnalysis(analysisId: string): Promise<void> {
  await request<void>(`/api/analyses/${analysisId}/cancel`, { method: "POST" });
}

/**
 * Reintenta uno que no terminó bien, reutilizando la misma fila: el enlace y
 * el identificador que ya tenías siguen valiendo.
 */
export function retryAnalysis(analysisId: string): Promise<{ analysis_id: string }> {
  return request(`/api/analyses/${analysisId}/retry`, { method: "POST" });
}

export interface Me {
  email: string;
  email_verified: boolean;
  has_password: boolean;
  github_username: string | null;
  github_connected: boolean;
  created_at: string;
}

export function getMe(): Promise<Me> {
  return request<Me>("/api/auth/me");
}

export async function changePassword(currentPassword: string, newPassword: string): Promise<void> {
  await request<TokenResponse>("/api/auth/password/change", {
    method: "POST",
    body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
  });
}

/** Cierra la sesión en todos los dispositivos, este incluido. */
export async function logoutAll(): Promise<void> {
  await request<void>("/api/auth/logout-all", { method: "POST" });
}

/** Retira el token de GitHub guardado. La identidad se conserva para poder seguir entrando. */
export async function disconnectGithub(): Promise<void> {
  await request<void>("/api/auth/github", { method: "DELETE" });
}

/** Borra la cuenta y todo lo que cuelga de ella. Irreversible. */
export async function deleteAccount(password?: string): Promise<void> {
  await request<void>("/api/auth/account", {
    method: "DELETE",
    body: JSON.stringify({ password: password ?? null }),
  });
}

// --- Insignia del README ---------------------------------------------------

export interface Badge {
  token: string;
  image_url: string;
  markdown: string;
}

/**
 * Enciende la insignia del repositorio y devuelve el markdown para pegar.
 *
 * Pedirla dos veces devuelve la misma: el token no cambia, o la insignia ya
 * pegada en un README dejaría de funcionar sin que nadie la tocara.
 */
export function createBadge(repositoryId: string): Promise<Badge> {
  return request<Badge>(`/api/repositories/${repositoryId}/badge`, { method: "POST" });
}

// --- Compartir informes ---------------------------------------------------

export interface ShareLink {
  token: string;
  expires_at: string;
}

export function shareAnalysis(analysisId: string,
  expiryDays?: number,
): Promise<ShareLink> {
  return request<ShareLink>(`/api/analyses/${analysisId}/share`, {
    method: "POST",
    body: JSON.stringify({ expiry_days: expiryDays ?? null }),
  });
}

/** Lee un informe compartido. Sin sesión: el token del enlace es la credencial. */
export function getSharedReport(shareToken: string): Promise<Analysis> {
  return request<Analysis>(`/api/reports/shared/${encodeURIComponent(shareToken)}`);
}

// --- Avisos ---------------------------------------------------------------

export interface NotificationItem {
  id: string;
  analysis_id: string;
  kind: string;
  severity: AnalysisFinding["severity"];
  title: string;
  body: string;
  read: boolean;
  created_at: string | null;
}

export interface NotificationList {
  unread_count: number;
  notifications: NotificationItem[];
}

export function listNotifications(): Promise<NotificationList> {
  return request<NotificationList>("/api/notifications");
}

export async function markAllNotificationsRead(): Promise<void> {
  await fetch(`${API_BASE_URL}/api/notifications/read-all`, {
    method: "POST",
  });
}

// --- Límites de uso -------------------------------------------------------

export interface Usage {
  last_hour: number;
  max_per_hour: number;
  last_day: number;
  max_per_day: number;
  running: number;
  max_concurrent: number;
}

export function getUsage(): Promise<Usage> {
  return request<Usage>("/api/usage");
}

// --- Seguimiento ----------------------------------------------------------

export interface MonitorItem {
  id: string;
  target_type: "repository" | "url";
  target_name: string;
  repository_id: string | null;
  app_id: string | null;
  is_active: boolean;
  interval_minutes: number;
  last_checked_at: string | null;
  last_commit_sha: string | null;
  latest_analysis_id: string | null;
  latest_score: number | null;
  latest_at: string | null;
}

export interface MonitorList {
  monitors: MonitorItem[];
  active: number;
  max_monitors: number;
  allowed_intervals: number[];
}

export function listMonitors(): Promise<MonitorList> {
  return request<MonitorList>("/api/monitors");
}

export function createMonitor(target: { repositoryId?: string; appId?: string; intervalMinutes: number },
): Promise<{ id: string; is_active: boolean }> {
  return request<{ id: string; is_active: boolean }>("/api/monitors", {
    method: "POST",
    body: JSON.stringify({
      repository_id: target.repositoryId ?? null,
      app_id: target.appId ?? null,
      interval_minutes: target.intervalMinutes,
    }),
  });
}

export async function deleteMonitor(monitorId: string): Promise<void> {
  const response = await fetch(`${API_BASE_URL}/api/monitors/${monitorId}`, {
    method: "DELETE",
  });
  if (!response.ok) {
    throw new ApiError(response.status, await parseErrorMessage(response));
  }
}

/**
 * Cierra la sesión también en el servidor. Sin esta llamada, el token de
 * refresco seguiría siendo válido 30 días aunque se borre del navegador.
 */
export async function logout(): Promise<void> {
  await fetch(`${API_BASE_URL}/api/auth/logout`, {
    method: "POST",
    credentials: "include",
  }).catch(() => {
    // Si la petición falla, la marca local se borra igual: es preferible
    // cerrar sesión aquí a dejar al usuario dentro por un fallo de red.
  });
}
