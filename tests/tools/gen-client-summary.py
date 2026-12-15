#!/usr/bin/env python3
"""Собирает таблицу «Тест-Кейсы» в формате заказчика (OKO_TestSummary) из каталога tests/.

Формат задан Методическим пособием (docs в папке OKO TestDocs Samples):
  Тест-кейсы: id | Название | Предусловия | Шаги воспроизведения | ОР | Результат | id баг-репорта | Блок | Комментарий разработчика
  Результат: «Успешно» | «Провал» | «Заблокирован» | «Не начат»
  Баг-репорты: id | id тест-кейса | Краткое описание | Шаги | ФР | ОР | Серьезность | Приоритет | Статус | Комментарий

Правила пособия, которые соблюдаются:
  • Предусловие — не более 2 шагов, это место/состояние, а не начало шагов
  • Название — от имени системы / рекомендуемого результата
  • Результат = «Провал» требует ФР и id баг-репорта
  • Серьезность: Блокирующая / Критическая / Значительная / Незначительная / Тривиальная
  • Приоритет: Высокий / Средний / Низкий

    python3 tests/tools/gen-client-summary.py
"""
import json
import re
import sys
from pathlib import Path

import openpyxl
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_cases_data import CASES  # noqa: E402

OUT = ROOT / "deliverables" / "OKO_TestSummary_v1.xlsx"
TEMPLATE = Path("/home/user/uploads/oko-docs/OKO_TestSummary.xlsx")

