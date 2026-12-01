#!/usr/bin/env bash

# Salir si ocurre un error inesperado no controlado
set -e

# ==========================================
# 1. Rutas base
# ==========================================
BASE_REPOS_DIR="/c/Development/workspaces"
WORKSPACE_PATH="/c/Development/worktrees"

# ==========================================
# 2. Valores por defecto
# ==========================================
SEARCH_REPOS_BY=""
WORK_BRANCH=""
RELEASE_BRANCH=""
DEFAULT_BRANCH="master"

# ==========================================
# 3. Parseo de parámetros
# ==========================================
while [ $# -gt 0 ]; do
  case "$1" in
    --search_repos_by)
      SEARCH_REPOS_BY="$2"
      shift 2
      ;;
    --work_branch)
      WORK_BRANCH="$2"
      shift 2
      ;;
    --release_branch)
      RELEASE_BRANCH="$2"
      shift 2
      ;;
    --default_branch)
      DEFAULT_BRANCH="$2"
      shift 2
      ;;
    -h|--help)
      echo "Uso:"
      echo "  $0 \\"
      echo "    --search_repos_by \"<patron>\" \\"
      echo "    --work_branch \"<rama-trabajo>\" \\"
      echo "    --release_branch \"<rama-release>\" \\"
      echo "    --default_branch \"<rama-default>\""
      exit 0
      ;;
    -*)
      echo "❌ Error: Opción desconocida: $1" >&2
      exit 1
      ;;
    *)
      # Argumento posicional no esperado
      shift
      ;;
  esac
done

# Validar parámetros requeridos
if [ -z "$WORK_BRANCH" ]; then
  echo "❌ Error: Debes especificar la rama de trabajo con --work_branch." >&2
  exit 1
fi

if [ -z "$SEARCH_REPOS_BY" ]; then
  echo "❌ Error: Debes especificar el patrón de repositorios con --search_repos_by." >&2
  exit 1
fi

# ==========================================
# 4. Búsqueda y filtrado de repositorios
# ==========================================
if [ ! -d "$BASE_REPOS_DIR" ]; then
  echo "❌ Error: No existe el directorio base de repositorios en: $BASE_REPOS_DIR" >&2
  exit 1
fi

SELECTED_REPOS=()
while IFS= read -r repo; do
  [ -n "$repo" ] && SELECTED_REPOS+=("$repo")
done < <(ls -1 "$BASE_REPOS_DIR" 2>/dev/null | grep -E "$SEARCH_REPOS_BY" || true)

if [ ${#SELECTED_REPOS[@]} -eq 0 ]; then
  echo "⚠️  No se encontró ningún repositorio que coincida con: '$SEARCH_REPOS_BY' en $BASE_REPOS_DIR"
  exit 0
fi

echo "=========================================="
echo "🎯 Work branch:      $WORK_BRANCH"
echo "🔍 Filtro repos:     $SEARCH_REPOS_BY"
echo "📦 Release branch:   ${RELEASE_BRANCH:-[No especificado]}"
echo "🛡️  Default branch:   $DEFAULT_BRANCH"
echo "📁 Destino:          $WORKSPACE_PATH/$WORK_BRANCH"
echo "Repositorios encontrados (${#SELECTED_REPOS[@]}):"
for r in "${SELECTED_REPOS[@]}"; do echo "  - $r"; done
echo "=========================================="

mkdir -p "$WORKSPACE_PATH/$WORK_BRANCH"

# ==========================================
# 5. Procesamiento de cada repositorio
# ==========================================
for repo in "${SELECTED_REPOS[@]}"; do
  clean_repo="${repo%/}"
  original_repo="$BASE_REPOS_DIR/$clean_repo"
  target_worktree="$WORKSPACE_PATH/$WORK_BRANCH/$clean_repo"

  echo ""
  echo ">>> Procesando: $clean_repo"

  # 1. Validar que sea un repositorio Git válido
  if [ ! -d "$original_repo/.git" ] && [ ! -f "$original_repo/HEAD" ]; then
    echo "⚠️  [SALTADO] '$clean_repo' no es un repositorio Git válido."
    continue
  fi

  # 2. Limpiar referencias a worktrees desincronizados
  git -C "$original_repo" worktree prune 2>/dev/null || true

  # 3. Validar si el worktree ya existe
  if [ -d "$target_worktree" ]; then
    if [ -e "$target_worktree/.git" ]; then
      echo "ℹ️  [YA EXISTE] El worktree ya está listo en: $target_worktree"
      continue
    else
      echo "⚠️  [CARPETA HUÉRFANA] La carpeta existe pero no es un worktree válido. Eliminando..."
      rm -rf "$target_worktree"
    fi
  fi

  # 4. Determinar rama base remota (Release vs Default)
  SOURCE_BASE=""

  if [ -n "$RELEASE_BRANCH" ]; then
    echo "   Buscando '$RELEASE_BRANCH' en origin..."
    if git -C "$original_repo" fetch origin "$RELEASE_BRANCH" 2>/dev/null && \
       git -C "$original_repo" show-ref --verify --quiet "refs/remotes/origin/$RELEASE_BRANCH"; then
      SOURCE_BASE="origin/$RELEASE_BRANCH"
      echo "   ✔ Rama release encontrada: $SOURCE_BASE"
    else
      echo "   ⚠️  La rama release '$RELEASE_BRANCH' no existe en origin."
    fi
  fi

  # Si no hay release o no existió en remoto, fallback a default_branch
  if [ -z "$SOURCE_BASE" ]; then
    echo "   Intentando fallback a '$DEFAULT_BRANCH'..."
    if git -C "$original_repo" fetch origin "$DEFAULT_BRANCH" 2>/dev/null && \
       git -C "$original_repo" show-ref --verify --quiet "refs/remotes/origin/$DEFAULT_BRANCH"; then
      SOURCE_BASE="origin/$DEFAULT_BRANCH"
      echo "   ✔ Usando rama default: $SOURCE_BASE"
    else
      echo "❌ [ERROR] Ni '$RELEASE_BRANCH' ni '$DEFAULT_BRANCH' existen en origin para $clean_repo. Omitiendo..."
      continue
    fi
  fi

  # 5. Crear el worktree
  if git -C "$original_repo" show-ref --verify --quiet "refs/heads/$WORK_BRANCH"; then
    echo "   ℹ️  La rama local '$WORK_BRANCH' ya existía, vinculando worktree..."
    if ! git -C "$original_repo" worktree add "$target_worktree" "$WORK_BRANCH" 2>/dev/null; then
      echo "❌ [ERROR] No se pudo enlazar el worktree a la rama existente '$WORK_BRANCH'."
      continue
    fi
  else
    echo "   🌱 Creando nueva rama '$WORK_BRANCH' desde $SOURCE_BASE..."
    if ! git -C "$original_repo" worktree add -b "$WORK_BRANCH" "$target_worktree" "$SOURCE_BASE" 2>/dev/null; then
      echo "❌ [ERROR] Falló la creación del worktree desde $SOURCE_BASE."
      continue
    fi
  fi

  echo "✅ Worktree creado con éxito en: $target_worktree"
done

echo ""
echo "🎉 ¡Finalizado el procesamiento de worktrees!"