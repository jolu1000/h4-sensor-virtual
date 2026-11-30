# H4: guía para terminar (presentación del jueves 3-dic)

> **Nota (30-11):** esta guía se escribió antes del montaje final. Los valores vigentes (rango de 10–30 cm, barrido de 70–112°, panel a 13–16 cm, pruebas realizadas y cuáles fueron físicas o inyectadas) están en el [README](../README.md). Abajo se corrigieron las instrucciones que cambiaron.

## 0. Una sola vez, porque la carpeta cambió de nombre

```bash
cd ~/Escritorio/"SiverFisico H4"
rm -rf venv && python3 -m venv venv && venv/bin/pip install pyserial matplotlib numpy
source venv/bin/activate
```

## 1. Montaje físico (hoy)

1. **Panel:** un rectángulo de cartón de unos 8 × 8 cm. *(Plan original: en la punta de un brazo de 10–12 cm. En el montaje final quedó casi centrado sobre el cuerno del servo, a 13–16 cm de los sensores.)* Mientras más largo el brazo, más cambia la distancia por cada grado, y mejor se detecta una falla del servo.
2. **Servo fijo:** pégalo con cinta o silicona a la mesa o a una caja, para que no se mueva cuando gira.
3. **Sensores:** los dos HC-SR04 juntos, a la misma altura, mirando hacia el panel, a unos 15–25 cm del eje del servo. No debe pasar ningún cable por delante de los cilindros.
4. **Ubicación:** el panel tiene que quedar frente a los sensores en todo el recorrido del barrido. Si en los extremos se sale del cono, se acorta el barrido (paso 3).
5. **LED:** el positivo (pata larga) al pin D8, con una resistencia de 220–330 Ω en serie, y el negativo a GND.
6. Opcional: un condensador de 100–470 µF entre 5 V y GND, si el Arduino se reinicia al moverse el servo.

## 2. Subir el sketch

Abre `firmware/h4_arduino/h4_arduino.ino` en el Arduino IDE, elige *Arduino Uno* y `/dev/ttyUSB0`, y súbelo.

En el Monitor Serie a 115200 baudios deberías ver una línea `# params ...` y después líneas como esta:

```
12345,90,25.3,26.1,25.9,0,0
```

Los campos son: tiempo, ángulo, d1, d2, d1 estimado, estado, enlace. El enlace aparece en 0 porque el Monitor Serie no envía heartbeat; es normal. **Cierra el Monitor Serie antes de usar los scripts.**

## 3. Ajustar el barrido y calibrar

Primero mira en qué ángulos el panel queda frente a los sensores. Mándalos desde `registrar.py` (paso 4) con `a60`, `a120`, etc., y fíjate en qué ángulos d1 y d2 ven el panel (entre 10 y 30 cm). Luego fija los límites del barrido, por ejemplo con `L60,120`; se envía igual que `a60` y queda guardado en el Arduino.

Calibración (unos 2 minutos):

```bash
python3 scripts/calibrar.py --desde 60 --hasta 120 --paso 5 --guardar
```

El script muestra a, b y el RMSE, guarda `calibracion.png` y envía los coeficientes al Arduino, que los guarda en la EEPROM. **Anota el RMSE, porque es un KPI.**

## 4. Pruebas (cada una con su etiqueta)

`registrar.py` acepta comandos mientras graba; escríbelos y presiona Enter:

| Comando | Qué hace |
|---|---|
| `m texto` | Marca el instante de una falla provocada |
| `h` | Corta o reanuda el heartbeat |
| `r` | Sale de MODO_SEGURO |
| `s` | Activa el barrido |
| `a90` | Fija el servo en 90° |
| `q` | Termina la grabación |

| Prueba | Comando | Qué hacer |
|---|---|---|
| P1 Normal | `python3 scripts/registrar.py --prueba P1 --duracion 1800 --silencioso` | No tocar nada durante 30 min (si falta tiempo, 10 min) |
| P2 Sensor 1 | `python3 scripts/registrar.py --prueba P2` | Desconectar el cable **Echo** del #1 y volver a conectarlo; esperar a que vuelva a NORMAL (2 s). Repetir 20 veces |
| P3 Sensor 2 | `python3 scripts/registrar.py --prueba P3` | Escribir `f2` (inyecta la falla: sensor 2 sin eco) → MODO_SEGURO. Escribir `f0`, `r` y `s`. Repetir 10 veces. *(Así se hizo; el plan original era desconectar el Echo del #2.)* |
| P4 Servo | `python3 scripts/registrar.py --prueba P4` | Se hizo de dos formas: **P4**, 10 veces con `f3` (corta la señal PWM por software), luego `f0`, `r`, `s`; y **P4_fisica**, 5 veces escribiendo `m servo` y desconectando en ese momento el cable **naranjo** (D9), luego reconectar, `r`, `s` |
| P5 Enlace | `python3 scripts/registrar.py --prueba P5` | Escribir `h` (corta el heartbeat por software; no se desconecta el USB) → en unos 3 s el enlace pasa a 0 y el Arduino sigue funcionando. Escribir `h` otra vez para reanudarlo. Repetir 10 veces |
| P6 Recuperación | Se cumple dentro de P2 | Cada reconexión del #1 debe volver a NORMAL sola |

## 5. KPIs y gráficos para las slides

```bash
python3 scripts/kpis.py --grafico P2      # tabla en kpis.md y gráfico prueba_P2.png
python3 scripts/kpis.py --grafico P4
```

## 6. Subir todo al repositorio

```bash
git add firmware scripts datos resultados docs informe README.md
git commit -m "Versión final: sensor virtual, máquina de estados, calibración y pruebas"
git push
```
