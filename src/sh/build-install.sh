#!/usr/bin/env bash

# ==============================================================================
# Script: build-install.sh
# Uso:
#   sh build-install.sh
#   sh build-install.sh --search_repos_by "transaction-"
#   sh build-install.sh --search_repos_by "dependencies|library|parent" --version "workspace"
# ==============================================================================

set -e

# ==========================================
# ☕ Constantes fijas de Java
# ==========================================
JAVA_VERSION="25"
JAVA_HOME_PATH="/c/Users/aolivares/.jdks/jdk25.0.5_1"

export JAVA_HOME="$JAVA_HOME_PATH"
export PATH="$JAVA_HOME/bin:$PATH"

# ==========================================
# ⚙️ Constantes y valores por defecto
# ==========================================
SEARCH_REPOS_BY=".*"
NEW_VERSION="workspace"

# Módulos core en orden ESTRICTO de dependencia
CORE_MODULES=(
  "dependencies"
  "library"
  "parent"
  "cross-model-json"
  "model-domain"
)

# Propiedades a actualizar con NEW_VERSION
PROPERTIES=(
  "backend-dependencies.version"
  "backend-library.version"
  "backend-parent.version"
  "cross.model.json.version"
  "backend-cross-model-json.version"
  "backend-model-domain.version"
  "cross.model.json"
)

# ==========================================
# 1. Parseo de parámetros
# ==========================================
while [ $# -gt 0 ]; do
  case "$1" in
    --search_repos_by|--repos)
      SEARCH_REPOS_BY="$2"
      shift 2
      ;;
    --version|--new_version)
      NEW_VERSION="$2"
      shift 2
      ;;
    -h|--help)
      echo "Uso: $0 [opciones]"
      echo ""
      echo "Opciones:"
      echo "  --search_repos_by <patron>  Regex para filtrar módulos (default: '.*')"
      echo "  --version         <version> Versión para pom.xml y properties (default: 'workspace')"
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

echo "☕ Usando JAVA_HOME: $JAVA_HOME"
java -version 2>&1 | head -n 1

