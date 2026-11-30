/*
  Proyecto H4 - Sensor virtual y reconfiguración ante fallas físicas
  Versión final: medición, sensor virtual, detector de fallas y máquina de estados.

  Pines:
    HC-SR04 #1 (principal, d1):  Trig D2, Echo D3
    HC-SR04 #2 (correlacionado): Trig D4, Echo D5
    Servo SG90 (señal):          D9
    LED de estado:               D8 (con resistencia de ~220 ohm a GND)

  Salida serial (115200 baudios), una línea cada 100 ms:
      t_ms,angulo,d1_cm,d2_cm,d1_est_cm,estado,enlace
    d1/d2/d1_est = -1 cuando no hay valor válido.
    estado: 0 = NORMAL, 1 = SENSOR_VIRTUAL, 2 = MODO_SEGURO
    enlace: 1 = llega el heartbeat, 0 = sin heartbeat hace más de 3 s
  Las líneas que empiezan con '#' son mensajes (cambios de estado, parámetros).

  Comandos (terminar con salto de línea):
    H          heartbeat (lo envía registrar.py cada 1 s)
    S          barrido automático entre ANG_MIN y ANG_MAX
    A<n>       fija el servo en n grados (se limita a ANG_MIN..ANG_MAX)
    R          sale de MODO_SEGURO y vuelve a NORMAL (barrido detenido)
    K<a>,<b>   guarda la calibración del sensor virtual: d1_est = a*d2 + b
    L<min>,<max>  guarda los límites del barrido (grados)
    U<cm>      guarda la distancia máxima a la que se considera que un sensor "ve" el panel
    P          imprime los parámetros actuales
    F<n>       inyecta una falla por software (no se guarda): F1 sensor 1 sin eco,
               F2 sensor 2 sin eco, F3 servo sin señal (se desconecta el PWM), F0 ninguna
  K, L y U quedan guardados en la EEPROM (sobreviven a un reinicio).

  LED: apagado = NORMAL, parpadeo = SENSOR_VIRTUAL, encendido fijo = MODO_SEGURO.
*/

#include <Servo.h>
#include <EEPROM.h>

// ---------------- Pines ----------------
const int TRIG1 = 2, ECHO1 = 3;
const int TRIG2 = 4, ECHO2 = 5;
const int SERVO_PIN = 9;
const int LED_PIN = 8;

// ---------------- Tiempos ----------------
const unsigned long PERIODO_MS = 100;       // 10 Hz
const unsigned long TIMEOUT_US = 25000;     // ~4 m
const unsigned long HB_TIMEOUT_MS = 3000;   // enlace perdido tras 3 s sin heartbeat
const int PASO_BARRIDO = 2;                 // grados por muestra

// ---------------- Reglas de detección ----------------
const int N_FALLA = 3;           // muestras seguidas para confirmar una falla
const int N_RECUPERA = 20;       // 2 s de coherencia para volver a NORMAL
const float DISCREPANCIA_CM = 5.0;    // RMSE del sensor virtual < 1 cm en el montaje del 29-11
const float RANGO_MIN = 10.0, RANGO_MAX = 30.0;    // lecturas plausibles con el panel a ~15 cm;
                                                   // fuera de esto son rebotes dobles o la pared

// Zonas del barrido (exploración del 29-11, montaje final). Si el montaje se mueve, hay que
// volver a medirlas. Con el servo quieto: d1 ve el panel desde ~80°; d2, entre ~66° y ~91°.
// El panel va ~0,3 s (~6°) atrasado respecto de la orden, así que las zonas dejan 6° de margen.
//   orden <= ZONA_A_MAX              -> d1 NO debe ver el panel
//   ZONA_D2_MIN <= orden <= ZONA_D2_MAX -> d2 SÍ debe verlo
//   orden >= ZONA_C_MIN              -> d2 NO debe verlo
//   ZONA_B_MIN <= orden <= ZONA_B_MAX  -> se compara d1 con el sensor virtual (si d2 ve el panel)
const int ZONA_A_MAX = 76, ZONA_D2_MIN = 80, ZONA_D2_MAX = 90, ZONA_C_MIN = 106;   // remedidas 29-11 17:59 (montaje corrido ~6°)
const int ZONA_B_MIN = 90, ZONA_B_MAX = 94;   // en las pruebas P1–P5 eran 84–88
const int N_SERVO = 4;             // desajustes seguidos para declarar la falla del servo
const uint8_t RETENCION_MAX = 15;  // muestras que el sensor virtual retiene el último d2 bueno (cubre la zona C)

