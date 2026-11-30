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

| KPI | Meta | Resultado | Cómo se probó |
|---|---|---|---|
| RMSE del sensor virtual (30 % de datos reservados) | ≤ 3 cm | 0,65 cm ✔, **pero no supera la línea base** (ver abajo) | calibración de las 15:19 |
| Detección de falla del sensor 1 (n = 25) | ≤ 500 ms | 203 ms ✔ | P2: cable Echo desconectado a mano (**física**) |
| Detección de falla del sensor 2 (n = 10) | ≤ 500 ms | 287 ms ✔ | P3: falla inyectada por software (`F2`) |
| Detección de falla del servo, inyectada (n = 10) | ≤ 2 s | 1,23 s (máx. 1,96 s) ✔ | P4: señal PWM cortada por software (`F3`) |
| Detección de falla del servo, física (n = 5) | ≤ 2 s | 2,73 s (máx. 3,30 s) ✘ | P4_fisica: cable D9 desconectado a mano (**física**) |
| Detección de pérdida de enlace (n = 10) | ≤ 3,5 s | 2,06 s ✔ | P5: heartbeat cortado por software (`h`), no desconexión USB |
| Reconfiguración exitosa | ≥ 95 % | 80 % ✘ (P2) | detección ≤ 0,5 s y d1_est válido al detectar |
| Falsas alarmas en 30 min de operación normal | 0 | 0 ✔ | P1 (18001 muestras) |
| Disponibilidad de la medición (P2 a P5) | ≥ 99 % | ≈ 95 % ✘ | P1, P3–P5: 100 %; P2: 92,7 % |

Tabla completa por prueba: [`resultados/kpis.md`](resultados/kpis.md). Gráficos en `resultados/`.

### Cómo leer estos resultados
- **Sensor virtual:** el RMSE cumple la meta, pero **predecir siempre la media de d1 da un error menor** (0,30 cm frente a 0,65 cm en la calibración, y lo mismo en todas las pruebas). Con el montaje final el panel casi no se acerca ni se aleja de los sensores: d1 varía apenas 0,2–0,3 cm (desviación estándar). Por eso el RMSE bajo no demuestra que el sensor virtual siga el movimiento de la barrera; solo que estima bien un valor casi constante.
- **Pendiente del modelo:** si se ajusta `a` libremente, sale negativa (−0,25; −0,40; −0,06 en las tres sesiones de calibración) y la correlación d1–d2 también (r entre −0,07 y −0,61). Se fijó `a = 1` porque es lo que predice el modelo geométrico (d1 = d2 + (D1 − D2)) y porque con ~2 cm de variación los datos no permiten estimar una pendiente con sentido.
- **Fallas físicas y simuladas:** solo dos fallas se probaron físicamente: el sensor 1 (P2, 25 veces) y el servo (P4_fisica, 5 veces, las 5 detectadas). El sensor 2 y el servo en P4 se probaron con **inyección por software** (comando `F`), y el enlace con el corte del heartbeat (`h`). La inyección da el instante exacto de la falla; `F3` corta la señal PWM del servo, lo mismo que sacar el cable D9.
- **Servo físico fuera de meta:** en P4_fisica el tiempo se mide desde la marca que escribe el operador (`m servo`) hasta MODO_SEGURO, así que incluye lo que tarda en sacar el cable. No se puede separar ese retraso con estos datos; por eso no se afirma que la detección física cumpla los 2 s.
- **Cómo se mide el tiempo de detección:** con inyección (P3, P4), desde el mensaje "falla inyectada" del Arduino. En P2, desde la primera muestra mala (subestima el tiempo real en hasta 100 ms, un período de muestreo). En P4_fisica, desde la marca del operador (lo sobrestima). En P5, desde el corte del heartbeat.
- **Reconfiguración y disponibilidad en P2:** P2 se grabó cuando el sensor virtual retenía el último d2 válido solo 8 muestras; en parte del barrido d2 no ve el panel por más tiempo y d1_est quedaba vacío. Se amplió la retención a 15 muestras después de P2, y P3–P5 ya tienen 100 % de disponibilidad, pero **P2 no se repitió con la versión final**: los valores de 80 % y 92,7 % corresponden a la versión anterior.
- **Pruebas descartadas:** `P2_descartada`, `P2_descartada2` y `diag`–`diag5` son grabaciones con versiones anteriores del detector del servo que daban falsas alarmas; sirvieron para rediseñarlo y no se usan en los KPIs. `demo` es la grabación del video de la demo.

