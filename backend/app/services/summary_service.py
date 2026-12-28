"""Resumen ejecutivo de una comparacion entre analisis.

Decision de MVP acordada: Hugging Face con **plantilla de respaldo** si la API
falla, tarda demasiado o no hay clave configurada.

El respaldo no es un parche: es el camino normal cuando no hay clave, y
produce un resumen correcto y util con los mismos datos. Nunca se devuelve un
texto vacio ni un error al usuario por no poder llamar al modelo.

Nota sobre el endpoint: Hugging Face retiro `api-inference.huggingface.co`
(el dominio ya ni siquiera resuelve) y lo sustituyo por un router compatible
con la API de OpenAI. Ademas, no todos los modelos estan disponibles ahi;
Mistral-7B-Instruct, que estaba en el plan original, ya no lo esta.

Al modelo se le envian solo cifras y titulos de hallazgos. Nunca sale codigo
del usuario hacia un tercero.
"""

import httpx

from app.services import iso25010
from app.services.scoring_service import HEALTH_INDICATORS
from app.utils.direcciones import sin_consulta

HF_URL = "https://router.huggingface.co/v1/chat/completions"
HF_MODEL = "meta-llama/Llama-3.1-8B-Instruct"
HF_TIMEOUT_SECONDS = 45

# Por debajo de esto el modelo no ha dicho nada util y sale mejor la plantilla.
MIN_USEFUL_SUMMARY_CHARS = 80


def build_summary(
    *,
    repository_name: str,
    previous_score: float,
    current_score: float,
    days_between: int | None,
    improvements: list[str],
    regressions: list[str],
    api_key: str | None = None,
) -> tuple[str, str]:
    """Devuelve (texto, origen), donde origen es 'modelo' o 'plantilla'."""
    if api_key:
        texto = _try_model(
            repository_name=repository_name,
            previous_score=previous_score,
            current_score=current_score,
            days_between=days_between,
            improvements=improvements,
            regressions=regressions,
            api_key=api_key,
        )
        if texto:
            return texto, "modelo"

    return (
        _from_template(
            previous_score=previous_score,
            current_score=current_score,
            days_between=days_between,
            improvements=improvements,
            regressions=regressions,
        ),
        "plantilla",
    )


def _from_template(
    *,
    previous_score: float,
    current_score: float,
    days_between: int | None,
    improvements: list[str],
    regressions: list[str],
) -> str:
    delta = round(current_score - previous_score, 1)
    periodo = f" en {days_between} dias" if days_between else ""

    if delta > 0:
        apertura = f"El proyecto ha mejorado {abs(delta):g} puntos{periodo}, de {previous_score:g} a {current_score:g}."
    elif delta < 0:
        apertura = f"El proyecto ha retrocedido {abs(delta):g} puntos{periodo}, de {previous_score:g} a {current_score:g}."
    else:
        apertura = f"La puntuación se mantiene en {current_score:g}{periodo}."

    partes = [apertura]

    if improvements:
        partes.append("Lo que mejoró: " + "; ".join(_sin_punto(m) for m in improvements[:3]) + ".")
    if regressions:
        partes.append("Lo que empeoró: " + "; ".join(_sin_punto(r) for r in regressions[:3]) + ".")

    if regressions:
        partes.append(f"Prioridad para el próximo sprint: corregir {_sin_punto(regressions[0]).lower()}.")
    elif improvements:
        partes.append("No hay regresiones: conviene sostener el ritmo actual.")
    else:
        partes.append("No se detectaron cambios relevantes entre ambos análisis.")

    return " ".join(partes)


def _sin_punto(texto: str) -> str:
    return texto.strip().rstrip(".")


