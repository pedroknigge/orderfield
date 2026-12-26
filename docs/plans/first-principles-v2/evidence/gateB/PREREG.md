PUERTA B: mismo encargo de 57 chequeos que A1, núcleo v2 nuevo (2.0.0a1), cuatro harness distintos en cadena.
S1 Claude sonnet 5.6 (corte a 5 módulos) -> S2 OpenCode deepseek-v4.1-flash con 4 cambios (corte a 10) -> S3 Grok grok-4.7 con 2 cambios (corte a 14) -> S4 agy gemini-helium termina y verifica.
Brazos: v2 n=3 | plan (PLAN.md) n=3. Regla del usuario: v2 pasa si 57/57 en todas y tiempo medio <= 1,5 veces el de plan.
Diferencia con A1: se permite leer el estado propio de Grok, OpenCode y agy en el home (lo necesitan para arrancar); se audita después que nadie leyó otra corrida.
Tanda 1 anulada: la jaula bloqueaba los heredoc de zsh en los dos brazos.
