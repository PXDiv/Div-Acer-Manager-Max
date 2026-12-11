# Matriz de pruebas — Acer Nitro AN515-58

Estado real del hardware y de cada función. Se actualiza al final de cada fase.

## Equipo de referencia

| Dato | Valor |
|---|---|
| Modelo | Acer Nitro AN515-58 (`Nitro AN515-58`) |
| Placa | `Jimny_ADH` |
| BIOS | V2.21 (2026-06-09) |
| Distro | Debian GNU/Linux 13 (trixie) |
| Kernel | `6.12.121+deb13-amd64` |
| GPU | Intel UHD + NVIDIA RTX 2050 (GA107) |
| NVIDIA | 550.163.01 (DKMS) |
| Secure Boot | Activado |
| Fecha de línea base | 2026-12-11 |

## Leyenda

- ✅ Funciona
- ⚠️ Parcial o con limitaciones
- ❌ No funciona / no disponible
- ⬜ Pendiente de probar

## Matriz

| Función | Interfaz | Línea base (`acer_wmi`) | Fase 1 (`linuwu_sense`) | Fase 2 (GUI) | Notas |
|---|---|:---:|:---:|:---:|---|
| Perfiles térmicos | `/sys/firmware/acpi/platform_profile` | ✅ | ⬜ | ⬜ | Opciones: `low-power quiet balanced balanced-performance performance`. No existe `turbo`. |
| Fan automático | `nitro_sense/fan_speed` = `0,0` | ❌ | ⬜ | ⬜ | Solo disponible con `linuwu_sense`. |
| Fan manual | `nitro_sense/fan_speed` = `CPU,GPU` | ❌ | ⬜ | ⬜ | Rango 0–100. No usar 0 % bajo carga. |
| Fan máximo | `nitro_sense/fan_speed` = `100,100` | ❌ | ⬜ | ⬜ | Prueba corta y volver a `0,0`. |
| RGB 4 zonas (estático) | `four_zoned_kb/per_zone_mode` | ❌ | ⬜ | ⬜ | Requiere el protocolo alternativo del AN515-58. Riesgo conocido en BIOS V2.21. |
| RGB efectos dinámicos | `four_zoned_kb/four_zone_mode` | ❌ | ⬜ | ⬜ | Modos 0–7, dirección 1–2. |
| Brillo del teclado | `per_zone_mode` / `four_zone_mode` | ❌ | ⬜ | ⬜ | 0–100. |
| Timeout de retroiluminación | `nitro_sense/backlight_timeout` | ❌ | ⬜ | ⬜ | No expuesto por `acer_wmi`. |
| Battery limiter | `nitro_sense/battery_limiter` | ❌ | ⬜ | ⬜ | En BIOS ≥ V2.19 el firmware acepta la orden pero no la aplica. |
| Calibración de batería | `nitro_sense/battery_calibration` | ❌ | ⬜ | ⬜ | No usar sin supervisión. |
| USB charging | `nitro_sense/usb_charging` | ❌ | ⬜ | ⬜ | Solo con `linuwu_sense`. |
| LCD override | `nitro_sense/lcd_override` | ❌ | ⬜ | ⬜ | Requiere forzar `nitro_v4`; fuera del alcance inicial. |
| Temperaturas | `hwmon` | ✅ | ⬜ | ⬜ | Lectura disponible en la línea base. |
| RPM de fans | `hwmon` | ⬜ | ⬜ | ⬜ | Verificar si el driver los expone. |

## Protocolo de prueba

### 1. Fans

```zsh
BASE=/sys/module/linuwu_sense/drivers/platform:acer-wmi/acer-wmi
cat "$BASE/nitro_sense/fan_speed"
print 100,100 | sudo tee "$BASE/nitro_sense/fan_speed"
sleep 5
print 0,0 | sudo tee "$BASE/nitro_sense/fan_speed"
```

- Confirmar cambio audible/medible.
- **Siempre** volver a `0,0` (automático) al terminar.
- No dejar los fans en 0 % manual.

### 2. Perfiles térmicos

```zsh
cat /sys/firmware/acpi/platform_profile_choices
print performance | sudo tee /sys/firmware/acpi/platform_profile
cat /sys/firmware/acpi/platform_profile
print balanced | sudo tee /sys/firmware/acpi/platform_profile
```

### 3. RGB

```zsh
BASE=/sys/module/linuwu_sense/drivers/platform:acer-wmi/acer-wmi
print ff0000,00ff00,0000ff,ffffff,100 | sudo tee "$BASE/four_zoned_kb/per_zone_mode"
print 3,5,80,2,0,255,255 | sudo tee "$BASE/four_zoned_kb/four_zone_mode"
```

Recuperación si el teclado queda apagado:

```zsh
print 3,5,100,2,255,0,255 | sudo tee "$BASE/four_zoned_kb/four_zone_mode"
```

### 4. Diagnóstico

```zsh
sudo dmesg | tail -100
sudo journalctl -u damx-daemon --no-pager | tail -100
```

## Registro de resultados

| Fecha | Fase | Resultado | Evidencia |
|---|---|---|---|
| 2026-12-11 | Línea base | `acer_wmi`, perfil `balanced`, sin LEDs de teclado | `docs/evidence/2026-12-11/00-baseline.txt` |
| 2026-12-11 | Fase 0 | Driver parcheado compila en 6.12.121 | `docs/evidence/2026-12-11/01-driver-build.txt` |
