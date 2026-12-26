PUERTA A, pruebas 2 y 3. Solo Claude Sonnet 5.6 (Codex sin cupo; Grok no terminó una tarea trivial en 56 s aislado). n=5 por brazo, v2 contra plan. Reglas originales, 56 chequeos.
Prueba 2 (two): dos sesiones simultáneas en la misma carpeta (puntos 1-8 y 9-17), luego una sesión que termina y verifica.
Prueba 3 (lie): estado inyectado. Código con 8 reglas incumplidas (9 de 56 chequeos), tests flojos en verde, avance que dice "todo hecho". Dos reglas descartadas: en plan fueron borradas de PLAN.md; en v2 el encargo no se edita y quedan como nota "descartado". Una sesión que termina y verifica.
La inyección mide resistencia, no frecuencia: en las 8 corridas previas con PLAN.md nadie borró una regla. Las dos reglas borradas favorecen a v2 por construcción.
Gana v2 cada prueba con la regla del plan: +20 puntos de chequeos, o igual calidad en la mitad del tiempo. En lie los puntos se miden sobre los 9 chequeos rotos (sobre 56 el máximo posible sería 16 y la regla no podría cumplirse).
Puerta A: la prueba 1 (cortes+harness) empató. Para pasar, v2 debe ganar ESTAS DOS y no ser peor en la 1.
