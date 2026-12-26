"""En qué orden se ven las luces y el comedero. Lo elige el usuario arrastrando las tarjetas.

Se guarda en orden.json (en el .gitignore: tiene los nombres de las luces, sin claves ni IDs).
El de los moods es el de su lista, en moods.json.
"""
import json
import os

COMEDERO = "*comedero"  # la tarjeta del comedero, que no es una luz


def limpio(lista):
    """La lista sin repetidos. Tira ValueError si no es una lista de nombres."""
    if not isinstance(lista, list) or len(lista) > 200 or not all(isinstance(n, str) and n for n in lista):
        raise ValueError("Orden inválido")
    return list(dict.fromkeys(lista))


class Orden:
    def __init__(self, archivo):
        self.archivo = archivo
        try:
            with open(archivo, encoding="utf-8") as f:
                self.lista = limpio(json.load(f)["luces"])
        except (OSError, ValueError, KeyError, TypeError):
            self.lista = []  # sin orden guardado, el de siempre

    def guardar(self, lista):
        lista = limpio(lista)
        with open(self.archivo + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"luces": lista}, f, indent=2, ensure_ascii=False)
        os.replace(self.archivo + ".tmp", self.archivo)
        self.lista = lista