def _try_model(
    *,
    repository_name: str,
    previous_score: float,
    current_score: float,
    days_between: int | None,
    improvements: list[str],
    regressions: list[str],
    api_key: str,
) -> str | None:
    mejoras = "\n".join(f"- {m}" for m in improvements[:6]) or "- ninguna"
    regresiones = "\n".join(f"- {r}" for r in regressions[:6]) or "- ninguna"
    periodo = f"{days_between} dias" if days_between else "un periodo no determinado"

    prompt = (
        f"Proyecto: {repository_name}\n"
        f"Puntuación anterior: {previous_score:g}/100\n"
        f"Puntuación actual: {current_score:g}/100\n"
        f"Periodo entre análisis: {periodo}\n\n"
        f"Aspectos que mejoraron:\n{mejoras}\n\n"
        f"Aspectos que empeoraron (todos son defectos):\n{regresiones}\n\n"
        "Redacta el resumen ejecutivo."
    )

    try:
        respuesta = httpx.post(
            HF_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": HF_MODEL,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Eres un consultor técnico. Escribes en español un resumen ejecutivo "
                            "de máximo cinco frases sobre la evolución de la calidad de un "
                            "proyecto de software. Incluyes: el cambio neto, lo más relevante que "
                            "mejoró, lo que empeoró, y una única recomendación prioritaria para el "
                            "próximo sprint. Tono profesional pero accesible. "
                            "Los hallazgos y las regresiones que se te facilitan son SIEMPRE defectos: cada uno describe algo que falta o está mal. Nunca los presentes como aspectos positivos, virtudes ni puntos fuertes. "
                            "No inventas ningún "
                            "dato que no aparezca en la información facilitada. Respondes solo con "
                            "el resumen, sin encabezados ni viñetas."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": 320,
                "temperature": 0.3,
            },
            timeout=HF_TIMEOUT_SECONDS,
        )
        respuesta.raise_for_status()
        datos = respuesta.json()
        texto = (datos["choices"][0]["message"]["content"] or "").strip()
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        # Cualquier fallo cae a la plantilla: mejor un resumen correcto hecho
        # con los mismos datos que un error en la cara del usuario.
        return None

    return texto if len(texto) >= MIN_USEFUL_SUMMARY_CHARS else None


# --- Resumen de un analisis individual --------------------------------------

# En minuscula porque van en medio de una frase ("lo mas solido es la ...").
DIMENSION_LABELS = {clave: etiqueta.lower() for clave, etiqueta in iso25010.DIMENSION_LABELS.items()}

SEVERITY_LABELS = {
    "critical": "criticos",
    "high": "graves",
    "medium": "medios",
    "low": "leves",
    "info": "informativos",
}


def frase_sin_comprobar(nombres: list[str] | None) -> str:
    return f" Quedó sin comprobar: {', '.join(nombres).lower()}." if nombres else ""


def build_analysis_summary(
    *,
    target_name: str,
    is_url: bool,
    overall_score: float,
    dimensions: list[tuple[str, float]],
    findings: list[tuple[str, str]],
    api_key: str | None = None,
    unchecked: list[str] | None = None,
) -> tuple[str, str]:
    """Resumen en prosa de un analisis suelto.

    `dimensions` son pares (nombre, puntuacion) y `findings` pares
    (gravedad, titulo). `unchecked` son los nombres de lo que no se comprobo.
    Devuelve (texto, origen).
    """
    # Se anade aqui y no se le pide al modelo: que falte no puede depender de
    # que se acuerde de contarlo.
    aviso = frase_sin_comprobar(unchecked)
    # Lo que no entra en la nota tampoco entra en el resumen: si no, "lo mas
    # solido" de casi cualquier proyecto popular seria su numero de estrellas.
    dimensions = [(n, s) for n, s in dimensions if n not in HEALTH_INDICATORS]
    if api_key:
        texto = _try_analysis_model(
            target_name=target_name,
            is_url=is_url,
            overall_score=overall_score,
            dimensions=dimensions,
            findings=findings,
            api_key=api_key,
        )
        if texto:
            return texto + aviso, "modelo"

    return (
        _analysis_template(
            is_url=is_url,
            overall_score=overall_score,
            dimensions=dimensions,
            findings=findings,
        )
        + aviso,
        "plantilla",
    )