// ---------------- Parámetros guardados en EEPROM ----------------
struct Params {
  uint16_t magia;
  float a, b;
  int angMin, angMax;
  float panelMax;     // [cm] un sensor "ve" el panel si mide <= panelMax
};
const uint16_t MAGIA = 0x4834;   // "H4"
Params p;

void paramsPorDefecto() {
  p.magia = MAGIA;
  p.a = 1.0;     // modelo d1 = d2 + b (pendiente fija); b se ajusta con calibrar.py
  p.b = -0.223;  // calibración cal_20261129_180039 (montaje de la demo); P1-P5 usaron -1.187
  p.angMin = 70;   // barrido que cruza las zonas (ver ZONA_*); en las pruebas P1–P5 era 64–104
  p.angMax = 112;
  p.panelMax = 19.0;  // panel a 13-17 cm; fuera de él, d1 ~22 cm y d2 ~120 cm
}

void cargarParams() {
  EEPROM.get(0, p);
  if (p.magia != MAGIA || isnan(p.a) || isnan(p.b) || p.angMin >= p.angMax) {
    paramsPorDefecto();
    EEPROM.put(0, p);
  }
}

void guardarParams() { EEPROM.put(0, p); }

void imprimirParams() {
  Serial.print(F("# params a="));   Serial.print(p.a, 4);
  Serial.print(F(" b="));           Serial.print(p.b, 3);
  Serial.print(F(" angMin="));      Serial.print(p.angMin);
  Serial.print(F(" angMax="));      Serial.print(p.angMax);
  Serial.print(F(" panelMax="));    Serial.println(p.panelMax, 1);
}

// ---------------- Estado ----------------
enum Estado { NORMAL = 0, SENSOR_VIRTUAL = 1, MODO_SEGURO = 2 };
// Prototipo explícito: el IDE generaría uno antes del enum y no compilaría.
void cambiarEstado(Estado nuevo, const __FlashStringHelper* motivo);
Estado estado = NORMAL;
const char* NOMBRES[] = {"NORMAL", "SENSOR_VIRTUAL", "MODO_SEGURO"};

Servo servo;
int angulo = 90;
int direccion = 1;
bool barrido = true;
unsigned long ultimo = 0;
unsigned long ultimoHB = 0;
bool enlace = false;
String comando = "";

int malas1 = 0, buenas1 = 0, malas2 = 0;
int malasServo = 0;               // muestras en que lo visto no calza con el ángulo ordenado
int fallaInyectada = 0;           // 0 ninguna, 1 sensor 1, 2 sensor 2, 3 servo (comando F)
float d2Ult = -1;                 // última lectura plausible de d2 (para el sensor virtual)
uint8_t edadD2 = 255;             // muestras desde esa lectura

// ---------------- Utilidades ----------------
float medirDistancia(int trig, int echo) {
  digitalWrite(trig, LOW);
  delayMicroseconds(2);
  digitalWrite(trig, HIGH);
  delayMicroseconds(10);
  digitalWrite(trig, LOW);
  unsigned long dur = pulseIn(echo, HIGH, TIMEOUT_US);
  if (dur == 0) return -1.0;
  return dur * 0.0343 / 2.0;
}

bool enRango(float d) { return d >= RANGO_MIN && d <= RANGO_MAX; }

void cambiarEstado(Estado nuevo, const __FlashStringHelper* motivo) {
  if (nuevo == estado) return;
  Serial.print(F("# estado "));
  Serial.print(NOMBRES[estado]);
  Serial.print(F(" -> "));
  Serial.print(NOMBRES[nuevo]);
  Serial.print(F(" ("));
  Serial.print(motivo);
  Serial.println(F(")"));
  estado = nuevo;
  malas1 = buenas1 = malas2 = malasServo = 0;
  if (estado == MODO_SEGURO) barrido = false;   // la barrera se detiene
}

