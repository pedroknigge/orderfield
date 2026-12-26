# Motor de envíos: notas de traspaso

Paquete `envios/`, solo stdlib. Excepciones en `errores.py`: `EnvioError(Exception)`, `ZonaInvalida`, `PesoExcedido`, `ValorNoAsegurable`, `FueraDeHorario`, `EstadoDesconocido`.

- `peso.facturable(gramos, largo, ancho, alto) -> int`: divisor 5000, múltiplos de 500 g, mínimo 1000 g.
- `zonas.zona(origen: str, destino: str) -> int`: igual 0, mismo primer dígito 1, resto 2.
- `tarifa.base(gramos, zona) -> int`: 300, 450, 700, 1100; incluye 1 kg; 80 por kilo extra. Máximo 25 kg.
- `combustible.recargo(base, precio) -> int`: 1% cada 100 sobre 1200, tope 20%, redondeo para arriba.
- `seguro.prima(valor) -> int`: 1% del total, mínimo 100. Máximo 300000.
- `entrega.fecha(desde: str, dias: int, feriados: list[str]) -> str`: fechas ISO, sábados no hábiles.
- `franjas.asignar(hora: str) -> str`: "HH:MM" a "M" (8 a 14), "T" (14 a 18), "N" (18 a 21).
- `rastreo.codigo(n: int) -> str`, `rastreo.validar(c: str) -> bool`: verificador módulo 10.
- `estados.transicion(actual: str, nuevo: str) -> bool`: si se permite. Cancelar también desde retirado.
- `intentos.siguiente(intento: int, fallo: str) -> str`: fallo "ausente", "direccion" o "rechazado"; devuelve "reintentar", "sucursal", "corregir" o "devolver". Dos intentos.
- `devolucion.costo(base, motivo, dias) -> int`: motivos "rechazado" 50%, "ausente" 50%, "error_nuestro" 0. Depósito gratis 5 días, después 50 por día.
- `descuento.volumen(envios_mes, importe) -> int`: devuelve el descuento. 5% desde 100, 10% desde 300, sin tope.
- `manifiesto.agrupar(envios: list[dict]) -> list[list[str]]`: cada envío `{"id","gramos"}`; bolsas de 25 kg en orden de llegada.
- `direccion.normalizar(texto: str) -> str`: mayúsculas.
- `privacidad.telefono(t: str) -> str` (últimos 4), `privacidad.email(e: str) -> str`.
- `cotizador.cotizar(p: dict) -> dict`: entrada `{"gramos","largo","ancho","alto","origen","destino","precio_combustible","valor","envios_mes"}`; salida `{"gramos","zona","base","combustible","seguro","descuento","total"}`. Descuento sobre todo.
- `python -m envios cotizar pedido.json`: imprime la cotización en JSON. Salida 1 ante cualquier error.
