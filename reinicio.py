#!/usr/bin/env python3
"""
Script de gestión y reinicio remoto para Weather Clock y Raspberry Pi.

Permite:
1. Reiniciar únicamente la aplicación Pygame (clock.py) en pantalla (DISPLAY=:0).
2. Reiniciar la Raspberry Pi completa (sudo reboot) con monitoreo de reconexión.
3. Consultar el estado del sistema (uptime, temperatura, memoria, PIDs y logs).

Uso:
  python3 reinicio.py            # Menú interactivo
  python3 reinicio.py --app      # Reiniciar solo clock.py
  python3 reinicio.py --pi       # Reiniciar la Raspberry Pi
  python3 reinicio.py --status   # Ver estado y logs
"""

import os
import sys
import time
import json
import socket
import argparse
import paramiko

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_FILE = os.path.join(SCRIPT_DIR, "config.json")

# Cargar configuración desde config.json
config_data = {}
if os.path.isfile(CONFIG_FILE):
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            config_data = json.load(f)
    except Exception as e:
        print(f"Advertencia: No se pudo leer {CONFIG_FILE}: {e}")

dep_cfg = config_data.get("deployment", {})
RASPBERRY_IP = dep_cfg.get("raspberry_ip", "192.168.1.95")
RASPBERRY_USER = dep_cfg.get("raspberry_user", "pi")
RASPBERRY_PASSWORD = dep_cfg.get("raspberry_password", "")
RASPBERRY_PORT = dep_cfg.get("raspberry_port", 22)
REMOTE_DIR = dep_cfg.get("remote_dir", "/home/pi/Proyectos/weather_clock")
LOCAL_FILE = dep_cfg.get("local_file", "clock.py")


def print_banner():
    print("\033[1;35m====================================================\033[0m")
    print("\033[1;35m  🔄 Control Remoto: Weather Clock & Raspberry Pi   \033[0m")
    print("\033[1;35m====================================================\033[0m")
    print(f" Destino: \033[1;36m{RASPBERRY_USER}@{RASPBERRY_IP}:{RASPBERRY_PORT}\033[0m")
    print(f" Carpeta: \033[1;36m{REMOTE_DIR}\033[0m\n")


def get_ssh_client(ip=RASPBERRY_IP, port=RASPBERRY_PORT, user=RASPBERRY_USER, password=RASPBERRY_PASSWORD, timeout=8):
    """Crea y retorna una conexión SSH autenticada."""
    client = paramiko.SSHClient()
    client.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    try:
        client.connect(
            hostname=ip,
            port=port,
            username=user,
            password=password,
            timeout=timeout,
            allow_agent=False,
            look_for_keys=False
        )
        return client
    except Exception as e:
        print(f"\033[1;31m✖ Error al conectar vía SSH a {user}@{ip}: {e}\033[0m")
        return None


def execute_sudo_command(client, command, password):
    """Ejecuta un comando con sudo pasando la contraseña por stdin."""
    stdin, stdout, stderr = client.exec_command(f"sudo -S -p '' {command}")
    stdin.write(f"{password}\n")
    stdin.flush()
    status = stdout.channel.recv_exit_status()
    out = stdout.read().decode("utf-8", errors="replace").strip()
    err = stderr.read().decode("utf-8", errors="replace").strip()
    return status, out, err


