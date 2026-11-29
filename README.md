# Proyecto H4: Sensor virtual y reconfiguración ante fallas físicas

Análisis y Diseño de Sistemas Ciber-Físicos, Universidad de Concepción, 2026-2. Grupo 7: Vicente Hernández Guerraty, Joaquín Arriagada Beltrán y Vicente Wiederhold Andrade.

Una barrera a escala: un servo SG90 gira un panel de cartón y dos sensores ultrasónicos HC-SR04 miden la distancia al panel. Un Arduino UNO detecta fallas físicas y reconfigura el sistema con una máquina de estados:

| Falla | Reacción |
|---|---|
| Sensor principal (d1) | **SENSOR_VIRTUAL**: d1 se reemplaza por d1_est = a·d2 + b. Vuelve solo a NORMAL tras 2 s de lecturas coherentes. |
| Sensor secundario (d2) | **MODO_SEGURO**: la barrera se detiene. Se reanuda con el comando `R`. |
| Servo (el panel no sigue la orden) | **MODO_SEGURO**. |
| Enlace con el registrador (sin heartbeat) | Se marca `enlace = 0` y el Arduino sigue operando solo. |

LED de estado: apagado en NORMAL, parpadeando en SENSOR_VIRTUAL, encendido fijo en MODO_SEGURO.

## Resultados (29-11-2026)

| KPI | Meta | Resultado |
|---|---|---|
| RMSE del sensor virtual (30 % de datos reservados) | ≤ 3 cm | 0,65 cm ✔ |
| Detección de falla del sensor 1 (P2, cable desconectado, n = 25) | ≤ 500 ms | 203 ms ✔ |
| Detección de falla del sensor 2 (P3, falla inyectada, n = 10) | ≤ 500 ms | 204 ms ✔ |
| Detección de falla del servo (P4, falla inyectada, n = 10) | ≤ 2 s | 1,23 s (máx. 1,96 s) ✔ |
| Detección de pérdida de enlace (P5, n = 10) | ≤ 3,5 s | 2,06 s ✔ |
| Reconfiguración exitosa (P2) | ≥ 95 % | 100 % ✔ |
| Falsas alarmas en 30 min de operación normal (P1) | 0 | 0 ✔ |
| Disponibilidad de la medición (P2 a P5) | ≥ 99 % | ≈ 95 % ✘ |

- P2 y `P4_fisica` (5 desconexiones reales del cable del servo, las 5 detectadas) son fallas físicas. P3 y P4 usan **inyección de fallas por software** (comando `F`), que da el instante exacto de la falla para medir el tiempo de detección.
- La disponibilidad no cumple por P2: la retención del sensor virtual era corta y se amplió después de esa prueba (P1 y P3 a P5: 100 %).
- Tabla completa por prueba: [`resultados/kpis.md`](resultados/kpis.md). Gráficos en `resultados/`.

### Cambios respecto del informe de avance
- **Detector del servo por zonas:** con el montaje final, el panel cambia la distancia solo ~1 cm al girar, lo mismo que el ruido del sensor. El criterio original (orden ≥ 20° y d2 cambia < 3 cm en 1,5 s) daba falsas alarmas. Se reemplazó por uno que verifica que lo que ven los sensores calce con el ángulo ordenado: con la orden ≤ 70°, d1 no debe ver el panel; entre 74° y 84°, d2 sí; con ≥ 98°, d2 no.
- **Rango de trabajo:** 10–30 cm, y barrido de 64° a 104°.
- **Sensor virtual con pendiente fija a = 1**, como predice el modelo geométrico del informe: d1_est = d2 − 1,19 cm.
- **Registrador en el PC:** no se migró a la Raspberry Pi por falta de fuente de alimentación y de un lector de SD. No afecta la operación, porque toda la detección y la reconfiguración ocurren en el Arduino.

### Limitaciones
- Con dos sensores no siempre se puede saber cuál falla: una lectura falsa de d2 puede atribuirse al sensor 1.
- En el tramo calibrado d1 casi no varía (r = −0,61): el RMSE bajo refleja eso más que un seguimiento del movimiento.

## Hardware y conexiones (todo al Arduino UNO)

| Componente | Conexión |
|---|---|
| HC-SR04 #1 (principal, d1) | VCC→5V, Trig→D2, Echo→D3, GND→GND |
| HC-SR04 #2 (correlacionado, d2) | VCC→5V, Trig→D4, Echo→D5, GND→GND |
| Servo SG90 | señal (naranjo)→D9, rojo→5V, marrón→GND |
| LED de estado | D8 → resistencia de 220 Ω → LED → GND |

Diagramas en `docs/`: `diagrama_final.png`, `montaje_panel.png` y `protoboard_led.png`.

## Estructura

```
firmware/h4_arduino/h4_arduino.ino   firmware del Arduino: medición a 10 Hz, sensor virtual, detectores de
                                     fallas, máquina de estados, heartbeat, LED e inyección de fallas
scripts/registrar.py                 lee la telemetría por USB, envía el heartbeat y guarda lecturas y eventos
                                     con marca de tiempo en SQLite
scripts/calibrar.py                  ensayo de identificación: ajusta a y b con el 70 % de los datos y mide el
                                     RMSE con el 30 % restante
scripts/kpis.py                      calcula los KPIs de cada prueba y genera los gráficos
scripts/graficar.py                  gráfico del primer hito
datos/h4_final.db                    datos finales: calibración y pruebas P1 a P5
datos/h4_lecturas.db                 datos del primer hito (09-11-2026)
resultados/                          kpis.md, calibracion.png, prueba_P2.png … prueba_P5.png, evidencia_hito1.png
docs/                                diagramas de conexión y montaje, guía de montaje y pruebas
informe/                             informe de avance (LaTeX)
```

## Cómo usarlo

1. Subir `firmware/h4_arduino/h4_arduino.ino` al Arduino UNO con el Arduino IDE (necesita la librería Servo).
2. Instalar las dependencias: `pip install pyserial matplotlib numpy`. En Linux, el usuario debe estar en el grupo `dialout`.
3. Registrar una prueba: `python3 scripts/registrar.py --prueba demo`. Mientras graba se pueden escribir comandos:
   - `m texto`: marca el instante de una falla provocada
   - `h`: corta o reanuda el heartbeat
   - `r`: sale de MODO_SEGURO; `s`: reanuda el barrido
   - `f1`, `f2`, `f3`: inyectan una falla (sensor 1, sensor 2, servo); `f0`: la quita
   - `q`: termina
4. Calibrar: `python3 scripts/calibrar.py --desde 82 --hasta 90 --paso 1 --pendiente 1 --guardar`.
5. Calcular los KPIs: `python3 scripts/kpis.py --grafico P2`.

Protocolo serial (115200 baudios): una línea cada 100 ms con `t_ms,angulo,d1_cm,d2_cm,d1_est_cm,estado,enlace` (−1 = sin valor; estado 0 NORMAL, 1 SENSOR_VIRTUAL, 2 MODO_SEGURO). Las líneas que empiezan con `#` son mensajes (cambios de estado, parámetros). Otros comandos: `A<n>` ángulo, `K<a>,<b>` calibración, `L<min>,<max>` límites del barrido, `U<cm>` distancia máxima a la que un sensor "ve" el panel, `P` parámetros. K, L y U se guardan en la EEPROM.
