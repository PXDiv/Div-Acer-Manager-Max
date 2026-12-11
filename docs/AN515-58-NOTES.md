# Notas técnicas — Acer Nitro AN515-58

Documento de trabajo del fork. Recoge lo que se sabe del modelo, las decisiones tomadas y las limitaciones conocidas.

## 1. Hardware y sistema

| Dato | Valor |
|---|---|
| Modelo | Acer Nitro AN515-58 |
| BIOS | V2.21 (2026-06-09) |
| Placa | `Jimny_ADH` |
| CPU | Intel 12.ª generación (Alder Lake) |
| GPU | Intel UHD + NVIDIA RTX 2050 |
| Distro | Debian 13 (trixie) |
| Kernel | `6.12.121+deb13-amd64` |
| Secure Boot | Activado (shim de Debian) |

## 2. Cadena de control

```
DAMX GUI (Avalonia/.NET 9)
        │  socket /var/run/DAMX.sock
        ▼
DAMX-Daemon (Python, root)
        │  escritura/lectura sysfs
        ▼
linuwu_sense.ko
        │  WMI / EC Acer
        ▼
Hardware (fans, perfiles, RGB)
```

Rutas principales:

```text
/sys/module/linuwu_sense/drivers/platform:acer-wmi/acer-wmi/
├── nitro_sense/
│   ├── fan_speed
│   ├── battery_limiter
│   ├── battery_calibration
│   ├── backlight_timeout
│   └── usb_charging
└── four_zoned_kb/
    ├── per_zone_mode
    └── four_zone_mode
```

El daemon espera exactamente el módulo `linuwu_sense`; por eso el fork conserva ese nombre y esas rutas.

## 3. Estado del soporte

- El AN515-58 está en la lista de compatibilidad de DAMX con el perfil `nitro_sense`.
- `acer_wmi` (driver de serie) expone perfiles térmicos, pero **no** fans ni RGB.
- Para fans y RGB hace falta `linuwu_sense`.
- No existe el perfil `turbo` en este equipo; las opciones reales son:
  `low-power quiet balanced balanced-performance performance`.

## 4. El problema del RGB (crítico)

En el AN515-58, el driver estándar de `Div-Linuwu-Sense` detecta el teclado de 4 zonas (`four_zone_kb = 1`), pero las escrituras RGB **no encienden el teclado**. En modo estático incluso puede apagarlo.

Referencias:

- DAMX #241: <https://github.com/PXDiv/Div-Acer-Manager-Max/issues/241>
- Linuwu-Sense #99: <https://github.com/0x7375646F/Linuwu-Sense/issues/99>
- Fix de `fabiannabil1`: <https://github.com/fabiannabil1/Linuwu-AN515-58-Linuwu-Sense-Fix>
- Reescritura en `acer-wmi-linuwu`: commit `bb49054` de <https://github.com/adityaruplaha/acer-wmi-linuwu>

El protocolo alternativo hace lo siguiente:

1. Consulta `GET_GAMING_SYS_INFO`.
2. Enciende las zonas con `SET_GAMING_LED`.
3. Escribe cada zona con el método 6, en 4 bytes y con el brillo aplicado.
4. Activa el modo estático con el payload de 16 bytes del método 20.

Este fork portará ese protocolo a `driver/src/linuwu_sense.c` manteniendo el nombre del módulo.

**Riesgo:** el equipo de referencia usa BIOS V2.21. Si el protocolo no funciona aquí, no se avanza a la GUI hasta resolverlo con trazas de `dmesg`/WMI.

## 5. Decisión sobre el kernel

- El código declara compatibilidad con 6.12 solo para `unaligned.h`, pero la API de `platform_profile` que usa (`platform_profile_ops`, `devm_platform_profile_register`, `platform_profile_notify(dev)`) llegó en **6.14**.
- Por eso el driver actual **no compilaba** en 6.12. Se añadió una capa de compatibilidad condicional (`#if LINUX_VERSION_CODE < KERNEL_VERSION(6,14,0)`) que usa la API antigua `platform_profile_handler`.
- Con ese cambio, `driver/src/linuwu_sense.ko` compila limpiamente en `6.12.121+deb13-amd64`.
- El parche está en `driver/patches/0001-platform-profile-kernel-6.12.patch`.
- **No se actualizará a backports 7.x** durante el desarrollo: el driver NVIDIA 550.163.01 es la dependencia más frágil y no queremos mezclar dos cambios de riesgo.

Si en el futuro se sube de kernel, la ruta nueva (≥ 6.14) sigue disponible sin cambios.

## 6. Secure Boot y MOK

Secure Boot está activado. El módulo se firma con una clave MOK propia:

```text
/var/lib/damx/secureboot/MOK.priv   (root, nunca al repositorio)
/var/lib/damx/secureboot/MOK.der
```

Pasos: generar clave → firmar `.ko` → `mokutil --import` → reiniciar → enrollar en la pantalla azul.

Cada vez que se recompile el módulo hay que volver a firmarlo. En la Fase 3 esto se automatiza en el instalador.

## 7. Limitaciones de firmware

- **Battery limiter:** en BIOS ≥ V2.19 la orden se acepta pero no tiene efecto (DAMX #184). Es comportamiento del firmware; no se promete como funcional.
- **LCD override:** requiere forzar `nitro_v4`; fuera del alcance inicial.
- **Turbo:** no existe en este modelo.
- **Teclado:** es de 4 zonas, no por tecla.

## 8. Recuperación

Si el módulo falla o el teclado queda apagado:

```zsh
sudo make -C driver uninstall
sudo rmmod linuwu_sense 2>/dev/null
sudo rm -f /etc/modprobe.d/blacklist-acer_wmi.conf
sudo modprobe acer_wmi
```

Antes de reiniciar tras un fallo, comprobar:

```zsh
lsmod | grep -E 'linuwu_sense|acer_wmi'
sudo dmesg | tail -100
```

## 9. Evidencias

Las pruebas reales se guardan en `docs/evidence/`. Ver `docs/EVIDENCE.md`.

## 10. Entorno de desarrollo (VSCode)

Si VSCode marca en rojo los `#include <linux/...>` con mensajes como
`cannot open source file "linux/init.h"`, **no es un error de sintaxis del C**.
El C/C++ IntelliSense no conoce las rutas de los headers del kernel, que en
Debian viven en `/usr/src/linux-headers-*` y no en `/usr/include`. El módulo
compila correctamente con `make`.

Para generar la configuración de IntelliSense con el kernel en ejecución:

```zsh
./scripts/gen-vscode-config.sh
```

Luego, en VSCode:

1. `Ctrl+Shift+P` → `C/C++: Reset IntelliSense Database`
2. `Ctrl+Shift+P` → `Developer: Reload Window`

El archivo generado es `.vscode/c_cpp_properties.json`. Hay que regenerarlo
después de cambiar de kernel. `.vscode/settings.json` oculta los artefactos
(`.o`, `.ko`, `.mod.c`, `.*.cmd`) para que no aparezcan en el explorador ni
IntelliSense intente analizarlos.

Diagnóstico rápido para confirmar que el problema es solo del editor:

```zsh
make -C driver clean
make -C driver
```

Si `make` termina con `linuwu_sense.ko` y sin errores, el código está bien.
