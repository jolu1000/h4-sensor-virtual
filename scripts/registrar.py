#!/usr/bin/env python3
"""
Proyecto H4 - Registrador (Raspberry Pi o PC).

Lee la telemetría del Arduino ("t_ms,angulo,d1,d2,d1_est,estado,enlace"), le agrega
la marca de tiempo y la guarda en SQLite. Envía el heartbeat ("H") cada 1 s y guarda
los mensajes del Arduino (cambios de estado) y las marcas del operador como eventos.

Uso:
    python3 registrar.py --prueba P2 --duracion 120
    python3 registrar.py --puerto /dev/ttyUSB0 --prueba P1
    python3 registrar.py --simular --duracion 20

Mientras graba, escribe en la terminal y presiona Enter:
    m [texto]   marca el instante de una falla provocada (ej.: "m desconecto sensor 1")
    h           corta / reanuda el heartbeat (prueba P5 de pérdida de enlace)
    r           envía R al Arduino (salir de MODO_SEGURO)
    s / a90     barrido / ángulo fijo (se envía tal cual: S, A90)
    p           pide los parámetros al Arduino
    q           termina la grabación
Ctrl+C también termina.
"""
import argparse
import math
import queue
import random
import sqlite3
import sys
import threading
import time
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent   # carpeta del proyecto

ESQUEMA = """
CREATE TABLE IF NOT EXISTS lecturas (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,     -- marca de tiempo ISO 8601 del equipo que registra
    ts_unix     REAL NOT NULL,
    prueba      TEXT,              -- etiqueta de la prueba (P1..P6, calibracion, demo)
    t_arduino   INTEGER,           -- millis() del Arduino
    angulo      INTEGER,           -- orden al servo [grados]
    d1_cm       REAL,              -- sensor principal (NULL = sin eco)
    d2_cm       REAL,              -- sensor correlacionado (NULL = sin eco)
    d1_est_cm   REAL,              -- sensor virtual a*d2+b (NULL = sin d2)
    estado      INTEGER,           -- 0 NORMAL, 1 SENSOR_VIRTUAL, 2 MODO_SEGURO
    enlace      INTEGER            -- 1 llega el heartbeat, 0 perdido
);
CREATE TABLE IF NOT EXISTS eventos (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    ts          TEXT NOT NULL,
    ts_unix     REAL NOT NULL,
    prueba      TEXT,
    tipo        TEXT,              -- falla, hb_off, hb_on, arduino, comando
    detalle     TEXT
);
"""
NOMBRES = {0: "NORMAL", 1: "VIRTUAL", 2: "SEGURO", None: "-"}


def ahora_ts():
    t = time.time()
    return t, datetime.fromtimestamp(t).isoformat(timespec="milliseconds")


def detectar_puerto():
    from serial.tools import list_ports
    puertos = list(list_ports.comports())
    for p in puertos:
        if p.vid in (0x1A86, 0x2341, 0x2A03):   # CH340 y Arduino originales
            return p.device
    for p in puertos:
        if "USB" in p.device or "ACM" in p.device:
            return p.device
    sys.exit("No encontré el Arduino. Indica el puerto: --puerto /dev/ttyUSB0 (o COM3)")


def parsear(linea):
    """Devuelve una tupla con los 7 campos, o None. Acepta también el formato viejo de 4."""
    partes = linea.strip().split(",")
    if len(partes) not in (4, 7):
        return None
    try:
        t_ms, ang = int(partes[0]), int(partes[1])
        nums = [float(x) for x in partes[2:5]] if len(partes) == 7 else \
               [float(partes[2]), float(partes[3]), -1.0]
        est = int(partes[5]) if len(partes) == 7 else None
        enl = int(partes[6]) if len(partes) == 7 else None
    except ValueError:
        return None
    d1, d2, d1e = (None if x < 0 else x for x in nums)
    return t_ms, ang, d1, d2, d1e, est, enl


class FuenteSerial:
    def __init__(self, puerto, baudios):
        import serial
        self.s = serial.Serial(puerto, baudios, timeout=1)
        time.sleep(2)                  # el UNO se reinicia al abrir el puerto
        self.s.reset_input_buffer()
        self.lock = threading.Lock()

    def leer(self):
        return self.s.readline().decode("utf-8", errors="ignore")

    def enviar(self, texto):
        with self.lock:
            self.s.write((texto.strip() + "\n").encode())

    def cerrar(self):
        self.s.close()


