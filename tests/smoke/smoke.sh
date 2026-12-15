#!/usr/bin/env bash
# ОКО ТПУ — быстрая проверка живого стенда (≈ 30 секунд). Запускать после каждого деплоя и перед демо.
#
#   BASE_URL=https://oko.example.org \
#   PUBLIC_KEY=pk_... SECRET_KEY=sk_... PUBLIC_ORIGIN=https://oko.example.org \
#   EVENT_TOKEN=... MONITORING_REF=qa-smoke \
#   bash tests/smoke/smoke.sh
#
# Локально напрямую в backend (без nginx): DIRECT=1 BASE_URL=http://localhost:8080 ...
# Windows: запускать в Git Bash или WSL (не в PowerShell). Нужны только bash и curl.
# Секреты берутся из переменных окружения и никуда не печатаются.
set -u

BASE_URL="${BASE_URL:-http://localhost:8080}"; BASE_URL="${BASE_URL%/}"
API="$BASE_URL/api/v1"
DIRECT="${DIRECT:-0}"
RUN="$(date +%s)-$RANDOM"
PASS=0; FAIL=0; SKIP=0
CURL=(curl -sS --max-time 15)

green() { printf '\033[32m%s\033[0m' "$1"; }
red()   { printf '\033[31m%s\033[0m' "$1"; }
ok()   { PASS=$((PASS+1)); printf '  %s %s\n' "$(green PASS)" "$1"; }
bad()  { FAIL=$((FAIL+1)); printf '  %s %s\n' "$(red FAIL)" "$1"; if [ -n "${2:-}" ]; then printf '       %s\n' "$2"; fi; }
skip() { SKIP=$((SKIP+1)); printf '  SKIP %s (%s)\n' "$1" "$2"; }

# status <метод> <url> [curl-аргументы...] -> печатает код; тело в $BODY, заголовки в $HEAD
# (файлы создаются один раз: status вызывается в $(...), переменные из подоболочки наружу не попадают)
BODY="$(mktemp)"; HEAD="$(mktemp)"
trap 'rm -f "$BODY" "$HEAD"' EXIT
status() {
  local method="$1" url="$2" code; shift 2
  : > "$BODY"; : > "$HEAD"
  code="$("${CURL[@]}" -X "$method" -o "$BODY" -D "$HEAD" -w '%{http_code}' "$url" "$@" 2>/dev/null)" || true
  echo "${code:-000}"
}
expect() { # expect <имя> <ожидаемый код> <метод> <url> [curl...]
  local name="$1" want="$2"; shift 2
  local got; got="$(status "$@")"
  if [ "$got" = "$want" ]; then ok "$name -> $got"; else bad "$name: ожидали $want, получили $got" "$(head -c 200 "$BODY" | tr '\n' ' ')"; fi
}
header_has() { grep -qi "$1" "$HEAD"; }

echo "ОКО smoke -> $BASE_URL"
echo "== 1. Доступность и защита служебного =="
got="$(status GET "$BASE_URL/actuator/health")"
if [ "$DIRECT" = 1 ]; then
  if [ "$got" = 200 ]; then ok "actuator/health (напрямую) -> 200"; else bad "actuator/health напрямую: $got"; fi
else
  if [ "$got" = 404 ]; then ok "actuator/health снаружи закрыт -> 404"; else bad "actuator/health снаружи отдаёт $got (должен быть 404)"; fi
fi
got="$(status GET "$API/auth/dev-login")"
if [ "$got" = 404 ] || [ "$got" = 401 ]; then ok "dev-login заглушки нет в prod -> $got"; else bad "dev-login доступен ($got): заглушка входа включена?!" "На стенде ЗАПРЕЩЕНО: любой войдёт админом."; fi
got="$(status GET "$BASE_URL/v3/api-docs")"
if [ "$got" = 200 ]; then bad "/v3/api-docs открыт ($got) — Swagger не должен быть доступен на prod"; else ok "/v3/api-docs закрыт -> $got"; fi
expect "панель без входа: /auth/me -> 401" 401 GET "$API/auth/me"
got="$(status GET "$BASE_URL/")"
if [ "$got" = 200 ] && header_has 'text/html'; then ok "панель (index.html) отдаётся -> 200"; else bad "панель: $got"; fi

echo "== 2. Виджет: статика =="
got="$(status GET "$BASE_URL/widget/v1/loader.js")"
if [ "$got" = 200 ]; then
  ok "loader.js -> 200"
  gz="$(gzip -c "$BODY" | wc -c | tr -d ' ')"
  if [ "$gz" -le 10240 ]; then ok "loader.js <= 10 КБ gzip ($gz Б)"; else bad "loader.js $gz Б gzip (лимит 10 КБ)"; fi
  if header_has 'nosniff'; then ok "loader.js: X-Content-Type-Options: nosniff"; else bad "loader.js без nosniff"; fi
else bad "loader.js -> $got (виджет не собран/не выложен?)"; fi

