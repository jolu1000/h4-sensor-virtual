#!/usr/bin/env python3
"""
Proyecto H4 - Ensayo de identificación del sensor virtual.

Mueve el servo por posiciones fijas, registra pares (d1, d2) en cada una, ajusta
d1_est = a*d2 + b con el 70 % de los pares y mide el error con el 30 % restante.
Con --guardar envía los coeficientes al Arduino (comando K, queda en la EEPROM).

Uso (cerrar antes registrar.py y el Monitor Serie):
    python3 calibrar.py                        # 30..150 en pasos de 10, 50 pares
    python3 calibrar.py --desde 60 --hasta 120 --paso 5 --guardar
    python3 calibrar.py --solo-ajustar         # rehace el ajuste con los datos ya guardados
    python3 calibrar.py --desde 80 --hasta 94 --paso 1 --pendiente 1 --guardar   # montaje actual

Genera calibracion.png y guarda los pares en la tabla 'calibracion' de h4_final.db.
"""
import argparse
import sqlite3
import time
from datetime import datetime

import numpy as np
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent   # carpeta del proyecto

ESQUEMA = """
CREATE TABLE IF NOT EXISTS calibracion (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts TEXT, ts_unix REAL, sesion TEXT,
    angulo INTEGER, d1_cm REAL, d2_cm REAL
);
"""
RANGO = (10.0, 30.0)     # igual que RANGO_MIN/RANGO_MAX del sketch (montaje del 29-11)


def capturar(args, con, sesion):
    import serial
    from registrar import detectar_puerto, parsear
    puerto = args.puerto or detectar_puerto()
    s = serial.Serial(puerto, 115200, timeout=1)
    time.sleep(2)
    s.reset_input_buffer()
    enviar = lambda c: s.write((c + "\n").encode())
    angulos = list(range(args.desde, args.hasta + 1, args.paso))
    print(f"Calibrando en {len(angulos)} posiciones: {angulos}")
    for ang in angulos:
        enviar("H")
        enviar(f"A{ang}")
        t_fin = time.time() + args.espera          # dejar que el servo llegue
        while time.time() < t_fin:
            s.readline()
        n, intentos = 0, 0
        while n < args.muestras and intentos < args.muestras * 3:
            linea = s.readline().decode("utf-8", errors="ignore")
            intentos += 1
            if intentos % 10 == 0:
                enviar("H")
            dato = parsear(linea)
            if dato is None:
                continue
            _, a_real, d1, d2, *_ = dato
            t = time.time()
            con.execute("INSERT INTO calibracion (ts, ts_unix, sesion, angulo, d1_cm, d2_cm) "
                        "VALUES (?,?,?,?,?,?)",
                        (datetime.fromtimestamp(t).isoformat(timespec="milliseconds"), t,
                         sesion, a_real, d1, d2))
            n += 1
        con.commit()
        print(f"  {ang:>3}°: {n} pares")
    s.close()
    return puerto


def ajustar(con, sesion, semilla=7, pendiente=None):
    filas = con.execute("SELECT angulo, d1_cm, d2_cm FROM calibracion WHERE sesion = ?",
                        (sesion,)).fetchall()
    datos = np.array([(a, d1, d2) for a, d1, d2 in filas
                      if d1 is not None and d2 is not None
                      and RANGO[0] <= d1 <= RANGO[1] and RANGO[0] <= d2 <= RANGO[1]], float)
    total = len(filas)
    if len(datos) < 10:
        raise SystemExit(f"Solo {len(datos)} pares válidos de {total}: revisa que el panel "
                         f"quede frente a ambos sensores en todas las posiciones.")
    rng = np.random.default_rng(semilla)
    idx = rng.permutation(len(datos))
    corte = int(0.7 * len(datos))
    ent, pru = datos[idx[:corte]], datos[idx[corte:]]
    if pendiente is None:
        a, b = np.polyfit(ent[:, 2], ent[:, 1], 1)
    else:                                   # modelo d1 = a*d2 + b con a fija (a = 1: d1 = d2 + b)
        a = pendiente
        b = float(np.mean(ent[:, 1] - a * ent[:, 2]))
    err = pru[:, 1] - (a * pru[:, 2] + b)
    a_libre, b_libre = np.polyfit(ent[:, 2], ent[:, 1], 1)
    err_libre = pru[:, 1] - (a_libre * pru[:, 2] + b_libre)
    err_base = pru[:, 1] - ent[:, 1].mean()          # línea base: predecir siempre la media de d1
    res = {
        "a": a, "b": b,
        "a_libre": float(a_libre), "rmse_libre": float(np.sqrt(np.mean(err_libre ** 2))),
        "rmse_base": float(np.sqrt(np.mean(err_base ** 2))), "sd_d1": float(datos[:, 1].std()),
        "rmse": float(np.sqrt(np.mean(err ** 2))),
        "mae": float(np.mean(np.abs(err))),
        "r": float(np.corrcoef(datos[:, 1], datos[:, 2])[0, 1]),
        "validos": len(datos), "total": total, "n_ent": len(ent), "n_pru": len(pru),
    }
    return res, ent, pru, datos


