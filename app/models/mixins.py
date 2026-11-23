# app/models/mixins.py
from app import db
from app.models.currency import Currency


class CurrencyMixin:
    """Mixin para agregar soporte de moneda a cualquier modelo."""

    currency_code = db.Column(
        db.String(3),
        db.ForeignKey('currencies.code', ondelete='SET NULL'),
        nullable=True,
        comment='Moneda original del monto (ISO 4217)'
    )

    def get_currency(self):
        """Retorna el objeto Currency asociado o None."""
        if self.currency_code:
            return Currency.query.filter_by(code=self.currency_code).first()
        return None

    def get_formatted_amount(self, amount_field, **kwargs):
        """
        Helper para formatear un campo de monto específico usando la moneda del registro.

        Args:
            amount_field: El valor numérico a formatear (ej. self.unit_price)
            **kwargs: Argumentos adicionales para format_amount (decimal_places, etc.)

        Returns:
            str: Monto formateado con la moneda correspondiente.
        """
        from app.utils.currency_utils import format_amount
        return format_amount(amount_field, currency=self.currency_code, **kwargs)