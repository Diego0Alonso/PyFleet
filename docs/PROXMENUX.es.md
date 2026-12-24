# PyFleet en Proxmox VE con ProxMenux

[English](PROXMENUX.md) · Español

PyFleet se puede instalar en un LXC de aplicación con su propia IP, dos volúmenes y Python como proceso principal. No necesitas Docker dentro de Proxmox ni acceso al socket Docker.

## Notas y etiquetas automáticas para OCI y Docker

Copia el proyecto al nodo Proxmox y ejecuta una sola vez desde su carpeta como root, antes o después de instalar PyFleet.

```sh
python3 -I deploy/proxmox/proxmox_sync.py --dry-run
bash deploy/proxmox/install-proxmox-notes.sh
```

En un clúster, repite la instalación en cada nodo donde pueda ejecutarse PyFleet. El instalador usa Python 3 del nodo y las herramientas de Proxmox. Guarda las plantillas y el programa en `/usr/local/lib/pyfleet-notes` y activa `pyfleet-notes.timer`. No instala credenciales de Proxmox en los LXC. Importar solo la imagen o el Compose no instala este temporizador.

Cada dos minutos, el nodo identifica el lanzador y el panel de PyFleet en los LXC activos. Distingue Docker dentro de LXC del OCI directo mediante el espacio de nombres de procesos. Si falta la IPv4 de la interfaz `net0`, espera al siguiente ciclo. El enlace usa `https://IP:8080`. La ficha corresponde al despliegue LAN del proyecto con un panel por LXC. Un cambio de IP actualiza los enlaces, pero no cambia el certificado, los puertos publicados ni las IP autorizadas. Reserva la IP en DHCP para evitar tener que reconfigurarlos.

Se añaden `pyfleet`, `python`, `lxc` y `docker` u `oci`. El texto fuera del bloque delimitado por `<!-- pyfleet:begin -->` y `<!-- pyfleet:end -->` y las etiquetas existentes se conservan. Para excluir un contenedor con otra ruta, dominio o puerto, añade la etiqueta `pyfleet-ignore`. Si cambias las plantillas en el código fuente, vuelve a ejecutar el instalador.

```sh
# Sincronizar ahora y consultar el resultado
systemctl start pyfleet-notes.service
journalctl -u pyfleet-notes.service -n 20 --no-pager
# Detener la automatización sin borrar las fichas
systemctl disable --now pyfleet-notes.timer
```

## Imagen de PyFleet

Para Linux AMD64, usa `ghcr.io/diego0alonso/pyfleet:latest` en OCI Manager. La plantilla ya incluye esta referencia. No necesitas una cuenta de GHCR. Para fijar una versión, sustituye `latest` por el SHA completo del commit publicado.

## Instalación

1. Edita [compose.proxmenux.yaml](../deploy/proxmox/compose.proxmenux.yaml) con el dominio HTTPS sin protocolo. Usa un proxy inverso existente. Para acceso directo en LAN, elimina PYFLEET_DOMAIN, configura PYFLEET_LAN_IPS con las direcciones IPv4 privadas autorizadas separadas por comas y coloca lan.crt y lan.key en /vault con permisos de lectura para el UID 10001. El certificado debe incluir las IP en SAN. El modo LAN admite clientes de la misma subred /24 y sirve HTTPS en 8080.
2. En **OCI manager Apps** elige **Install an image that is not in the catalog** y pega el Compose o cárgalo desde el nodo. Revisa la traducción antes de crear el LXC. [Guía de ProxMenux](https://proxmenux.com/en/docs/oci-manager/custom-image/).
3. Mantén dos puntos de montaje persistentes independientes, `/data` para proyectos, navegadores y estados, y `/vault` para las claves. Ambos deben permitir escritura al UID y GID 10001 dentro del LXC. Para una primera prueba con un navegador sugiero 2 vCPU, 2 GiB de RAM y espacio suficiente para descargar Chromium. Ajusta los recursos según los bots. [Almacenamiento y red](https://proxmenux.com/en/docs/oci-manager/storage-network/).
4. En la primera visita, abre el panel desde una red de confianza y crea tu administrador en la web. El formulario se cierra al registrar la primera cuenta. Si migras una instalación anterior, restaura los dos volúmenes antes de arrancar.
5. Si usas un proxy HTTPS, conserva Host y WebSockets en /ws y limita el acceso al puerto interno al proxy. En modo LAN abre `https://IP_DEL_LXC:8080`. Usa una IP reservada para el contenedor.
6. Sube [examples/playwright](../examples/playwright), selecciona **Playwright + Chromium**, Python 3.12 y escribe `--estado /data/estado.json` en Argumentos y ejecútalo dos veces. En **Archivos → Datos persistentes** comprueba que `estado.json` indica dos ejecuciones. Este ejemplo termina al guardar el archivo. Un estado detenido con código cero es normal.

La compatibilidad con el LXC concreto requiere comprobar la instalación en el nodo. No desactives las restricciones de seguridad del contenedor para ejecutar scripts desconocidos. El lanzador asigna un usuario por servicio. El comando de la imagen usa el modo Docker con /dev/shm privado en tmpfs. Para el montaje privado nativo de un LXC que admita espacios de nombres de montaje, usa /usr/bin/setpriv --no-new-privs /usr/local/bin/python -I /app/broker.py sin la opción --docker.
