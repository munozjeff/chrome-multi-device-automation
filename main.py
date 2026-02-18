import time
import os
import subprocess
import threading
import queue
import tkinter as tk
from tkinter import filedialog, messagebox
import pandas as pd
from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.service import Service
from openpyxl import Workbook

# ============================================================
# 🔹 CONFIGURACIÓN
# ============================================================
URL = "https://www.portabilidadcolombia.com.co/"
CHROMEDRIVER_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "chromedriver.exe")
RESULTADOS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resultados")
os.makedirs(RESULTADOS_DIR, exist_ok=True)

# Navegadores disponibles (variantes de Chrome)
NAVEGADORES = {
    "Chrome":        "com.android.chrome",
    "Chrome Beta":   "com.chrome.beta",
    "Chrome Dev":    "com.chrome.dev",
    "Chrome Canary": "com.chrome.canary",
}

# ============================================================
# 🔹 FUNCIONES ADB
# ============================================================
def obtener_dispositivos():
    """Obtiene lista de todos los dispositivos ADB conectados."""
    result = subprocess.run(
        ["adb", "devices"],
        capture_output=True, text=True
    )
    lines = result.stdout.strip().split("\n")[1:]
    devices = [line.split()[0] for line in lines if line.strip() and "device" in line and "offline" not in line]
    return devices

def adb_shell(device_id, cmd):
    """Ejecuta un comando ADB shell en un dispositivo específico."""
    subprocess.run(
        ["adb", "-s", device_id, "shell"] + cmd,
        check=True, capture_output=True
    )

def adb_force_stop(device_id, package):
    """Cierra un navegador en el dispositivo."""
    try:
        subprocess.run(
            ["adb", "-s", device_id, "shell", "am", "force-stop", package],
            capture_output=True, check=False
        )
    except:
        pass

# ============================================================
# 🔹 CREAR DRIVER PARA UN NAVEGADOR ESPECÍFICO
# ============================================================
def abrir_navegador_adb(device_id, navegador_nombre, prefix):
    """Abre el navegador con ADB (no dispara la pantalla FRE)."""
    package = NAVEGADORES[navegador_nombre]

    # Abrir navegador con ADB intent - no muestra FRE
    subprocess.run(
        ["adb", "-s", device_id, "shell", "am", "start", "-a",
         "android.intent.action.VIEW", "-d", "about:blank", "-n",
         f"{package}/com.google.android.apps.chrome.Main"],
        capture_output=True, check=False
    )
    print(f"{prefix}   📲 Navegador lanzado con ADB")
    time.sleep(5)

def crear_driver(device_id, device_index, navegador_nombre):
    """Crea un driver Chromedriver conectándose al navegador ya abierto."""
    package = NAVEGADORES[navegador_nombre]

    options = webdriver.ChromeOptions()
    options.add_experimental_option('androidPackage', package)
    options.add_experimental_option('androidUseRunningApp', True)
    options.add_experimental_option('androidDeviceSerial', device_id)

    # Flags para evitar pantalla de primera ejecución
    options.add_argument('--no-first-run')
    options.add_argument('--no-default-browser-check')
    options.add_argument('--disable-fre')

    service = Service(
        executable_path=CHROMEDRIVER_PATH,
        port=9515 + device_index
    )

    driver = webdriver.Chrome(service=service, options=options)
    return driver

