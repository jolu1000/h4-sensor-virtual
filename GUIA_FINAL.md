# H4: guía para terminar (presentación del jueves 3-dic)

## 0. Una sola vez, porque la carpeta cambió de nombre

```bash
cd ~/Escritorio/"SiverFisico H4"
rm -rf venv && python3 -m venv venv && venv/bin/pip install pyserial matplotlib numpy
source venv/bin/activate
```

## 1. Montaje físico (hoy)

1. **Panel:** un rectángulo de cartón de unos 8 × 8 cm, pegado en la punta de un brazo de cartón de 10–12 cm fijado al "cuerno" blanco del servo. Mientras más largo el brazo, más cambia la distancia por cada grado, y mejor se detecta una falla del servo.
2. **Servo fijo:** pégalo con cinta o silicona a la mesa o a una caja, para que no se mueva cuando gira.
3. **Sensores:** los dos HC-SR04 juntos, a la misma altura, mirando hacia el panel, a unos 15–25 cm del eje del servo. No debe pasar ningún cable por delante de los cilindros.
4. **Ubicación:** el panel tiene que quedar frente a los sensores en todo el recorrido del barrido. Si en los extremos se sale del cono, se acorta el barrido (paso 3).
5. **LED:** el positivo (pata larga) al pin D8, con una resistencia de 220–330 Ω en serie, y el negativo a GND.
6. Opcional: un condensador de 100–470 µF entre 5 V y GND, si el Arduino se reinicia al moverse el servo.

## 2. Subir el sketch

Abre `h4_arduino/h4_arduino.ino` en el Arduino IDE, elige *Arduino Uno* y `/dev/ttyUSB0`, y súbelo.

En el Monitor Serie a 115200 baudios deberías ver una línea `# params ...` y después líneas como esta:

```
12345,90,25.3,26.1,25.9,0,0
```

Los campos son: tiempo, ángulo, d1, d2, d1 estimado, estado, enlace. El enlace aparece en 0 porque el Monitor Serie no envía heartbeat; es normal. **Cierra el Monitor Serie antes de usar los scripts.**

## 3. Ajustar el barrido y calibrar

Primero mira en qué ángulos el panel queda frente a los sensores. Mándalos desde `registrar.py` (paso 4) con `a60`, `a120`, etc., y fíjate en qué ángulos d1 y d2 dan valores razonables (entre 10 y 100 cm). Luego fija los límites del barrido, por ejemplo con `L60,120`; se envía igual que `a60` y queda guardado en el Arduino.

Calibración (unos 2 minutos):

```bash
python3 calibrar.py --desde 60 --hasta 120 --paso 5 --guardar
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
| P1 Normal | `python3 registrar.py --prueba P1 --duracion 1800 --silencioso` | No tocar nada durante 30 min (si falta tiempo, 10 min) |
| P2 Sensor 1 | `python3 registrar.py --prueba P2` | Desconectar el cable **Echo** del #1 y volver a conectarlo; esperar a que vuelva a NORMAL (2 s). Repetir 20 veces |
| P3 Sensor 2 | `python3 registrar.py --prueba P3` | Desconectar el Echo del #2 → MODO_SEGURO. Reconectar, escribir `r` y luego `s`. Repetir 10 veces |
| P4 Servo | `python3 registrar.py --prueba P4` | Con el barrido activo, escribir `m servo` y en ese momento desconectar el cable **naranjo** del servo → MODO_SEGURO en menos de 2 s. Reconectar, `r`, `s`. Repetir 10 veces |
| P5 Enlace | `python3 registrar.py --prueba P5` | Escribir `h` (corta el heartbeat) → en unos 3 s el enlace pasa a 0 y el Arduino sigue funcionando. Escribir `h` otra vez para reanudarlo. Repetir 10 veces |
| P6 Recuperación | Se cumple dentro de P2 | Cada reconexión del #1 debe volver a NORMAL sola |

## 5. KPIs y gráficos para las slides

```bash
python3 kpis.py --grafico P2      # tabla en kpis.md y gráfico prueba_P2.png
python3 kpis.py --grafico P4
```

## 6. Subir todo al repositorio

```bash
git add h4_arduino registrar.py calibrar.py kpis.py GUIA_FINAL.md h4_final.db \
        calibracion.png kpis.md prueba_*.png informe/main.tex informe/figs
git commit -m "Versión final: sensor virtual, máquina de estados, calibración y pruebas"
git push
```