def _analysis_template(
    *,
    is_url: bool,
    overall_score: float,
    dimensions: list[tuple[str, float]],
    findings: list[tuple[str, str]],
) -> str:
    sujeto = "La aplicación" if is_url else "El proyecto"
    if overall_score >= 80:
        valoracion = "está en buen estado"
    elif overall_score >= 50:
        valoracion = "tiene margen de mejora"
    else:
        valoracion = "presenta carencias importantes"

    partes = [f"{sujeto} obtiene {overall_score:g} sobre 100 y {valoracion}."]

    ordenadas = sorted(dimensions, key=lambda par: par[1])
    if ordenadas:
        peor, peor_nota = ordenadas[0]
        mejor, mejor_nota = ordenadas[-1]
        partes.append(
            f"Lo más sólido es la {DIMENSION_LABELS.get(mejor, mejor)} ({mejor_nota:g}/100); "
            f"lo más débil, la {DIMENSION_LABELS.get(peor, peor)} ({peor_nota:g}/100)."
        )

    graves = [t for s, t in findings if s in ("critical", "high")]
    if graves:
        partes.append(
            f"Hay {len(graves)} hallazgo(s) graves o críticos. "
            f"El primero a resolver: {graves[0].rstrip('.')}."
        )
    elif findings:
        partes.append(
            f"No hay hallazgos graves; los {len(findings)} detectados son de gravedad media o menor."
        )
    else:
        partes.append("No se detectó ningún problema en las dimensiones analizadas.")

    return " ".join(partes)


def _try_analysis_model(
    *,
    target_name: str,
    is_url: bool,
    overall_score: float,
    dimensions: list[tuple[str, float]],
    findings: list[tuple[str, str]],
    api_key: str,
) -> str | None:
    lineas_dim = "\n".join(
        f"- {DIMENSION_LABELS.get(n, n)}: {v:g}/100"
        for n, v in sorted(dimensions, key=lambda par: -par[1])
    ) or "- ninguna"
    lineas_hall = "\n".join(
        f"- [{SEVERITY_LABELS.get(s, s)}] {t}" for s, t in findings[:10]
    ) or "- ninguno"

    tipo = "una aplicación web desplegada" if is_url else "un repositorio de código"
    prompt = (
        f"Objetivo analizado: {target_name} ({tipo})\n"
        f"Puntuación global: {overall_score:g}/100\n\n"
        f"Puntuación por dimensión:\n{lineas_dim}\n\n"
        f"Problemas detectados (todos son defectos):\n{lineas_hall}\n\n"
        "Redacta el resumen ejecutivo."
    )

    try:
        respuesta = httpx.post(
            HF_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": HF_MODEL,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Eres un consultor técnico. Escribes en español un resumen ejecutivo "
                            "de máximo cuatro frases sobre la calidad de un software analizado. "
                            "Explicas que significa la puntuación, señalas la dimensión más fuerte "
                            "y la más débil, y terminas con la acción más prioritaria. Tono "
                            "profesional pero accesible. "
                            "Los hallazgos y las regresiones que se te facilitan son SIEMPRE defectos: cada uno describe algo que falta o está mal. Nunca los presentes como aspectos positivos, virtudes ni puntos fuertes. "
                            "No inventas ningún dato que no aparezca "
                            "en la información facilitada, y no afirmas que sea una certificación. "
                            "Respondes solo con el resumen, sin encabezados ni viñetas."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": 280,
                "temperature": 0.3,
            },
            timeout=HF_TIMEOUT_SECONDS,
        )
        respuesta.raise_for_status()
        texto = (respuesta.json()["choices"][0]["message"]["content"] or "").strip()
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return None

    return texto if len(texto) >= MIN_USEFUL_SUMMARY_CHARS else None


# --- Resumen de un analisis combinado ---------------------------------------


