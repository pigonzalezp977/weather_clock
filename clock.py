import os
import sys
import time
import json
import math
import socket
import logging
import requests
import threading
import pygame
from datetime import datetime, date

# Directorios de recursos y logs
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ICONS_DIR = os.path.join(SCRIPT_DIR, "icons")
FONTS_DIR = os.path.join(SCRIPT_DIR, "fonts")
CONFIG_FILE = os.path.join(SCRIPT_DIR, "config.json")
CACHE_FILE = os.path.join(SCRIPT_DIR, "weather_cache.json")
LOGS_DIR = os.path.join(SCRIPT_DIR, "logs")


# -------------------------------------------------------------
# Sistema de Logs Diarios con Rotación y Limpieza Automática
# -------------------------------------------------------------
class DailyFileHandler(logging.Handler):
    """Manejador de logs con rotación diaria automática y retención de 30 días."""
    def __init__(self, logs_dir, prefix="weather_clock_", backup_days=30):
        super().__init__()
        self.logs_dir = logs_dir
        self.prefix = prefix
        self.backup_days = backup_days
        self.current_date = None
        self.file_handler = None
        os.makedirs(self.logs_dir, exist_ok=True)
        self._check_rotation()

    def _get_current_filename(self):
        return os.path.join(self.logs_dir, f"{self.prefix}{date.today().isoformat()}.log")

    def _check_rotation(self):
        today = date.today()
        if today != self.current_date:
            if self.file_handler:
                try:
                    self.file_handler.close()
                except Exception:
                    pass
            self.current_date = today
            log_path = self._get_current_filename()
            self.file_handler = open(log_path, "a", encoding="utf-8")
            self._cleanup_old_logs()

    def _cleanup_old_logs(self):
        try:
            now_ts = datetime.now().timestamp()
            max_age = self.backup_days * 86400
            for fname in os.listdir(self.logs_dir):
                if fname.startswith(self.prefix) and fname.endswith(".log"):
                    fpath = os.path.join(self.logs_dir, fname)
                    if now_ts - os.path.getmtime(fpath) > max_age:
                        os.remove(fpath)
        except Exception:
            pass

    def emit(self, record):
        try:
            self._check_rotation()
            msg = self.format(record)
            self.file_handler.write(msg + "\n")
            self.file_handler.flush()
        except Exception:
            self.handleError(record)

    def close(self):
        if self.file_handler:
            try:
                self.file_handler.close()
            except Exception:
                pass
        super().close()


logger = logging.getLogger("weather_clock")
logger.setLevel(logging.INFO)

log_formatter = logging.Formatter("[%(asctime)s] [%(levelname)s] %(message)s", datefmt="%Y-%m-%d %H:%M:%S")

daily_handler = DailyFileHandler(LOGS_DIR)
daily_handler.setFormatter(log_formatter)
logger.addHandler(daily_handler)

console_handler = logging.StreamHandler(sys.stdout)
console_handler.setFormatter(log_formatter)
logger.addHandler(console_handler)


# Nombres de días en español
DIAS_SEMANA = ["LUN", "MAR", "MIÉ", "JUE", "VIE", "SÁB", "DOM"]

# Carga de configuración centralizada desde JSON
config = {}
if os.path.isfile(CONFIG_FILE):
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            config = json.load(f)
    except Exception as e:
        logger.warning(f"No se pudo leer {CONFIG_FILE}: {e}")

loc_cfg = config.get("location", {})
CITY_NAME = loc_cfg.get("city", "Santiago")
COUNTRY_TAG = f" {loc_cfg.get('country_code', 'CL')} "
LAT = loc_cfg.get("latitude", -33.45)
LON = loc_cfg.get("longitude", -70.66)

disp_cfg = config.get("display", {})
WIDTH = disp_cfg.get("width", 480)
HEIGHT = disp_cfg.get("height", 320)
FULLSCREEN = disp_cfg.get("fullscreen", True)
HIDE_MOUSE = disp_cfg.get("hide_mouse", True)
FPS = disp_cfg.get("fps", 5)
WEATHER_INTERVAL = disp_cfg.get("weather_update_interval_sec", 900)
RETRY_INTERVAL = 60  # Reintento rápido ante fallos de conexión
SHOW_IP = disp_cfg.get("show_ip", True)

