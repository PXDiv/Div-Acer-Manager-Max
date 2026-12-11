# Driver vendorizado — notas del fork

Este directorio contiene una copia de `Div-Linuwu-Sense`, el driver usado por DAMX.

## Origen

| Dato | Valor |
|---|---|
| Repositorio | <https://github.com/PXDiv/Div-Linuwu-Sense> |
| Commit vendorizado | `a02ef398ea04c6a478a590e727683f831e6e08d8` |
| Fecha del commit | 2026-11-16 |
| Módulo resultante | `linuwu_sense.ko` |

El commit exacto también está en `UPSTREAM_COMMIT`.

## Licencia

- El código fuente declara `SPDX-License-Identifier: GPL-2.0-or-later`.
- El archivo `LICENSE` del repositorio es **GNU GPL v3**.
- `GPL-2.0-or-later` permite distribuir bajo GPLv3, por lo que es compatible con la licencia GPL-3.0 de DAMX.
- Se conservan los avisos de copyright originales.

## Alcance del fork

En la Fase 1 se añadirá el **protocolo alternativo de iluminación RGB para el Acer Nitro AN515-58**, manteniendo el nombre `linuwu_sense` y las rutas sysfs que espera el daemon de DAMX.

Cambios previstos:

1. Quirk específico para `Nitro AN515-58`.
2. Encendido de las 4 zonas con `SET_GAMING_LED` antes de escribir colores.
3. Escritura por zona con el método 6, 4 bytes y brillo aplicado.
4. Activación del modo estático con el payload de 16 bytes del método 20.

## Cambios ya aplicados en este fork

### 0001 — Compatibilidad de `platform_profile` con kernel 6.12

El código original usa la API nueva de `platform_profile` (kernel 6.14+). Debian 13 usa 6.12, así que se añadió una capa condicional:

- `#if LINUX_VERSION_CODE < KERNEL_VERSION(6,14,0)` usa `struct platform_profile_handler`.
- La ruta ≥ 6.14 se conserva intacta.
- `platform_profile_notify()` y `platform_profile_remove()` se ajustan según la versión.

Parche: `driver/patches/0001-platform-profile-kernel-6.12.patch`.

Resultado: el módulo compila en `6.12.121+deb13-amd64` (evidencia en `docs/evidence/2026-12-11/01-driver-build.txt`).

## Créditos

- `0x7375646F` — Linuwu-Sense original.
- `Div Sharp (PXDiv)` — Div-Linuwu-Sense y DAMX.
- `fabiannabil1` — protocolo de iluminación del AN515-58.
- `adityaruplaha` — reescritura del protocolo en `acer-wmi-linuwu`.
- `BillyAddlers` — confirmación del protocolo en el AN515-55.

## Compilar e instalar

```zsh
make -C driver
sudo make -C driver install
```

Con Secure Boot activo, el `.ko` debe firmarse antes de instalarlo. Ver `docs/AN515-58-NOTES.md`.

## Advertencia

El driver interactúa con WMI/EC de bajo nivel. Un uso incorrecto puede afectar a ventiladores, perfiles o iluminación. Se recomienda tener claro el procedimiento de recuperación antes de instalarlo.