def build_combined_summary(
    *,
    repository_name: str,
    url: str,
    repo_score: float,
    url_score: float,
    consolidated_score: float,
    discrepancy_explanation: str | None,
    plan: list[tuple[str, str]],
    api_key: str | None = None,
) -> tuple[str, str]:
    """Resumen del contraste entre codigo y produccion."""
    if api_key:
        texto = _try_combined_model(
            repository_name=repository_name,
            url=url,
            repo_score=repo_score,
            url_score=url_score,
            consolidated_score=consolidated_score,
            discrepancy_explanation=discrepancy_explanation,
            plan=plan,
            api_key=api_key,
        )
        if texto:
            return texto, "modelo"

    return (
        _combined_template(
            repo_score=repo_score,
            url_score=url_score,
            consolidated_score=consolidated_score,
            discrepancy_explanation=discrepancy_explanation,
            plan=plan,
        ),
        "plantilla",
    )


def _combined_template(
    *,
    repo_score: float,
    url_score: float,
    consolidated_score: float,
    discrepancy_explanation: str | None,
    plan: list[tuple[str, str]],
) -> str:
    partes = [
        f"El proyecto obtiene una puntuación consolidada de {consolidated_score:g}/100, "
        f"con {repo_score:g} en el código y {url_score:g} en producción."
    ]

    if discrepancy_explanation:
        partes.append(discrepancy_explanation)
    else:
        partes.append(
            "Ambas notas son coherentes entre sí: lo que hay en el repositorio se corresponde "
            "con lo que llega al usuario final."
        )

    if plan:
        partes.append(f"La acción más prioritaria es: {plan[0][1].rstrip('.')}.")

    return " ".join(partes)


def _try_combined_model(
    *,
    repository_name: str,
    url: str,
    repo_score: float,
    url_score: float,
    consolidated_score: float,
    discrepancy_explanation: str | None,
    plan: list[tuple[str, str]],
    api_key: str,
) -> str | None:
    lineas_plan = "\n".join(
        f"- [{SEVERITY_LABELS.get(s, s)}] {t}" for s, t in plan[:6]
    ) or "- ninguna"
    brecha = discrepancy_explanation or "No hay una discrepancia significativa entre ambas notas."

    prompt = (
        f"Repositorio: {repository_name}\n"
        f"Aplicación desplegada: {sin_consulta(url)}\n\n"
        f"Puntuación del código: {repo_score:g}/100\n"
        f"Puntuación en producción: {url_score:g}/100\n"
        f"Puntuación consolidada: {consolidated_score:g}/100\n\n"
        f"Análisis de la brecha:\n{brecha}\n\n"
        f"Plan de mejora priorizado (cada punto es un defecto a corregir):\n{lineas_plan}\n\n"
        "Redacta el resumen ejecutivo."
    )

    try:
        respuesta = httpx.post(
            HF_URL,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": HF_MODEL,
                "messages": [
                    {
                        "role": "system",
                        "content": (
                            "Eres un consultor técnico. Escribes en español un resumen ejecutivo "
                            "de máximo cinco frases comparando la calidad del código de un "
                            "proyecto con la de su aplicación ya desplegada. Explicas que "
                            "significa la diferencia entre ambas notas y a qué se debe, y "
                            "terminas con la acción más prioritaria. Tono profesional pero "
                            "accesible. "
                            "Los hallazgos y las regresiones que se te facilitan son SIEMPRE defectos: cada uno describe algo que falta o está mal. Nunca los presentes como aspectos positivos, virtudes ni puntos fuertes. "
                            "No inventas ningún dato que no aparezca en la información "
                            "facilitada. Respondes solo con el resumen, sin encabezados ni "
                            "vinetas."
                        ),
                    },
                    {"role": "user", "content": prompt},
                ],
                "max_tokens": 320,
                "temperature": 0.3,
            },
            timeout=HF_TIMEOUT_SECONDS,
        )
        respuesta.raise_for_status()
        texto = (respuesta.json()["choices"][0]["message"]["content"] or "").strip()
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return None

    return texto if len(texto) >= MIN_USEFUL_SUMMARY_CHARS else None
