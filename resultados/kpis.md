# KPIs del proyecto H4

| Prueba | Muestras | Disp. [%] | RMSE virtual [cm] | RMSE base [cm] | Det. sensor 1 [ms] | Det. sensor 2 [ms] | Det. servo [s] | Det. enlace [s] | Reconf. [%] | Cambios de estado |
|---|---|---|---|---|---|---|---|---|---|---|
| P1 | 18001 | 100.0 | 1.5 | 0.7 | — | — | — | — | — | 0 |
| P2 | 4638 | 92.7 | 1.4 | 0.8 | 203.39 (máx 206.72, n=25) ✔ | — | — | — | 80.0 | 50 |
| P3 | 671 | 100.0 | 1.5 | 0.7 | — | 287.24 (máx 303.35, n=10) ✔ | — | — | — | 20 |
| P4 | 860 | 100.0 | 1.5 | 0.7 | 204.66 (máx 204.94, n=4) ✔ | — | 1.23 (máx 1.96, n=10) ✔ | — | 100.0 | 24 |
| P4_fisica | 1791 | 100.0 | 2.0 | 1.1 | 204.27 (máx 205.18, n=2) ✔ | — | 2.73 (máx 3.30, n=5) ✘ | — | 100.0 | 12 |
| P5 | 941 | 100.0 | 1.4 | 0.6 | — | — | — | 2.06 (máx 2.10, n=10) ✔ | — | 0 |

Metas: disponibilidad >= 99 %, RMSE <= 3 cm, sensor 1 y 2 <= 500 ms, servo <= 2 s, enlace <= 3,5 s, reconfiguración >= 95 %, 0 cambios de estado en P1.

- RMSE base: error al predecir siempre la media de d1. Si el RMSE virtual no es menor, la prueba no demuestra que el sensor virtual aporte información (el panel casi no se mueve).
- P2: tiempo medido desde la primera muestra mala (subestima hasta 100 ms). P3 y P4: desde la inyección (exacto). P4_fisica: desde la marca del operador (incluye el retraso humano).
- Reconf.: detección <= 0,5 s y d1_est válido al detectar.
