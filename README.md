# Analizador de Cédulas — Lector Rápido

Herramienta local (un único PC) para extraer datos de la **cédula de ciudadanía colombiana amarilla** (código **PDF417** + **fecha y lugar de expedición** por OCR local), recibir la foto desde el celular mediante **código QR temporal**, y copiar cualquier campo en un clic desde el panel lateral del navegador mientras llenas los portales de las financieras.

## Privacidad y seguridad
- Las fotos se procesan exclusivamente en RAM (`bytes` -> OpenCV -> `zxing-cpp` / `RapidOCR`) y **nunca** se guardan en disco.
- El enlace QR es de **un solo uso** (red local Wi-Fi) y no caduca por tiempo mientras esperas la foto.
- Las sesiones de datos expiran automáticamente en `40 minutos` o de inmediato con **Limpiar**.
- La extensión **no** accede ni modifica ninguna página web (solo usa `sidePanel` y `storage`).

## 1. Iniciar el backend (Python)

Haz doble clic en `iniciar.cmd` (crea `.venv`, instala `backend/requirements.txt` y levanta FastAPI en `0.0.0.0:8000` sin logs de datos personales).

Al arrancar verás en consola:
- `URL local (extensión)`: `http://127.0.0.1:8000`
- `URL Wi-Fi (celular QR)`: `http://<IP_DE_TU_PC>:8000`
- `API Key`: cópiala y pégala en la pestaña **Ajustes** de la extensión.

> La primera vez que arranques el servidor, el Firewall de Windows pedirá permiso para el puerto `8000`. Permite **solo redes Privadas** para que el celular conectado al mismo Wi-Fi pueda abrir el QR.

## 2. Cargar la extensión en Chrome o Edge

1. Compila la extensión (si aún no está compilada):
   ```powershell
   cd extension
   npm install
   npm run build
   ```
2. Abre `chrome://extensions` (o `edge://extensions`).
3. Activa **Modo de desarrollador**.
4. Pulsa **Cargar descomprimida** y selecciona `extension/dist`.
5. Haz clic en el ícono **Analizador de Cédulas** para abrir el **Side Panel**.
6. En **Ajustes**, pega la `API Key` mostrada por `iniciar.cmd` y pulsa **Guardar y probar conexión**.

## 3. Uso diario

1. En **Escanear QR**, escanea el código con el celular (o sube/pega `Ctrl+V` la foto desde el PC).
2. En **Datos**, usa los botones de **Copia rápida** (Cédula, Nombres, Apellidos, Nombre completo, Fecha de expedición, Fecha de nacimiento, Celular, Correo o **Copiar resumen completo**) y el selector de formato de fecha (`DD/MM/AAAA`, `AAAA-MM-DD`, `DD-MM-AAAA`) según lo que pida cada financiera.
3. Completa los datos adicionales de la consulta si el cliente los da una vez (celular, correo, dirección, ingresos, etc.) para tenerlos a la mano mientras cambias de pestaña.
4. Al terminar con el cliente, pulsa **Limpiar** para borrar la sesión de memoria.

## 4. Pruebas automatizadas

### Backend (`pytest`)
```powershell
cd backend
.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.venv\Scripts\python.exe -m pytest -v
```

### Extensión (`vitest` + `tsc` + `vite`)
```powershell
cd extension
npm run typecheck
npm test
npm run build
```
