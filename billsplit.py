import argparse
import re
import sys


_AMOUNT_RE = re.compile(r"[0-9]+\.[0-9]{1,2}")


def parse_amount(raw):
    """Переводит сумму в целые копейки без использования float."""
    if not isinstance(raw, str) or _AMOUNT_RE.fullmatch(raw) is None:
        raise ValueError("некорректная сумма")

    whole, fraction = raw.split(".")
    kopecks = int(whole) * 100 + int(fraction.ljust(2, "0"))
    if kopecks <= 0:
        raise ValueError("сумма должна быть больше нуля")
    return kopecks


def parse_expenses(lines):
    """Разбирает строки расходов и возвращает записи и номера битых строк."""
    records = []
    bad_lines = []

    for line_number, line in enumerate(lines, start=1):
        text = line.rstrip("\r\n")
        if not text.strip() or text.lstrip().startswith("#"):
            continue

        parts = text.split(";", 2)
        if len(parts) != 3:
            bad_lines.append(line_number)
            continue

        name = parts[0].strip()
        raw_amount = parts[1]
        description = parts[2]

        if not name:
            bad_lines.append(line_number)
            continue
        try:
            amount = parse_amount(raw_amount)
        except ValueError:
            bad_lines.append(line_number)
            continue

        records.append((name, amount, description))

    return records, bad_lines


def calculate_balances(expenses):
    """Считает балансы участников в копейках: потрачено минус доля."""
    spent = {}
    for record in expenses:
        name = record[0]
        amount = record[1]
        spent[name] = spent.get(name, 0) + amount

    participants = sorted(spent)
    if not participants:
        return {}

    total = sum(spent.values())
    count = len(participants)
    base = total // count
    remainder = total % count

    balances = {}
    for index, name in enumerate(participants):
        share = base + (1 if index < remainder else 0)
        balances[name] = spent[name] - share
    return balances


def settle_debts(balances):
    """Сводит долги жадно: крупнейший должник -> крупнейшему кредитору."""
    debtors = [
        [name, -amount] for name, amount in balances.items() if amount < 0
    ]
    creditors = [
        [name, amount] for name, amount in balances.items() if amount > 0
    ]
    transfers = []

    while debtors and creditors:
        debtors.sort(key=lambda item: (-item[1], item[0]))
        creditors.sort(key=lambda item: (-item[1], item[0]))

        debtor, debt = debtors[0]
        creditor, credit = creditors[0]
        amount = min(debt, credit)
        transfers.append((debtor, creditor, amount))

        debtors[0][1] -= amount
        creditors[0][1] -= amount
        if debtors[0][1] == 0:
            debtors.pop(0)
        if creditors[0][1] == 0:
            creditors.pop(0)

    transfers.sort(key=lambda item: (item[0], item[1]))
    return transfers


def format_amount(kopecks):
    """Форматирует целое число копеек как сумму с двумя знаками после точки."""
    sign = "-" if kopecks < 0 else ""
    absolute = abs(kopecks)
    return f"{sign}{absolute // 100}.{absolute % 100:02d}"


class _ArgumentParser(argparse.ArgumentParser):
    def error(self, message):
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def build_parser():
    parser = _ArgumentParser(
        description="Расчёт общих расходов и переводов в целых копейках."
    )
    parser.add_argument("file", help="путь к файлу расходов в кодировке UTF-8")
    return parser


def run(path):
    try:
        with open(path, "r", encoding="utf-8") as source:
            lines = source.readlines()
    except (OSError, UnicodeDecodeError) as error:
        print(f"Ошибка: не удалось прочитать файл {path}: {error}", file=sys.stderr)
        return 1

    records, bad_lines = parse_expenses(lines)
    for line_number in bad_lines:
        print(f"WARNING: строка {line_number}.", file=sys.stderr)

    if not records:
        print("Ошибка: нет корректных записей.", file=sys.stderr)
        return 1

    balances = calculate_balances(records)
    transfers = settle_debts(balances)

    if not transfers:
        print("Переводы не требуются")
        return 0

    for payer, recipient, amount in transfers:
        print(f"{payer} -> {recipient}: {format_amount(amount)}")
    return 0


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    return run(args.file)


if __name__ == "__main__":
    sys.exit(main())