echo "== 3. Ключи и приём оценок =="
if [ -n "${SECRET_KEY:-}" ]; then
  expect "оценка с неверным ключом -> 401" 401 POST "$API/ratings" -H 'Content-Type: application/json' -H 'X-Api-Key: sk_wrong_000000000000000000000000000000' -d '{"score":5,"raterId":"x"}'
  got="$(status POST "$API/ratings" -H 'Content-Type: application/json' -H "X-Api-Key: $SECRET_KEY" -d "{\"score\":5,\"raterId\":\"smoke-$RUN\",\"comment\":\"smoke\"}")"
  if [ "$got" = 201 ]; then ok "оценка с сервера -> 201 ($(tr -d '\n' < "$BODY"))"; else bad "оценка с сервера -> $got" "$(head -c 200 "$BODY")"; fi
  expect "та же персона повторно -> 409" 409 POST "$API/ratings" -H 'Content-Type: application/json' -H "X-Api-Key: $SECRET_KEY" -d "{\"score\":4,\"raterId\":\"smoke-$RUN\"}"
  expect "оценка 6 -> 400" 400 POST "$API/ratings" -H 'Content-Type: application/json' -H "X-Api-Key: $SECRET_KEY" -d "{\"score\":6,\"raterId\":\"smoke-$RUN-b\"}"
  big="$(head -c 17000 /dev/zero | tr '\0' 'x')"
  expect "тело > 16 КБ -> 400" 400 POST "$API/ratings" -H 'Content-Type: application/json' -H "X-Api-Key: $SECRET_KEY" -d "{\"score\":5,\"raterId\":\"smoke-$RUN-c\",\"comment\":\"$big\"}"
else skip "приём оценок с сервера" "нет SECRET_KEY"; fi

echo "== 4. Виджет: публичные эндпоинты =="
if [ -n "${PUBLIC_KEY:-}" ]; then
  got="$(status GET "$API/widget/config" -H "X-Api-Key: $PUBLIC_KEY")"
  if [ "$got" = 200 ]; then
    ok "widget/config -> 200"
    if header_has 'no-store'; then ok "config: Cache-Control no-store"; else bad "config без no-store"; fi
  else bad "widget/config -> $got"; fi
  got="$(status GET "$API/widget/frame?key=$PUBLIC_KEY")"
  if [ "$got" = 200 ]; then
    ok "widget/frame -> 200"
    if header_has 'frame-ancestors'; then ok "frame: CSP frame-ancestors есть"; else bad "frame без frame-ancestors (встраивание не ограничено!)"; fi
  else bad "widget/frame -> $got"; fi
  expect "frame с плохим ключом -> 403" 403 GET "$API/widget/frame?key=pk_wrong"
  if [ -n "${PUBLIC_ORIGIN:-}" ]; then
    got="$(status POST "$API/widget/ratings" -H 'Content-Type: application/json' -H "X-Api-Key: $PUBLIC_KEY" -H "Origin: $PUBLIC_ORIGIN" -d "{\"score\":5,\"raterId\":\"widget-smoke-$RUN\"}")"
    if [ "$got" = 201 ]; then ok "оценка из виджета (Origin ОКО) -> 201"; else bad "оценка из виджета -> $got" "PUBLIC_ORIGIN должен совпадать с OKO_PUBLIC_ORIGIN backend. $(head -c 160 "$BODY")"; fi
    expect "оценка с чужим Origin -> 403" 403 POST "$API/widget/ratings" -H 'Content-Type: application/json' -H "X-Api-Key: $PUBLIC_KEY" -H 'Origin: https://evil.example' -d "{\"score\":5,\"raterId\":\"widget-evil-$RUN\"}"
  else skip "оценка из виджета" "нет PUBLIC_ORIGIN"; fi
else skip "публичные эндпоинты виджета" "нет PUBLIC_KEY"; fi

echo "== 5. Мониторинг (push) =="
expect "событие без токена -> 401" 401 POST "$API/status/events" -H 'Content-Type: application/json' -d '{}'
if [ -n "${EVENT_TOKEN:-}" ] && [ -n "${MONITORING_REF:-}" ]; then
  eid="$(cat /proc/sys/kernel/random/uuid 2>/dev/null || uuidgen 2>/dev/null || python3 -c 'import uuid;print(uuid.uuid4())')"
  now="$(date -u +%Y-%m-%dT%H:%M:%S.000Z)"
  ev="{\"event_id\":\"$eid\",\"event_type\":\"STATUS_CHANGED\",\"resource_id\":\"$MONITORING_REF\",\"resource_name\":\"smoke\",\"status\":\"UP\",\"check_type\":\"HTTP\",\"checked_at\":\"$now\",\"response_time_ms\":12.4,\"error\":null}"
  expect "событие UP -> 202" 202 POST "$API/status/events" -H 'Content-Type: application/json' -H "Authorization: Bearer $EVENT_TOKEN" -d "$ev"
  expect "повтор события -> 200 (duplicate)" 200 POST "$API/status/events" -H 'Content-Type: application/json' -H "Authorization: Bearer $EVENT_TOKEN" -d "$ev"
else skip "приём событий мониторинга" "нет EVENT_TOKEN / MONITORING_REF"; fi

echo
if [ "$FAIL" -gt 0 ]; then f="$(red "$FAIL fail")"; else f="0 fail"; fi
echo "Итого: $(green "$PASS ok"), $f, $SKIP skip"
[ "$FAIL" -eq 0 ]
