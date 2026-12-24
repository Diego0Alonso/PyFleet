<p align="center">
  <img src="docs/icon.svg" width="112" height="112" alt="PyFleet">
</p>

<h1 align="center">PyFleet</h1>

<p align="center">
  <strong>Tus bots y servicios de Python en un solo panel.</strong><br>
  Sube un proyecto, ejecútalo en tu servidor y sigue su consola desde el navegador.
</p>

<p align="center">
  <a href="#instalación"><strong>Instalar con Docker</strong></a>
  &nbsp;·&nbsp;
  <a href="docs/GUIDE.es.md">Guía de uso</a>
  &nbsp;·&nbsp;
  <a href="docs/PROXMENUX.es.md">Proxmox VE</a>
  &nbsp;·&nbsp;
  <a href="README.md">English</a>
</p>

<p align="center">
  <img src="docs/dashboard.es.png" width="100%" alt="PyFleet con cinco servicios de ejemplo y la consola en directo de un monitor de tareas">
</p>

## Funciones

- **Sube un proyecto** como archivo `.py`, carpeta o ZIP. PyFleet crea un entorno virtual por servicio e instala las dependencias de `requirements.txt`.
- **Controla cada proceso** desde el navegador. Inicia, detén o reinicia servicios y consulta su consumo de CPU y memoria.
- **Interactúa con la consola** por WebSocket. Puedes enviar comandos al programa y pausar la vista mientras sigue trabajando.
- **Elige Python 3.12 o 3.14** y configura Playwright, Selenium con Chromium, FFmpeg o paquetes personalizados.
- **Conserva el estado** entre reinicios. Cada servicio dispone de almacenamiento persistente, variables cifradas y archivos privados en `/run/secrets/`.

## Instalación

Para una instalación nueva en Linux AMD64, ejecuta la [imagen de PyFleet](https://github.com/Diego0Alonso/PyFleet/pkgs/container/pyfleet) con Docker.

```sh
docker run -d --name pyfleet --init --restart unless-stopped \
  --security-opt=no-new-privileges --cap-drop ALL \
  --cap-add CHOWN --cap-add DAC_OVERRIDE --cap-add FOWNER \
  --cap-add KILL --cap-add SETGID --cap-add SETUID \
  -p 127.0.0.1:8080:8080 -v pyfleet_proyectos:/data -v pyfleet_claves:/vault \
  ghcr.io/diego0alonso/pyfleet:latest
```

Si prefieres compilar desde el código fuente, ejecuta este comando en la raíz del repositorio.

```sh
docker compose up -d --build
```

Abre [PyFleet](http://127.0.0.1:8080), selecciona **Español** y crea la cuenta de administrador. El registro se cierra al crear la primera cuenta.

Para probarlo, pulsa **Nuevo servicio → Carpeta**, elige [examples/bot](examples/bot) y activa **Iniciar al crear**. Envía `ping` en la consola y recibirás `pong`.

## En tu servidor

La instalación predeterminada solo acepta conexiones locales. Para acceder desde otro equipo, sigue la [guía de HTTPS con Caddy](docs/GUIDE.es.md#instalar-en-un-servidor) o instala PyFleet en [Proxmox VE con ProxMenux](docs/PROXMENUX.es.md).

Ejecuta únicamente código de confianza. Los servicios comparten la red y el núcleo del sistema. Consulta cómo [proteger tus datos y respaldar las claves](docs/GUIDE.es.md#cuenta-actualizaciones-y-copias).

## Desarrollo

Consulta la [guía de desarrollo y pruebas](docs/GUIDE.es.md#desarrollo-y-pruebas) para ejecutar PyFleet con Python 3.14 y verificar tus cambios.

## Seguridad

Consulta [cómo comunicar una vulnerabilidad en privado](SECURITY.md). Evita incluir información sensible en incidencias o solicitudes de cambios públicas.

## Licencia

PyFleet se distribuye bajo la [GNU Affero General Public License v3.0](LICENSE) (`AGPL-3.0-only`).
