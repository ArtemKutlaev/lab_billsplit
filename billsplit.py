import argparse
import re
import sys


_AMOUNT_RE = re.compile(r"[0-9]+(?:\.[0-9]{1,2})?")


def parse_amount(raw):
    """Переводит строку с суммой в целые копейки без использования float.

    Допускается целое число или число с точкой и одной/двумя цифрами после
    неё. Ведущие нули разрешены; пробелы, запятая и другие форматы
    отклоняются. Сумма должна быть строго больше нуля. При некорректном
    значении выбрасывается ValueError.
    """
    if not isinstance(raw, str) or _AMOUNT_RE.fullmatch(raw) is None:
        raise ValueError("некорректная сумма")

    if "." in raw:
        whole, fraction = raw.split(".")
        kopecks = int(whole) * 100 + int(fraction.ljust(2, "0"))
    else:
        kopecks = int(raw) * 100
    if kopecks <= 0:
        raise ValueError("сумма должна быть больше нуля")
    return kopecks


def _parse_record(text):
    """Разбирает одну непустую строку расхода в запись либо возвращает None."""
    parts = text.split(";", 2)
    if len(parts) != 3:
        return None

    name = parts[0].strip()
    if not name:
        return None

    try:
        amount = parse_amount(parts[1])
    except ValueError:
        return None

    return name, amount, parts[2]


def parse_expenses(lines):
    """Разбирает строки файла расходов.

    Пустые строки и строки, начинающиеся с #, пропускаются. У имени
    обрезаются пробелы по краям, сумма переводится в целые копейки,
    описание сохраняется как есть (включая символы ';').

    Возвращает пару (records, bad_lines): records — список кортежей
    (имя, копейки, описание), bad_lines — номера битых строк, начиная с 1.
    """
    records = []
    bad_lines = []

    for line_number, line in enumerate(lines, start=1):
        text = line.rstrip("\r\n")
        if not text.strip() or text.lstrip().startswith("#"):
            continue

        record = _parse_record(text)
        if record is None:
            bad_lines.append(line_number)
        else:
            records.append(record)

    return records, bad_lines


def calculate_balances(expenses):
    """Рассчитывает балансы участников в копейках.

    expenses — последовательность записей (имя, копейки, описание).
    Расходы одного участника суммируются, участники сортируются по имени.
    Общая сумма делится на всех: base = total // N, rem = total % N;
    первые rem участников по алфавиту получают base + 1 копейку.
    Возвращает словарь имя -> потрачено - доля. Сумма балансов равна нулю.
    """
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


def _debt_priority(item):
    """Ключ приоритета: сначала большая сумма, затем имя по алфавиту."""
    return -item[1], item[0]


def settle_debts(balances):
    """Сводит балансы в переводы жадным алгоритмом.

    На каждом шаге крупнейший должник платит крупнейшему кредитору;
    при равных суммах выбирается имя по алфавиту. Входной словарь
    не изменяется. Возвращает список кортежей (плательщик, получатель,
    копейки), отсортированный по плательщику, затем по получателю.
    """
    debtors = [
        [name, -amount] for name, amount in balances.items() if amount < 0
    ]
    creditors = [
        [name, amount] for name, amount in balances.items() if amount > 0
    ]
    transfers = []

    while debtors and creditors:
        debtors.sort(key=_debt_priority)
        creditors.sort(key=_debt_priority)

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
    """Форматирует целое число копеек как «рубли.копейки».

    Дробная часть всегда содержит два знака; отрицательные значения
    получают знак минус. Расчёт выполняется только в целых числах.
    """
    sign = "-" if kopecks < 0 else ""
    absolute = abs(kopecks)
    return f"{sign}{absolute // 100}.{absolute % 100:02d}"


class _ArgumentParser(argparse.ArgumentParser):
    """Argparse-парсер, завершающий ошибки аргументов кодом 1."""

    def error(self, message):
        """Выводит usage и сообщение об ошибке в stderr, затем выходит с кодом 1."""
        self.print_usage(sys.stderr)
        self.exit(1, f"{self.prog}: error: {message}\n")


def build_parser():
    """Создаёт CLI-парсер с обязательным путём к файлу расходов."""
    parser = _ArgumentParser(
        description="Расчёт общих расходов и переводов в целых копейках."
    )
    parser.add_argument("file", help="путь к файлу расходов в кодировке UTF-8")
    return parser


def run(path):
    """Читает файл расходов, выводит предупреждения и переводы.

    Ошибки и предупреждения направляются в stderr; исходный файл
    открывается только для чтения. Возвращает 0 при успехе и 1 при
    ошибке чтения или отсутствии корректных записей.
    """
    try:
        with open(path, "r", encoding="utf-8") as source:
            lines = source.readlines()
    except (OSError, UnicodeDecodeError) as error:
        print(
            f"Ошибка: не удалось прочитать файл {path}: {error}",
            file=sys.stderr,
        )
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
        print("Переводы не требуются.")
        return 0

    for payer, recipient, amount in transfers:
        print(f"{payer} -> {recipient}: {format_amount(amount)}")
    return 0


def main(argv=None):
    """Точка входа CLI: разбирает аргументы и запускает расчёт."""
    parser = build_parser()
    args = parser.parse_args(argv)
    return run(args.file)


if __name__ == "__main__":
    sys.exit(main())
