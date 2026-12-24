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

## Instalación con ProxMenux

1. En **OCI manager Apps**, elige **Install an image that is not in the catalog**. Pega el [Compose completo](../deploy/proxmox/compose.proxmenux.yaml). Si importas solo el nombre de la imagen, se omiten los ajustes de red y memoria compartida.
2. Comprueba que la vista previa incluya `shm_size: 128m` (tmpfs privado en `/dev/shm`), `PYFLEET_LAN_IPS: auto` y dos volúmenes administrados independientes en `/data` y `/vault`. Usa un LXC sin privilegios con 2 núcleos, 2 GiB de RAM y una IPv4 privada en `eth0`, por DHCP o estática. Si falta el montaje de memoria compartida, actualiza ProxMenux antes de instalar.
3. Arranca el LXC. Desde un equipo de confianza en la misma subred /24, abre **https://IP_DEL_LXC:8080** y regístrate enseguida. La primera cuenta será administradora. El navegador mostrará una advertencia por el certificado autofirmado. Comprueba su huella por un canal de confianza antes de introducir credenciales.

### Qué ocurre al arrancar

ProxMenux monta la memoria compartida. PyFleet asigna el UID y GID 10001 solo a la raíz de ambos volúmenes. Espera hasta 60 segundos a que haya una dirección privada y guarda una clave y un certificado propios en `/vault/auto-https`. HTTPS funciona sin instalar scripts en el nodo. El asistente de notas y etiquetas es opcional.

Reserva la dirección DHCP. Si cambia la IP, reinicia el LXC. Al arrancar, PyFleet emite un certificado para la dirección detectada si hace falta y renueva los certificados generados cuando quedan menos de 30 días. Reinicia al menos una vez durante ese plazo. Si proporcionas `/vault/lan.crt` y `/vault/lan.key`, tendrán prioridad. En ese caso, gestiona su renovación, la IP en el SAN y los permisos de lectura para el UID 10001.

Si migras, restaura ambos volúmenes antes de arrancar. Para usar un proxy inverso, elimina `PYFLEET_LAN_IPS`, configura `PYFLEET_DOMAIN` con el dominio y reenvía Host y WebSockets en `/ws`. Limita el acceso HTTP interno al proxy.

### Comprobar la instalación

Sube [examples/playwright](../examples/playwright), selecciona **Playwright + Chromium**, Python 3.12 y escribe `--estado /data/estado.json` en Argumentos y ejecútalo dos veces. En **Archivos → Datos persistentes** comprueba que `estado.json` indica dos ejecuciones. Este ejemplo termina al guardar el archivo. Un estado detenido con código cero es normal.
