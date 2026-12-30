import random
import sqlite3

from pathlib import Path


ROOT = Path(__file__).resolve().parent
DATABASE = ROOT / "markov.db"

ALLOWED = frozenset("абвгдеёжзийклмнопрстуфхцчшщъыьэюя .,!?")
MAX_ORDER = 13


def normalize(text):
    return "".join(
        char for char in text.lower()
        if char in ALLOWED
    )


def prepare_probability_tables(connection):
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")

    for order in range(MAX_ORDER):
        name = f"probabilities_{order}"

        kind = connection.execute(
            "SELECT type FROM sqlite_master WHERE name = ?",
            (name,)
        ).fetchone()

        if kind and kind[0] == "table":
            continue

        if not kind or kind[0] != "view":
            raise SystemExit(
                f"Данные для порядка {order} отсутствуют или имеют "
                "неверный формат."
            )

        temporary = f"{name}_data"

        connection.execute("BEGIN")

        try:
            connection.execute(f"DROP TABLE IF EXISTS {temporary}")
            connection.execute(
                f"CREATE TABLE {temporary} AS SELECT * FROM {name}"
            )

            if order:
                connection.execute(
                    f"CREATE INDEX idx_{name}_prefix "
                    f"ON {temporary}(prefix)"
                )

            connection.execute(f"DROP VIEW {name}")
            connection.execute(
                f"ALTER TABLE {temporary} RENAME TO {name}"
            )

            connection.commit()

        except Exception:
            connection.rollback()
            raise


def get_next_symbol(connection, context, global_rows):
    prefix = context[-MAX_ORDER:]

    rows = connection.execute(
        """
        SELECT substr(gram, -1, 1), frequency
        FROM ngrams
        WHERE gram >= ? AND gram < ?
        AND length(gram) = 14
        """,
        (prefix, prefix + "\U0010ffff")
    ).fetchall()

    if not rows:
        for order in range(MAX_ORDER - 1, 0, -1):
            prefix = context[-order:]

            rows = connection.execute(
                f"""
                SELECT next_symbol, occurrences
                FROM probabilities_{order}
                WHERE prefix = ?
                """,
                (prefix,)
            ).fetchall()

            if rows:
                break

    if not rows:
        rows = global_rows

    symbols = [row[0] for row in rows]
    frequencies = [row[1] for row in rows]
    total = sum(frequencies)
    probabilities = [frequency / total for frequency in frequencies]

    return random.choices(
        symbols,
        weights=probabilities,
        k=1
    )[0]


def main():
    if not DATABASE.is_file():
        raise SystemExit("Файл markov.db не найден.")

    seed = normalize(input("Введите начальный текст: "))

    if len(seed) < MAX_ORDER:
        raise SystemExit("Введите не менее 13 учитываемых символов.")

    try:
        length = int(input("Количество символов для генерации: "))
    except ValueError:
        raise SystemExit("Количество символов должно быть целым числом.")

    if length <= 0:
        raise SystemExit("Количество символов должно быть положительным.")

    connection = sqlite3.connect(DATABASE)

    try:
        prepare_probability_tables(connection)

        global_rows = connection.execute(
            """
            SELECT next_symbol, occurrences
            FROM probabilities_0
            """
        ).fetchall()

        if not global_rows:
            raise SystemExit("В базе данных отсутствуют данные о частотах.")

        context = seed[-MAX_ORDER:]
        generated = []

        for _ in range(length):
            symbol = get_next_symbol(
                connection,
                context,
                global_rows
            )

            generated.append(symbol)
            context = (context + symbol)[-MAX_ORDER:]

    finally:
        connection.close()

    print("\nРезультат генерации:\n")
    print(seed + "".join(generated))


if __name__ == "__main__":
    main()
