"""Strict immutable Money representation backed by Decimal."""

from decimal import Decimal, ROUND_HALF_EVEN
from typing import Union, Any
from src.errors import ImmutabilityError


class Money:
    """Strict immutable Money class backed by decimal.Decimal only."""

    __slots__ = ("_amount",)
    _amount: Decimal

    def __init__(self, value: Union[Decimal, int, str, "Money"] = 0):
        if isinstance(value, float):
            raise TypeError("Float is not permitted in Money operations")
        if isinstance(value, Money):
            dec = value._amount
        elif isinstance(value, Decimal):
            dec = value
        elif isinstance(value, (int, str)):
            dec = Decimal(str(value))
        else:
            raise TypeError(f"Invalid type for Money: {type(value).__name__}")

        quantized = dec.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)
        object.__setattr__(self, "_amount", quantized)

    @property
    def amount(self) -> Decimal:
        return self._amount

    def __setattr__(self, name: str, value: Any) -> None:
        raise ImmutabilityError("Money is immutable")

    def __delattr__(self, name: str) -> None:
        raise ImmutabilityError("Money is immutable")

    def is_zero(self) -> bool:
        return self._amount == Decimal("0.00")

    def is_positive(self) -> bool:
        return self._amount > Decimal("0.00")

    def is_negative(self) -> bool:
        return self._amount < Decimal("0.00")

    def to_json(self) -> str:
        return f"{self._amount:.2f}"

    @classmethod
    def zero(cls) -> "Money":
        return cls(0)

    @classmethod
    def from_float(cls, value: float) -> "Money":
        """Explicitly convert a float to a Decimal-backed Money object with 2 decimal places."""
        return cls(Decimal(str(round(value, 2))))

    def __add__(self, other: Any) -> "Money":
        if isinstance(other, float):
            raise TypeError("Float is not permitted in Money operations")
        if isinstance(other, Money):
            return Money(self._amount + other._amount)
        return NotImplemented

    def __radd__(self, other: Any) -> "Money":
        return self.__add__(other)

    def __sub__(self, other: Any) -> "Money":
        if isinstance(other, float):
            raise TypeError("Float is not permitted in Money operations")
        if isinstance(other, Money):
            return Money(self._amount - other._amount)
        return NotImplemented

    def __rsub__(self, other: Any) -> "Money":
        if isinstance(other, float):
            raise TypeError("Float is not permitted in Money operations")
        if isinstance(other, Money):
            return Money(other._amount - self._amount)
        return NotImplemented

    def __mul__(self, other: Any) -> "Money":
        if isinstance(other, float):
            raise TypeError("Float is not permitted in Money operations")
        if isinstance(other, Money):
            return Money(self._amount * other._amount)
        if isinstance(other, (int, Decimal, str)):
            return Money(self._amount * Decimal(str(other)))
        return NotImplemented

    def __rmul__(self, other: Any) -> "Money":
        return self.__mul__(other)

    def __truediv__(self, other: Any) -> "Money":
        if isinstance(other, float):
            raise TypeError("Float is not permitted in Money operations")
        if isinstance(other, Money):
            return Money(self._amount / other._amount)
        if isinstance(other, (int, Decimal, str)):
            return Money(self._amount / Decimal(str(other)))
        return NotImplemented

    def __neg__(self) -> "Money":
        return Money(-self._amount)

    def __abs__(self) -> "Money":
        return Money(abs(self._amount))

    def __eq__(self, other: Any) -> bool:
        if isinstance(other, Money):
            return self._amount == other._amount
        return False

    def __lt__(self, other: Any) -> bool:
        if isinstance(other, float):
            raise TypeError("Float is not permitted in Money operations")
        if not isinstance(other, Money):
            raise TypeError(f"'<' not supported between instances of 'Money' and '{type(other).__name__}'")
        return self._amount < other._amount

    def __le__(self, other: Any) -> bool:
        if isinstance(other, float):
            raise TypeError("Float is not permitted in Money operations")
        if not isinstance(other, Money):
            raise TypeError(f"'<=' not supported between instances of 'Money' and '{type(other).__name__}'")
        return self._amount <= other._amount

    def __gt__(self, other: Any) -> bool:
        if isinstance(other, float):
            raise TypeError("Float is not permitted in Money operations")
        if not isinstance(other, Money):
            raise TypeError(f"'>' not supported between instances of 'Money' and '{type(other).__name__}'")
        return self._amount > other._amount

    def __ge__(self, other: Any) -> bool:
        if isinstance(other, float):
            raise TypeError("Float is not permitted in Money operations")
        if not isinstance(other, Money):
            raise TypeError(f"'>=' not supported between instances of 'Money' and '{type(other).__name__}'")
        return self._amount >= other._amount

    def __hash__(self) -> int:
        return hash(self._amount)

    def __repr__(self) -> str:
        return f"Money('{self._amount}')"

    def __str__(self) -> str:
        return f"₹{self._amount:,.2f}"

    @classmethod
    def __get_pydantic_core_schema__(cls, source_type: Any, handler: Any) -> Any:
        from pydantic_core import core_schema

        def validate_from_input(value: Any) -> "Money":
            if isinstance(value, Money):
                return value
            if isinstance(value, float):
                raise TypeError("Float is not permitted in Money operations")
            return Money(value)

        return core_schema.no_info_plain_validator_function(
            validate_from_input,
            serialization=core_schema.plain_serializer_function_ser_schema(
                lambda v: v.to_json() if isinstance(v, Money) else str(v),
                return_schema=core_schema.str_schema(),
            ),
        )


ZERO = Money(0)
