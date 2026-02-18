# Chrome Multi-Device Automation

Herramienta de automatización de alto rendimiento para Android utilizando **Chromedriver directo** (sin Appium Server) y ADB.

## Características

- 🚀 **Multi-hilo real:** Control simultáneo de múltiples dispositivos Android.
- ⚡ **Alto rendimiento:** Usa Chromedriver directo (~15MB RAM por dispositivo vs ~200MB de Appium).
- 🔄 **Smart Retry:** Sistema inteligente de reintentos y recuperación de fallos.
- 🚫 **Blacklist dinámica:** Detecta y descarta navegadores incompatibles automáticamente.
- 🛡️ **Anti-FRE:** Evita las pantallas de "Bienvenida" y "Inicia sesión" de Chrome.
- 📊 **Scraping a Excel:** Extrae datos de tablas HTML directamente a archivos Excel individuales por hilo.
- 📱 **Soporte Multi-Navegador:** Alterna automáticamente entre Chrome, Chrome Beta, Chrome Dev y Chrome Canary.

## Requisitos

- Python 3.10+
- ADB instalado y en el PATH (`platform-tools`)
- Chromedriver compatible con la versión de Chrome de tus dispositivos
- Librerías Python: `selenium`, `openpyxl`

## Instalación

1. Clonar el repositorio:
   ```bash
   git clone https://github.com/TU_USUARIO/chrome-multi-device-automation.git
   cd chrome-multi-device-automation
   ```

2. Instalar dependencias:
   ```bash
   pip install selenium openpyxl
   ```

3. Descargar `chromedriver.exe` y colocarlo en la raíz del proyecto.

## Uso

1. Conectar dispositivos Android y verificar con `adb devices`.
2. Ejecutar el script:
   ```bash
   python main.py
   ```
3. Seleccionar el archivo Excel con los números a procesar (columna "Celular").
4. El sistema detectará los dispositivos y comenzará el proceso.

## Estructura de Salida

Los resultados se guardan en la carpeta `resultados/`:
- `resultados_DEVICEID.xlsx`: Archivo Excel individual por dispositivo.
- Columnas: `Numeracion`, `NRN`, `Prestador Receptor`, `Prestador Donante`, `Fecha Ventana`, `Estado`, `NIP Vigente`.

## Solución de Problemas

- **"Session not created"**: El script detectará si es por versión de Chrome incompatible y descartará ese navegador automáticamente.
- **"Please close..."**: El script cerrará forzadamente todos los procesos de Chrome y reintentará.
