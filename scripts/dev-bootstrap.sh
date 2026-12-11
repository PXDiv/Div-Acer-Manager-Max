#!/usr/bin/env zsh
# Comprueba que el entorno tenga todo lo necesario para construir DAMX y el driver.
# No instala nada y no modifica el sistema.

emulate -L zsh
set -u

REPO_DIR=${0:A:h:h}
KERNEL=$(uname -r)
HEADERS_DIR="/usr/src/linux-headers-${KERNEL}"
MISSING=()
WARN=()

usage() {
  print -- "Uso: ${0:t} [--build-driver]"
  print -- ""
  print -- "  --build-driver   Además de comprobar, compila driver/src/linuwu_sense.ko"
  print -- "  --help           Muestra esta ayuda"
}

check_cmd() {
  local cmd=$1
  if command -v "$cmd" >/dev/null 2>&1; then
    printf '  ✅ %-10s %s\n' "$cmd" "$(command -v "$cmd")"
  else
    printf '  ❌ %-10s FALTA\n' "$cmd"
    MISSING+=("$cmd")
  fi
}

BUILD_DRIVER=false
for arg in "$@"; do
  case "$arg" in
    --build-driver) BUILD_DRIVER=true ;;
    --help|-h) usage; exit 0 ;;
    *) print -u2 "Opción desconocida: $arg"; usage; exit 2 ;;
  esac
done

print -- "== DAMX — comprobación de entorno =="
print -- "Repositorio : $REPO_DIR"
print -- "Kernel      : $KERNEL"
print -- "Fecha       : $(date)"
print -- ""

print -- "== Herramientas =="
for cmd in gcc make dkms mokutil openssl rsync git python3; do
  check_cmd "$cmd"
done

if command -v dotnet >/dev/null 2>&1; then
  printf '  ✅ %-10s %s (%s)\n' "dotnet" "$(command -v dotnet)" "$(dotnet --version 2>/dev/null)"
else
  printf '  ❌ %-10s FALTA (ver instrucciones abajo)\n' "dotnet"
  MISSING+=("dotnet")
fi
print -- ""

print -- "== Kernel headers =="
if [[ -d "$HEADERS_DIR" ]]; then
  print -- "  ✅ $HEADERS_DIR"
  if [[ -x "$HEADERS_DIR/scripts/sign-file" ]]; then
    print -- "  ✅ sign-file disponible"
  else
    print -- "  ⚠️  sign-file no encontrado; revisar linux-headers"
    WARN+=("sign-file")
  fi
else
  print -- "  ❌ No existe $HEADERS_DIR"
  MISSING+=("linux-headers")
fi
print -- ""

print -- "== Secure Boot =="
if command -v mokutil >/dev/null 2>&1; then
  sb=$(mokutil --sb-state 2>&1 | head -1)
  print -- "  $sb"
  if [[ "$sb" == *"enabled"* ]]; then
    print -- "  ⚠️  Secure Boot activo: el módulo deberá firmarse con MOK."
    WARN+=("secureboot")
  fi
else
  print -- "  ⚠️  mokutil no disponible; no se puede comprobar Secure Boot"
  WARN+=("mokutil")
fi
print -- ""

print -- "== Driver vendorizado =="
if [[ -f "$REPO_DIR/driver/src/linuwu_sense.c" ]]; then
  print -- "  ✅ driver/src/linuwu_sense.c"
  if [[ -f "$REPO_DIR/driver/UPSTREAM_COMMIT" ]]; then
    print -- "  ✅ commit upstream: $(<"$REPO_DIR/driver/UPSTREAM_COMMIT")"
  fi
else
  print -- "  ❌ Falta driver/src/linuwu_sense.c"
  MISSING+=("driver")
fi
print -- ""

if (( ${#MISSING} > 0 )); then
  print -- "== Faltan dependencias =="
  print -- "  ${(j:, :)MISSING}"
  print -- ""
  print -- "En Debian/Ubuntu:"
  print -- "  sudo apt install build-essential dkms mokutil openssl rsync python3"
  print -- ""
  print -- "Para .NET 9 (sin root):"
  print -- "  curl -fsSL https://dot.net/v1/dotnet-install.sh -o /tmp/dotnet-install.sh"
  print -- "  bash /tmp/dotnet-install.sh --channel 9.0 --install-dir \"\$HOME/.dotnet\""
  print -- "  print -r -- 'export DOTNET_ROOT=\"\$HOME/.dotnet\"' >> ~/.zshrc"
  print -- "  print -r -- 'export PATH=\"\$HOME/.dotnet:\$PATH\"' >> ~/.zshrc"
  print -- "  source ~/.zshrc && rehash"
  exit 1
fi

if [[ "$BUILD_DRIVER" == true ]]; then
  print -- "== Compilando driver =="
  if make -C "$REPO_DIR/driver"; then
    print -- "  ✅ driver/src/linuwu_sense.ko generado"
  else
    print -- "  ❌ Falló la compilación del driver"
    exit 1
  fi
fi

print -- "== VSCode (opcional) =="
if [[ -f "$REPO_DIR/.vscode/c_cpp_properties.json" ]]; then
  if grep -q "$KERNEL" "$REPO_DIR/.vscode/c_cpp_properties.json"; then
    print -- "  ✅ IntelliSense configurado para $KERNEL"
  else
    print -- "  ⚠️  .vscode/c_cpp_properties.json es de otro kernel"
    print -- "     Ejecuta: ./scripts/gen-vscode-config.sh"
    WARN+=("vscode")
  fi
else
  print -- "  ⚠️  Sin .vscode/c_cpp_properties.json"
  print -- "     Ejecuta: ./scripts/gen-vscode-config.sh"
  WARN+=("vscode")
fi
print -- ""

print -- "== Resultado =="
if (( ${#WARN} > 0 )); then
  print -- "  Entorno listo con advertencias: ${(j:, :)WARN}"
else
  print -- "  Entorno listo."
fi
print -- ""
print -- "Siguiente paso: Fase 0 → revisar cambios antes de commit."