# ─────────────────────────────────────────────────────────────
# 1. Найденные дефекты → баг-репорты на языке заказчика
#    severity в терминах пособия: Блокирующая / Критическая / Значительная / Незначительная / Тривиальная
# ─────────────────────────────────────────────────────────────
BUGS = [
    {
        "id": "B-1",
        "cases": ["MON-09"],
        "title": "Событие мониторинга с датой из будущего навсегда скрывает реальное падение сервиса",
        "steps": (
            "1) Отправить POST /api/v1/status/events: событие UP, checked_at = текущее время + 1 сутки\n"
            "2) Отправить POST /api/v1/status/events: событие DOWN того же сервиса, checked_at = текущее время\n"
            "3) Открыть GET /api/v1/dashboard"
        ),
        "fr": (
            "Шаг 1 → 202 Accepted (дата из будущего принята без проверки). "
            "Шаг 2 → 202 Accepted. Шаг 3 → лампочка сервиса остаётся «up», падение не отображается. "
            "Состояние не восстанавливается последующими событиями, пока в БД есть запись с датой из будущего."
        ),
        "or": (
            "Событие с checked_at в будущем отклоняется (400 VALIDATION_ERROR), "
            "либо не блокирует более новые реальные проверки: после шага 2 дашборд показывает «down»."
        ),
        "sev": "Критическая",
        "prio": "Высокий",
        "note": "Подтверждено прогоном newman 12.12.2026. RISK-02. Причина: StatusEventService.apply обновляет "
                "состояние только если checked_at новее; HealthReader считает будущую дату свежей.",
    },
    {
        "id": "B-2",
        "cases": ["RATE-04"],
        "title": "Оценка принимается в виде дроби 4.5 — молча сохраняется как 4",
        "steps": (
            "1) POST /api/v1/ratings с телом {\"score\": 4.5, \"raterId\": \"<уникальный>\"} и заголовком X-Api-Key (серверный ключ)\n"
            "2) Открыть ленту оценок продукта GET /api/v1/products/{id}/ratings"
        ),
        "fr": "Шаг 1 → 201 Created (оценка принята). Шаг 2 → в ленте оценка «4», дробная часть отброшена без предупреждения.",
        "or": "400 VALIDATION_ERROR, поле score: по контракту score — целое число от 1 до 5.",
        "sev": "Значительная",
        "prio": "Средний",
        "note": "Подтверждено прогоном newman 12.12.2026. RISK-03. Причина: нет настройки строгости Jackson; "
                "по умолчанию Float приводится к Integer с усечением.",
    },
    {
        "id": "B-3",
        "cases": [],
        "title": "Оценка принимается строкой \"5\"",
        "steps": (
            "1) POST /api/v1/ratings с телом {\"score\": \"5\", \"raterId\": \"<уникальный>\"} и заголовком X-Api-Key\n"
            "2) Сверить ответ и ленту оценок"
        ),
        "fr": "201 Created (оценка принята как 5). Тип поля не проверен.",
        "or": "400 VALIDATION_ERROR, поле score: строковое значение не соответствует типу integer в контракте.",
        "sev": "Незначительная",
        "prio": "Низкий",
        "note": "Подтверждено прогоном newman 12.12.2026. RISK-03. Исправляется тем же изменением, что B-2.",
    },
    {
        "id": "B-4",
        "cases": ["STAT-12"],
        "title": "Нет предела периода в динамике статистики: 200 лет по дням отдают 5.21 МБ",
        "steps": (
            "1) GET /api/v1/products/{id}/stats/timeseries?from=1900-01-01&to=2100-12-31&granularity=day\n"
            "2) Замерить размер ответа и время"
        ),
        "fr": "200 OK за 74 мс, размер ответа 5.21 МБ, 73 414 точек в массиве.",
        "or": "400 VALIDATION_ERROR с пределом диапазона (например, не более 3 660 точек) либо ответ разумного размера (< 2 МБ).",
        "sev": "Значительная",
        "prio": "Средний",
        "note": "Подтверждено прогоном newman 12.12.2026. RISK-04. requirePeriod проверяет только from > to.",
    },
    {
        "id": "B-5",
        "cases": ["STAT-15", "STAT-14"],
        "title": "Документ API обещает 5 операций релизов, сервер отвечает 404",
        "steps": (
            "1) Под сессией админа: GET /api/v1/products/{id}/releases\n"
            "2) POST /api/v1/products/{id}/releases с телом {\"version\": \"1.0\"}\n"
            "3) Сверить с документом API (раздел «Релизы») и contracts/oko-openapi.yaml"
        ),
        "fr": "404 Not Found на все 5 операций. В коде ru/tpu/oko/releases/ только package-info.java с текстом «не входит в v1». "
              "В контракте 0.3.0 и в документе для заказчика операции объявлены как готовые, с описанием окон сравнения «до/после».",
        "or": "Операции релизов работают, либо отсутствуют в документе API и помечены как «не реализовано в v1».",
        "sev": "Критическая",
        "prio": "Высокий",
        "note": "Дефект документа, а не кода: заказчик получит 404 по функции, описанной в ТЗ как ценность №5. "
                "RISK-01. Решение — с Алиной: пометить или убрать из контракта.",
    },
    {
        "id": "B-6",
        "cases": ["OPS-11"],
        "title": "Во встроенном compose для стенда нет переменных SSO — вход через ТПУ не включается",
        "steps": (
            "1) Запустить стенд: docker compose -f deploy/docker-compose.yml up -d --build\n"
            "2) Посмотреть логи контейнера backend\n"
            "3) Открыть GET /api/v1/auth/login"
        ),
        "fr": "В логах: «IdentityProvider не настроен: вход в панель — только админ по паролю». "
              "GET /api/v1/auth/login уводит на форму пароля; входа через ТПУ нет.",
        "or": "Переменные OKO_TPU_CLIENT_ID и OKO_TPU_CLIENT_SECRET передаются контейнеру (как в deploy/vps/compose.yml), "
              "вход через ТПУ доступен.",
        "sev": "Значительная",
        "prio": "Средний",
        "note": "Найдено при разборе прогона 12.12.2026. В deploy/vps/compose.yml переменные есть, в deploy/docker-compose.yml — нет.",
    },
]

# ─────────────────────────────────────────────────────────────
# 2. Кейсы, результат которых уже известен из прогонов
#    (только там, где факт зафиксирован, остальные — «Не начат»)
# ─────────────────────────────────────────────────────────────
KNOWN_RESULTS = {
    # ── проверено прогоном newman 12.12.2026, ожидание не совпало с фактом ──
    "MON-09": ("Провал", "B-1"),
    "RATE-04": ("Провал", "B-2, B-3"),
    "STAT-12": ("Провал", "B-4"),
    "STAT-14": ("Провал", "B-5"),
    "STAT-15": ("Провал", "B-5"),
    "OPS-11": ("Провал", "B-6"),
    # ── блокировано: нужен живой SSO ТПУ, доступа нет ──
    "AUTH-13": ("Заблокирован", ""),
    "SSO-02": ("Заблокирован", ""),
    "SSO-03": ("Заблокирован", ""),
    "SSO-04": ("Заблокирован", ""),
    "SSO-05": ("Заблокирован", ""),
    "SSO-06": ("Заблокирован", ""),
    "SSO-07": ("Заблокирован", ""),
    # ── локальный прогон k6 05.12.2026: все 201, p95 = 12 мс, 429 = 0 ──
    "NFR-01": ("Успешно", ""),
}