### Lo propuesto en el informe de avance y lo realizado
| Aspecto | Informe de avance | Realizado |
|---|---|---|
| Detector del servo | orden ≥ 20° y d2 cambia < 3 cm en 1,5 s | verificación por zonas: lo visto debe calzar con el ángulo ordenado (4 desajustes seguidos) |
| Falla del sensor 1 | 3 muestras sin eco o \|d1 − d1_est\| > 15 cm | 3 muestras sin eco, o en la zona calibrada \|d1 − d1_est\| > 5 cm |
| Rango de trabajo | 10–100 cm | 10–30 cm (el panel queda a 13–16 cm) |
| Barrido | 30–150° | 64–104° en las pruebas; 70–112° en la demo (el montaje se movió) |
| Sensor virtual | regresión lineal libre, se esperaba a ≈ 1 | a = 1 fija, ajuste solo de b |
| Prueba del sensor 1 | 10 desconexiones físicas | 25 desconexiones físicas |
| Prueba del servo | 10 desconexiones físicas | 10 inyectadas + 5 físicas |
| Prueba del enlace | 10 cortes del registrador | 10 cortes del heartbeat por software |
| Identificación del actuador | saltos de 60° para medir ω_max | se midió el atraso real del panel: ~0,3 s |
| Registrador | Raspberry Pi | PC (no hubo fuente micro-USB ni lector de SD); `docs/diagrama_conexiones.png` aún muestra la Raspberry |

### Calibraciones
| Sesión | Rango | b | RMSE / línea base | Uso |
|---|---|---|---|---|
| `cal_20261129_151902` | 82–90° | −1,187 | 0,65 / 0,30 cm | pruebas P1–P5 |
| `cal_20261129_180039` | 88–96° | −0,223 | 0,31 / 0,18 cm | demo (montaje corrido ~6°); es la que tiene el Arduino ahora |

### Limitaciones
- Con dos sensores no siempre se puede saber cuál falla: una lectura falsa de d2 puede atribuirse al sensor 1 (en 4 de 10 fallas de P4 el sistema pasó primero por SENSOR_VIRTUAL).
- El montaje no permite validar el sensor virtual (ver "Cómo leer estos resultados").
- Las zonas del detector del servo son constantes del firmware medidas para un montaje concreto; si el montaje se mueve hay que volver a medirlas.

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
4. Calibrar en la zona donde ambos sensores ven el panel: `python3 scripts/calibrar.py --desde 88 --hasta 96 --paso 1 --pendiente 1 --guardar` con el montaje actual (las pruebas P1–P5 usaron 82–90°). El script muestra también la pendiente libre y la línea base.
5. Calcular los KPIs: `python3 scripts/kpis.py --grafico P2`.

Protocolo serial (115200 baudios): una línea cada 100 ms con `t_ms,angulo,d1_cm,d2_cm,d1_est_cm,estado,enlace` (−1 = sin valor; estado 0 NORMAL, 1 SENSOR_VIRTUAL, 2 MODO_SEGURO). Las líneas que empiezan con `#` son mensajes (cambios de estado, parámetros). Otros comandos: `A<n>` ángulo, `K<a>,<b>` calibración, `L<min>,<max>` límites del barrido, `U<cm>` distancia máxima a la que un sensor "ve" el panel, `P` parámetros. K, L y U se guardan en la EEPROM.