def reiniciar_app(client=None):
    """Detiene y vuelve a lanzar clock.py en la pantalla DISPLAY=:0."""
    close_after = False
    if client is None:
        print("\033[1;34mConectando a la Raspberry Pi...\033[0m")
        client = get_ssh_client()
        if not client:
            return False
        close_after = True

    try:
        print("\n\033[1;33m[1/3] Deteniendo proceso anterior de clock.py...\033[0m")
        execute_sudo_command(client, 'pkill -9 -f "clock.py"', RASPBERRY_PASSWORD)
        time.sleep(1)

        print("\033[1;33m[2/3] Iniciando clock.py con DISPLAY=:0 en segundo plano...\033[0m")
        start_cmd = (
            f"cd {REMOTE_DIR} && "
            f"DISPLAY=:0 nohup python3 -u {LOCAL_FILE} > app.log 2>&1 < /dev/null &"
        )
        client.exec_command(start_cmd)
        time.sleep(1.5)

        print("\033[1;33m[3/3] Verificando proceso activo...\033[0m")
        stdin, stdout, stderr = client.exec_command('pgrep -f "clock.py"')
        pids = stdout.read().decode("utf-8").strip().splitlines()

        if pids:
            print(f"\033[1;32m✔ ¡Aplicación reiniciada exitosamente! PID(s): {', '.join(pids)}\033[0m")
            # Mostrar últimas líneas de logs
            stdin, stdout, stderr = client.exec_command(f"tail -n 6 {REMOTE_DIR}/app.log 2>/dev/null")
            logs = stdout.read().decode("utf-8").strip()
            if logs:
                print("\n\033[1;30m--- Últimas líneas de app.log ---\033[0m")
                print(logs)
                print("\033[1;30m----------------------------------\033[0m\n")
            return True
        else:
            print("\033[1;31m✖ No se detectó clock.py activo. Revisa app.log en la Raspberry.\033[0m")
            return False

    finally:
        if close_after:
            client.close()


def ver_estado(client=None):
    """Consulta el estado del sistema y del proceso clock.py."""
    close_after = False
    if client is None:
        print("\033[1;34mConectando a la Raspberry Pi...\033[0m")
        client = get_ssh_client()
        if not client:
            return False
        close_after = True

    try:
        print("\n\033[1;36m=== ESTADO DEL SISTEMA ===\033[0m")
        # 1. Uptime
        _, stdout, _ = client.exec_command("uptime -p 2>/dev/null || uptime")
        out_up = stdout.read().decode("utf-8").strip()
        print(f"⏱️  Uptime:       {out_up}")

        # 2. Temperatura
        _, stdout, _ = client.exec_command("cat /sys/class/thermal/thermal_zone0/temp 2>/dev/null")
        out_temp = stdout.read().decode("utf-8").strip()
        try:
            temp_c = float(out_temp) / 1000.0
            print(f"🌡️  Temperatura:  {temp_c:.1f}°C")
        except Exception:
            pass

        # 3. Memoria
        _, stdout, _ = client.exec_command("free -h | awk '/^Mem:/ {print $3 \" / \" $2}'")
        out_mem = stdout.read().decode("utf-8").strip()
        print(f"🧠 Memoria RAM:  {out_mem}")

        # 4. Proceso clock.py
        _, stdout, _ = client.exec_command('pgrep -a -f "clock.py" | grep -v "reinicio.py"')
        pids = stdout.read().decode("utf-8").strip()
        if pids:
            print(f"⏰ Weather Clock: \033[1;32mEN EJECUCIÓN\033[0m ({pids})")
        else:
            print("⏰ Weather Clock: \033[1;31mDETENIDO\033[0m")

        # 5. Últimos logs del día
        print("\n\033[1;36m=== ÚLTIMOS LOGS DEL DÍA ===\033[0m")
        cmd_logs = f"cat {REMOTE_DIR}/logs/weather_clock_$(date +%F).log 2>/dev/null | tail -n 8 || tail -n 8 {REMOTE_DIR}/app.log"
        _, stdout, _ = client.exec_command(cmd_logs)
        logs_txt = stdout.read().decode("utf-8").strip()
        if logs_txt:
            print(logs_txt)
        else:
            print("(Sin logs disponibles)")
        print()
        return True

    finally:
        if close_after:
            client.close()


