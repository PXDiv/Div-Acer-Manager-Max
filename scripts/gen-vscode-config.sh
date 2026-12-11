#!/usr/bin/env zsh
# Genera .vscode/c_cpp_properties.json con las rutas reales de los headers
# del kernel en ejecución. Sin esto, el C/C++ de VSCode marca en rojo todos
# los #include <linux/...> aunque el módulo compile perfectamente con make.
#
# Uso:
#   ./scripts/gen-vscode-config.sh
#
# Regenerar después de cambiar de kernel.

emulate -L zsh
set -eu

REPO_DIR=${0:A:h:h}
KERNEL=$(uname -r)
KCOMMON="/usr/src/linux-headers-${KERNEL%-*}-common"
KBUILD="/usr/src/linux-headers-${KERNEL}"

if [[ ! -d "$KCOMMON" || ! -d "$KBUILD" ]]; then
  print -u2 "No encuentro los headers del kernel $KERNEL."
  print -u2 "  Esperado: $KCOMMON"
  print -u2 "  Esperado: $KBUILD"
  print -u2 ""
  print -u2 "Instala los headers con:"
  print -u2 "  sudo apt install linux-headers-$KERNEL"
  exit 1
fi

python3 - "$REPO_DIR" "$KERNEL" "$KCOMMON" "$KBUILD" <<'PY'
import json
import os
import sys

repo, kernel, common, build = sys.argv[1:5]

config = {
    "version": 4,
    "configurations": [
        {
            "name": f"Kernel module ({kernel})",
            "compilerPath": "/usr/bin/gcc",
            "cStandard": "gnu11",
            "intelliSenseMode": "linux-gcc-x64",
            "includePath": [
                "${workspaceFolder}/driver/src",
                f"{common}/arch/x86/include",
                f"{build}/arch/x86/include/generated",
                f"{common}/include",
                f"{build}/include",
                f"{common}/arch/x86/include/uapi",
                f"{build}/arch/x86/include/generated/uapi",
                f"{common}/include/uapi",
                f"{build}/include/generated/uapi",
            ],
            "defines": [
                "__KERNEL__",
                "MODULE",
                'KBUILD_MODNAME="linuwu_sense"',
                'KBUILD_BASENAME="linuwu_sense"',
                "__KBUILD_MODNAME=kmod_linuwu_sense",
                "CC_USING_FENTRY",
            ],
            "forcedInclude": [
                f"{common}/include/linux/compiler-version.h",
                f"{common}/include/linux/kconfig.h",
                f"{common}/include/linux/compiler_types.h",
            ],
        }
    ],
}

out_dir = os.path.join(repo, ".vscode")
os.makedirs(out_dir, exist_ok=True)
out_file = os.path.join(out_dir, "c_cpp_properties.json")
with open(out_file, "w", encoding="utf-8") as fh:
    json.dump(config, fh, indent=2)
    fh.write("\n")

print(f"Escrito {out_file}")
print(f"Kernel: {kernel}")
PY

print ""
print "Reinicia IntelliSense si VSCode estaba abierto:"
print "  Ctrl+Shift+P → 'C/C++: Reset IntelliSense Database'"
print "  Ctrl+Shift+P → 'Developer: Reload Window'"
