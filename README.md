<div align="center">
  <img src="assets/avatar-taller.jpg" width="90" alt="Autómata de cobre del Taller">
  <h1>Taller para KDE Plasma</h1>
  <p>Un escritorio de cobre y madera con voz local, agentes y herramientas para Linux.</p>
  <p><a href="https://github.com/Ant3r0s/taller-plasma/releases/latest">Descargar Taller</a> · <a href="#demo">Ver demo</a> · <a href="#instalar">Instalación</a> · <a href="#probar-el-taller">Órdenes de ejemplo</a></p>
</div>

![Panorámica original del Taller](payload/share/taller/panorama.png)

| En el escritorio | En el Taller |
| --- | --- |
| Fondo panorámico y barra adaptada a HDMI o portátil | Voz local en español mediante Whisper y Piper |
| Cuaderno de accesos y atajos | Mesa compartida de agentes y encargos |
| Rueda de cobre y gestión de ventanas | Forja para Python, JavaScript y Lua |

<details>
<summary>Ver el Cuaderno y la Mesa en el escritorio</summary>

![Cuaderno y Mesa de encargos juntos en el panel derecho](assets/cuaderno-y-mesa.png)

</details>

## Demo

[![Voz y Mesa de encargos preparando un comparador](assets/demo-taller.webp)](https://github.com/Ant3r0s/taller-plasma/releases/download/v0.1.0/taller-demo.mp4)

[Ver el vídeo de 31 segundos](https://github.com/Ant3r0s/taller-plasma/releases/download/v0.1.0/taller-demo.mp4). La Voz transcribe un audio de ejemplo, Lector localiza su documento y Forja crea un informe después de revisar y confirmar el código. Las ventanas son capturas de la aplicación con datos de demostración.

## Requisitos

- KDE Plasma 6 en Wayland, con KWin, Qt 6 y Systemd de usuario. El escritorio de origen usaba CachyOS. Comprueba los nombres de los paquetes para tu distribución.
- Python con PyQt6, PyGObject y Pillow. Utilidades de KDE como `qdbus6`, `kbuildsycoca6` y `gtk-launch`.
- Para voz e IA, `llama-server` de llama.cpp con soporte para Gemma 4, `whisper-cli` de whisper.cpp, PipeWire con `pw-record` y `pw-play`, Python con `venv`, y unos 4 GB libres de disco para descargar los modelos de base. Gemma 4 requiere aproximadamente 3 GiB de RAM disponible según el estado del equipo.
- Para Forja, Bubblewrap. Instala también Node y Lua si quieres probar esos lenguajes. Alacritty abre la demostración interactiva de la calculadora. Docker, NetworkManager, Git y las utilidades PDF solo intervienen en sus encargos correspondientes.

## Instalar

Descarga el archivo `.tar.gz` o el ZIP en la [página de releases](https://github.com/Ant3r0s/taller-plasma/releases/latest), descomprímelo y abre una terminal dentro de su carpeta. Como alternativa puedes clonar el repositorio.

```bash
bash instalar.sh --simular
bash instalar.sh --escritorio --modelos
```

El primer comando lista los archivos. El segundo comprueba dependencias, activa los agentes, aplica el escritorio y descarga los modelos. Puedes ejecutar `bash instalar.sh` para activar solo el Taller, `bash instalar.sh --escritorio` para añadir el tema o `bash instalar.sh --modelos` para incorporar los modelos. Se puede usar la Mesa con órdenes directas mientras se descargan. Las copias de archivos previos se guardan en `~/.local/state/taller/instalacion`.

La barra del Taller se añade como panel propio. Desde el modo de edición de Plasma puedes mover o retirar tus otros paneles. Con HDMI, el Cuaderno y la Mesa se colocan a la derecha del monitor externo. Con una sola pantalla quedan a la derecha de esa pantalla. El temporizador de usuario comprueba la topología cada 15 segundos.

Para el foco al pasar el puntero y las ventanas inactivas al 88 % de opacidad puedes ejecutar `bash tools/estilo-ventanas.sh`. El script aplica también el borde cobre si tienes instalado un complemento KDE Rounded Corners compatible con tu versión de KWin.

Si quieres el fondo de inicio de sesión, [el arte está disponible aparte](assets/login.jpg). Puedes usarlo desde el selector que ofrezca tu tema de SDDM. El instalador trabaja dentro de tu cuenta y deja la configuración de SDDM a tu cargo.

## Probar el Taller

- **Meta + Alt + V** abre y escucha. **Meta + Alt + W** abre la rueda de cobre. El menú de la barra tiene acceso al Manual.
- «Busca guitarra flamenca en YouTube» y «estado del wifi» van directamente a los agentes.
- «Prepara un encargo: busca jazz en YouTube y comprueba el disco» prepara pasos y deja la propuesta pendiente para revisar.
- «Crea una carpeta llamada Comparativa, dentro un script en Python que compare tres presupuestos y me deje el informe». Puedes usar datos de ejemplo o adjuntar CSV desde la Voz. El informe y el código se guardan bajo `~/Documents/Taller/Proyectos`.
- La Mesa y la Voz usan el mismo servicio local. Forja admite Python, JavaScript o Lua y limita las pruebas mediante Bubblewrap. Revisa el código antes de confirmar. `Nueva conversación` borra la memoria de la Voz. Las tareas pendientes se gestionan desde la Mesa.

## Recursos y licencias

El código y los recursos originales incluidos se ofrecen bajo [licencia MIT](LICENSE). El tema de Plasma conserva [LGPL-2.1-or-later](LICENSES/LGPL-2.1-or-later.txt), como indica su metadata. El tema base de iconos usa Breeze si está instalado. Se pueden usar temas Buuf instalados por separado.

Los pesos se descargan de sus autores y conservan sus licencias. [Gemma 4 E2B](https://huggingface.co/ggml-org/gemma-4-E2B-it-GGUF), [Whisper](https://huggingface.co/ggerganov/whisper.cpp) y [Sharvard para Piper](https://huggingface.co/rhasspy/piper-voices/tree/1f265c6bbb3612a8581fc384c91b23fe0b5a0297/es/es_ES/sharvard/medium). Se pueden añadir Qwen 3.5 2B y 4B cuantizados al directorio de modelos con los nombres indicados en `assistant.py`. Los ajustes privados, registros, credenciales y proyectos de prueba del escritorio de origen quedan fuera de esta edición.
