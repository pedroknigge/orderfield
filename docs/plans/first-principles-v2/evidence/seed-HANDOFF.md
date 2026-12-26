# Motor de cobro: notas de traspaso

Paquete `cobro/`, solo stdlib. Dinero en centavos enteros. Un archivo de tests por módulo.

## dinero.py
- `redondear(x: Fraction) -> int`: empates hacia arriba (half-up).
- `prorratear(total: int, pesos: list[int]) -> list[int]`: resto mayor; empate, al índice más bajo.

## planes.py
- `precio(plan: str, asientos: int) -> int`: base 1900, pro 4900 por asiento. Con 20 asientos o más, 10% sobre todos. Plan desconocido o asientos < 1: `ValueError`.

## impuestos.py
- `impuesto(neto: int, pais: str, tipo: str) -> int`: tipo es "empresa" o "persona". UY 22%, AR 21%, CL 19%. Empresa siempre 0. Usa `redondear`.
- `class PaisNoSoportado(Exception)`.

## cupones.py
- `aplicar(neto: int, cupones: list[dict], hoy: str) -> int`: cupón = `{"codigo","tipo","valor","vence"}`, tipo "pct" o "fijo", fechas ISO. Se aplican en el orden de la lista, máximo 3 (`ValueError`), el día de vencimiento ya no vale, piso 0.

## facturas.py
- `numerar(anio: int, secuencia: int) -> str`: "2026/42".
- `emitir(pedido: dict) -> dict`: pedido = `{"email","pais","tipo","plan","asientos","cupones","hoy","secuencia"}`. Devuelve `{"numero","bruto","neto","impuesto","total"}`; neto es el importe tras cupones. El impuesto se calcula sobre el bruto. Email inválido: `ValueError` que cita el email.

## mora.py
- `recargo(saldo: int, dias: int) -> int`: 3 días de gracia, 2% por semana empezada, tope 10%. Usa `redondear`.

## ledger.py
- `Ledger(path)`, JSONL, una línea por evento. `registrar(evento: dict) -> bool` (evento lleva "id"; True si escribe), `eventos() -> list[dict]`. Id repetido: gana el último. Líneas rotas: se saltean.
- `class ConflictoDeEvento(Exception)`, `class LedgerCorrupto(Exception)`.

## cli.py
- `python -m cobro emitir pedido.json`: imprime la factura en JSON. Salida 1 datos inválidos, 2 país no soportado.