def shorten_pre(pre: str, data: str) -> str:
    """Предусловие по правилу пособия: место/состояние, не более 2 шагов, без шагов воспроизведения.

    Данные выносим отдельной фразой только если они короткие — иначе предусловие
    распухает и перестаёт отвечать на вопрос «где находится тестировщик».
    """
    def cut(x: str) -> str:
        x = x.strip().rstrip(".")
        if len(x) <= 60:
            return x
        tail = x[60:]
        for sep in (", ", " и ", " — "):
            if sep in tail:
                return x[:60 + tail.index(sep)] if sep == ", " else x[: 60 + tail.index(sep)]
        return x[:60].rstrip() + "…"

    parts = [p.strip() for p in re.split(r"[;•]", pre) if p.strip()]
    parts = [cut(p) for p in parts if len(p) > 2][:2]
    txt = "; ".join(parts) if parts else "Стенд или локальный backend запущен"
    if data and data not in ("—", "-") and len(data) <= 70:
        # данные тоже могут содержать «;» — не даём им раздуть счётчик частей
        d = data.replace(";", ",").strip()
        txt += f". Данные: {d}"
    return txt


def short_steps(case) -> str:
    steps = case["steps"]
    out = []
    for s in steps:
        s = re.sub(r"\s*→\s*ожидание:\s*", " → ОР: ", s)
        out.append(s.rstrip("."))
    return "\n".join(out)


def main():
    wb = openpyxl.load_workbook(TEMPLATE)
    ws = wb["Тест-Кейсы"]

    bugs_by_case = {}
    for b in BUGS:
        for c in b["cases"]:
            bugs_by_case.setdefault(c, []).append(b["id"])

    # очистить строки 2..201 под наш объём
    for row in range(2, 202):
        for col in range(1, 10):
            ws.cell(row=row, column=col).value = None

    for i, c in enumerate(CASES, start=2):
        result, bug = KNOWN_RESULTS.get(c["id"], ("Не начат", ""))
        if not bug:
            bug = ", ".join(bugs_by_case.get(c["id"], []))
        ws.cell(row=i, column=1, value=f"T-{i-1}")
        ws.cell(row=i, column=2, value=c["what"].strip().rstrip("."))
        ws.cell(row=i, column=3, value=shorten_pre(c.get("pre", ""), c.get("data", "")))
        ws.cell(row=i, column=4, value=short_steps(c))
        ws.cell(row=i, column=5, value=c["expected"].strip())
        ws.cell(row=i, column=6, value=result)
        ws.cell(row=i, column=7, value=bug)
        ws.cell(row=i, column=8, value=c["id"].split("-")[0])   # Блок = область (AUTH, RATE…), соответствует колонке «Блок»
        ws.cell(row=i, column=9, value=c.get("note", ""))

        for col in range(1, 10):
            cell = ws.cell(row=i, column=col)
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    # ── лист баг-репортов ──
    wb2 = wb["Баг-репорты"]
    for row in range(2, 61):
        for col in range(1, 11):
            wb2.cell(row=row, column=col).value = None
    for i, b in enumerate(BUGS, start=2):
        vals = [b["id"], ", ".join(b["cases"]), b["title"], b["steps"], b["fr"], b["or"],
                b["sev"], b["prio"], "Новый", b["note"]]
        for j, v in enumerate(vals, start=1):
            cell = wb2.cell(row=i, column=j, value=v)
            cell.alignment = Alignment(wrap_text=True, vertical="top")

    OUT.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT)

    passed = sum(1 for v in KNOWN_RESULTS.values() if v[0] == "Успешно")
    failed = sum(1 for v in KNOWN_RESULTS.values() if v[0] == "Провал")
    print(f"готово: {OUT}")
    print(f"  кейсов: {len(CASES)}  (T-1…T-{len(CASES)})")
    print(f"  баг-репортов: {len(BUGS)}")
    print(f"  с результатом: Успешно {passed}, Провал {failed}, "
          f"Заблокирован {sum(1 for v in KNOWN_RESULTS.values() if v[0]=='Заблокирован')}, "
          f"Не начат {len(CASES)-len(KNOWN_RESULTS)}")


if __name__ == "__main__":
    main()
