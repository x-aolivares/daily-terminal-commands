#!/usr/bin/env bash

# ==============================================================================
# Script: run-services.sh
# Levanta en local las apps Spring Boot cuyo directorio coincide con el patron.
# Solo toma directorios con pom.xml y una clase con main (apps Spring Boot).
# Uso:
#   sh run-services.sh --search_repos_by "transaction-"
#   sh run-services.sh --search_repos_by "refund-interbanking" --timeout 400
#   sh run-services.sh --stop --search_repos_by "transaction-"
# ==============================================================================

# ==========================================
# ☕ Constantes fijas de Java
# ==========================================
JAVA_VERSION="25"
JAVA_HOME_PATH="/c/Users/aolivares/.jdks/jdk25.0.5_1"

export JAVA_HOME="$JAVA_HOME_PATH"
export PATH="$JAVA_HOME/bin:$PATH"

# ==========================================
# ☁️ Constantes de AWS y perfil Spring
# ==========================================
AWS_PROFILE_NAME="US_WEST_1"
AWS_REGION_NAME="us-west-1"
SPRING_PROFILE="dev"

export AWS_PROFILE="$AWS_PROFILE_NAME"
export AWS_REGION="$AWS_REGION_NAME"
export AWS_PAGER=""
export SPRING_PROFILES_ACTIVE="$SPRING_PROFILE"

# ==========================================
# ⚙️ Valores por defecto
# ==========================================
SEARCH_REPOS_BY=""
TIMEOUT_SECONDS=300
STOP_MODE=0
ROOT_DIR="$(pwd)"
LOG_DIR="$ROOT_DIR/.run-apps"

# ==========================================
# 1. Parseo de parámetros
# ==========================================
while [ $# -gt 0 ]; do
  case "$1" in
    --search_repos_by|--repos)
      SEARCH_REPOS_BY="$2"
      shift 2
      ;;
    --timeout)
      TIMEOUT_SECONDS="$2"
      shift 2
      ;;
    --stop)
      STOP_MODE=1
      shift
      ;;
    -h|--help)
      echo "Uso: $0 --search_repos_by <patron> [opciones]"
      echo ""
      echo "Opciones:"
      echo "  --search_repos_by <patron>  Regex sobre el nombre del directorio (obligatorio)"
      echo "  --timeout         <segs>    Espera máxima por app para considerarla arrancada (default: 300)"
      echo "  --stop                      Detiene las apps que coincidan con el patron"
      exit 0
      ;;
    -*)
      echo "❌ Error: Opción desconocida: $1" >&2
      exit 1
      ;;
    *)
      shift
      ;;
  esac
done

if [ -z "$SEARCH_REPOS_BY" ]; then
  echo "❌ Falta --search_repos_by <patron>. Ejemplo: sh run-services.sh --search_repos_by \"transaction-\"" >&2
  exit 1
fi

echo "☕ Usando JAVA_HOME: $JAVA_HOME"
java -version 2>&1 | head -n 1