def cerrar_pantalla_cuenta(device_id, prefix):
    """Cierra la pantalla de 'Iniciar sesión' / FRE de Chrome usando ADB."""
    try:
        # Dump de la UI actual
        subprocess.run(
            ["adb", "-s", device_id, "shell", "uiautomator", "dump", "/sdcard/ui_dump.xml"],
            capture_output=True, timeout=10
        )
        result = subprocess.run(
            ["adb", "-s", device_id, "shell", "cat", "/sdcard/ui_dump.xml"],
            capture_output=True, text=True, timeout=10
        )
        ui_xml = result.stdout

        # Buscar botones conocidos para cerrar FRE
        import re
        patrones = [
            r'text="Usar sin una cuenta"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
            r'text="Continuar sin acceder"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
            r'text="Use without an account"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
            r'resource-id="com.android.chrome:id/signin_fre_dismiss_button"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
            r'text="No, gracias"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
            r'text="No thanks"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
            r'text="Aceptar y continuar"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
            r'text="Accept & continue"[^>]*bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"',
        ]

        for patron in patrones:
            match = re.search(patron, ui_xml)
            if match:
                x1, y1, x2, y2 = int(match.group(1)), int(match.group(2)), int(match.group(3)), int(match.group(4))
                tap_x = (x1 + x2) // 2
                tap_y = (y1 + y2) // 2
                adb_shell(device_id, ["input", "tap", str(tap_x), str(tap_y)])
                print(f"{prefix}   ✅ Pantalla de cuenta cerrada (ADB tap {tap_x},{tap_y})")
                time.sleep(2)
                return True

        # Si no encontramos el botón por texto, buscar por clase en la parte inferior
        # Algunos dispositivos muestran el botón como TextView sin texto reconocible
        if 'signin_fre' in ui_xml or 'Personaliza' in ui_xml or 'Acceder' in ui_xml or 'Sign in' in ui_xml:
            # Hay pantalla FRE pero no encontramos el botón, presionar Back
            adb_shell(device_id, ["input", "keyevent", "4"])  # KEYCODE_BACK
            print(f"{prefix}   ✅ Pantalla de cuenta cerrada (Back)")
            time.sleep(2)
            return True

    except Exception as e:
        print(f"{prefix}   ⚠ Error verificando pantalla de cuenta: {e}")

    return False

