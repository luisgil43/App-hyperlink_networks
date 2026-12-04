from datetime import date, timedelta

from django.utils import timezone


def _week_label(value):
    year, week, _ = value.isocalendar()
    return f"{year:04d}-W{week:02d}"


def update_billing_execution_date(session, execution_at, execution_date):
    """Move a locked Real Plan Billing within the caller's transaction."""
    year, week, _ = execution_date.isocalendar()
    execution_week = _week_label(execution_date)
    session.creado_en = execution_at

    if session.semana_pago_proyectada == execution_week:
        session.save(update_fields=["creado_en"])
        return

    session.semana_pago_proyectada = execution_week
    update_fields = ["creado_en", "semana_pago_proyectada"]
    monday = date.fromisocalendar(year, week, 1)
    snapshots = list(
        session.pay_week_snapshots.select_for_update()
        .filter(is_adjustment=False, adjustment_of__isnull=True)
        .exclude(payment_status__in=("adjustment_pending", "adjustment_paid"))
        .order_by("pk")
    )
    changed = []
    for snapshot in snapshots:
        if (
            snapshot.payment_status != "pending"
            or snapshot.paid_at is not None
            or snapshot.weekly_payment_id is not None
        ):
            continue

        result = _week_label(monday + timedelta(weeks=snapshot.payment_weeks))
        if (snapshot.semana_base, snapshot.semana_resultado) != (execution_week, result):
            snapshot.semana_base = execution_week
            snapshot.semana_resultado = result
            changed.append(snapshot)

    if changed:
        now = timezone.now()
        for snapshot in changed:
            snapshot.updated_at = now
        session.pay_week_snapshots.bulk_update(
            changed, ["semana_base", "semana_resultado", "updated_at"]
        )
        session.semana_pago_real = max(snapshot.semana_resultado for snapshot in snapshots)
        update_fields.append("semana_pago_real")

    session.save(update_fields=update_fields)