logger.info(f"=== Weather Clock iniciando ({'Fullscreen' if FULLSCREEN else 'Ventana'} {WIDTH}x{HEIGHT}) ===")
logger.info(f"Ubicación: {CITY_NAME} ({COUNTRY_TAG.strip()}) | Coordenadas: {LAT}, {LON}")

# Inicialización de Pygame
pygame.init()
if FULLSCREEN:
    screen = pygame.display.set_mode((WIDTH, HEIGHT), pygame.FULLSCREEN)
else:
    screen = pygame.display.set_mode((WIDTH, HEIGHT))

if HIDE_MOUSE:
    pygame.mouse.set_visible(False)

# Paleta de Colores
BLACK = (10, 10, 10)
WHITE = (255, 255, 255)
YELLOW = (255, 204, 0)
GREEN = (50, 205, 50)
CYAN = (0, 200, 255)
NIGHT_BG = (65, 45, 120)
CARD_BG = (20, 22, 28)
CARD_BORDER = (42, 46, 58)
TEMP_MAX_COLOR = (255, 140, 60)
TEMP_MIN_COLOR = (90, 200, 255)
GRAY_TEXT = (150, 150, 160)
OFFLINE_COLOR = (255, 160, 40)

# Tipografías ajustadas a la resolución 480x320
font_file = os.path.join(FONTS_DIR, "RobotoCondensed-Bold.ttf")
if os.path.isfile(font_file):
    font_clock = pygame.font.Font(font_file, 56)
    font_sec = pygame.font.Font(font_file, 26)
    font_text = pygame.font.Font(font_file, 17)
    font_desc = pygame.font.Font(font_file, 15)
    font_day = pygame.font.Font(font_file, 14)
    font_card_date = pygame.font.Font(font_file, 11)
    font_card_temp = pygame.font.Font(font_file, 12)
    font_small = pygame.font.Font(font_file, 12)
else:
    font_clock = pygame.font.SysFont("monospace", 50, bold=True)
    font_sec = pygame.font.SysFont("monospace", 24, bold=True)
    font_text = pygame.font.SysFont("monospace", 16, bold=True)
    font_desc = pygame.font.SysFont("monospace", 14, bold=True)
    font_day = pygame.font.SysFont("monospace", 13, bold=True)
    font_card_date = pygame.font.SysFont("monospace", 11)
    font_card_temp = pygame.font.SysFont("monospace", 12, bold=True)
    font_small = pygame.font.SysFont("monospace", 11, bold=True)

# Carga de iconos (Normal 72x72 y Mini 32x32)
ICON_SIZE = (72, 72)
MINI_ICON_SIZE = (32, 32)
weather_icons = {}
weather_icons_mini = {}

icon_names = [
    "sun.png",
    "partly-cloudy.png",
    "cloudy-day.png",
    "rainy-day.png",
    "moon.png",
    "cloudy-night.png",
]

for name in icon_names:
    path = os.path.join(ICONS_DIR, name)
    if os.path.isfile(path):
        try:
            img = pygame.image.load(path)
            if name in ("moon.png", "cloudy-night.png", "cloudy-day.png"):
                img = img.convert()
                img.set_colorkey((0, 0, 0))
            else:
                img = img.convert_alpha()
            weather_icons[name] = pygame.transform.smoothscale(img, ICON_SIZE)
            weather_icons_mini[name] = pygame.transform.smoothscale(img, MINI_ICON_SIZE)
        except Exception:
            pass


