#!/usr/bin/env python3
"""
Proyecto H4 - Cálculo de KPIs a partir de h4_final.db.

Uso:
    python3 kpis.py                     # resumen de todas las pruebas
    python3 kpis.py --grafico P2        # además, gráfico de la prueba P2 (prueba_P2.png)

Solo se tabulan las pruebas de la entrega (etiquetas P1, P2, ..., P4_fisica). Las corridas
diag*, P2_descartada*, demo y revision son diagnósticos o la grabación de la demo.

Cómo se mide cada tiempo de detección (t_estado - t_falla):
  - Si la falla se inyectó por software (F1, F2, F3), t_falla = instante del mensaje
    "# falla inyectada" del Arduino (exacto).
  - Sensor principal sin inyección (P2, cable desconectado a mano): t_falla = primera muestra
    mala de la racha que termina en SENSOR_VIRTUAL (sin eco, o en la zona B d1 fuera del panel
    o con |d1 - d1_est| > 5 cm). Subestima el tiempo real en hasta un período (100 ms),
    porque la desconexión ocurre en algún momento entre esa muestra y la anterior.
  - Sensor secundario sin inyección: igual, con la primera muestra sin eco de d2.
  - Servo sin inyección (P4_fisica): t_falla = marca "m" del operador. Incluye el retraso
    humano entre escribir la marca y sacar el cable, así que sobrestima el tiempo real.
  - Enlace: t_falla = momento en que se cortó el heartbeat (comando "h").

Reconfiguración exitosa (sensor 1): la falla se detecta en <= 0,5 s y, en la muestra del
cambio a SENSOR_VIRTUAL, d1_est existe y está en el rango plausible (10-30 cm).

RMSE base: error que se obtendría prediciendo siempre la media de d1 (referencia para
juzgar si el sensor virtual aporta algo).

ZONA_B corresponde a las pruebas P1-P5 (barrido 64-104°). Para el firmware ajustado para la
demo (barrido 70-112°) la zona B es 90-94°.
"""
import argparse
import sqlite3

import numpy as np
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent   # carpeta del proyecto

RANGO = (10.0, 30.0)     # igual que RANGO_MIN/RANGO_MAX del sketch (montaje del 29-11)
DISCREPANCIA = 5.0       # igual que DISCREPANCIA_CM del sketch
PANEL_MAX = 19.0         # igual que panelMax (comando U) del sketch
ZONA_B = (84, 88)        # ZONA_B_MIN/ZONA_B_MAX con que se hicieron P1-P5 (ver docstring)
NOMBRE = {0: "NORMAL", 1: "SENSOR_VIRTUAL", 2: "MODO_SEGURO"}


def cargar(con, prueba):
    L = con.execute("SELECT ts_unix, angulo, d1_cm, d2_cm, d1_est_cm, estado, enlace "
                    "FROM lecturas WHERE prueba = ? ORDER BY ts_unix", (prueba,)).fetchall()
    E = con.execute("SELECT ts_unix, tipo, detalle FROM eventos WHERE prueba = ? "
                    "ORDER BY ts_unix", (prueba,)).fetchall()
    return L, E


def en_zona_b(f):
    """Orden en la zona B y d2 viendo el panel: solo ahí se compara d1 con el sensor virtual."""
    _, ang, _, d2, d1e, _, _ = f
    return ZONA_B[0] <= ang <= ZONA_B[1] and d2 is not None and d2 <= PANEL_MAX \
        and d1e is not None


def mala1(f):
    """Misma regla que el sketch: sin eco, o (en zona B) d1 fuera del panel o lejos de d1_est."""
    d1, d1e = f[2], f[4]
    if d1 is None:
        return True
    return en_zona_b(f) and (not RANGO[0] <= d1 <= PANEL_MAX or abs(d1 - d1e) > DISCREPANCIA)


def inicio_racha(L, i, es_mala):
    """Índice de la primera muestra mala de la racha que termina en la muestra i."""
    j = i
    while j >= 0 and es_mala(L[j]):
        j -= 1
    return j + 1 if j + 1 <= i else None