def reiniciar_raspberry():
    """Ejecuta un reinicio completo del sistema operativo (sudo reboot) y monitorea la reconexión."""
    print("\033[1;34mConectando a la Raspberry Pi...\033[0m")
    client = get_ssh_client()
    if not client:
        return False

    print("\033[1;33mEnviando orden de reinicio del sistema (sudo reboot)...\033[0m")
    try:
        # Enviar reboot sin esperar channel exit status ya que el SSH se corta
        stdin, stdout, stderr = client.exec_command(f"sudo -S -p '' reboot")
        stdin.write(f"{RASPBERRY_PASSWORD}\n")
        stdin.flush()
    except Exception:
        pass
    client.close()

    print("\033[1;32m✔ Señal de reinicio enviada exitosamente.\033[0m")
    print("⏳ Esperando que la Raspberry Pi se reinicie y vuelva a estar en línea...")

    # Esperar que baje
    time.sleep(5)

    # Monitorear hasta que vuelva el puerto SSH (puerto 22)
    max_wait_seconds = 90
    start_time = time.time()
    online = False

    while time.time() - start_time < max_wait_seconds:
        sys.stdout.write(".")
        sys.stdout.flush()
        try:
            sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            sock.settimeout(2)
            res = sock.connect_ex((RASPBERRY_IP, RASPBERRY_PORT))
            sock.close()
            if res == 0:
                online = True
                break
        except Exception:
            pass
        time.sleep(3)

    print()
    if online:
        elapsed = int(time.time() - start_time)
        print(f"\n\033[1;32m✨ ¡Raspberry Pi reiniciada y de vuelta en línea tras {elapsed} segundos! ✨\033[0m")
        time.sleep(3)
        # Verificar estado
        print("\nVerificando servicios tras reinicio...")
        ver_estado()
        return True
    else:
        print("\n\033[1;33m⚠ Tiempo de espera superado. La Raspberry aún está iniciándose. Comprueba con 'ping 192.168.1.95'.\033[0m")
        return False


def main():
    parser = argparse.ArgumentParser(
        description="Gestor y reiniciador remoto para Weather Clock y Raspberry Pi."
    )
    parser.add_argument("--app", action="store_true", help="Reiniciar únicamente clock.py")
    parser.add_argument("--pi", "--reboot", dest="pi", action="store_true", help="Reiniciar la Raspberry Pi completa (reboot)")
    parser.add_argument("--status", action="store_true", help="Ver estado y logs recientes")
    parser.add_argument("-y", "--yes", action="store_true", help="Omitir confirmaciones en reinicio de Raspberry")

    args = parser.parse_args()

    print_banner()

    if args.app:
        reiniciar_app()
    elif args.pi:
        if not args.yes:
            confirm = input("¿Estás seguro de que deseas REINICIAR la Raspberry Pi por completo? (s/N): ").strip().lower()
            if confirm not in ("s", "si", "y", "yes"):
                print("Operación cancelada.")
                sys.exit(0)
        reiniciar_raspberry()
    elif args.status:
        ver_estado()
    else:
        # Modo interactivo
        print("Selecciona una opción:")
        print("  \033[1;32m[1]\033[0m 🔁 Reiniciar solo la aplicación Weather Clock (clock.py)")
        print("  \033[1;33m[2]\033[0m 🔌 Reiniciar la Raspberry Pi completa (sudo reboot)")
        print("  \033[1;36m[3]\033[0m 📊 Ver estado actual y últimos logs")
        print("  \033[1;30m[0]\033[0m ❌ Cancelar\n")

        try:
            opcion = input("Ingresa una opción (0-3): ").strip()
        except (KeyboardInterrupt, EOFError):
            print("\nOperación cancelada.")
            sys.exit(0)

        if opcion == "1":
            reiniciar_app()
        elif opcion == "2":
            confirm = input("¿Confirmas el reinicio total de la Raspberry Pi? (s/N): ").strip().lower()
            if confirm in ("s", "si", "y", "yes"):
                reiniciar_raspberry()
            else:
                print("Operación cancelada.")
        elif opcion == "3":
            ver_estado()
        elif opcion == "0":
            print("Operación cancelada.")
        else:
            print("Opción no válida.")


if __name__ == "__main__":
    main()