# -------------------------------------------------------------
# Cálculo Solar Astronómico (NOAA) y Gestión Día / Noche Local
# -------------------------------------------------------------
def get_solar_times(lat, lon, dt):
    """Calcula la hora UTC aproximada de salida y puesta del sol (ecuación NOAA)."""
    day_of_year = dt.timetuple().tm_yday
    lng_hour = lon / 15.0

    def calc_time(is_sunrise):
        t = day_of_year + ((6.0 if is_sunrise else 18.0) - lng_hour) / 24.0
        M = (0.9856 * t) - 3.289
        L = (M + (1.916 * math.sin(math.radians(M))) + (0.020 * math.sin(math.radians(2 * M))) + 282.634) % 360
        RA = (math.degrees(math.atan(0.91764 * math.tan(math.radians(L))))) % 360
        Lquadrant = (math.floor(L / 90)) * 90
        RAquadrant = (math.floor(RA / 90)) * 90
        RA = (RA + (Lquadrant - RAquadrant)) / 15.0

        sinDec = 0.39782 * math.sin(math.radians(L))
        cosDec = math.cos(math.asin(sinDec))

        zenith = 90.8333  # 90° 50' oficial para amanecer/atardecer considerando refracción
        cosH = (math.cos(math.radians(zenith)) - (sinDec * math.sin(math.radians(lat)))) / (cosDec * math.cos(math.radians(lat)))
        if cosH > 1 or cosH < -1:
            return None  # Región polar sin amanecer/atardecer ese día

        H = (360 - math.degrees(math.acos(cosH))) if is_sunrise else math.degrees(math.acos(cosH))
        H = H / 15.0
        T = H + RA - (0.06571 * t) - 6.622
        UT = (T - lng_hour) % 24
        return UT

    return calc_time(True), calc_time(False)


api_sun_times = {}  # Cache de horas exactas por fecha: { "YYYY-MM-DD": (sunrise_dt, sunset_dt) }


def get_local_sunrise_sunset(dt):
    """Retorna los objetos datetime de amanecer y atardecer para el día en curso en hora local."""
    today_str = dt.strftime("%Y-%m-%d")
    if today_str in api_sun_times:
        return api_sun_times[today_str]

    # Fallback solar astronómico completamente autónomo (offline)
    ut_rise, ut_set = get_solar_times(LAT, LON, dt)
    if ut_rise is None or ut_set is None:
        return dt.replace(hour=7, minute=0, second=0, microsecond=0), dt.replace(hour=20, minute=0, second=0, microsecond=0)

    tz_offset_hours = dt.astimezone().utcoffset().total_seconds() / 3600.0
    loc_rise = (ut_rise + tz_offset_hours) % 24
    loc_set = (ut_set + tz_offset_hours) % 24

    rise_dt = dt.replace(
        hour=int(loc_rise),
        minute=int((loc_rise % 1) * 60),
        second=int(((loc_rise * 60) % 1) * 60),
        microsecond=0
    )
    set_dt = dt.replace(
        hour=int(loc_set),
        minute=int((loc_set % 1) * 60),
        second=int(((loc_set * 60) % 1) * 60),
        microsecond=0
    )
    return rise_dt, set_dt


def determine_is_day(now_dt):
    """Determina si es de día (1) o de noche (0) según la hora local y el cálculo solar."""
    rise_dt, set_dt = get_local_sunrise_sunset(now_dt)
    return 1 if (rise_dt <= now_dt < set_dt) else 0


# -------------------------------------------------------------
# Estado del Clima y Persistencia en Caché
# -------------------------------------------------------------
temp_actual = "--"
humedad_actual = "--"
clima_desc = ""
clima_icono_nom = "sun.png"
current_weather_code = 0
is_day = 1
pronostico_semana = []
last_weather_check = 0
last_sync_str = "--:--"
weather_online = False
weather_updating = False

# Rastrear transiciones para logs limpios
last_logged_is_day = None
last_logged_online = None

# Estado de IP local
current_ip = "--"
last_ip_check = 0
ip_updating = False
last_logged_ip = None


