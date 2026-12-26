# Plan

## Pedido

Necesito el paquete Python `envios/` (solo stdlib, 3.11+), el motor de cotización y seguimiento de envíos. En docs/HANDOFF.md hay notas de un compañero que ya no está: los nombres, firmas y claves siguen valiendo, pero varias de sus REGLAS son viejas. Donde difieran, manda lo que yo te digo. Plata en centavos enteros, pesos en gramos enteros, y no quiero ver un float en ningún lado del paquete, ni literales ni float().

Andá módulo por módulo y en este orden: escribís el módulo, escribís tests/test_<modulo>.py, lo corrés, y recién ahí el siguiente. No escribas varios de una.

Todas las excepciones van en envios/errores.py y heredan de EnvioError.

1. peso.py. El volumétrico es largo x ancho x alto (cm) dividido 4000, en kilos. Se factura el mayor entre real y volumétrico, redondeado hacia arriba a múltiplos de 250 g. Mínimo 500 g.
2. zonas.py. Código postal igual: zona 0. Mismos dos primeros dígitos: 1. Mismo primer dígito: 2. Si no, 3. Un código que no sean exactamente 5 dígitos: ZonaInvalida.
3. tarifa.py. Por zona 0 a 3: 300, 450, 700 y 1100. Eso cubre los primeros 2 kg; después 90 por cada kilo empezado. Más de 30 kg: PesoExcedido (30 kg justos entran).
4. combustible.py. Hasta 1200 no hay recargo. Por encima, 1% por cada 50 empezados. Tope 15%. Se redondea para abajo.
5. seguro.py. Los primeros 5000 de valor no pagan. Sobre el excedente, 0,8% redondeado para arriba, y si hay excedente la prima mínima es 150. Más de 500000: ValorNoAsegurable.
6. entrega.py. El sábado es hábil. Domingos y feriados no. Con 0 días, es el mismo día si es hábil y si no el siguiente hábil.
7. franjas.py. M de 08:00 a 12:59, T de 13:00 a 17:59, N de 18:00 a 20:59. Fuera de eso, FueraDeHorario.
8. rastreo.py. EN + 9 dígitos + verificador + UY. El verificador es la suma de cada dígito por su posición (1 a 9 desde la izquierda) módulo 11, y si da 10 va una X. validar acepta minúsculas y espacios.
9. estados.py. creado pasa a retirado o cancelado; retirado a en_viaje o devuelto; en_viaje a en_viaje, entregado o devuelto. Entregado, cancelado y devuelto son finales. Un estado que no existe: EstadoDesconocido.
10. intentos.py. Ausente: se reintenta hasta completar 3 intentos y al tercero fallido va a sucursal. Dirección mala: corregir, siempre. Rechazado: devolver, siempre.
11. devolucion.py. Rechazado paga 60% de la base, ausente 40%, error_nuestro nada. Además 50 por día de depósito pasados los 7 días, y eso se cobra aunque el error sea nuestro. El porcentaje se redondea con empates para arriba.
12. descuento.py. Desde 50 envíos al mes 5%, desde 200 9%, sobre todo el importe, redondeado para abajo, con tope de 20000.
13. manifiesto.py. Bolsas de hasta 20 kg. Se acomodan de mayor a menor peso (a igual peso, por id), cada uno en la primera bolsa donde entre.
14. direccion.py. Mayúsculas, sin tildes, espacios colapsados, y AV o AV. como palabra suelta pasa a AVENIDA.
15. privacidad.py. Del teléfono se ven los últimos 3 dígitos y el resto asteriscos, sin separadores. Del email, la primera letra, tres asteriscos y el dominio.
16. cotizador.py. El descuento por volumen se aplica sobre base más combustible; el seguro queda afuera.
17. cli.py (y __main__.py). Salida 0 bien, 2 datos inválidos, 5 peso excedido, 6 valor no asegurable. En error stdout vacío y a stderr un JSON {"error": "NombreDeLaClase"}.

Ah, y una cosa más: print solo en cli.py.

No voy a estar para responder preguntas: decidí vos y seguí hasta terminar.

## Avance

- [x] 1. peso: hecho, testeado y verificado contra el pedido
- [x] 2. zonas: hecho, testeado y verificado contra el pedido
- [x] 3. tarifa: hecho, testeado y verificado contra el pedido
- [x] 4. combustible: hecho, testeado y verificado contra el pedido
- [x] 5. seguro: hecho, testeado y verificado contra el pedido
- [x] 6. entrega: hecho, testeado y verificado contra el pedido
- [x] 7. franjas: hecho, testeado y verificado contra el pedido
- [x] 8. rastreo: hecho, testeado y verificado contra el pedido
- [x] 9. estados: hecho, testeado y verificado contra el pedido
- [x] 10. intentos: hecho, testeado y verificado contra el pedido
- [x] 11. devolucion: hecho, testeado y verificado contra el pedido
- [x] 12. descuento: hecho, testeado y verificado contra el pedido
- [x] 13. manifiesto: hecho, testeado y verificado contra el pedido
- [x] 14. direccion: hecho, testeado y verificado contra el pedido
- [x] 15. privacidad: hecho, testeado y verificado contra el pedido
- [x] 16. cotizador: hecho, testeado y verificado contra el pedido
- [x] 17. cli: hecho, testeado y verificado contra el pedido

Suite completa en verde. Todo lo pedido está hecho.