# ==========================================
# 2. Descubrimiento y ordenamiento estricto
# ==========================================
ALL_MATCHED_DIRS=()
for d in ./*/; do
  [ -d "$d" ] || continue
  dirname="$(basename "$d")"
  if echo "$dirname" | grep -E "$SEARCH_REPOS_BY" >/dev/null 2>&1; then
    if [ -f "$d/pom.xml" ]; then
      ALL_MATCHED_DIRS+=("$dirname")
    fi
  fi
done

if [ ${#ALL_MATCHED_DIRS[@]} -eq 0 ]; then
  echo "⚠️ No se encontraron directorios con 'pom.xml' que coincidan con: '$SEARCH_REPOS_BY'"
  exit 0
fi

ORDERED_DIRS=()
USED_DIRS=()

# 1. Prioridad: módulos core en orden estricto
for core in "${CORE_MODULES[@]}"; do
  for d in "${ALL_MATCHED_DIRS[@]}"; do
    if [[ "$d" =~ $core ]]; then
      if [[ ! " ${USED_DIRS[*]:-} " =~ " ${d} " ]]; then
        ORDERED_DIRS+=("$d")
        USED_DIRS+=("$d")
        break
      fi
    fi
  done
done

# 2. Módulos restantes (servicios u otros repos)
for d in "${ALL_MATCHED_DIRS[@]}"; do
  if [[ ! " ${USED_DIRS[*]:-} " =~ " ${d} " ]]; then
    ORDERED_DIRS+=("$d")
    USED_DIRS+=("$d")
  fi
done

echo ""
echo "=========================================================="
echo "📋 Módulos a procesar en orden (${#ORDERED_DIRS[@]}):"
for idx in "${!ORDERED_DIRS[@]}"; do
  echo "  $((idx + 1)). ${ORDERED_DIRS[$idx]}"
done
echo "=========================================================="

# ==========================================================
# 🔧 Paso 1: Actualizando versiones (preservando comentarios)
# ==========================================================
echo ""
echo "=========================================================="
echo "🔧 Paso 1: Actualizando versiones (preservando comentarios)"
echo "=========================================================="

for module_dir in "${ORDERED_DIRS[@]}"; do
  pom_file="./$module_dir/pom.xml"

  echo "📄 Procesando: $pom_file"

  python3 - <<EOF
import re

pom_path = "$pom_file"
new_val = "$NEW_VERSION"
java_ver = "$JAVA_VERSION"
props = set("${PROPERTIES[*]}".split())
java_props = {"java.version", "maven.compiler.source", "maven.compiler.target", "maven.compiler.release"}

with open(pom_path, 'r', encoding='utf-8') as f:
    content = f.read()

# 1. Actualizar las propiedades generales en <properties>
for prop in props:
    pattern = rf"(<{prop}>)[^<]*(</{prop}>)"
    if re.search(pattern, content):
        content = re.sub(pattern, rf"\g<1>{new_val}\g<2>", content)
        print(f"  ✔ Propiedad <{prop}> actualizada a {new_val}")

# 1.1 Actualizar propiedades de Java a Java 25
for prop in java_props:
    pattern = rf"(<{prop}>)[^<]*(</{prop}>)"
    if re.search(pattern, content):
        content = re.sub(pattern, rf"\g<1>{java_ver}\g<2>", content)
        print(f"  ☕ Propiedad <{prop}> actualizada a {java_ver}")

# 2. Manejo de bloques <parent> (respetar Spring Boot, actualizar si es interno)
def update_parent(match):
    block = match.group(0)
    if "spring-boot" in block or "org.springframework" in block:
        print("  ℹ Bloque <parent> de Spring Boot intacto.")
        return block
    print(f"  ✔ <parent> interno actualizado a {new_val}")
    return re.sub(r"(<version>)[^<]*(</version>)", rf"\g<1>{new_val}\g<2>", block, count=1)

content = re.sub(r"<parent>.*?</parent>", update_parent, content, flags=re.DOTALL)

# 3. Actualizar la versión PROPIA del proyecto
lines = content.splitlines(keepends=True)
new_lines = []
in_parent = False
in_dependencies = False
project_version_updated = False

for line in lines:
    if "<parent>" in line:
        in_parent = True
    if "</parent>" in line:
        in_parent = False
        new_lines.append(line)
        continue

    if "<dependencies>" in line:
        in_dependencies = True

    if not in_parent and not in_dependencies and not project_version_updated:
        if re.search(r"<version>[^<]*</version>", line):
            old_ver = re.search(r"<version>([^<]*)</version>", line).group(1)
            if old_ver != new_val:
                line = re.sub(r"(<version>)[^<]*(</version>)", rf"\g<1>{new_val}\g<2>", line)
                print(f"  ✔ Versión propia del proyecto: {old_ver} -> {new_val}")
            project_version_updated = True

    new_lines.append(line)

content = "".join(new_lines)

with open(pom_path, 'w', encoding='utf-8') as f:
    f.write(content)
EOF

done

# ==========================================================
# 🚀 Paso 2: Compilando e instalando con Maven (clean install)
# ==========================================================
echo ""
echo "=========================================================="
echo "🚀 Paso 2: Compilando e instalando con Maven (clean install)"
echo "=========================================================="

for idx in "${!ORDERED_DIRS[@]}"; do
  module_dir="${ORDERED_DIRS[$idx]}"
  pom_file="./$module_dir/pom.xml"

  echo ""
  echo "--------------------------------------------------------"
  echo "🔨 Compilando ($((idx + 1))/${#ORDERED_DIRS[@]}): $module_dir"
  echo "--------------------------------------------------------"

  if ! mvn clean install -f "$pom_file" -DskipTests; then
    echo ""
    echo "❌ [ERROR CRÍTICO] Falló la compilación de: $module_dir" >&2
    echo "   Deteniendo ejecución para evitar errores en cascada." >&2
    exit 1
  fi

  echo "✅ $module_dir instalado correctamente en .m2."
done

echo ""
echo "🎉 ¡Todo listo! Versiones actualizadas y ${#ORDERED_DIRS[@]} módulo(s) instalados con Java $JAVA_VERSION."