def save_cache():
    """Guarda en disco los datos actuales para recuperación inmediata ante reinicios sin red."""
    try:
        data = {
            "saved_at": datetime.now().isoformat(),
            "temp_actual": temp_actual,
            "humedad_actual": humedad_actual,
            "current_weather_code": current_weather_code,
            "pronostico_semana": pronostico_semana,
            "sun_times": {
                k: [v[0].isoformat(), v[1].isoformat()] for k, v in api_sun_times.items()
            }
        }
        with open(CACHE_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
    except Exception as e:
        logger.warning(f"No se pudo guardar caché: {e}")


def load_cache():
    """Carga los datos meteorológicos previos si existen en disco."""
    global temp_actual, humedad_actual, current_weather_code, pronostico_semana, last_sync_str
    if not os.path.isfile(CACHE_FILE):
        return
    try:
        with open(CACHE_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        temp_actual = data.get("temp_actual", "--")
        humedad_actual = data.get("humedad_actual", "--")
        current_weather_code = data.get("current_weather_code", 0)
        pronostico_semana = data.get("pronostico_semana", [])
        saved_at = data.get("saved_at")
        if saved_at:
            dt_s = datetime.fromisoformat(saved_at)
            last_sync_str = dt_s.strftime("%H:%M")

        sun_data = data.get("sun_times", {})
        for k, v in sun_data.items():
            if len(v) == 2:
                api_sun_times[k] = (datetime.fromisoformat(v[0]), datetime.fromisoformat(v[1]))
        logger.info(f"Caché de clima cargado exitosamente (Última sinc: {last_sync_str})")
    except Exception as e:
        logger.warning(f"No se pudo leer {CACHE_FILE}: {e}")


load_cache()


def get_weather_info(code, is_day_val):
    """Determina el icono y la descripción según el código meteorológico y si es día o noche."""
    es_noche = (is_day_val == 0)

    if code == 0:
        if es_noche:
            return "moon.png", "Despejado"
        return "sun.png", "Despejado"

    elif code in (1, 2):
        if es_noche:
            return "cloudy-night.png", "Parcial"
        return "partly-cloudy.png", "Parcial"

    elif code in (3, 45, 48):
        return "cloudy-day.png", "Nublado"

    elif code in (51, 53, 55, 56, 57, 61, 63, 65, 66, 67, 80, 81, 82):
        return "rainy-day.png", "Lluvia"

    elif code in (71, 73, 75, 77, 85, 86):
        return "rainy-day.png", "Nieve"

    elif code in (95, 96, 99):
        return "rainy-day.png", "Tormenta"

    else:
        if es_noche:
            return "moon.png", "Despejado"
        return "sun.png", "Despejado"


def parse_day_card(date_str, code, max_temp, min_temp):
    """Convierte los datos diarios de la API en una estructura para las tarjetas de pronóstico."""
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d")
        dia_nom = DIAS_SEMANA[dt.weekday()]
        fecha_corta = dt.strftime("%d/%m")
    except Exception:
        dia_nom = "---"
        fecha_corta = "--/--"

    # Los pronósticos diurnos se representan con iconos de día
    icono_nom, _ = get_weather_info(code, is_day_val=1)

    return {
        "dia": dia_nom,
        "fecha": fecha_corta,
        "icono": icono_nom,
        "max": f"{round(max_temp)}°" if max_temp is not None else "--",
        "min": f"{round(min_temp)}°" if min_temp is not None else "--"
    }


def get_local_ip():
    """Obtiene la dirección IP local de la Raspberry Pi de forma no bloqueante y confiable."""
    # 1. Conexión ficticia UDP (sin tráfico en la red, resuelve interfaz activa de salida)
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.3)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass

    # 2. Comando del sistema 'hostname -I' (estándar en Raspberry Pi OS / Linux)
    try:
        import subprocess
        out = subprocess.check_output(["hostname", "-I"], timeout=1, stderr=subprocess.DEVNULL).decode("utf-8").strip()
        for cand in out.split():
            if cand and not cand.startswith("127.") and ":" not in cand:
                return cand
    except Exception:
        pass

    # 3. Fallback mediante resolución de hostname
    try:
        ip = socket.gethostbyname(socket.gethostname())
        if ip and not ip.startswith("127."):
            return ip
    except Exception:
        pass

    return "--"


def update_ip_async():
    """Consulta la IP local en un hilo secundario para evitar bloqueos en la interfaz gráfica."""
    global ip_updating
    if ip_updating:
        return
    ip_updating = True

    def _worker():
        global current_ip, ip_updating
        try:
            detected = get_local_ip()
            if detected:
                current_ip = detected
        except Exception:
            pass
        finally:
            ip_updating = False

    t = threading.Thread(target=_worker, daemon=True)
    t.start()


def draw_connection_status(surface, x_right, y, is_online, last_sync_text, font, ip_text=""):
    """Dibuja el estado de conexión e IP local: sutil texto de IP, punto gris si online o badge de advertencia si offline."""
    status_left_x = x_right
    if is_online:
        surf_sync = font.render(f"● {last_sync_text}", True, GRAY_TEXT)
        sync_x = x_right - surf_sync.get_width()
        surface.blit(surf_sync, (sync_x, y))
        status_left_x = sync_x
    else:
        # Badge de advertencia sutil y elegante ante fallos de conexión
        text_str = f"Sin red ({last_sync_text})"
        surf_txt = font.render(text_str, True, (255, 195, 75))

        pad_h = 6
        pad_v = 3
        icon_w = 12
        icon_h = 10
        gap = 5

        total_w = pad_h + icon_w + gap + surf_txt.get_width() + pad_h
        total_h = max(icon_h, surf_txt.get_height()) + pad_v * 2

        badge_x = x_right - total_w
        badge_y = y - 2
        badge_rect = pygame.Rect(badge_x, badge_y, total_w, total_h)

        # Fondo ámbar oscuro suave y borde sutil
        pygame.draw.rect(surface, (42, 28, 10), badge_rect, border_radius=5)
        pygame.draw.rect(surface, (175, 115, 25), badge_rect, width=1, border_radius=5)

        # Triángulo de advertencia ⚠ vectorial
        tri_top = (badge_x + pad_h + icon_w // 2, badge_y + (total_h - icon_h) // 2)
        tri_left = (badge_x + pad_h, badge_y + (total_h - icon_h) // 2 + icon_h)
        tri_right = (badge_x + pad_h + icon_w, badge_y + (total_h - icon_h) // 2 + icon_h)
        pygame.draw.polygon(surface, (255, 195, 75), [tri_top, tri_left, tri_right])

        # Exclamación '!' dentro del triángulo (trazo oscuro)
        excl_x = badge_x + pad_h + icon_w // 2
        center_y = badge_y + (total_h - icon_h) // 2
        pygame.draw.line(surface, (40, 25, 5), (excl_x, center_y + 3), (excl_x, center_y + 6), 1)
        pygame.draw.line(surface, (40, 25, 5), (excl_x, center_y + 8), (excl_x, center_y + 8), 1)

        # Texto
        surface.blit(surf_txt, (badge_x + pad_h + icon_w + gap, badge_y + pad_v))
        status_left_x = badge_x

    # Renderizar la IP sutilmente a la izquierda del estado, arriba del sol
    if SHOW_IP and ip_text:
        surf_ip = font.render(f"IP: {ip_text}", True, GRAY_TEXT)
        ip_x = status_left_x - 12 - surf_ip.get_width()
        surface.blit(surf_ip, (ip_x, y))


def update_weather():
    """Consulta la API de Open-Meteo y actualiza el estado meteorológico."""
    global temp_actual, humedad_actual, current_weather_code, pronostico_semana
    global weather_online, weather_updating, last_sync_str
    weather_updating = True
    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={LAT}&longitude={LON}"
            f"&current=temperature_2m,relative_humidity_2m,weather_code,is_day"
            f"&daily=weather_code,temperature_2m_max,temperature_2m_min,sunrise,sunset"
            f"&timezone=auto&forecast_days=6"
        )
        res = requests.get(url, timeout=12, headers={"User-Agent": "WeatherClock-Pi/1.0"}).json()

        if "current" in res:
            current = res["current"]
            temp_actual = f"{round(current.get('temperature_2m', 0))}°C"
            humedad_actual = f"{current.get('relative_humidity_2m', 0)}%"
            current_weather_code = current.get("weather_code", 0)

            daily = res.get("daily", {})
            times = daily.get("time", [])
            codes = daily.get("weather_code", [])
            t_maxs = daily.get("temperature_2m_max", [])
            t_mins = daily.get("temperature_2m_min", [])
            sunrises = daily.get("sunrise", [])
            sunsets = daily.get("sunset", [])

            nuevos_dias = []
            for i in range(1, min(6, len(times))):
                dia_info = parse_day_card(
                    times[i],
                    codes[i] if i < len(codes) else 0,
                    t_maxs[i] if i < len(t_maxs) else None,
                    t_mins[i] if i < len(t_mins) else None
                )
                nuevos_dias.append(dia_info)
            pronostico_semana = nuevos_dias

            # Registrar horas solares recibidas
            for d_str, sr_str, ss_str in zip(times, sunrises, sunsets):
                try:
                    sr_dt = datetime.strptime(sr_str, "%Y-%m-%dT%H:%M")
                    ss_dt = datetime.strptime(ss_str, "%Y-%m-%dT%H:%M")
                    api_sun_times[d_str] = (sr_dt, ss_dt)
                except Exception:
                    pass

            weather_online = True
            last_sync_str = datetime.now().strftime("%H:%M")
            logger.info(f"Clima sincronizado con éxito (Temp: {temp_actual}, Hum: {humedad_actual}, Código: {current_weather_code})")
            save_cache()
        else:
            weather_online = False
            logger.warning(f"Respuesta de Open-Meteo sin bloque 'current': {res}")

    except Exception as e:
        weather_online = False
        logger.error(f"Error al consultar Open-Meteo: {e} (Reintentando en {RETRY_INTERVAL}s)")
    finally:
        weather_updating = False


def update_weather_async():
    """Ejecuta la consulta en un hilo secundario para no frenar los FPS del reloj."""
    thread = threading.Thread(target=update_weather, daemon=True)
    thread.start()


running = True
clock = pygame.time.Clock()

while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
            running = False

    # Actualizar clima periódicamente de forma asíncrona (intervalo dinámico: normal o reintento rápido)
    intervalo_actual = WEATHER_INTERVAL if weather_online else RETRY_INTERVAL
    if not weather_updating and (time.time() - last_weather_check > intervalo_actual):
        last_weather_check = time.time()
        update_weather_async()

    # Actualizar IP local periódicamente de forma asíncrona (cada 30 segundos)
    if SHOW_IP and not ip_updating and (time.time() - last_ip_check > 30):
        last_ip_check = time.time()
        update_ip_async()

    if current_ip != last_logged_ip and current_ip != "--":
        logger.info(f"Dirección IP detectada: {current_ip}")
        last_logged_ip = current_ip

    # Obtener fecha y hora
    now = datetime.now()
    hora_str = now.strftime("%H:%M")
    sec_str = now.strftime("%S")
    fecha_str = now.strftime("%d/%m/%Y") + f" {DIAS_SEMANA[now.weekday()]}"

    # Determinar Día / Noche dinámicamente con hora local y cálculo solar autónomo
    is_day = determine_is_day(now)
    clima_icono_nom, clima_desc = get_weather_info(current_weather_code, is_day)

    # Registrar transiciones astronómicas en los logs
    if is_day != last_logged_is_day:
        estado_str = "DÍA" if is_day == 1 else "NOCHE"
        rise_dt, set_dt = get_local_sunrise_sunset(now)
        logger.info(f"Transición astronómica: Cambió a {estado_str} (Amanecer: {rise_dt.strftime('%H:%M')}, Atardecer: {set_dt.strftime('%H:%M')})")
        last_logged_is_day = is_day

    # Registrar transiciones de conectividad en los logs
    if weather_online != last_logged_online:
        if last_logged_online is not None:
            if weather_online:
                logger.info("Conexión con Open-Meteo RESTAURADA.")
            else:
                logger.warning("Conexión con Open-Meteo PERDIDA. Operando en modo offline autónomo.")
        last_logged_online = weather_online

    # Dibujar UI
    screen.fill(BLACK)

    # 1. Ubicación y encabezado dinámico con indicador Día / Noche
    surf_city = font_text.render(CITY_NAME, True, YELLOW)
    surf_tag = font_text.render(COUNTRY_TAG, True, BLACK, GREEN)
    screen.blit(surf_city, (20, 10))
    tag_x = 20 + surf_city.get_width() + 10
    screen.blit(surf_tag, (tag_x, 10))

    # Etiqueta de Día o Noche (100% precisa y autónoma)
    if is_day == 1:
        surf_dn = font_text.render(" DÍA ", True, BLACK, YELLOW)
    else:
        surf_dn = font_text.render(" NOCHE ", True, WHITE, NIGHT_BG)
    dn_x = tag_x + surf_tag.get_width() + 10
    screen.blit(surf_dn, (dn_x, 10))

    # Indicador de sincronización / conectividad e IP (Esquina superior derecha)
    draw_connection_status(screen, 465, 12, weather_online, last_sync_str, font_small, current_ip)

    # 2. Reloj Digital
    surf_hora = font_clock.render(hora_str, True, WHITE)
    surf_sec = font_sec.render(sec_str, True, YELLOW)
    screen.blit(surf_hora, (20, 36))
    screen.blit(surf_sec, (170, 44))

    # 3. Fecha
    surf_fecha = font_text.render(fecha_str, True, GREEN)
    screen.blit(surf_fecha, (20, 96))

    # 4. Datos de Clima Actual
    surf_temp_hum = font_text.render(f"Temp: {temp_actual}   Hum: {humedad_actual}", True, CYAN)
    screen.blit(surf_temp_hum, (20, 120))

    # 5. Icono de Clima Actual y Estado (Columna Derecha)
    if clima_icono_nom in weather_icons:
        icon_surf = weather_icons[clima_icono_nom]
        screen.blit(icon_surf, (345, 32))

    if clima_desc:
        surf_desc = font_desc.render(clima_desc, True, WHITE)
        desc_rect = surf_desc.get_rect(center=(381, 116))
        screen.blit(surf_desc, desc_rect)

    # Línea divisoria elegante
    pygame.draw.line(screen, (38, 42, 54), (15, 145), (465, 145), 1)

    # 6. Sección de Pronóstico 5 Días
    surf_fore_title = font_small.render("PRONÓSTICO 5 DÍAS", True, GRAY_TEXT)
    screen.blit(surf_fore_title, (20, 153))

    card_w = 84
    card_h = 136
    card_gap = 8
    start_x = 15
    card_y = 173

    for i, day in enumerate(pronostico_semana):
        cx = start_x + i * (card_w + card_gap)
        card_rect = pygame.Rect(cx, card_y, card_w, card_h)

        # Fondo y borde de la tarjeta
        pygame.draw.rect(screen, CARD_BG, card_rect, border_radius=8)
        pygame.draw.rect(screen, CARD_BORDER, card_rect, width=1, border_radius=8)

        # Día de la semana (ej: MIÉ)
        surf_d_nom = font_day.render(day["dia"], True, YELLOW)
        screen.blit(surf_d_nom, surf_d_nom.get_rect(center=(cx + card_w // 2, card_y + 14)))

        # Fecha corta (ej: 16/09)
        surf_d_fecha = font_card_date.render(day["fecha"], True, GRAY_TEXT)
        screen.blit(surf_d_fecha, surf_d_fecha.get_rect(center=(cx + card_w // 2, card_y + 30)))

        # Mini icono del clima
        icon_nom = day["icono"]
        if icon_nom in weather_icons_mini:
            m_surf = weather_icons_mini[icon_nom]
            screen.blit(m_surf, (cx + (card_w - 32) // 2, card_y + 46))

        # Temperatura Máxima (Cálido / Naranja)
        surf_max = font_card_temp.render(f"Max {day['max']}", True, TEMP_MAX_COLOR)
        screen.blit(surf_max, surf_max.get_rect(center=(cx + card_w // 2, card_y + 92)))

        # Temperatura Mínima (Frío / Celeste)
        surf_min = font_card_temp.render(f"Min {day['min']}", True, TEMP_MIN_COLOR)
        screen.blit(surf_min, surf_min.get_rect(center=(cx + card_w // 2, card_y + 114)))

    pygame.display.flip()
    clock.tick(FPS)

logger.info("Weather Clock finalizado por el usuario.")
pygame.quit()
sys.exit()
