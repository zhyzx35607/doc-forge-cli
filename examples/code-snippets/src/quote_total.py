from decimal import Decimal, ROUND_HALF_UP


def calculate_total(unit_price: Decimal, quantity: int, tax_rate: Decimal) -> Decimal:
    if unit_price < 0:
        raise ValueError("unit_price must not be negative")
    if quantity < 1:
        raise ValueError("quantity must be positive")
    if not Decimal("0") <= tax_rate <= Decimal("1"):
        raise ValueError("tax_rate must be between 0 and 1")

    total = unit_price * quantity * (Decimal("1") + tax_rate)
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def main() -> None:
    total = calculate_total(Decimal("12.50"), quantity=3, tax_rate=Decimal("0.06"))
    print(f"含税合计：{total:.2f} 元")


if __name__ == "__main__":
    main()