# ============================================================
# 🔹 WORKER: UN HILO POR DISPOSITIVO
# ============================================================
def worker(device_id, device_index, cola, resultados_lock, stats, cambiar_cada):
    """Hilo que procesa números alternando navegadores."""
    prefix = f"[{device_id[:20]}]"
    print(f"{prefix} 🚀 Iniciando...")

    # Crear Excel para este hilo
    excel_path = os.path.join(RESULTADOS_DIR, f"resultados_{device_id}.xlsx")
    wb = Workbook()
    ws = wb.active
    ws.title = "Resultados"
    ws.append(["Numeración", "NRN", "Prestador Receptor", "Prestador Donante", "Fecha Ventana", "Estado", "NIP Vigente"])
    wb.save(excel_path)
    print(f"{prefix} 📊 Excel: {excel_path}")

    navegadores_lista = list(NAVEGADORES.keys())
    nav_index = 0
    procesados_en_nav = 0
    driver = None
    wait = None
    navegadores_descartados = set()  # Navegadores que fallaron por chromedriver

    def iniciar_navegador():
        nonlocal driver, wait, nav_index, procesados_en_nav

        # Cerrar driver anterior si existe
        if driver:
            try:
                driver.quit()
            except:
                pass
            time.sleep(1)

        # Cerrar TODOS los navegadores Chrome con ADB (doble pasada para asegurar)
        for pkg in NAVEGADORES.values():
            adb_force_stop(device_id, pkg)
        time.sleep(2)
        for pkg in NAVEGADORES.values():
            adb_force_stop(device_id, pkg)
        time.sleep(1)

        # Filtrar navegadores disponibles (no descartados)
        disponibles = [n for n in navegadores_lista if n not in navegadores_descartados]
        if not disponibles:
            raise Exception("Todos los navegadores fueron descartados por incompatibilidad con chromedriver")

        # Intentar abrir cada navegador disponible
        intentos_totales = 0
        max_intentos = len(disponibles) * 2  # Permitir reintentos por "please close"
        while intentos_totales < max_intentos:
            nav_nombre = disponibles[nav_index % len(disponibles)]
            intentos_totales += 1
            try:
                print(f"{prefix} 🌐 Abriendo {nav_nombre}... ({len(disponibles)} disponibles, {len(navegadores_descartados)} descartados)")

                # 1. Abrir con ADB (no dispara FRE)
                abrir_navegador_adb(device_id, nav_nombre, prefix)

                # 2. Conectar chromedriver al navegador ya abierto
                driver = crear_driver(device_id, device_index, nav_nombre)
                wait = WebDriverWait(driver, 20)
                driver.get(URL)
                time.sleep(3)

                # 3. Verificar que la página cargó correctamente
                try:
                    input_check = wait.until(
                        EC.presence_of_element_located((By.XPATH, "//input[@type='number']"))
                    )
                    if not input_check:
                        raise Exception("Input de número no encontrado en la página")
                except Exception as ve:
                    raise Exception(f"Página no cargó correctamente: {ve}")

                procesados_en_nav = 0
                print(f"{prefix} ✅ {nav_nombre} listo y página verificada")
                return nav_nombre
            except Exception as e:
                error_msg = str(e)
                print(f"{prefix} ⚠ {nav_nombre} falló: {error_msg}")
                try:
                    driver.quit()
                except:
                    pass
                driver = None

                if "ChromeDriver only supports" in error_msg:
                    # Error de versión de chromedriver → DESCARTAR PERMANENTE
                    navegadores_descartados.add(nav_nombre)
                    print(f"{prefix} 🚫 {nav_nombre} DESCARTADO (chromedriver versión incompatible)")
                    disponibles = [n for n in navegadores_lista if n not in navegadores_descartados]
                    if not disponibles:
                        raise Exception("Todos los navegadores fueron descartados por incompatibilidad con chromedriver")
                    nav_index += 1
                elif "please close" in error_msg:
                    # Error recuperable → force-stop todo y reintentar
                    print(f"{prefix}   🔧 Cerrando navegadores residuales y reintentando...")
                    for pkg in NAVEGADORES.values():
                        adb_force_stop(device_id, pkg)
                    time.sleep(3)
                    for pkg in NAVEGADORES.values():
                        adb_force_stop(device_id, pkg)
                    time.sleep(2)
                    # No cambiar de navegador, reintentar el mismo
                else:
                    # Otro error → probar siguiente navegador (sin descartar)
                    nav_index += 1

        # Si llegamos aquí, no se pudo abrir ninguno
        disponibles = [n for n in navegadores_lista if n not in navegadores_descartados]
        if not disponibles:
            raise Exception("Todos los navegadores fueron descartados por incompatibilidad con chromedriver")
        raise Exception("No se pudo abrir ningún navegador después de múltiples intentos")

    def procesar_numero(numero):
        """Procesa un número y devuelve True si tuvo éxito, False si no."""
        try:
            # 1. Click en el input para dar foco
            input_numero = wait.until(
                EC.element_to_be_clickable((By.XPATH, "//input[@type='number']"))
            )
            input_numero.click()
            time.sleep(0.5)

            # 2. Limpiar con JavaScript (no pierde foco)
            driver.execute_script("arguments[0].value = '';", input_numero)
            time.sleep(0.5)

            # 3. Escribir número con ADB
            adb_shell(device_id, ["input", "text", numero])
            print(f"{prefix}   ✍ Número escrito: {numero}")
            time.sleep(10)

            # 4. Buscar captcha o dar Enter
            captcha_encontrado = False
            try:
                captcha = driver.find_element(
                    By.XPATH, "//*[contains(@text, 'Verifica que eres')]"
                )
                location = captcha.location
                size = captcha.size
                tap_x = location['x'] - 30
                tap_y = location['y'] + size['height'] // 2
                adb_shell(device_id, ["input", "tap", str(tap_x), str(tap_y)])
                print(f"{prefix}   👆 Tap en captcha")
                captcha_encontrado = True
            except:
                pass

            if not captcha_encontrado:
                print(f"{prefix}   ⏎ Enter")
                adb_shell(device_id, ["input", "keyevent", "66"])

            # 5. Esperar resultados
            time.sleep(5)

            # 6. Scrape tabla de resultados con JavaScript
            datos = driver.execute_script("""
                var result = {};
                // Tabla 1: Estado de la numeración
                var tablas = document.querySelectorAll('table.table');
                if (tablas.length > 0) {
                    var filas = tablas[0].querySelectorAll('tbody tr');
                    if (filas.length > 0) {
                        var celdas = filas[0].querySelectorAll('td');
                        if (celdas.length >= 6) {
                            result.numeracion = celdas[0].innerText.trim();
                            result.nrn = celdas[1].innerText.trim();
                            result.prestador_receptor = celdas[2].innerText.trim();
                            result.prestador_donante = celdas[3].innerText.trim();
                            result.fecha_ventana = celdas[4].innerText.trim();
                            result.estado = celdas[5].innerText.trim();
                        }
                    }
                }
                // Tabla 2: Vigencia NIP
                if (tablas.length > 1) {
                    var filas2 = tablas[1].querySelectorAll('tbody tr');
                    if (filas2.length > 0) {
                        var celdas2 = filas2[0].querySelectorAll('td');
                        if (celdas2.length >= 2) {
                            result.nip_vigente = celdas2[1].innerText.trim();
                        } else if (celdas2.length == 1) {
                            result.nip_vigente = celdas2[0].innerText.trim();
                        }
                    }
                }
                return result;
            """)

            if datos and datos.get('numeracion'):
                ws.append([
                    datos.get('numeracion', ''),
                    datos.get('nrn', ''),
                    datos.get('prestador_receptor', ''),
                    datos.get('prestador_donante', ''),
                    datos.get('fecha_ventana', ''),
                    datos.get('estado', ''),
                    datos.get('nip_vigente', ''),
                ])
                wb.save(excel_path)
                print(f"{prefix}   ✅ Datos guardados: {datos.get('prestador_receptor', '?')} → {datos.get('estado', '?')}")
                return True
            else:
                print(f"{prefix}   ⚠ No se encontró tabla de resultados")
                return False

        except Exception as e:
            print(f"{prefix}   ❌ Error procesando: {e}")
            return False

    try:
        nav_actual = iniciar_navegador()
        fallos_consecutivos = 0  # Cuenta fallos de reprocesamiento consecutivos

        while not cola.empty():
            try:
                numero = cola.get_nowait()
            except queue.Empty:
                break

            try:
                # ¿Toca cambiar de navegador?
                if cambiar_cada > 0 and procesados_en_nav >= cambiar_cada:
                    nav_index += 1
                    nav_actual = iniciar_navegador()
                    fallos_consecutivos = 0

                print(f"{prefix} 📱 [{nav_actual}] Procesando {numero}")

                # Intento 1
                exito = procesar_numero(numero)

                if not exito:
                    # Reintento: sin refrescar, reprocesar el número normalmente
                    print(f"{prefix}   🔄 Reintentando {numero}...")
                    exito = procesar_numero(numero)

                if exito:
                    fallos_consecutivos = 0  # Reset en éxito
                    with resultados_lock:
                        stats['procesados'] += 1
                    procesados_en_nav += 1
                else:
                    # El número falló incluso con reintento
                    fallos_consecutivos += 1
                    print(f"{prefix}   ⚠ {numero} falló después de reintento ({fallos_consecutivos}/2 fallos consecutivos)")
                    with resultados_lock:
                        stats['errores'] += 1

                    # Si 2 números distintos fallan consecutivamente → navegador roto
                    if fallos_consecutivos >= 2:
                        print(f"{prefix} 🚫 {nav_actual} DESCARTADO: 2 fallos consecutivos de reprocesamiento")
                        navegadores_descartados.add(nav_actual)
                        try:
                            nav_index += 1
                            nav_actual = iniciar_navegador()
                            fallos_consecutivos = 0
                        except Exception as ne:
                            print(f"{prefix} ❌ No hay más navegadores: {ne}")
                            break

            except Exception as e:
                print(f"{prefix}   ❌ Error con {numero}: {e}")
                with resultados_lock:
                    stats['errores'] += 1
                # Intentar recuperar
                try:
                    driver.get(URL)
                    time.sleep(3)
                except:
                    try:
                        nav_index += 1
                        nav_actual = iniciar_navegador()
                        fallos_consecutivos = 0
                    except:
                        pass
            finally:
                cola.task_done()

    except Exception as e:
        print(f"{prefix} ❌ Error fatal: {e}")
    finally:
        if driver:
            try:
                driver.quit()
            except:
                pass
        print(f"{prefix} 🏁 Finalizado")

