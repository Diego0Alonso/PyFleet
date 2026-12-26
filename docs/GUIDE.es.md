# Guía de PyFleet

[PyFleet](../README.es.md) · [English](GUIDE.md)

Elige **Español** en la pantalla de acceso o en la cabecera. El navegador recuerda tu elección. Guarda los cambios antes de cambiar de idioma.

## Inicio rápido con Docker Compose

Desde la carpeta del proyecto, ejecuta

```sh
docker compose up -d --build
```

Abre [PyFleet](http://127.0.0.1:8080) y crea la cuenta de administrador. La configuración predeterminada solo permite el acceso desde el equipo anfitrión.

- [Instalar en un servidor con HTTPS](#instalar-en-un-servidor)
- [Instalar en Proxmox VE con ProxMenux](PROXMENUX.es.md)
- [Activar notas y etiquetas automáticas para OCI y Docker](PROXMENUX.es.md#notas-y-etiquetas-automáticas-para-oci-y-docker)
- [Probar el primer bot](#primer-bot)

## Perfiles de ejecución

1. Sube tu carpeta con `main.py` y `requirements.txt`. El Dockerfile del proyecto no se ejecuta.
2. Elige el perfil, la versión de Python y los argumentos que admita tu programa. Para el ejemplo de navegador, selecciona Python 3.12, Playwright + Chromium y `--estado /data/estado.json`. También puedes cambiar estos campos en **Ajustes** y reiniciar.
3. El primer inicio necesita internet para descargar las dependencias y el navegador correspondiente al Playwright del proyecto. Usa Chromium sin ventana. La imagen contiene libatomic1 y las bibliotecas nativas. Para probar el perfil, sube `examples/playwright`.
4. En **Archivos → Datos persistentes** solo se muestra código editable. El panel traduce las rutas de argumentos `/data/archivo` y `--opcion=/data/archivo` a `/data/<id>/storage/archivo`. También puedes usar `os.environ["PYFLEET_DATA_DIR"]`. Las rutas absolutas escritas dentro del propio código no se traducen. Este directorio sobrevive a la reconstrucción del entorno y a la sustitución del LXC si mantienes el volumen.
5. Las comillas agrupan argumentos. No se ejecuta una shell ni se expanden variables. Los argumentos se guardan sin cifrar, así que usa las variables cifradas para contraseñas y tokens.

| Perfil | Preparación |
| --- | --- |
| Python básico | Entorno virtual y requirements.txt |
| Playwright + Chromium | Instala Playwright junto con tus requisitos y descarga su Chromium en el entorno |
| Selenium + Chromium | Instala Selenium y utiliza Chromium y ChromeDriver de Debian. Configura el navegador sin ventana en tu script |
| FFmpeg | Permite invocar ffmpeg y ffprobe del sistema |
| Personalizado | Añade paquetes Python de la lista aprobada por el administrador |

Puedes configurar la lista de complementos con `PYFLEET_PACKAGES=requests,httpx,pillow` en el entorno del panel. La lista afecta al selector y no restringe el contenido de requirements.txt. Para incluir bibliotecas del sistema adicionales durante la construcción usa por ejemplo `docker build --build-arg EXTRA_APT_PACKAGES="libpq5" -t pyfleet:local .`. Los scripts comparten las bibliotecas de sistema. El entorno se reconstruye si cambia el perfil, la versión, los complementos o el contenido de requirements.txt.

La imagen proporciona Python 3.14 y 3.12. En instalaciones manuales se detecta python3.12 en PATH o se puede indicar su ejecutable con PYFLEET_PYTHON_312.

## Instalar en un servidor

Clona o descarga el proyecto en un servidor con Docker y Docker Compose v2 o posterior. Los comandos se ejecutan en esa carpeta.

1. Apunta un dominio o subdominio al servidor, por ejemplo `bots.example.com`. Deja los puertos TCP 80 y 443 disponibles para Caddy y accesibles desde Internet. El panel y la consola se sirven por HTTPS y WSS. El puerto 8080 queda dentro de la red de Compose. Consulta la [guía de HTTPS automático de Caddy](https://caddyserver.com/docs/automatic-https).
2. Copia `.env.example` a `.env` junto a `compose.server.yaml` y sustituye el dominio por el tuyo. Omite el protocolo y cualquier barra final.

```dotenv
PYFLEET_DOMAIN=bots.example.com
```

3. Construye la imagen y arranca el panel. Restringe el primer acceso a tu red de confianza hasta crear el administrador.

```sh
docker compose -f compose.server.yaml build panel
docker compose -f compose.server.yaml up -d --no-build
```

En la primera visita a la web, crea el administrador. El registro se cierra en cuanto existe una cuenta. En modo dominio HTTPS se requieren 15 caracteres. En modo LAN o local el mínimo es 8. Usa una contraseña única y larga. Caddy descarga su imagen en el primer arranque. Abre tu dominio por HTTPS desde cualquier equipo. Para comprobar el estado usa `docker compose -f compose.server.yaml ps` y `docker compose -f compose.server.yaml logs --tail=80`.

Puedes generar un TAR para otro equipo de la misma arquitectura con `python scripts/pack_image.py` en una máquina con Docker. En el destino sustituye la construcción por `docker load -i pyfleet.tar`.

## Cuenta, actualizaciones y copias

Existe una cuenta administradora. Puedes usarla en varios equipos. Cada sesión dura ocho horas. **Salir** revoca la sesión actual y desconecta sus consolas. Reiniciar el panel cierra todas las sesiones. El servidor limita los intentos de acceso y guarda un verificador scrypt con sal aleatoria.

Si pierdes el acceso, usa `docker compose -f compose.server.yaml run --rm --no-deps --user 10001:10001 panel python security.py` con el mismo proyecto y volumen de claves. Después ejecuta `docker compose -f compose.server.yaml restart panel`. Al cambiar la contraseña se conserva la clave de las variables.

Antes de actualizar, detén la versión anterior y haz una copia. Mantén el nombre del proyecto de Compose para reutilizar los volúmenes. Si migras a otra máquina, traslada los volúmenes con el panel detenido. En el primer arranque, PyFleet cifra automáticamente las variables antiguas en el volumen `proyectos`. Las copias previas pueden conservar los valores en claro.

**Respalda por separado los volúmenes `proyectos` y `claves`.** Protege el segundo como un secreto. Contiene la clave aleatoria y el verificador de la cuenta. Sin la clave original, las variables cifradas no se pueden recuperar. Evita `down -v` si quieres conservar los datos.

## Primer bot

1. Pulsa **Nuevo servicio**, elige **Carpeta** y selecciona `examples/bot`. También puedes subir archivos sueltos o un ZIP sin cifrar. Se admiten hasta 1000 archivos y 100 MiB antes y después de descomprimir.
2. PyFleet detecta un script único o un único `main.py`. Si hay varias opciones indica la ruta relativa, por ejemplo `bots/ventas.py`.
3. Añade las variables y los secretos antes de crear el servicio. Activa **Iniciar al crear** si quieres ejecutarlo de inmediato.
4. Escribe `ping` en **Consola** y pulsa **Enviar**. El ejemplo responde `pong`. También admite `hora`.

## Uso diario

- **Consola** recibe la salida y los errores por WebSocket, junto con el estado del proceso. **Pausar vista** congela la pantalla mientras el programa sigue activo. Se guardan las últimas 500 líneas en memoria. La página vuelve a conectarse automáticamente. **Ocultar entrada** oculta la barra de comandos y el navegador recuerda la elección. **Enviar** escribe una línea en la entrada estándar del script, que debe leerla, por ejemplo con `input()`.
- **Métricas** muestra la CPU y la memoria residente del proceso principal cada segundo. El 100 % de CPU equivale a un núcleo. El estado indica si el proceso está vivo, sin comprobar su conexión a servicios externos.
- **Archivos** permite crear, abrir, guardar y eliminar archivos. Por ejemplo, crea `utilidades/saludos.py` para añadir un módulo. El editor solo admite código fuente UTF-8 de hasta 1 MiB. Las imágenes y los datos como JSON se conservan fuera del editor. Reinicia el proceso tras editar código.
- **Migración**. Detén el servicio, guarda los cambios y abre **Ajustes → Exportar servicio cifrado**. Introduce la contraseña de administrador y elige otra de 12 a 256 caracteres para la copia. El archivo `.pyfleet` incluye el proyecto completo, los datos persistentes, los ajustes, las variables y los secretos. Admite hasta 100 MiB con metadatos y 10 000 entradas sin enlaces. No incluye la cuenta del panel, el entorno virtual, el directorio personal ni los registros de consola.
- En el destino selecciona **Nuevo servicio → Restaurar .pyfleet** y usa la contraseña de migración. Se crea un servicio detenido con identificador nuevo. Conserva el inicio automático para el siguiente arranque del panel. La versión de Python y los paquetes deben estar disponibles en destino.
- **Ajustes** permite activar el inicio con el panel y los reintentos si el proceso termina con código distinto de cero. Ambas opciones vienen desactivadas. Los reintentos esperan 1, 2, 4, 8 segundos y así hasta 60. **Detener** cancela los reintentos. El inicio automático vuelve a aplicarse al arrancar PyFleet.
- **Variables de entorno** admite varias entradas por guardado. El programa las lee con `os.environ["TOKEN"]`.
- **Secretos** permite escribir valores o importar varios archivos de texto UTF-8. Al importar `token.txt`, PyFleet propone el nombre `token`. Revísalo antes de guardar. El programa puede seguir leyendo `/run/secrets/token`. Se conservan los saltos de línea del archivo. El límite es de 64 KiB por archivo, 100 secretos y 1 MiB en total por servicio.
- **Guardado** indica que hay un valor cifrado. **Vacío** indica que la variable no tiene contenido. **Mostrar** y **Ocultar** solo actúan sobre el texto que estás escribiendo.
- En **Ajustes**, deja en blanco los valores guardados para conservarlos, escribe un valor para sustituirlo o usa **Quitar**. Para sustituir desde un archivo, quita la entrada anterior e importa la nueva en el mismo guardado. Reinicia el servicio para aplicar los cambios.
- PyFleet cifra por separado variables y secretos con AES-256-GCM antes de escribir `service.json`. El panel devuelve los nombres e indica qué variables están vacías. Los archivos del proyecto, incluidos los `.env`, los argumentos y la salida de consola quedan fuera de este cifrado. Evita imprimir credenciales y protege ambas copias de seguridad.
- Cada servicio usa un entorno virtual y se ejecuta desde la carpeta de su script. PyFleet busca el `requirements.txt` más cercano en esa carpeta o sus superiores dentro del proyecto. Si cambia su contenido, el siguiente inicio reconstruye el entorno. La instalación puede necesitar internet o bibliotecas adicionales en el Dockerfile.

## Límites y desarrollo

En un LXC con el lanzador nativo `broker.py` sin la opción `--docker`, el lanzador Linux inicia el panel sin privilegios y asigna una identidad de sistema a cada servicio. Cada proceso recibe un montaje privado en memoria para `/run/secrets`. Los archivos son de solo lectura para el bot. El instalador de dependencias recibe el directorio vacío. La red y el núcleo siguen siendo compartidos. Ejecuta solo código y dependencias de confianza.

## Secretos en Docker

Los dos archivos Compose del panel ya incluyen los permisos necesarios. No actives el modo privilegiado ni montes el socket de Docker. Reserva la ruta `/run/secrets` para PyFleet y usa el espacio de memoria compartida privado del contenedor. Evita `ipc: host`.

El lanzador comienza como root dentro del contenedor para asignar usuarios y permisos. El panel se ejecuta como UID 10001 y los bots usan identidades distintas. Conserva propietarios, grupos y permisos al migrar los volúmenes. Los archivos de secretos se crean en `/dev/shm` mientras se ejecuta el servicio. Cada bot lee su directorio desde `/run/secrets` mediante el descriptor 198. Si un bot lanza otro programa que necesita la misma ruta, conserva ese descriptor con `subprocess.run(comando, pass_fds=(198,))`. Los subprocesos que cierran descriptores heredados pierden el acceso por esa ruta. El montaje privado del LXC no tiene esa limitación.

La ejecución directa de `app.py` sin lanzador bloquea el arranque de servicios con secretos de archivo.

## Desarrollo y pruebas

Para desarrollo local con Python 3.14 usa un entorno virtual y ejecuta `python -m pip install -r requirements.txt`, luego `python src/app.py` y abre la web para crear la cuenta local en `.vault/`. Los servicios locales corren con los permisos de tu usuario y se guardan en `data/`. Sigue los pasos de [Primer bot](#primer-bot) para comprobar la consola.

## Licencia

PyFleet se distribuye bajo la [GNU Affero General Public License, versión 3](../LICENSE) (`AGPL-3.0-only`).

Si modificas PyFleet y permites que otras personas usen esa versión a través de la red, debes ofrecerles de forma visible y gratuita acceso al código fuente correspondiente de esa versión. Consulta la sección 13 de la [licencia](../LICENSE) para conocer los detalles.
