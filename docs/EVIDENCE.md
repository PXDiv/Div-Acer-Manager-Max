# Evidencias del proyecto

Registro reproducible de lo que se prueba en el Acer Nitro AN515-58.

## Estructura

```text
docs/evidence/
└── YYYY-MM-DD/
    ├── 00-baseline.txt      # hardware, kernel, drivers, estado inicial
    ├── 01-driver.txt        # compilación, firma, carga del módulo
    ├── 02-fans.txt          # pruebas de ventiladores
    ├── 03-profiles.txt      # pruebas de perfiles térmicos
    ├── 04-rgb.md            # comandos + resultado + fotos/vídeo
    └── 05-gui/              # capturas de la interfaz
```

## Reglas

1. **Nunca** subir claves MOK (`MOK.priv`, `MOK.der`), contraseñas ni tokens.
2. No incluir números de serie, UUIDs de disco ni MACs.
3. Cada prueba debe indicar: fecha, comando ejecutado, salida y resultado.
4. El RGB se demuestra con **foto o vídeo**; una captura de pantalla no basta.
5. Si una prueba falla, se guarda igual: el fallo también es evidencia.

## Cómo capturar una prueba

```zsh
mkdir -p docs/evidence/$(date +%F)
{
  print -- "== Fecha =="; date
  print -- "== Kernel =="; uname -r
  print -- "== Comando =="; print -- '<comando ejecutado>'
  print -- "== Salida =="
} > docs/evidence/$(date +%F)/02-fans.txt 2>&1
```

Para capturar la salida de un comando con `sudo` sin perderla:

```zsh
print 100,100 | sudo tee "$BASE/nitro_sense/fan_speed" 2>&1 | tee -a docs/evidence/$(date +%F)/02-fans.txt
```

## Índice

| Fecha | Archivo | Contenido | Resultado |
|---|---|---|---|
| 2026-12-11 | `2026-12-11/00-baseline.txt` | Equipo, BIOS, kernel, `acer_wmi`, perfil `balanced`, sin LEDs | Línea base registrada |
| 2026-12-11 | `2026-12-11/01-driver-build.txt` | Compilación limpia del driver parcheado en 6.12.121 | `linuwu_sense.ko` generado |

## Pendiente por fase

- [ ] Fase 1: compilación y firma del módulo.
- [ ] Fase 1: fans (auto, manual, máximo).
- [ ] Fase 1: perfiles térmicos.
- [ ] Fase 1: RGB 4 zonas + efecto dinámico + foto/vídeo.
- [ ] Fase 2: capturas de la GUI y log del daemon.
- [ ] Fase 3: instalación limpia + reinicio.
- [ ] Fase 4: suspensión/reanudación y actualización de kernel.