class FuenteSimulada:
    """Imita al Arduino nuevo, para probar sin hardware."""
    def __init__(self):
        self.t0 = time.time()
        self.ultimo_hb = time.time()
        self.estado = 0

    def leer(self):
        time.sleep(0.1)
        t = time.time() - self.t0
        ang = int(90 + 50 * math.sin(2 * math.pi * t / 12))
        d2 = 30 + 0.25 * (ang - 40) + random.gauss(0, 0.4)
        d1 = 0.99 * d2 + 0.5 + random.gauss(0, 0.4)
        if 8 < t % 30 < 14:            # falla simulada del sensor 1
            d1 = -1
        self.estado = 1 if d1 < 0 else 0
        enl = 1 if time.time() - self.ultimo_hb < 3 else 0
        return f"{int(t * 1000)},{ang},{d1:.1f},{d2:.1f},{0.986 * d2 + 0.19:.1f},{self.estado},{enl}\n"

    def enviar(self, texto):
        if texto.strip() == "H":
            self.ultimo_hb = time.time()

    def cerrar(self):
        pass


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--puerto")
    ap.add_argument("--baudios", type=int, default=115200)
    ap.add_argument("--db", default=str(RAIZ / "datos" / "h4_final.db"))
    ap.add_argument("--prueba", default="libre", help="etiqueta: P1..P6, demo, ...")
    ap.add_argument("--duracion", type=float, default=0, help="segundos (0 = hasta q/Ctrl+C)")
    ap.add_argument("--simular", action="store_true")
    ap.add_argument("--silencioso", action="store_true", help="no imprime cada muestra")
    args = ap.parse_args()

    con = sqlite3.connect(args.db)
    con.executescript(ESQUEMA)
    con.commit()

    fuente = FuenteSimulada() if args.simular else \
        FuenteSerial(args.puerto or detectar_puerto(), args.baudios)

    heartbeat_on = threading.Event()
    heartbeat_on.set()
    salir = threading.Event()
    eventos = queue.Queue()            # (tipo, detalle) para guardar desde el hilo principal

    def hilo_heartbeat():
        while not salir.is_set():
            if heartbeat_on.is_set():
                try:
                    fuente.enviar("H")
                except Exception:
                    pass
            salir.wait(1.0)

    def hilo_teclado():
        for linea in sys.stdin:
            c = linea.strip()
            if not c:
                continue
            k = c.lower()
            if k == "q":
                salir.set()
                break
            elif k == "h":
                if heartbeat_on.is_set():
                    heartbeat_on.clear()
                    eventos.put(("hb_off", "heartbeat cortado por el operador"))
                    print(">> heartbeat CORTADO")
                else:
                    heartbeat_on.set()
                    eventos.put(("hb_on", "heartbeat reanudado"))
                    print(">> heartbeat reanudado")
            elif k.startswith("m"):
                eventos.put(("falla", c[1:].strip() or "falla provocada"))
                print(">> marca de falla registrada")
            else:
                fuente.enviar(c.upper())
                eventos.put(("comando", c.upper()))

    threading.Thread(target=hilo_heartbeat, daemon=True).start()
    threading.Thread(target=hilo_teclado, daemon=True).start()

    print(f"Guardando en {args.db} (prueba {args.prueba}). Comandos: m, h, r, s, a90, p, q\n")
    print(f"{'hora':<24}{'ang':>5}{'d1':>8}{'d2':>8}{'d1_est':>8}  {'estado':<8}{'enlace':>6}")
    inicio = time.time()
    n = 0
    fmt = lambda d: "  ---" if d is None else f"{d:.1f}"
    try:
        while not salir.is_set():
            linea = fuente.leer()
            while not eventos.empty():
                tipo, det = eventos.get()
                tu, ts = ahora_ts()
                con.execute("INSERT INTO eventos (ts, ts_unix, prueba, tipo, detalle) "
                            "VALUES (?,?,?,?,?)", (ts, tu, args.prueba, tipo, det))
            if not linea:
                continue
            if linea.startswith("#"):
                tu, ts = ahora_ts()
                con.execute("INSERT INTO eventos (ts, ts_unix, prueba, tipo, detalle) "
                            "VALUES (?,?,?,?,?)", (ts, tu, args.prueba, "arduino", linea.strip()))
                print(f"{ts:<24}{linea.strip()}")
                continue
            dato = parsear(linea)
            if dato is None:
                continue
            tu, ts = ahora_ts()
            con.execute("INSERT INTO lecturas (ts, ts_unix, prueba, t_arduino, angulo, d1_cm, "
                        "d2_cm, d1_est_cm, estado, enlace) VALUES (?,?,?,?,?,?,?,?,?,?)",
                        (ts, tu, args.prueba) + dato)
            n += 1
            if n % 10 == 0:
                con.commit()
            if not args.silencioso:
                _, ang, d1, d2, d1e, est, enl = dato
                print(f"{ts:<24}{ang:>5}{fmt(d1):>8}{fmt(d2):>8}{fmt(d1e):>8}  "
                      f"{NOMBRES.get(est, est):<8}{'-' if enl is None else enl:>6}")
            if args.duracion and tu - inicio >= args.duracion:
                break
    except KeyboardInterrupt:
        pass
    finally:
        salir.set()
        con.commit()
        con.close()
        fuente.cerrar()
        print(f"\n{n} lecturas guardadas en {args.db} (prueba {args.prueba})")


if __name__ == "__main__":
    main()