def analizar(L, E):
    r = {"n": len(L)}
    if not L:
        return r
    t = np.array([f[0] for f in L])
    dur = t[-1] - t[0]
    r["duracion_s"] = dur
    r["esperadas"] = int(round(dur * 10)) + 1
    # Definición del informe: muestras con d1 o con d1_est válido / muestras totales
    validas = sum(1 for f in L if f[2] is not None or
                  (f[4] is not None and RANGO[0] <= f[4] <= RANGO[1]))
    r["disponibilidad_%"] = 100.0 * validas / r["esperadas"]

    # Error del sensor virtual en operación normal (zona B, ambos sensores viendo el panel)
    pares = [(f[2], f[4]) for f in L if f[5] == 0 and f[2] is not None and en_zona_b(f)
             and RANGO[0] <= f[2] <= PANEL_MAX]
    if pares:
        e = np.array([a - b for a, b in pares])
        r["rmse_virtual_cm"] = float(np.sqrt(np.mean(e ** 2)))
        r["mae_virtual_cm"] = float(np.mean(np.abs(e)))
        d1s = np.array([a for a, _ in pares])
        r["rmse_base_cm"] = float(d1s.std())

    def inyecciones(n):
        return [ev[0] for ev in E if ev[1] == "arduino" and f"falla inyectada F{n}" in ev[2]]
    iny1, iny2, iny3 = inyecciones(1), inyecciones(2), inyecciones(3)
    marcas = [ev[0] for ev in E if ev[1] == "falla"] + iny3      # para el servo

    def ultima(ts, te):
        previas = [t for t in ts if t <= te and te - t < 10]
        return previas[-1] if previas else None
    hb_off = [ev for ev in E if ev[1] == "hb_off"]
    det_s1, det_s2, det_servo, reconf_ok = [], [], [], []
    transiciones = 0
    for i in range(1, len(L)):
        antes, ahora = L[i - 1][5], L[i][5]
        if antes is None or ahora is None or antes == ahora:
            continue
        transiciones += 1
        te = L[i][0]
        if ahora == 1:
            tf = ultima(iny1, te)
            if tf is None:
                k = inicio_racha(L, i, mala1)
                tf = L[k][0] if k is not None else None
            if tf is not None:
                dt = te - tf
                det_s1.append(dt)
                d1e = L[i][4]
                reconf_ok.append(dt <= 0.5 and d1e is not None and RANGO[0] <= d1e <= RANGO[1])
        elif ahora == 2:
            tf2 = ultima(iny2, te)
            k = inicio_racha(L, i, lambda f: f[3] is None)
            if tf2 is not None or k is not None:
                det_s2.append(te - (tf2 if tf2 is not None else L[k][0]))
            else:
                tm = ultima(marcas, te)
                if tm is not None:
                    det_servo.append(te - tm)
    r["transiciones"] = transiciones

    det_enl = []
    for ev in hb_off:
        despues = [f for f in L if f[0] >= ev[0] and f[6] == 0]
        if despues:
            det_enl.append(despues[0][0] - ev[0])
    caidas_enlace = sum(1 for i in range(1, len(L)) if L[i - 1][6] == 1 and L[i][6] == 0)
    r["caidas_enlace_sin_corte"] = max(0, caidas_enlace - len(det_enl))

    for nombre, xs in (("det_sensor1_ms", det_s1), ("det_sensor2_ms", det_s2),
                       ("det_servo_s", det_servo), ("det_enlace_s", det_enl)):
        if xs:
            esc = 1000 if nombre.endswith("_ms") else 1
            v = np.array(xs) * esc
            r[nombre] = (len(v), float(v.mean()), float(v.max()))
    if reconf_ok:
        r["reconfiguracion_%"] = 100.0 * sum(reconf_ok) / len(reconf_ok)
    return r