def graficar(res, ent, pru, datos, salida):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(9, 3.6))
    ax1.scatter(ent[:, 2], ent[:, 1], s=6, label="ajuste (70 %)")
    ax1.scatter(pru[:, 2], pru[:, 1], s=6, label="prueba (30 %)")
    xs = np.linspace(datos[:, 2].min(), datos[:, 2].max(), 20)
    ax1.plot(xs, res["a"] * xs + res["b"], "k-", lw=1.2,
             label=f"d1 = {res['a']:.3f}·d2 {res['b']:+.2f}".replace(".", ","))
    ax1.set_xlabel("d2 [cm]"); ax1.set_ylabel("d1 [cm]")
    ax1.set_title(f"RMSE prueba = {res['rmse']:.2f} cm".replace(".", ","))
    ax1.legend(fontsize=8); ax1.grid(alpha=.3)
    for ang in np.unique(datos[:, 0]):
        m = datos[:, 0] == ang
        ax2.errorbar(ang, datos[m, 1].mean(), yerr=datos[m, 1].std(), fmt="o", color="C0", ms=4)
        ax2.errorbar(ang, datos[m, 2].mean(), yerr=datos[m, 2].std(), fmt="s", color="C1", ms=4)
    ax2.plot([], [], "o", color="C0", label="d1"); ax2.plot([], [], "s", color="C1", label="d2")
    ax2.set_xlabel("Ángulo ordenado [°]"); ax2.set_ylabel("Distancia [cm]")
    ax2.set_title("Media ± desviación por posición"); ax2.legend(fontsize=8); ax2.grid(alpha=.3)
    fig.tight_layout()
    fig.savefig(salida, dpi=200)


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--puerto")
    ap.add_argument("--db", default=str(RAIZ / "datos" / "h4_final.db"))
    ap.add_argument("--desde", type=int, default=30)
    ap.add_argument("--hasta", type=int, default=150)
    ap.add_argument("--paso", type=int, default=10)
    ap.add_argument("--muestras", type=int, default=50)
    ap.add_argument("--espera", type=float, default=1.0, help="s para que el servo llegue")
    ap.add_argument("--sesion", help="nombre de la sesión (por defecto, fecha y hora)")
    ap.add_argument("--solo-ajustar", action="store_true")
    ap.add_argument("--guardar", action="store_true", help="enviar K<a>,<b> al Arduino")
    ap.add_argument("--salida", default=str(RAIZ / "resultados" / "calibracion.png"))
    ap.add_argument("--pendiente", type=float,
                    help="fija a (p. ej. 1 para d1 = d2 + b) y ajusta solo b; útil si el rango es corto")
    args = ap.parse_args()

    con = sqlite3.connect(args.db)
    con.executescript(ESQUEMA)
    if args.solo_ajustar:
        sesion = args.sesion or con.execute(
            "SELECT sesion FROM calibracion ORDER BY id DESC LIMIT 1").fetchone()[0]
        puerto = args.puerto
    else:
        sesion = args.sesion or datetime.now().strftime("cal_%Y%m%d_%H%M%S")
        puerto = capturar(args, con, sesion)

    res, ent, pru, datos = ajustar(con, sesion, pendiente=args.pendiente)
    graficar(res, ent, pru, datos, args.salida)
    print(f"\nSesión {sesion}: {res['validos']} pares válidos de {res['total']} "
          f"({res['n_ent']} ajuste / {res['n_pru']} prueba)")
    print(f"  d1_est = {res['a']:.4f} * d2 + {res['b']:.3f}")
    print(f"  RMSE (prueba) = {res['rmse']:.2f} cm   MAE = {res['mae']:.2f} cm   r = {res['r']:.3f}")
    print(f"  Meta del informe: RMSE <= 3 cm -> {'CUMPLE' if res['rmse'] <= 3 else 'NO cumple'}")
    print(f"  Pendiente libre: a = {res['a_libre']:.3f} (RMSE {res['rmse_libre']:.2f} cm)")
    print(f"  Línea base (predecir la media de d1): RMSE {res['rmse_base']:.2f} cm; desv. est. de d1 = {res['sd_d1']:.2f} cm")
    if res["rmse"] >= res["rmse_base"]:
        print("  OJO: el sensor virtual no mejora la línea base; d1 varía demasiado poco para validarlo.")
    print(f"  Gráfico: {args.salida}")

    if args.guardar:
        import serial
        from registrar import detectar_puerto
        s = serial.Serial(puerto or detectar_puerto(), 115200, timeout=1)
        time.sleep(2)
        s.write(f"K{res['a']:.4f},{res['b']:.3f}\n".encode())
        time.sleep(0.5)
        print("  Arduino:", s.read_all().decode(errors="ignore").strip().splitlines()[-1:])
        s.close()
    con.close()


if __name__ == "__main__":
    main()
