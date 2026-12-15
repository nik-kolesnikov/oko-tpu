#!/usr/bin/env python3
"""Собирает рабочую таблицу для ручного прогона (только ручные кейсы).

Облегчённая версия листа «Тест-Кейсы» формата заказчика: колонки те же,
но строки отсортированы по приоритету (P0 → P2) и типу, чтобы проходить
сверху вниз и не искать, за что взяться.

    python3 tests/tools/gen-manual-run.py

После прохода: колонки «Результат», «id баг-репорта», «ФР», «Комментарий»
заполняются руками. Потом переносим в OKO_TestSummary_v1.xlsx (там автотесты).
"""
import csv
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "deliverables" / "OKO_ManualRun.xlsx"

MANUAL_TYPES = {"MAN", "SEC", "OPS", "EXP"}   # E2E уже в Playwright, LOAD — в k6, PM — в newman
PRIO_ORDER = {"P0": 0, "P1": 1, "P2": 2}
HEADERS = ["id тест-кейса", "Блок", "Приоритет", "Название тест-кейса",
           "Предусловия", "Шаги воспроизведения", "ОР", "Результат",
           "id баг-репорта", "ФР (фактический результат)", "Комментарий"]

FILL_HEAD = PatternFill("solid", fgColor="7627BA")
FILL_P0 = PatternFill("solid", fgColor="FFE0E0")
FILL_P1 = PatternFill("solid", fgColor="FFF4D6")


def main():
    rows = list(csv.DictReader(
        (ROOT / "tests" / "test-cases.csv").open(encoding="utf-8-sig"), delimiter=";"))
    manual = [r for r in rows if r["Тип"] in MANUAL_TYPES]
    manual.sort(key=lambda r: (PRIO_ORDER.get(r["Приоритет"], 9), r["ID"]))

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Ручной прогон"

    for j, h in enumerate(HEADERS, 1):
        c = ws.cell(row=1, column=j, value=h)
        c.font = Font(bold=True, size=12, color="FFFFFF")
        c.fill = FILL_HEAD
        c.alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")

    for i, r in enumerate(manual, start=2):
        pre = " ".join(r["Предусловия"].split()).replace("; ", "; ")
        data = r["Данные"]
        if data and data not in ("—", "-"):
            pre = f"{pre}. Данные: {data}"
        steps = r["Шаги"].replace("→ ожидание:", "→ ОР:")
        vals = [r["ID"], r["ID"].split("-")[0], r["Приоритет"], r["Что проверяем"],
                pre, steps, r["Ожидаемый результат"], "Не начат", "", "", ""]
        for j, v in enumerate(vals, 1):
            c = ws.cell(row=i, column=j, value=v)
            c.alignment = Alignment(wrap_text=True, vertical="top")
            if j <= 4:
                c.fill = FILL_P0 if r["Приоритет"] == "P0" else (FILL_P1 if r["Приоритет"] == "P1" else PatternFill())

    widths = {"A": 11, "B": 8, "C": 9, "D": 34, "E": 34, "F": 60, "G": 44, "H": 13, "I": 13, "J": 40, "K": 30}
    for col, w in widths.items():
        ws.column_dimensions[col].width = w
    ws.freeze_panes = "E2"
    ws.auto_filter.ref = f"A1:K{len(manual)+1}"

    dv = DataValidation(type="list", formula1='"Не начат,Успешно,Провал,Заблокирован,Пропущен"',
                        allow_blank=False)
    ws.add_data_validation(dv)
    dv.add(f"H2:H{len(manual)+1}")

    # лист-шпаргалка
    ws2 = wb.create_sheet("Как проходить")
    tips = [
        ("Порядок", "Сверху вниз: P0 (красные) → P1 (жёлтые) → P2. Внутри — по блокам, чтобы не прыгать по разделам."),
        ("Что записывать", "Результат: Успешно / Провал / Заблокирован / Пропущен (выпадающий список)."),
        ("Если Провал", "Обязательно заполнить ФР — что получилось вместо ОР. иначе дефект не заведут."),
        ("id баг-репорта", "Пиши B-7, B-8… (B-1…B-6 уже заняты прогоном newman). Описание — в лист «Баг-репорты» итоговой таблицы."),
        ("Если Заблокирован", "В комментарий — почему: нет доступа, нет стенда, нет SSO. Это не провал теста."),
        ("Ссылки на автотесты", "В колонке «Комментарий» можно писать имя теста, если он подтверждает шаг: RatingIntakeIT#method."),
        ("Совет", "Скриншот при Провале — быстрее, чем описывать словами. Имя файла = ID кейса."),
    ]
    ws2.cell(row=1, column=1, value="Как проходить ручной прогон").font = Font(bold=True, size=14)
    for i, (k, v) in enumerate(tips, start=3):
        ws2.cell(row=i, column=1, value=k).font = Font(bold=True)
        ws2.cell(row=i, column=2, value=v).alignment = Alignment(wrap_text=True, vertical="top")
    ws2.column_dimensions["A"].width = 22
    ws2.column_dimensions["B"].width = 95

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)

    from collections import Counter
    prio = Counter(r["Приоритет"] for r in manual)
    blocks = Counter(r["ID"].split("-")[0] for r in manual)
    print(f"готово: {OUT}")
    print(f"  ручных кейсов: {len(manual)}  P0={prio['P0']} P1={prio['P1']} P2={prio['P2']}")
    print("  блоки:", ", ".join(f"{k} {v}" for k, v in sorted(blocks.items())))


if __name__ == "__main__":
    main()
