from datetime import date, datetime, timezone
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from operaciones.services.billing_execution_week import update_billing_execution_date


class BillingExecutionWeekTests(TestCase):
    def make_session(self, *snapshots):
        session = Mock(semana_pago_proyectada="2026-W44", semana_pago_real="2026-W48")
        snapshots_query = session.pay_week_snapshots.select_for_update.return_value
        snapshots_query.filter.return_value.exclude.return_value.order_by.return_value = snapshots
        return session

    def make_snapshot(self, status="pending", payment_id=None, paid_at=None):
        return SimpleNamespace(
            payment_status=status,
            weekly_payment_id=payment_id,
            paid_at=paid_at,
            payment_weeks=4,
            semana_base="2026-W44",
            semana_resultado="2026-W48",
        )

    @patch("operaciones.services.billing_execution_week.timezone.now")
    def test_rebases_only_unlinked_pending_lines(self, now):
        pending = self.make_snapshot()
        protected = (
            self.make_snapshot("paid"),
            self.make_snapshot(paid_at=datetime(2026, 11, 25, tzinfo=timezone.utc)),
            self.make_snapshot(payment_id=10),
            self.make_snapshot("queued"),
            self.make_snapshot("reopened"),
        )
        session = self.make_session(pending, *protected)
        execution_at = datetime(2026, 12, 4, tzinfo=timezone.utc)

        update_billing_execution_date(session, execution_at, execution_at.date())

        self.assertEqual(session.creado_en, execution_at)
        self.assertEqual(session.semana_pago_proyectada, "2026-W49")
        self.assertEqual(pending.semana_base, "2026-W49")
        self.assertEqual(pending.semana_resultado, "2026-W53")
        self.assertEqual(session.semana_pago_real, "2026-W53")
        for snapshot in protected:
            self.assertEqual(snapshot.semana_base, "2026-W44")
            self.assertEqual(snapshot.semana_resultado, "2026-W48")
        session.pay_week_snapshots.bulk_update.assert_called_once_with(
            [pending], ["semana_base", "semana_resultado", "updated_at"]
        )

    @patch("operaciones.services.billing_execution_week.timezone.now")
    def test_rollover_can_cross_iso_year(self, now):
        snapshot = self.make_snapshot()
        session = self.make_session(snapshot)
        execution_at = datetime(2026, 12, 7, tzinfo=timezone.utc)

        update_billing_execution_date(session, execution_at, execution_at.date())

        self.assertEqual(snapshot.semana_base, "2026-W50")
        self.assertEqual(snapshot.semana_resultado, "2027-W01")

    def test_move_within_same_week_only_changes_date(self):
        session = self.make_session()
        execution_at = datetime(2026, 10, 30, tzinfo=timezone.utc)

        update_billing_execution_date(session, execution_at, date(2026, 10, 30))

        session.save.assert_called_once_with(update_fields=["creado_en"])
        session.pay_week_snapshots.select_for_update.assert_not_called()