# ==========================================
# 2. Descubrimiento de apps Spring Boot
# ==========================================
APP_DIRS=()
for d in ./*/; do
  [ -d "$d" ] || continue
  dirname="$(basename "$d")"
  if echo "$dirname" | grep -E "$SEARCH_REPOS_BY" >/dev/null 2>&1; then
    if [ -f "$d/pom.xml" ] && grep -rlq "public static void main" "$d/src/main/java" 2>/dev/null; then
      APP_DIRS+=("$dirname")
    fi
  fi
done

if [ ${#APP_DIRS[@]} -eq 0 ]; then
  echo "⚠️ No hay apps Spring Boot que coincidan con: '$SEARCH_REPOS_BY'"
  exit 0
fi

echo ""
echo "=========================================================="
echo "📋 Apps encontradas (${#APP_DIRS[@]}):"
for idx in "${!APP_DIRS[@]}"; do
  echo "  $((idx + 1)). ${APP_DIRS[$idx]}"
done
echo "=========================================================="

# Ruta absoluta de Windows y consulta del proceso java de la app.
# Maven pasa el directorio del proyecto en la línea de comando, así que
# sirve para encontrar tanto el launcher de mvn como el proceso de la app.
# El proceso java del launcher de Maven lleva -Dmaven.multiModuleProjectDirectory=<repo>.
# El proceso de la app es hijo de ese launcher; el classpath va en un argfile, así que
# la línea de comando de la app no contiene la ruta del repo.
maven_pids_of() {
  local mark
  mark="$(cygpath -m "$ROOT_DIR/$1")"
  powershell.exe -NoProfile -Command "Get-CimInstance Win32_Process -Filter \"Name='java.exe'\" | Where-Object { \$_.CommandLine -like '*multiModuleProjectDirectory=${mark}*' } | ForEach-Object { \$_.ProcessId }" 2>/dev/null | tr -d '\r'
}

count_running() {
  maven_pids_of "$1" | grep -c .
}

kill_app() {
  local pid
  for pid in $(maven_pids_of "$1"); do
    taskkill //PID "$pid" //T //F >/dev/null 2>&1
  done
}

# ==========================================
# 3. Modo --stop
# ==========================================
if [ "$STOP_MODE" -eq 1 ]; then
  echo ""
  echo "🛑 Deteniendo apps..."
  for app in "${APP_DIRS[@]}"; do
    kill_app "$app"
    echo "  ✔ $app detenida (si estaba corriendo)"
  done
  exit 0
fi

# ==========================================
# 4. Arranque en paralelo
# ==========================================
mkdir -p "$LOG_DIR"

echo ""
echo "=========================================================="
echo "🚀 Levantando apps (perfil: $SPRING_PROFILE, región: $AWS_REGION_NAME)"
echo "=========================================================="

STARTED_APPS=()
for app in "${APP_DIRS[@]}"; do
  running="$(count_running "$app")"
  if [ "${running:-0}" -gt 0 ]; then
    echo "  ↪ $app ya está corriendo, se omite."
    continue
  fi

  log="$LOG_DIR/$app.log"
  : > "$log"
  ( cd "$app" && nohup mvn -B spring-boot:run > "$log" 2>&1 ) &
  echo "  ▶ $app (log: $log)"
  STARTED_APPS+=("$app")
done

# ==========================================
# 5. Espera de resultado por app
# ==========================================
declare -A STATUS
PENDING=("${STARTED_APPS[@]}")
DEADLINE=$(( $(date +%s) + TIMEOUT_SECONDS ))

while [ ${#PENDING[@]} -gt 0 ] && [ "$(date +%s)" -lt "$DEADLINE" ]; do
  sleep 5
  NEXT=()
  for app in "${PENDING[@]}"; do
    log="$LOG_DIR/$app.log"
    if grep -qE "Started .* in [0-9.]+ seconds" "$log" 2>/dev/null; then
      STATUS[$app]="ARRANCADA"
    elif grep -qE "APPLICATION FAILED|BUILD FAILURE|Application run failed" "$log" 2>/dev/null; then
      STATUS[$app]="FALLÓ"
    else
      NEXT+=("$app")
    fi
  done
  PENDING=("${NEXT[@]}")
done

for app in "${PENDING[@]}"; do
  STATUS[$app]="TIMEOUT"
done

# ==========================================
# 6. Resumen
# ==========================================
echo ""
echo "=========================================================="
echo "📊 Resumen"
echo "=========================================================="
for app in "${STARTED_APPS[@]}"; do
  port="$(grep -oE 'Tomcat started on port [0-9]+' "$LOG_DIR/$app.log" 2>/dev/null | grep -oE '[0-9]+$' | head -n 1)"
  line="  $app => ${STATUS[$app]:-?}"
  if [ -n "$port" ]; then
    line="$line (puerto $port)"
  fi
  echo "$line"
done
echo ""
echo "Logs en: $LOG_DIR"
echo "Para detener: sh run-services.sh --stop --search_repos_by \"$SEARCH_REPOS_BY\""