bool vePanel(float d) { return d > 0 && d <= p.panelMax; }

void moverServo(int a) {
  if (estado == MODO_SEGURO) return;            // en modo seguro no se mueve
  angulo = constrain(a, p.angMin, p.angMax);
  servo.write(angulo);
}

// ---------------- Comandos ----------------
void ejecutar(String c) {
  c.trim();
  if (c.length() == 0) return;
  char k = c.charAt(0);
  String resto = c.substring(1);
  int coma = resto.indexOf(',');

  if (k == 'H') {
    ultimoHB = millis();
    if (!enlace) Serial.println(F("# enlace recuperado"));
    enlace = true;
  } else if (k == 'S') {
    if (estado != MODO_SEGURO) barrido = true;
  } else if (k == 'A') {
    barrido = false;
    moverServo(resto.toInt());
  } else if (k == 'R') {
    if (estado == MODO_SEGURO) {
      estado = NORMAL;
      malas1 = buenas1 = malas2 = malasServo = 0;
      Serial.println(F("# estado MODO_SEGURO -> NORMAL (reinicio R)"));
    }
  } else if (k == 'K' && coma > 0) {
    p.a = resto.substring(0, coma).toFloat();
    p.b = resto.substring(coma + 1).toFloat();
    guardarParams();
    imprimirParams();
  } else if (k == 'L' && coma > 0) {
    int mn = resto.substring(0, coma).toInt();
    int mx = resto.substring(coma + 1).toInt();
    if (mn >= 0 && mx <= 180 && mn < mx) {
      p.angMin = mn;
      p.angMax = mx;
      guardarParams();
    }
    imprimirParams();
  } else if (k == 'U') {
    float u = resto.toFloat();
    if (u > 0) { p.panelMax = u; guardarParams(); }
    imprimirParams();
  } else if (k == 'P') {
    imprimirParams();
  } else if (k == 'F') {
    int n = resto.toInt();
    if (n < 0 || n > 3) return;
    if (n == 3 && fallaInyectada != 3) servo.detach();          // el servo deja de recibir PWM
    if (n != 3 && fallaInyectada == 3) { servo.attach(SERVO_PIN); servo.write(angulo); }
    fallaInyectada = n;
    Serial.print(F("# falla inyectada F")); Serial.println(n);
  }
}

void leerComandos() {
  while (Serial.available()) {
    char ch = Serial.read();
    if (ch == '\n' || ch == '\r') {
      ejecutar(comando);
      comando = "";
    } else if (comando.length() < 32) {
      comando += ch;
    }
  }
}

// ---------------- LED ----------------
void actualizarLED(unsigned long ahora) {
  if (estado == NORMAL) digitalWrite(LED_PIN, LOW);
  else if (estado == MODO_SEGURO) digitalWrite(LED_PIN, HIGH);
  else digitalWrite(LED_PIN, (ahora / 250) % 2);   // parpadeo 2 Hz
}

// ---------------- Programa ----------------
void setup() {
  pinMode(TRIG1, OUTPUT); pinMode(ECHO1, INPUT);
  pinMode(TRIG2, OUTPUT); pinMode(ECHO2, INPUT);
  pinMode(LED_PIN, OUTPUT);
  Serial.begin(115200);
  cargarParams();
  angulo = constrain(90, p.angMin, p.angMax);
  servo.attach(SERVO_PIN);
  servo.write(angulo);
  Serial.println(F("# t_ms,angulo,d1_cm,d2_cm,d1_est_cm,estado,enlace"));
  imprimirParams();
}

