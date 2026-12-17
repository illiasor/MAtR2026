"""Тексти сповіщень (українською). Повертають (title, body) у plain-text."""

from datetime import date

def _when(days: int) -> str:
    if days <= 0:
        return "сьогодні"
    if days == 1:
        return "завтра"
    return f"через {days} дн."

def _money(amount: float, currency: str) -> str:
    return f"{amount:,.2f} {currency}".replace(",", " ")

def payment_due(title: str, price: float, currency: str, pay_date: date, days: int) -> tuple[str, str]:
    head = f"Скоро списання: {title}"
    body = (
        f"Підписка «{title}» буде списана {_when(days)} ({pay_date:%d.%m.%Y}).\n"
        f"Сума: {_money(price, currency)}.\n"
        "Якщо вже оплатили — позначте це в застосунку, і нагадувань більше не буде."
    )
    return head, body

def limit_exceeded(limit: float, spending: float, exceeded_by: float) -> tuple[str, str]:
    return (
        "Перевищено місячний ліміт витрат",
        f"Ваші витрати на підписки: {_money(spending, 'UAH')} при ліміті {_money(limit, 'UAH')}.\n"
        f"Перевищення: {_money(exceeded_by, 'UAH')}.\n"
        "Перегляньте підписки та призупиніть зайві.",
    )

def limit_threshold(limit: float, spending: float, threshold: float) -> tuple[str, str]:
    percent = spending / limit * 100 if limit else 0
    return (
        f"Ви використали {percent:.0f}% місячного ліміту",
        f"Витрати на підписки: {_money(spending, 'UAH')} з {_money(limit, 'UAH')} "
        f"(поріг сповіщення — {threshold:.0f}%).",
    )

def test_message() -> tuple[str, str]:
    return "Тестове сповіщення SunSub", "Якщо ви це бачите — канал сповіщень налаштовано правильно ✅"