def grafico(L, E, prueba, salida):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from datetime import datetime
    t = [datetime.fromtimestamp(f[0]) for f in L]
    col = lambda k: np.array([np.nan if f[k] is None else f[k] for f in L], float)
    est = col(5)
    fig, (ax, axe) = plt.subplots(2, 1, figsize=(9, 4.2), sharex=True,
                                  gridspec_kw={"height_ratios": [3, 1]})
    ax.plot(t, col(2), lw=1, label="d1 (principal)")
    ax.plot(t, col(3), lw=1, label="d2 (correlacionado)")
    ax.plot(t, col(4), lw=1, ls="--", label="d1_est (virtual)")
    for ev in E:
        if ev[1] in ("falla", "hb_off"):
            ax.axvline(datetime.fromtimestamp(ev[0]), color="k", lw=0.8, ls=":")
    ax.set_ylabel("Distancia [cm]"); ax.set_ylim(0, 120); ax.grid(alpha=.3)
    ax.legend(fontsize=7, ncol=3, loc="upper right")
    ax.set_title(f"Prueba {prueba}")
    axe.step(t, est, where="post", color="C3")
    axe.set_yticks([0, 1, 2]); axe.set_yticklabels(["NORMAL", "VIRTUAL", "SEGURO"], fontsize=7)
    axe.set_ylim(-0.3, 2.3); axe.grid(alpha=.3); axe.set_xlabel("Hora")
    fig.tight_layout(); fig.savefig(salida, dpi=200)
    print(f"Gráfico: {salida}")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--db", default=str(RAIZ / "datos" / "h4_final.db"))
    ap.add_argument("--grafico", help="prueba a graficar (P1..P6, demo, ...)")
    args = ap.parse_args()
    con = sqlite3.connect(args.db)
    import re
    pruebas = [p for (p,) in con.execute("SELECT DISTINCT prueba FROM lecturas ORDER BY prueba")
               if re.fullmatch(r"P\d(_fisica)?", p or "")]
    metas = {"det_sensor1_ms": 500, "det_sensor2_ms": 500, "det_servo_s": 2, "det_enlace_s": 3.5}
    lineas = ["| Prueba | Muestras | Disp. [%] | RMSE virtual [cm] | RMSE base [cm] | Det. sensor 1 [ms] | "
              "Det. sensor 2 [ms] | Det. servo [s] | Det. enlace [s] | Reconf. [%] | Cambios de estado |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for p in pruebas:
        L, E = cargar(con, p)
        r = analizar(L, E)
        def cel(k):
            v = r.get(k)
            if v is None:
                return "—"
            if isinstance(v, tuple):
                n, media, mx = v
                ok = "✔" if mx <= metas[k] else "✘"
                return f"{media:.2f} (máx {mx:.2f}, n={n}) {ok}"
            return f"{v:.1f}" if isinstance(v, float) else str(v)
        lineas.append(f"| {p} | {r['n']} | {cel('disponibilidad_%')} | {cel('rmse_virtual_cm')} | {cel('rmse_base_cm')} | "
                      f"{cel('det_sensor1_ms')} | {cel('det_sensor2_ms')} | {cel('det_servo_s')} | "
                      f"{cel('det_enlace_s')} | {cel('reconfiguracion_%')} | {cel('transiciones')} |")
    tabla = "\n".join(lineas)
    print(tabla)
    with open(RAIZ / "resultados" / "kpis.md", "w", encoding="utf-8") as f:
        f.write("# KPIs del proyecto H4\n\n" + tabla + "\n\n"
                "Metas: disponibilidad >= 99 %, RMSE <= 3 cm, sensor 1 y 2 <= 500 ms, "
                "servo <= 2 s, enlace <= 3,5 s, reconfiguración >= 95 %, "
                "0 cambios de estado en P1.\n\n"
                "- RMSE base: error al predecir siempre la media de d1. Si el RMSE virtual no es menor, "
                "la prueba no demuestra que el sensor virtual aporte información (el panel casi no se mueve).\n"
                "- P2: tiempo medido desde la primera muestra mala (subestima hasta 100 ms). "
                "P3 y P4: desde la inyección (exacto). P4_fisica: desde la marca del operador "
                "(incluye el retraso humano).\n"
                "- Reconf.: detección <= 0,5 s y d1_est válido al detectar.\n")
    print("\nTabla guardada en resultados/kpis.md")
    if args.grafico:
        L, E = cargar(con, args.grafico)
        grafico(L, E, args.grafico, str(RAIZ / "resultados" / f"prueba_{args.grafico}.png"))


if __name__ == "__main__":
    main()
