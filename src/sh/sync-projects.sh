#!/usr/bin/env bash

# ==============================================================================
# Script: sync-projects.sh
# Uso con flags nombrados:
#   sh sync-projects.sh \
#     --default_branch "development" \
#     --update_from "performance/springboot-4.2.0-upgrade" \
#     --work_branch "wb/workspace-config" \
#     --search_repos_by "yappy-"
# ==============================================================================

set -u

# ==========================================
# 1. Valores por defecto
# ==========================================
DEFAULT_BRANCH="development"
UPDATE_FROM_BRANCH=""
WORK_BRANCH=""
SEARCH_REPOS_BY="yappy-"

ROOT="$(pwd)"
LOG="$ROOT/sync.log"
: > "$LOG"

# ==========================================
# 2. Parseo de parámetros
# ==========================================
while [ $# -gt 0 ]; do
  case "$1" in
    --default_branch)
      DEFAULT_BRANCH="$2"
      shift 2
      ;;
    --update_from|--update_from_branch|--release)
      UPDATE_FROM_BRANCH="$2"
      shift 2
      ;;
    --work_branch|--desired_local_branch)
      WORK_BRANCH="$2"
      shift 2
      ;;
    --search_repos_by)
      SEARCH_REPOS_BY="$2"
      shift 2
      ;;
    -h|--help)
      echo "Uso: $0 [opciones]"
      echo ""
      echo "Opciones:"
      echo "  --default_branch   <rama>    Rama remota base/fallback (default: development)"
      echo "  --update_from      <rama>    Rama remota preferida a traer (ej: feature/..., performance/...)"
      echo "  --work_branch      <rama>    Rama local objetivo (opcional; si se omite, usa la actual)"
      echo "  --search_repos_by  <patron>  Regex para filtrar carpetas de repos (default: yappy-)"
      echo ""
      echo "Ejemplos:"
      echo "  $0 --default_branch \"development\" --update_from \"performance/springboot-4.2.0\""
      echo "  $0 --default_branch \"master\" --update_from \"release/REP-123\" --work_branch \"wb/YNC-4163\""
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

# Si no se pasó --update_from, usamos la default_branch
if [ -z "$UPDATE_FROM_BRANCH" ]; then
  UPDATE_FROM_BRANCH="$DEFAULT_BRANCH"
fi

log() { echo "[$(date +%T)] [$project] $*" | tee -a "$LOG"; }

# ==========================================
# 3. Función de sincronización por repo
# ==========================================
sync_project() {
  local dir="$1"
  cd "$dir" || return 1

  # Fetch silencioso y poda de ramas eliminadas
  if ! git fetch origin --prune -q 2>>"$LOG"; then
    log "❌ Error: 'git fetch' falló en origin"
    return 1
  fi

  # 1. Asegurar la rama local de trabajo
  local current_branch
  current_branch="$(git branch --show-current 2>/dev/null || echo "")"

  if [[ -n "$WORK_BRANCH" && "$current_branch" != "$WORK_BRANCH" ]]; then
    if git show-ref --verify --quiet "refs/heads/$WORK_BRANCH"; then
      git checkout -q --ignore-other-worktrees "$WORK_BRANCH" 2>/dev/null || \
      git checkout -q "$WORK_BRANCH" || { log "❌ No se pudo cambiar a la rama local '$WORK_BRANCH'"; return 1; }
    else
      git checkout -q -b "$WORK_BRANCH" || { log "❌ No se pudo crear la rama local '$WORK_BRANCH'"; return 1; }
    fi
    current_branch="$WORK_BRANCH"
  fi

  # 2. Determinar la fuente remota (Update From vs Default)
  local source_branch="$DEFAULT_BRANCH"
  if git ls-remote --exit-code --heads origin "$UPDATE_FROM_BRANCH" >/dev/null 2>&1; then
    source_branch="$UPDATE_FROM_BRANCH"
  else
    if [[ "$UPDATE_FROM_BRANCH" != "$DEFAULT_BRANCH" ]]; then
      log "⚠️  '$UPDATE_FROM_BRANCH' no existe en remoto -> usando fallback a 'origin/$DEFAULT_BRANCH'"
    fi
  fi

  # 3. Stash preventivo si hay cambios sin commitear
  local stashed=0
  if [[ -n "$(git status --porcelain)" ]]; then
    git stash push -u -m "sync-projects $(date +%F_%T)" -q || { log "❌ 'git stash' falló"; return 1; }
    stashed=1
  fi

  local err=0

  # 4. Fusionar la fuente remota en la rama actual
  log "Fusionando 'origin/$source_branch' en '$current_branch'..."
  if ! git merge --no-edit -q "origin/$source_branch" 2>>"$LOG"; then
    log "❌ Conflicto o error al fusionar 'origin/$source_branch'"
    err=1
  fi

  # 5. Restaurar stash si se aplicó
  if [[ $stashed -eq 1 ]]; then
    if ! git stash pop -q 2>>"$LOG"; then
      mapfile -t conflicts < <(git diff --name-only --diff-filter=U)
      if [[ ${#conflicts[@]} -gt 0 ]]; then
        for f in "${conflicts[@]}"; do
          git checkout --theirs -- "$f" && git reset -q -- "$f"
        done
        git stash drop -q
        log "⚠️  Conflictos de stash resueltos a favor del stash local: ${conflicts[*]}"
      else
        log "⚠️  'git stash pop' falló sin conflictos; cambios guardados en 'git stash list'"
        return 1
      fi
    fi
  fi

  [[ $err -eq 0 ]] && log "✔ OK ($current_branch <- origin/$source_branch)"
  return $err
}

# ==========================================
# 4. Búsqueda y ejecución
# ==========================================
SELECTED_DIRS=()
for d in "$ROOT"/*/; do
  [ -d "$d" ] || continue
  dirname="$(basename "$d")"
  if echo "$dirname" | grep -E "$SEARCH_REPOS_BY" >/dev/null 2>&1; then
    if [[ -e "$d/.git" ]]; then
      SELECTED_DIRS+=("$d")
    fi
  fi
done

if [ ${#SELECTED_DIRS[@]} -eq 0 ]; then
  echo "⚠️  No se encontraron repositorios válidos que coincidan con: '$SEARCH_REPOS_BY' en $ROOT"
  exit 0
fi

echo "=========================================="
echo "📁 Directorio base:   $ROOT"
echo "🔍 Filtro repos:      $SEARCH_REPOS_BY"
echo "🎯 Rama local:        ${WORK_BRANCH:-[Mantener rama actual]}"
echo "📥 Rama a traer:      $UPDATE_FROM_BRANCH"
echo "🛡️  Rama default:      $DEFAULT_BRANCH"
echo "Repositorios a sincronizar (${#SELECTED_DIRS[@]}):"
for d in "${SELECTED_DIRS[@]}"; do echo "  - $(basename "$d")"; done
echo "=========================================="

ok=(); fail=()

for dir in "${SELECTED_DIRS[@]}"; do
  project="$(basename "$dir")"
  echo ""
  echo ">>> Sincronizando: $project"
  if sync_project "$dir"; then
    ok+=("$project")
  else
    fail+=("$project")
  fi
done

echo ""
echo "=========================================="
echo "✔ OK:     ${ok[*]:-ninguno}"
echo "❌ FALLÓ:  ${fail[*]:-ninguno} (detalle en $LOG)"
echo "=========================================="

[[ ${#fail[@]} -eq 0 ]]