# ============================================================
# 🔹 GUI TKINTER
# ============================================================
class AppGUI:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("📱 Automatización Multi-Dispositivo")
        self.root.geometry("520x480")
        self.root.resizable(False, False)
        self.root.configure(bg="#1e1e2e")

        self.excel_path = None
        self.numeros = []
        self.dispositivos = []

        self._crear_ui()
        self._detectar_dispositivos()

    def _crear_ui(self):
        # Título
        tk.Label(
            self.root, text="🔹 Automatización Chrome / Edge Android",
            font=("Segoe UI", 13, "bold"), fg="#cdd6f4", bg="#1e1e2e"
        ).pack(pady=10)

        # Frame Excel
        frame_excel = tk.Frame(self.root, bg="#1e1e2e")
        frame_excel.pack(fill="x", padx=20, pady=5)

        tk.Button(
            frame_excel, text="📂 Seleccionar Excel",
            command=self._seleccionar_excel,
            font=("Segoe UI", 10), bg="#45475a", fg="#cdd6f4",
            activebackground="#585b70", relief="flat", cursor="hand2"
        ).pack(side="left")

        self.lbl_excel = tk.Label(
            frame_excel, text="No seleccionado",
            font=("Segoe UI", 9), fg="#a6adc8", bg="#1e1e2e"
        )
        self.lbl_excel.pack(side="left", padx=10)

        # Info números
        self.lbl_numeros = tk.Label(
            self.root, text="Números: 0",
            font=("Segoe UI", 10), fg="#a6e3a1", bg="#1e1e2e"
        )
        self.lbl_numeros.pack(pady=5)

        # Frame alternancia de navegador
        frame_nav = tk.Frame(self.root, bg="#1e1e2e")
        frame_nav.pack(fill="x", padx=20, pady=5)

        tk.Label(
            frame_nav, text="🔄 Cambiar navegador cada:",
            font=("Segoe UI", 10), fg="#cdd6f4", bg="#1e1e2e"
        ).pack(side="left")

        self.spin_cambiar = tk.Spinbox(
            frame_nav, from_=0, to=1000, width=5,
            font=("Segoe UI", 10), bg="#313244", fg="#cdd6f4",
            buttonbackground="#45475a", relief="flat"
        )
        self.spin_cambiar.delete(0, "end")
        self.spin_cambiar.insert(0, "10")
        self.spin_cambiar.pack(side="left", padx=5)

        tk.Label(
            frame_nav, text="números (0 = no alternar)",
            font=("Segoe UI", 9), fg="#a6adc8", bg="#1e1e2e"
        ).pack(side="left")

        # Frame dispositivos
        tk.Label(
            self.root, text="📱 Dispositivos ADB conectados:",
            font=("Segoe UI", 10, "bold"), fg="#cdd6f4", bg="#1e1e2e"
        ).pack(pady=(10, 0))

        frame_devices = tk.Frame(self.root, bg="#313244")
        frame_devices.pack(fill="both", expand=True, padx=20, pady=5)

        self.txt_devices = tk.Text(
            frame_devices, height=8, font=("Consolas", 9),
            bg="#313244", fg="#cdd6f4", relief="flat",
            state="disabled", wrap="word"
        )
        self.txt_devices.pack(fill="both", expand=True, padx=5, pady=5)

        # Botones
        frame_btns = tk.Frame(self.root, bg="#1e1e2e")
        frame_btns.pack(fill="x", padx=20, pady=10)

        tk.Button(
            frame_btns, text="🔄 Redetectar",
            command=self._detectar_dispositivos,
            font=("Segoe UI", 10), bg="#45475a", fg="#cdd6f4",
            activebackground="#585b70", relief="flat", cursor="hand2"
        ).pack(side="left")

        self.btn_iniciar = tk.Button(
            frame_btns, text="▶ INICIAR",
            command=self._iniciar,
            font=("Segoe UI", 12, "bold"), bg="#a6e3a1", fg="#1e1e2e",
            activebackground="#94e2d5", relief="flat", cursor="hand2",
            state="disabled"
        )
        self.btn_iniciar.pack(side="right")

    def _seleccionar_excel(self):
        path = filedialog.askopenfilename(
            title="Seleccionar archivo Excel",
            filetypes=[("Excel", "*.xlsx *.xls")]
        )
        if path:
            try:
                df = pd.read_excel(path)
                self.numeros = df["celular"].astype(str).tolist()
                self.excel_path = path
                self.lbl_excel.config(text=os.path.basename(path))
                self.lbl_numeros.config(text=f"Números: {len(self.numeros)}")
                self._actualizar_estado()
            except Exception as e:
                messagebox.showerror("Error", f"Error leyendo Excel:\n{e}")

    def _detectar_dispositivos(self):
        self.dispositivos = obtener_dispositivos()
        self.txt_devices.config(state="normal")
        self.txt_devices.delete("1.0", "end")
        if self.dispositivos:
            for i, d in enumerate(self.dispositivos, 1):
                self.txt_devices.insert("end", f"  {i}. {d}\n")
        else:
            self.txt_devices.insert("end", "  ⚠ No se encontraron dispositivos\n")
        self.txt_devices.config(state="disabled")
        self._actualizar_estado()

    def _actualizar_estado(self):
        if self.numeros and self.dispositivos:
            self.btn_iniciar.config(state="normal")
        else:
            self.btn_iniciar.config(state="disabled")

    def _iniciar(self):
        if not self.numeros:
            messagebox.showwarning("Aviso", "Selecciona un archivo Excel primero")
            return
        if not self.dispositivos:
            messagebox.showwarning("Aviso", "No hay dispositivos conectados")
            return

        cambiar_cada = int(self.spin_cambiar.get())

        nav_info = "sin alternar" if cambiar_cada == 0 else f"alternando cada {cambiar_cada}"
        msg = (f"Se procesarán {len(self.numeros)} números\n"
               f"en {len(self.dispositivos)} dispositivos\n"
               f"Navegadores: Chrome ↔ Edge ({nav_info})\n\n¿Iniciar?")
        if not messagebox.askyesno("Confirmar", msg):
            return

        self.root.destroy()

        # Crear cola
        cola = queue.Queue()
        for n in self.numeros:
            cola.put(n)

        resultados_lock = threading.Lock()
        stats = {'procesados': 0, 'errores': 0}

        print(f"\n{'='*60}")
        print(f"🚀 Iniciando {len(self.dispositivos)} hilos para {len(self.numeros)} números")
        print(f"🔄 Alternancia: {nav_info}")
        print(f"{'='*60}\n")

        # Crear hilos
        hilos = []
        for i, device_id in enumerate(self.dispositivos):
            t = threading.Thread(
                target=worker,
                args=(device_id, i, cola, resultados_lock, stats, cambiar_cada),
                daemon=True
            )
            hilos.append(t)

        # Iniciar con 3s de diferencia
        for t in hilos:
            t.start()
            time.sleep(3)

        # Esperar
        for t in hilos:
            t.join()

        print(f"\n{'='*60}")
        print(f"🎉 Proceso finalizado")
        print(f"   ✅ Procesados: {stats['procesados']}")
        print(f"   ❌ Errores: {stats['errores']}")
        print(f"   📁 Resultados en: {RESULTADOS_DIR}")
        print(f"{'='*60}")

    def run(self):
        self.root.mainloop()

# ============================================================
# 🔹 PUNTO DE ENTRADA
# ============================================================
if __name__ == "__main__":
    app = AppGUI()
    app.run()
