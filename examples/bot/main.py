import threading
import time
from mensajes import saludo


def comandos():
    while True:
        try:
            orden = input().strip().lower()
        except EOFError:
            return
        if orden == "hora":
            print(time.strftime("%H:%M:%S"))
        elif orden == "ping":
            print("pong")
        else:
            print("Comandos disponibles: ping, hora")


print(saludo())
print("Escribe ping o hora en la consola y pulsa Enviar.")
threading.Thread(target=comandos, daemon=True).start()
while True:
    print("Bot activo", time.strftime("%H:%M:%S"))
    time.sleep(5)