void loop() {
  leerComandos();
  unsigned long ahora = millis();
  actualizarLED(ahora);
  if (ahora - ultimo < PERIODO_MS) return;
  ultimo = ahora;

  // 1) Actuación: barrido
  if (barrido && estado != MODO_SEGURO) {
    int sig = angulo + direccion * PASO_BARRIDO;
    if (sig >= p.angMax || sig <= p.angMin) direccion = -direccion;
    moverServo(sig);
  }

  // 2) Medición (disparo alternado para evitar ecos cruzados)
  float d1 = medirDistancia(TRIG1, ECHO1);
  delay(15);
  float d2 = medirDistancia(TRIG2, ECHO2);
  if (fallaInyectada == 1) d1 = -1.0;            // sensor sin eco, como al sacar su cable Echo
  if (fallaInyectada == 2) d2 = -1.0;

  // 3) Sensor virtual. Si falta una lectura plausible de d2 (por ejemplo, en la zona C),
  //    mantiene la última durante RETENCION_MAX muestras (muestreo y retención).
  bool v2 = (d2 > 0);
  bool ok2 = v2 && enRango(d2);
  if (ok2) { d2Ult = d2; edadD2 = 0; } else if (edadD2 < 255) edadD2++;
  float d1est = (d2Ult > 0 && edadD2 <= RETENCION_MAX) ? p.a * d2Ult + p.b : -1.0;

  // 4) Enlace con la Raspberry Pi (no detiene el control)
  if (enlace && ahora - ultimoHB > HB_TIMEOUT_MS) {
    enlace = false;
    Serial.println(F("# enlace perdido"));
  }

  // 5) Detector de fallas del sensor principal. Sin eco es falla en cualquier zona; la
  //    comparación con el sensor virtual solo vale en la zona B, donde se calibró.
  bool v1 = (d1 > 0);
  bool zonaB = angulo >= ZONA_B_MIN && angulo <= ZONA_B_MAX;
  bool comparable = zonaB && v1 && vePanel(d2);
  bool discrepa = comparable && (!vePanel(d1) || d1 < RANGO_MIN || fabs(d1 - d1est) > DISCREPANCIA_CM);
  if (!v1 || discrepa) { malas1++; buenas1 = 0; }
  else { buenas1++; malas1 = 0; }

  // 6) Detector de falla del sensor secundario
  if (!v2) malas2++; else malas2 = 0;

  // 7) Supervisión del servo: lo que ven los sensores debe calzar con el ángulo ordenado.
  //    Si el panel se queda quieto (servo desconectado o trabado), el barrido llega a una
  //    zona donde lo visto no corresponde y, tras N_SERVO muestras seguidas, se declara la falla.
  bool calza = true, revisa = true;
  if (angulo <= ZONA_A_MAX)                            calza = (estado != NORMAL) || !vePanel(d1);
  else if (angulo >= ZONA_D2_MIN && angulo <= ZONA_D2_MAX) calza = vePanel(d2) || !v2;  // sin eco: detector del sensor 2
  else if (angulo >= ZONA_C_MIN)                       calza = !vePanel(d2);
  else revisa = false;                                 // zonas de transición: no se juzga
  if (estado != MODO_SEGURO && revisa) {
    if (calza) malasServo = 0; else malasServo++;
  }
  bool servoFalla = malasServo >= N_SERVO;

  // 8) Máquina de estados
  if (estado == NORMAL) {
    if (malas2 >= N_FALLA)       cambiarEstado(MODO_SEGURO, F("falla del sensor 2"));
    else if (servoFalla)         cambiarEstado(MODO_SEGURO, F("el panel no sigue la orden"));
    else if (malas1 >= N_FALLA)  cambiarEstado(SENSOR_VIRTUAL, F("falla del sensor 1"));
  } else if (estado == SENSOR_VIRTUAL) {
    if (malas2 >= N_FALLA)       cambiarEstado(MODO_SEGURO, F("falla del sensor 2"));
    else if (servoFalla)         cambiarEstado(MODO_SEGURO, F("el panel no sigue la orden"));
    else if (buenas1 >= N_RECUPERA) cambiarEstado(NORMAL, F("sensor 1 coherente 2 s"));
  }

  // 9) Telemetría
  Serial.print(ahora);        Serial.print(',');
  Serial.print(angulo);       Serial.print(',');
  Serial.print(d1, 1);        Serial.print(',');
  Serial.print(d2, 1);        Serial.print(',');
  Serial.print(d1est, 1);     Serial.print(',');
  Serial.print((int)estado);  Serial.print(',');
  Serial.println(enlace ? 1 : 0);
}
