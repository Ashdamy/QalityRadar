"""Cierra los analisis que se quedaron a medias.

Si el worker se cae, se reinicia o Celery lo corta al llegar al tiempo maximo,
el proceso muere sin poder escribir nada: la fila se queda en "analizando" para
siempre y el usuario ni lo ve terminar ni puede reintentarlo.

Aqui se cierran como `timeout`, que la interfaz ya sabe explicar y desde el que
se puede reintentar sin gastar cuota.
"""

from datetime import datetime, timedelta, timezone

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.models.analysis import Analysis
from app.services.rate_limit_service import RUNNING_TTL_SECONDS, has_reservation, release

EN_PROCESO = ("cloning", "running", "scoring")

# Por encima del corte duro de Celery (10 minutos, 20 el combinado): pasado
# esto ya no puede quedar nadie trabajando en el.
MAX_MINUTES = 15
MAX_MINUTES_COMBINED = 25

MENSAJE = "El análisis se interrumpió antes de terminar. Puedes volver a intentarlo."


def close_stuck_analyses(db: Session) -> int:
    """Cierra los colgados y devuelve su hueco. Devuelve cuantos eran."""
    ahora = datetime.now(timezone.utc)
    colgados = [
        *db.scalars(
            select(Analysis).where(
                Analysis.status.in_(EN_PROCESO),
                or_(
                    Analysis.started_at < ahora - timedelta(minutes=MAX_MINUTES_COMBINED),
                    (Analysis.analysis_type != "combined")
                    & (Analysis.started_at < ahora - timedelta(minutes=MAX_MINUTES)),
                ),
            )
        ),
        # En cola la fecha no basta: un reintento conserva la de creacion. Lo
        # que dice si sigue esperando es su reserva, que se toma al encolar.
        *(
            analisis
            for analisis in db.scalars(
                select(Analysis).where(
                    Analysis.status == "pending",
                    Analysis.created_at < ahora - timedelta(seconds=RUNNING_TTL_SECONDS),
                )
            )
            if not has_reservation(str(analisis.id))
        ),
    ]

    for analisis in colgados:
        analisis.status = "timeout"
        analisis.error_message = MENSAJE
        analisis.completed_at = ahora
    db.commit()

    for analisis in colgados:
        release(analisis.user_id, str(analisis.id))
    return len(colgados)
